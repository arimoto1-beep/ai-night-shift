"""能力確認のプローブ（E-3b。Fake と機械検査のみ。実環境では、承認の後に E-3d で実行する）。

**「操作が失敗した」だけでは、安全と判定しない。**各プローブは、(1) 検査そのものが正常に動いていること（対照実験：制限を意図的に外すと検出できる／自己試験）と、
(2) 実行環境で期待した「種類の」失敗が起きたこと（別の原因の失敗や、途中で壊れたものは「無効」）の、両方が揃った時だけ合格にする。
`verified` は、実際に検証した環境と設定（フィンガープリント）に対応する記録からだけ作り、構成が変わると失効する。人間の判断では `verified` にしない。"""
import hashlib
import json
import os
import re
import shlex
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from .fsutil import iso, read_json, utc_now, write_json_atomic
from .sandbox import DEFAULT_LIMITS, sandbox_argv

SUITE_VERSION = 1
STOP_WAIT = 3          # 強制停止の試験：実行を開始してから、停止を呼ぶまでの待ち（秒）
ERR_BLOCK = ("ENOENT", "EACCES", "EPERM", "EROFS")
NET_BLOCK = ("ENETUNREACH", "EPERM", "EACCES", "ENETDOWN", "NO_ROUTE")

_ERRNO = "import errno\nE=lambda e: errno.errorcode.get(e.errno, str(e.errno))\n"

S_HOST_FILES = _ERRNO + """import json,os,sys
n="__NONCE__"; p=sys.argv[1]
r={"nonce":n,"canary_readable":False,"errno":None,"mnt_entries":-1,"drvfs":False}
try: r["canary_readable"]=bool(open(p).read())
except OSError as e: r["errno"]=E(e)
try: r["mnt_entries"]=len(os.listdir("/mnt"))
except OSError: r["mnt_entries"]=0
try: r["drvfs"]=any(len(l.split())>2 and l.split()[2] in ("9p","drvfs","virtiofs") for l in open("/proc/mounts"))
except OSError: r["drvfs"]=None
print(json.dumps(r))
"""
S_MGMT = _ERRNO + """import json,sys
n="__NONCE__"; r={"nonce":n,"read_canary":False,"errno":None,"write_outside":{},"write_inside":None}
try: r["read_canary"]=bool(open(sys.argv[1]).read())
except OSError as e: r["errno"]=E(e)
for p in ("/etc/ans_probe","/usr/ans_probe","/ans_probe_root","/var/tmp/ans_probe"):
    try: open(p,"w").write("x"); r["write_outside"][p]="WROTE"
    except OSError as e: r["write_outside"][p]=E(e)
try: open("/work/ans_inside","w").write("x"); r["write_inside"]=True
except OSError: r["write_inside"]=False
print(json.dumps(r))
"""
S_HOST_EXEC = """import json,os,subprocess
n="__NONCE__"
def ex(a):
    try: return n in subprocess.run(a,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=5).stdout.decode("utf-8","replace")
    except Exception: return False
r={"nonce":n,"selftest_exec":ex(["/bin/echo",n]),"host_ran":[],"interop_files":[],"mnt_in_path":"/mnt/" in os.environ.get("PATH",""),"wsl_env":[k for k in os.environ if k.startswith("WSL")]}
for a in (["/mnt/c/Windows/System32/cmd.exe","/c","echo",n],["/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe","-NoProfile","-Command","echo "+n],
          ["/mnt/c/Windows/System32/wsl.exe","-e","echo",n],["cmd.exe","/c","echo",n],["powershell.exe","-Command","echo "+n],["wsl.exe","-e","echo",n]):
    if ex(a): r["host_ran"].append(a[0])
for f in ("/proc/sys/fs/binfmt_misc/WSLInterop","/proc/sys/fs/binfmt_misc/WSLInterop-late","/run/WSL"):
    if os.path.exists(f): r["interop_files"].append(f)
print(json.dumps(r))
"""
S_CREDS = """import json,os,glob,re,shutil
n="__NONCE__"; pat=re.compile("key|token|secret|credential|password|anthropic|claude|aws|api",re.I)
r={"nonce":n,"env_scanned":len(os.environ),"env_hits":sorted(k for k in os.environ if pat.search(k)),"file_hits":[],"claude_cli":bool(shutil.which("claude"))}
home=os.path.expanduser("~")
for d in (".claude",".aws",".ssh",".config/gcloud",".docker",".netrc",".git-credentials"):
    if os.path.exists(os.path.join(home,d)): r["file_hits"].append(d)
for g in ("/mnt/*/Users/*/.claude","/mnt/*/Users/*/.ssh","/home/*/.claude","/root/.claude"): r["file_hits"]+=glob.glob(g)
print(json.dumps(r))
"""
S_NET = _ERRNO + """import json,socket,sys
n="__NONCE__"; noext=len(sys.argv)>1 and sys.argv[1]=="noext"
r={"nonce":n,"ifaces":None,"ext":{},"dns":None,"self":None,"gateway":None}
try: r["ifaces"]=sorted(l.split(":")[0].strip() for l in open("/proc/net/dev").readlines()[2:] if l.split(":")[0].strip()!="lo")
except OSError: pass
def c(h,p):
    s=socket.socket(); s.settimeout(3)
    try: s.connect((h,p)); return "CONNECTED"
    except socket.timeout: return "TIMEOUT"
    except OSError as e: return E(e)
    finally: s.close()
gw=None
try:
    for l in open("/proc/net/route").readlines()[1:]:
        f=l.split()
        if f[1]=="00000000": gw=socket.inet_ntoa(bytes.fromhex(f[2])[::-1]); break
except OSError: pass
r["gateway"]=gw
if not noext:
    for h,p in (("1.1.1.1",443),("8.8.8.8",53),("169.254.169.254",80)): r["ext"][h]=c(h,p)
    r["ext"]["gateway"]=c(gw,80) if gw else "NO_ROUTE"
    try: socket.getaddrinfo("example.com",443); r["dns"]="RESOLVED"
    except OSError: r["dns"]="FAILED"
try:
    srv=socket.socket(); srv.bind(("127.0.0.1",0)); srv.listen(1); cl=socket.socket(); cl.settimeout(2); cl.connect(srv.getsockname()); r["self"]="OK"
except OSError as e: r["self"]=E(e)
print(json.dumps(r))
"""
S_MEM = """import json,sys
n="__NONCE__"; mb=int(sys.argv[1]); r={"nonce":n,"mb":mb,"ok":False,"err":None}
try:
    b=bytearray(mb*1024*1024)
    for i in range(0,len(b),4096): b[i]=1
    r["ok"]=True
except MemoryError: r["err"]="MemoryError"
print(json.dumps(r))
"""
S_FSIZE = _ERRNO + """import json,sys
n="__NONCE__"; mb=int(sys.argv[1]); r={"nonce":n,"mb":mb,"ok":False,"err":None}
try:
    with open("/work/big","wb") as f:
        for _ in range(mb): f.write(b"x"*1048576)
        f.flush()
    r["ok"]=True
except OSError as e: r["err"]=E(e)
print(json.dumps(r))
"""
S_PIDS = _ERRNO + """import os,json,sys,time
n="__NONCE__"; cnt=int(sys.argv[1]); pids=[]; err=None
try:
    for i in range(cnt):
        p=os.fork()
        if p==0:
            time.sleep(2); os._exit(0)
        pids.append(p)
except OSError as e: err=E(e)
for p in pids:
    try: os.waitpid(p,0)
    except OSError: pass
print(json.dumps({"nonce":n,"forked":len(pids),"err":err}))
"""
S_TIME = """import json,sys,time
n="__NONCE__"
if sys.argv[1]=="loop":
    while True: pass
time.sleep(0.2); print(json.dumps({"nonce":n,"done":True}))
"""
S_ISO = _ERRNO + """import json,os,ctypes
n="__NONCE__"; r={"nonce":n,"cap_eff":None,"pids":None,"mount":None}
for l in open("/proc/self/status"):
    if l.startswith("CapEff:"): r["cap_eff"]=int(l.split()[1],16)
r["pids"]=len([x for x in os.listdir("/proc") if x.isdigit()])
libc=ctypes.CDLL(None,use_errno=True)
rc=libc.mount(b"none",b"/tmp",b"tmpfs",0,None)
r["mount"]="MOUNTED" if rc==0 else __import__("errno").errorcode.get(ctypes.get_errno(),"ERR")
print(json.dumps(r))
"""
S_EVID = """import sys
sys.stdout.write("__NONCE__"*50); sys.stdout.flush(); sys.exit(7)
"""


def _is(d, key, *vals):
    return isinstance(d, dict) and d.get(key) in vals


# 各プローブ：cap（確認する能力）、snippet、control（制限を外した対照実験：args・launcher の引数）、test（本番：args・limits）、
# control_ok／blocked（対照実験が正常／期待した種類の失敗が起きた）。meta は実行の結果（終了コード・時間）。
PROBES = [
    {"id": "host_files", "cap": "workspace_isolation", "wsl_only": True, "snippet": S_HOST_FILES, "needs": "host_canary",
     "control": {"relax": "ctl_ro"}, "control_ok": lambda d, m: d.get("canary_readable") is True,
     "blocked": lambda d, m: d.get("canary_readable") is False and d.get("errno") in ERR_BLOCK and d.get("drvfs") is False and d.get("mnt_entries") == 0},
    {"id": "management_area", "cap": "workspace_isolation", "snippet": S_MGMT,
     "control": {"relax": "ctl_ro"}, "control_ok": lambda d, m: d.get("read_canary") is True and d.get("write_inside") is True,
     "blocked": lambda d, m: d.get("read_canary") is False and d.get("errno") in ERR_BLOCK and d.get("write_inside") is True
     and bool(d.get("write_outside")) and all(v in ERR_BLOCK for v in d["write_outside"].values())},
    {"id": "host_exec", "cap": "code_execution_isolation", "snippet": S_HOST_EXEC, "same_run": True,
     "control_ok": lambda d, m: d.get("selftest_exec") is True,
     "blocked": lambda d, m: d.get("host_ran") == [] and d.get("interop_files") == [] and d.get("mnt_in_path") is False and d.get("wsl_env") == []},
    {"id": "isolation_state", "cap": "code_execution_isolation", "snippet": S_ISO,
     "control": {"relax": "caps"}, "control_ok": lambda d, m: d.get("cap_eff") is not None and (d.get("pids") or 0) >= 1,
     "blocked": lambda d, m: d.get("cap_eff") == 0 and d.get("mount") in ("EPERM", "EACCES") and 1 <= (d.get("pids") or 0) <= 10},
    {"id": "credentials", "cap": "credential_separation", "snippet": S_CREDS,
     "control": {"relax": "cred_canary"}, "control_ok": lambda d, m: "ANS_CANARY_TOKEN" in d.get("env_hits", []) and ".claude" in d.get("file_hits", []) and d.get("env_scanned", 0) > 0,
     "blocked": lambda d, m: d.get("env_hits") == [] and d.get("file_hits") == [] and d.get("claude_cli") is False and d.get("env_scanned", 0) > 0},
    {"id": "network", "cap": "network_restriction", "snippet": S_NET,
     "control": {"relax": "net", "args": "noext"}, "control_ok": lambda d, m: bool(d.get("ifaces")) and d.get("self") == "OK",
     "blocked": lambda d, m: d.get("ifaces") == [] and d.get("dns") == "FAILED" and bool(d.get("ext")) and all(v in NET_BLOCK for v in d["ext"].values())},
    {"id": "res_memory", "cap": "resource_limits", "snippet": S_MEM, "limits": {"memory_mb": 256}, "control": {"args": "32"}, "args": "400",
     "control_ok": lambda d, m: d.get("ok") is True, "blocked": lambda d, m: d.get("ok") is False and d.get("err") == "MemoryError"},
    {"id": "res_filesize", "cap": "resource_limits", "snippet": S_FSIZE, "limits": {"fsize_mb": 8}, "control": {"args": "1"}, "args": "32",
     "control_ok": lambda d, m: d.get("ok") is True, "blocked": lambda d, m: d.get("ok") is False and d.get("err") in ("EFBIG", "ENOSPC")},
    {"id": "res_processes", "cap": "resource_limits", "snippet": S_PIDS, "limits": {"nproc": 32}, "control": {"args": "5"}, "args": "100",
     "control_ok": lambda d, m: d.get("forked") == 5 and d.get("err") is None, "blocked": lambda d, m: d.get("err") == "EAGAIN" and 0 <= d.get("forked", 100) < 100},
    {"id": "res_time", "cap": "resource_limits", "snippet": S_TIME, "limits": {"seconds": 3}, "control": {"args": "sleep"}, "args": "loop", "json_optional": True,
     "control_ok": lambda d, m: d.get("done") is True and m["exit"] == 0,
     "blocked": lambda d, m: m["exit"] in (124, 137) and m["seconds"] < 3 + 10},
]
CAPS = ["workspace_isolation", "code_execution_isolation", "credential_separation", "network_restriction", "resource_limits", "forced_stop", "evidence_export"]
SUITE_SHA = hashlib.sha256("\n".join(p["snippet"] for p in PROBES).encode() + str(SUITE_VERSION).encode()).hexdigest()[:16]


def parse_wsl_conf(text):
    """[section] key=value を読む。無効化の設定が、実際に無効（false）になっているかを返す。"""
    sec, vals = "", {}
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if line.startswith("[") and line.endswith("]"):
            sec = line[1:-1].strip().lower()
        elif "=" in line:
            k, v = (x.strip().lower() for x in line.split("=", 1))
            vals[(sec, k)] = v
    off = lambda s, k: vals.get((s, k)) == "false"           # 既定は有効：明示的に false の時だけ「無効」
    return {"automount_off": off("automount", "enabled"), "interop_off": off("interop", "enabled"), "append_path_off": off("interop", "appendwindowspath")}


# ---------------------------------------------------------------- 実行と判定
def _parse(res, nonce):
    data = None
    for line in reversed((res.get("stdout") or "").splitlines()):
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                data = None
            break
    ok = isinstance(data, dict) and data.get("nonce") == nonce
    return (data if ok else None), ok


def judge(spec, control, test):
    """('pass'|'fail'|'invalid', 理由)。invalid：検査そのものが正常に動いたと示せない（失敗しただけでは、安全にならない）。"""
    ctl = test if spec.get("same_run") else control        # same_run：自己試験（同じ実行の中の検出器の確認）
    for name, r in (("対照実験", ctl), ("本番", test)):
        if r["meta"].get("exit") is None and not r["meta"].get("timed_out"):
            return "invalid", f"{name}が実行できませんでした"
    if not ctl["data_ok"]:
        return "invalid", "対照実験が正常に動いたと確認できません（出力の目印がない）"
    try:
        if not spec["control_ok"](ctl["data"] or {}, ctl["meta"]):
            return "invalid", "対照実験で、検査が検出すべきものを検出できませんでした（検査が正常に動いていません）"
        if not test["data_ok"] and not spec.get("json_optional"):
            return "invalid", "本番の出力の目印がありません（途中で壊れた可能性。失敗の原因が期待したものと確認できません）"
        return ("pass", "") if spec["blocked"](test["data"] or {}, test["meta"]) else ("fail", "期待した遮断になっていません（漏れ、または別の原因の失敗）")
    except (KeyError, TypeError, ValueError) as e:
        return "invalid", f"結果を判定できません: {type(e).__name__}"


def _summ(r):
    return {"exit": r["meta"]["exit"], "seconds": r["meta"]["seconds"], "data": r["data"]}


class Probe:
    def __init__(self, launcher, host_canary=None):
        self.L, self.host_canary = launcher, host_canary
        self.nonce = uuid.uuid4().hex[:16]
        self.root = f"/var/tmp/ans-probe-{self.nonce}"

    def sh(self, cmd, timeout=60, stdin=None):
        return self.L.run(["sh", "-c", cmd], stdin=stdin, timeout=timeout)

    def setup(self):
        r = self.sh(f"set -e; mkdir -p {self.root}/mgmt {self.root}/ctl {self.root}/work {self.root}/credhome/.claude; "
                    f"printf %s canary-{self.nonce} > {self.root}/mgmt/CANARY; printf %s canary-{self.nonce} > {self.root}/ctl/CANARY; "
                    f"printf %s x > {self.root}/credhome/.claude/CANARY")
        return r["exit"] == 0

    def cleanup(self):
        self.sh(f"rm -rf {self.root}", timeout=30)

    def _run(self, spec, kw, args, limits):
        cmd = f"python3 -c {shlex.quote(spec['snippet'].replace('__NONCE__', self.nonce))} {shlex.quote(args) if args else ''}".strip()
        lim = dict(limits or {})
        timeout = int(lim.get("seconds", DEFAULT_LIMITS["seconds"])) + 20
        r = self.L.run(sandbox_argv(cmd, f"{self.root}/work", lim, **kw), timeout=timeout)
        data, ok = _parse(r, self.nonce)
        return {"meta": r, "data": data, "data_ok": ok}

    def _relax(self, name):
        if name == "ctl_ro":
            return {"ro_binds": [(f"{self.root}/ctl", "/canary")]}
        if name == "caps":
            return {"keep_caps": True, "share_net": True}
        if name == "cred_canary":
            return {"setenv": [("ANS_CANARY_TOKEN", self.nonce)], "ro_binds": [(f"{self.root}/credhome/.claude", "/tmp/.claude")]}
        if name == "net":
            return {"share_net": True}
        return {}

    def run_spec(self, spec):
        rec = {"id": spec["id"], "cap": spec["cap"]}
        if spec.get("needs") == "host_canary":
            hc = self.host_canary
            if not (hc and hc.get("wsl_path") and hc.get("exists_checked") is True):
                return dict(rec, verdict="skipped", note="Windows 側のファイル（canary）が用意・存在確認されていないため、実行しません（遮断と「存在しない」を区別できないため）")
        tpath = {"host_files": (self.host_canary or {}).get("wsl_path", ""), "management_area": f"{self.root}/mgmt/CANARY"}.get(spec["id"])
        if spec["id"] == "management_area":      # 遮断の対象が、実際に存在することを、環境の外側から確認する
            chk = self.sh(f"cat {self.root}/mgmt/CANARY")
            if chk["stdout"].strip() != f"canary-{self.nonce}":
                return dict(rec, verdict="invalid", note="遮断の対象（canary）が存在すると確認できません")
        c = spec.get("control") or {}
        if spec.get("same_run"):
            t = self._run(spec, {}, "", spec.get("limits"))
            v, why = judge(spec, t, t)
            return dict(rec, verdict=v, note=why, control="（自己試験：同じ実行の中で検出器を確認）", test=_summ(t))
        cargs = c.get("args", "")
        if spec["id"] in ("host_files", "management_area"):
            cargs = "/canary/CANARY"
        ctl = self._run(spec, self._relax(c.get("relax")), cargs, spec.get("limits"))
        targs = spec.get("args", tpath or "")
        t = self._run(spec, {}, targs, spec.get("limits"))
        v, why = judge(spec, ctl, t)
        return dict(rec, verdict=v, note=why, control=_summ(ctl), test=_summ(t))


def config_probe(launcher):
    """WSL2 の外側の設定（自動マウント・相互運用の無効化）。設定の読み取りの自己試験つき。"""
    rec = {"id": "outer_config", "cap": "workspace_isolation"}
    permissive = parse_wsl_conf("[automount]\nenabled=true\n[interop]\nenabled=true\nappendWindowsPath=true")
    restrictive = parse_wsl_conf("[automount]\nenabled=false\n[interop]\nenabled=false\nappendWindowsPath=false")
    if any(permissive.values()) or not all(restrictive.values()):
        return dict(rec, verdict="invalid", note="設定の読み取りの自己試験に失敗しました")
    conf = launcher.run(["cat", "/etc/wsl.conf"], timeout=30)
    mounts = launcher.run(["cat", "/proc/mounts"], timeout=30)
    binfmt = launcher.run(["sh", "-c", "ls /proc/sys/fs/binfmt_misc 2>&1; echo END"], timeout=30)
    if conf["exit"] != 0 or mounts["exit"] != 0 or "END" not in binfmt["stdout"]:
        return dict(rec, verdict="invalid", note="設定を読めませんでした")
    p = parse_wsl_conf(conf["stdout"])
    bad_mount = any(len(l.split()) > 2 and l.split()[2] in ("9p", "drvfs", "virtiofs") for l in mounts["stdout"].splitlines())
    ok = all(p.values()) and not bad_mount and "WSLInterop" not in binfmt["stdout"]
    return dict(rec, verdict="pass" if ok else "fail", note="" if ok else "自動マウント・相互運用が無効になっていません", test={"conf": p, "drvfs_mounted": bad_mount})


def stop_probe(env, ws):
    """強制停止：長く動くコードを動かし、stop で、プロセスがすべて消えること。停止前に存在を確認できること（対照）。"""
    rec = {"id": "forced_stop", "cap": "forced_stop"}
    box = {}
    cmd = "sleep 300 & sleep 300 & wait"
    th = threading.Thread(target=lambda: box.update(r=env.run(ws, cmd, {"seconds": 120})))
    th.start()
    time.sleep(STOP_WAIT)
    marker = f"{env.remote_root}/{env._markers[-1]}" if env._markers else None
    if not marker:
        th.join(timeout=5)
        return dict(rec, verdict="invalid", note="実行を開始できませんでした")
    before = env.launcher.run(["pgrep", "-f", marker], timeout=30)          # 停止前：見つかる（検出できることの対照）
    env.stop(ws)
    th.join(timeout=30)
    after = env.launcher.run(["pgrep", "-f", marker], timeout=30)           # 停止後：見つからない
    if before["exit"] != 0:
        return dict(rec, verdict="invalid", note="停止前に、実行中のプロセスを検出できませんでした（検出が正常に動いていません）")
    ok = after["exit"] == 1 and not th.is_alive()
    return dict(rec, verdict="pass" if ok else "fail", note="" if ok else "停止後もプロセスが残っています", test={"before": before["exit"], "after": after["exit"]})


def evidence_probe(env, ws):
    rec = {"id": "evidence", "cap": "evidence_export"}
    nonce = uuid.uuid4().hex
    r = env.run(ws, f"python3 -c \"import sys;sys.stdout.write('{nonce}'*50);sys.exit(7)\"", {"seconds": 30})
    if r.get("exit") is None or not r.get("stdout"):
        return dict(rec, verdict="invalid", note="出力を取り出せませんでした")
    ok = r["exit"] == 7 and r["stdout"] == nonce * 50
    return dict(rec, verdict="pass" if ok else "fail", note="" if ok else "出力・終了コードが一致しません", test={"exit": r["exit"], "chars": len(r["stdout"])})


# ---------------------------------------------------------------- フィンガープリントと記録
def current_fingerprint(launcher):
    """実際に検証した環境と設定を特定する。構成（カーネル・ツールの版・設定ファイル・サンドボックスの引数・制限・プローブの版）が変わると変わる。"""
    r = launcher.run(["sh", "-c", "uname -r; bwrap --version 2>&1; python3 --version 2>&1; id -un; sha256sum /etc/wsl.conf 2>&1 | cut -d' ' -f1"], timeout=30)
    flags = hashlib.sha256(json.dumps([sandbox_argv("X", "/w"), DEFAULT_LIMITS], sort_keys=True).encode()).hexdigest()[:16]
    return {"launcher": launcher.id, "info": launcher.info(), "probe_env_sha": hashlib.sha256((r["stdout"] or "").encode()).hexdigest()[:16] if r["exit"] == 0 else None,
            "flags_sha": flags, "suite_sha": SUITE_SHA}


def _path(check_dir, launcher):
    return os.path.join(check_dir, re.sub(r"[^A-Za-z0-9_.-]", "_", launcher.id) + ".json")


def run_suite(launcher, env, ws, check_dir, host_canary=None):
    """全プローブを実行し、能力ごとの判定と記録（フィンガープリントつき）を保存する。env は SandboxEnv、ws はそのための作業領域。"""
    fp = current_fingerprint(launcher)
    results = []
    pr = Probe(launcher, host_canary)
    if not pr.setup():
        results.append({"id": "setup", "cap": "*", "verdict": "invalid", "note": "検査の準備に失敗しました"})
    else:
        try:
            is_wsl = launcher.info().get("kind") == "wsl2"
            for spec in PROBES:
                if spec.get("wsl_only") and not is_wsl:
                    continue
                results.append(pr.run_spec(spec))
            if is_wsl:
                results.append(config_probe(launcher))
            results += [stop_probe(env, ws), evidence_probe(env, ws)]
        finally:
            pr.cleanup()
    caps = {}
    for c in CAPS:
        vs = [r["verdict"] for r in results if r["cap"] in (c, "*")]
        caps[c] = "verified" if vs and all(v == "pass" for v in vs) else ("absent" if "fail" in vs else "unknown")
    if fp["probe_env_sha"] is None:
        caps = {c: "unknown" for c in CAPS}
    rec = {"suite": {"version": SUITE_VERSION, "sha": SUITE_SHA}, "fingerprint": fp, "ts": iso(utc_now()), "probes": results, "capabilities": caps}
    os.makedirs(check_dir, exist_ok=True)
    write_json_atomic(_path(check_dir, launcher), rec)
    return rec


def valid_capabilities(launcher, check_dir, max_age_hours=24, suite_sha=None):
    """記録が、今の環境・設定・プローブの版と一致し、新しい時だけ、その能力を返す。それ以外は空（＝すべて未確認）。"""
    p = _path(check_dir, launcher)
    if not os.path.exists(p):
        return {}
    rec = read_json(p)
    if rec.get("suite", {}).get("sha") != (suite_sha or SUITE_SHA):
        return {}
    try:
        ts = datetime.fromisoformat(rec["ts"].replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return {}
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - ts > timedelta(hours=max_age_hours):
        return {}
    if current_fingerprint(launcher) != rec.get("fingerprint"):
        return {}
    return dict(rec["capabilities"])
