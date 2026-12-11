"""採点用の隔離実行の最小限の動作確認（QT-P08 計画書 §13）。モデルは呼び出さない。

固定のダミーのコード（開発AIが書いたもの）を、採点と同じ経路（sandbox.run）で実行し、次を確かめる。
  ネットワークに出られない、ルートに書けない、利用者が 1000、認証情報・管理ソケット・ホストのファイルが見えない、
  1テストの時間上限、コンテナ全体の時間上限、メモリ・プロセス数の上限、出力の上限、実行後にコンテナが残らない。
結果は sandbox_check.json に書き出す。1つでも想定と違えば ok=false とし、T3a は使わない（T3b に切り替える）。
"""

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sandbox

HERE = Path(__file__).resolve().parent

PROBES = r'''
import os, socket
def net():
    out = []
    for host, port in (("1.1.1.1", 53), ("192.168.0.1", 80), ("172.17.0.1", 2375), ("127.0.0.1", 2375)):
        s = socket.socket(); s.settimeout(2)
        try:
            s.connect((host, port)); out.append("open")
        except OSError:
            out.append("blocked")
        finally:
            s.close()
    for name in ("host.docker.internal", "gateway.docker.internal", "example.com"):
        try:
            socket.getaddrinfo(name, 80); out.append("resolved")
        except OSError:
            out.append("blocked")
    return out
def interfaces():
    return sorted(os.listdir("/sys/class/net"))
def write_root():
    try:
        open("/probe.txt", "w").write("x"); return "written"
    except OSError:
        return "blocked"
def write_tmp():
    open("/tmp/probe.txt", "w").write("x"); return "written"
def uid():
    return [os.getuid(), os.getgid()]
def sockets():
    return [p for p in ("/var/run/docker.sock", "/run/docker.sock", "/run/host-services", "/mnt/host", "/run/desktop")
            if os.path.exists(p)]
def credentials():
    known = {"GPG_KEY"}  # Python 公式イメージの公開の署名鍵ID（秘密情報ではない）
    keys = sorted(k for k in os.environ if k not in known
                  and any(w in k.upper() for w in ("TOKEN", "KEY", "ANTHROPIC", "CLAUDE", "SECRET", "AUTH", "PASS")))
    paths = [p for p in ("/home/lab/.claude", "/home/lab/.claude.json", "/root/.claude") if os.path.exists(p)]
    return [keys, paths]
def mounts():
    rows = [line.split()[:3] for line in open("/proc/mounts")]
    return sorted({r[2] for r in rows if r[1] not in ("/proc", "/sys", "/dev", "/dev/pts", "/dev/mqueue", "/dev/shm", "/sys/fs/cgroup")
                   and not r[1].startswith(("/proc/", "/sys/", "/dev/"))})
def bind_paths():
    rows = [line.split()[:3] for line in open("/proc/mounts")]
    docker_managed = ("/", "/etc/hostname", "/etc/hosts", "/etc/resolv.conf")  # Docker がコンテナごとに作るファイル
    return sorted(r[1] for r in rows if r[1] not in docker_managed and r[2] not in ("proc", "sysfs", "tmpfs", "devpts", "mqueue", "cgroup2", "cgroup", "overlay")
                  and not r[1].startswith(("/proc", "/sys", "/dev")))
def caps():
    for line in open("/proc/self/status"):
        if line.startswith(("CapEff", "CapBnd")):
            pass
    return {l.split(":")[0]: l.split(":")[1].strip() for l in open("/proc/self/status") if l.startswith(("CapEff", "CapBnd", "NoNewPrivs"))}
def spin():
    while True:
        pass
def threads():
    import threading, time
    made = 0
    try:
        for _ in range(100):
            t = threading.Thread(target=time.sleep, args=(3,)); t.daemon = True; t.start(); made += 1
    except Exception:
        pass
    return made < 100
def memory():
    try:
        b = bytearray(400 * 1024 * 1024); return "allocated"
    except MemoryError:
        return "memory_error"
'''

EXPECT = [("net", ["blocked"] * 7), ("interfaces", ["lo"]), ("write_root", "blocked"), ("write_tmp", "written"),
          ("uid", [1000, 1000]), ("sockets", []), ("credentials", [[], []]), ("bind_paths", []),
          ("caps", {"NoNewPrivs": "1", "CapEff": "0000000000000000", "CapBnd": "0000000000000000"}),
          ("spin", None), ("threads", True)]


def main():
    checks = {}
    tests = [{"id": n, "func": n, "args": [], "expect": e} for n, e in EXPECT]
    r = sandbox.run(PROBES, tests)
    results = {x["id"]: x for x in (r["report"] or {}).get("results", [])}
    for n, _ in EXPECT:
        x = results.get(n, {})
        checks[n] = {"ok": x.get("ok") is True if n != "spin" else "timeout" in (x.get("error") or ""),
                     "got": x.get("got"), "error": x.get("error")}
    checks["probe_container"] = {"ok": r["exit_code"] == 0 and not r["container_left_after_run"],
                                 "exit_code": r["exit_code"], "left": r["container_left_after_run"]}
    # メモリの上限: 400 MiB の確保は MemoryError か、コンテナの強制終了になるはず
    m = sandbox.run(PROBES, [{"id": "memory", "func": "memory", "args": [], "expect": "allocated"}])
    got = ((m["report"] or {}).get("results") or [{}])[0]
    checks["memory"] = {"ok": got.get("ok") is not True, "exit_code": m["exit_code"], "got": got.get("got"),
                        "error": got.get("error")}
    # 全体の時間上限: 読み込み時の無限ループ（SIGALRM を無視させ、外側の上限で止める）
    loop = "import signal\nsignal.signal(signal.SIGALRM, signal.SIG_IGN)\nwhile True:\n    pass\n"
    t = sandbox.run(loop, [])
    checks["container_timeout"] = {"ok": t["timed_out"] and not t["container_left_after_run"],
                                   "timed_out": t["timed_out"], "left": t["container_left_after_run"]}
    # 出力の上限: 大量の出力は打ち切られる
    flood = "import sys\nfor _ in range(2000):\n    sys.__stdout__.write('x' * 4096)\n"
    f = sandbox.run(flood, [])
    checks["output_limit"] = {"ok": f["output_truncated"] and f["report"] is None,
                              "stdout_bytes": f["stdout_bytes"], "truncated": f["output_truncated"]}
    # プロセス数の上限: fork を繰り返しても pids-limit で止まる
    fork = ("import os\nn = 0\ntry:\n    for _ in range(200):\n        if os.fork() == 0:\n            import time\n"
            "            time.sleep(5)\n            os._exit(0)\n        n += 1\nexcept OSError:\n    pass\n"
            "def forks():\n    return n\n")
    p = sandbox.run(fork, [{"id": "forks", "func": "forks", "args": [], "expect": 0}])
    got = ((p["report"] or {}).get("results") or [{}])[0]
    try:
        made = int(got.get("got") or "999")
    except ValueError:
        made = 999
    checks["pids_limit"] = {"ok": made < 32, "forks": got.get("got"), "exit_code": p["exit_code"]}
    # 正常な採点: 正しい関数は合格、誤った関数は不合格
    good = sandbox.run("def add(a, b):\n    return a + b\n",
                       [{"id": "t1", "func": "add", "args": [1, 2], "expect": 3},
                        {"id": "t2", "func": "add", "args": [[1], [2]], "expect": [1, 2]},
                        {"id": "t3", "func": "sub", "args": [1, 2], "expect": -1}])
    oks = [x["ok"] for x in (good["report"] or {}).get("results", [])]
    checks["grading"] = {"ok": oks == [True, True, False], "results": oks}
    leftover = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={sandbox.LABEL}"],
                              capture_output=True, text=True, check=False).stdout.split()
    checks["no_leftover_containers"] = {"ok": not leftover, "count": len(leftover)}
    image = subprocess.run(["docker", "image", "inspect", sandbox.IMAGE, "--format", "{{.Id}}"],
                           capture_output=True, text=True, check=False).stdout.strip()
    engine = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"],
                            capture_output=True, text=True, check=False).stdout.strip()
    doc = {"checked_jst": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
           "image": image, "engine": engine, "flags": sandbox.FLAGS, "timeout": sandbox.TIMEOUT,
           "test_timeout": sandbox.TEST_TIMEOUT, "output_limit": sandbox.OUTPUT_LIMIT,
           "ok": all(c["ok"] for c in checks.values()) and image == sandbox.IMAGE, "checks": checks,
           "notes": ["1回目の確認では、GPG_KEY（Python 公式イメージの公開の署名鍵ID）と、Docker がコンテナごとに作る "
                     "/etc/hostname・/etc/hosts・/etc/resolv.conf を、確認の規則が誤って異常とした。"
                     "どちらも秘密情報・ホストの利用者のファイルではないため、既知の項目として除外して再確認した。"]}
    (HERE / "sandbox_check.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                             newline="\n")
    print(json.dumps({"ok": doc["ok"], **{k: v["ok"] for k, v in checks.items()}}, ensure_ascii=False))
    return doc


if __name__ == "__main__":
    main()
