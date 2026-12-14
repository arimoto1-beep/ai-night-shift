"""Linux 実行層と、起動方法（E-3b。Fake と機械検査のみ。実環境は未構築・未承認）。

生成コードの確認コマンドを、軽量サンドボックス（bubblewrap）の中で実行する、環境に依存しない部品。
起動方法だけを差し替える：Linux 本体なら直接（LocalLauncher）、Windows なら wsl.exe 経由（WslLauncher）。
Windows 固有の部分は WslLauncher に閉じ込める（WSL2 を必須条件にしない）。AI サービスへの通信は AI アダプタの側で、生成コードの通信とは別。
サンドボックスの安全性は、ここでは確かめられない（組み立てた引数の試験だけ）。実機で probes.py のプローブが確かめる。"""
import io
import os
import subprocess
import tarfile
import time
import uuid

from .env import FakeWorkspaceEnv

FORBIDDEN_DISTROS = ("docker-desktop", "docker-desktop-data")      # 既存のサービスの領域。決して使わない
DEFAULT_LIMITS = {"seconds": 60, "memory_mb": 512, "nproc": 64, "fsize_mb": 16, "nofile": 256}
MAX_OUTPUT = 1_000_000


def sandbox_argv(command, workdir, limits=None, share_net=False, ro_binds=(), setenv=(), keep_caps=False):
    """サンドボックスの中で command（sh -c）を実行する引数。既定は、すべての名前空間を分離（通信なし）・環境変数なし・権限なし・作業領域だけ書ける。
    share_net・ro_binds・setenv・keep_caps は、プローブの「対照実験」（制限を意図的に外した実行）のためだけに使う。"""
    lim = dict(DEFAULT_LIMITS, **(limits or {}))
    argv = ["timeout", "-s", "KILL", str(lim["seconds"]),
            "prlimit", f"--as={lim['memory_mb'] * 1024 * 1024}", f"--nproc={lim['nproc']}", f"--fsize={lim['fsize_mb'] * 1024 * 1024}",
            f"--nofile={lim['nofile']}", "--core=0", "--",
            "bwrap"]
    argv += (["--unshare-user", "--unshare-ipc", "--unshare-pid", "--unshare-uts", "--unshare-cgroup-try"] if share_net else ["--unshare-all"])
    argv += ["--die-with-parent", "--new-session", "--clearenv"]
    if not keep_caps:
        argv += ["--cap-drop", "ALL"]
    argv += ["--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
             "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/home", "--bind", workdir, "/work", "--chdir", "/work"]
    for src, dst in ro_binds:
        argv += ["--ro-bind", src, dst]
    argv += ["--remount-ro", "/"]                 # ルート自体を読み取り専用に（書けるのは作業領域と /tmp だけ）
    env = [("PATH", "/usr/bin:/bin"), ("HOME", "/tmp"), ("LANG", "C.UTF-8")] + list(setenv)
    for k, v in env:
        argv += ["--setenv", k, v]
    return argv + ["--", "sh", "-c", command]


# ---------------------------------------------------------------- 起動方法
class _Base:
    id = "launcher"

    def _result(self, cp, t0, timed_out=False):
        out = (cp.stdout or b"")[:MAX_OUTPUT].decode("utf-8", "replace") if cp is not None else ""
        return {"exit": (cp.returncode if cp is not None else None), "stdout": out, "seconds": round(time.time() - t0, 2), "timed_out": timed_out}

    def _exec(self, argv, stdin, timeout, env):
        t0 = time.time()
        try:
            cp = subprocess.run(argv, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=env, check=False)
            return self._result(cp, t0)
        except subprocess.TimeoutExpired as e:
            cp = subprocess.CompletedProcess(argv, -9, stdout=e.stdout or b"")
            return self._result(cp, t0, True)


class LocalLauncher(_Base):
    """Linux 本体で、直接実行する。"""
    id = "local-linux"

    def info(self):
        return {"kind": "linux-local", "distro": ""}

    def wrap(self, argv):
        return list(argv)

    def run(self, argv, stdin=None, timeout=60):
        return self._exec(self.wrap(argv), stdin, timeout, {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})


class WslLauncher(_Base):
    """Windows から、専用の WSL2 ディストリビューションの中で実行する。**必ず -d で名前を指定する**（既定のディストリビューションは使わない）。
    Docker Desktop の領域は拒否する。Windows 側の環境変数は渡さない。"""

    def __init__(self, distro, user="ans-sandbox"):
        d = (distro or "").strip()
        if not d or any(d.lower().startswith(x) for x in FORBIDDEN_DISTROS):
            raise ValueError("専用のディストリビューション名を指定してください（既定・docker-desktop は使えません）")
        self.distro, self.user = d, user
        self.id = f"wsl2:{d}"

    def info(self):
        return {"kind": "wsl2", "distro": self.distro}

    def wrap(self, argv):
        return ["wsl.exe", "-d", self.distro, "-u", self.user, "--cd", "/", "--exec"] + list(argv)

    def run(self, argv, stdin=None, timeout=60):
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT")}
        env["PATH"] = os.path.join(env.get("SYSTEMROOT", r"C:\Windows"), "System32")          # WSLENV は設定しない（何も引き継がない）
        return self._exec(self.wrap(argv), stdin, timeout, env)


class ScriptedLauncher:
    """試験用。決まった規則で応答し、受け取った引数を記録する。"""
    id = "scripted"

    def __init__(self, behavior=None, info=None):
        self.behavior, self._info, self.calls = behavior, info or {"kind": "scripted", "distro": "t"}, []

    def info(self):
        return dict(self._info)

    def wrap(self, argv):
        return list(argv)

    def run(self, argv, stdin=None, timeout=60):
        self.calls.append({"argv": list(argv), "stdin": stdin})
        r = self.behavior(list(argv), stdin) if self.behavior else {"exit": 0, "stdout": ""}
        return {"exit": r.get("exit", 0), "stdout": r.get("stdout", ""), "seconds": r.get("seconds", 0.0), "timed_out": bool(r.get("timed_out"))}


# ---------------------------------------------------------------- 作業領域の受け渡し（tar。パスは検証済みの相対パスだけ）
def pack(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for p, c in files.items():
            b = c.encode("utf-8")
            ti = tarfile.TarInfo(p)
            ti.size, ti.mode, ti.uid, ti.gid = len(b), 0o644, 0, 0
            t.addfile(ti, io.BytesIO(b))
    return buf.getvalue()


class SandboxEnv(FakeWorkspaceEnv):
    """環境アダプタ（Linux 実行層）。作業領域の正本は管理側のフォルダ（Guard が検証して書く）。確認コマンドの実行のたびに、
    ファイルを環境の中に新しく置いて実行し、置いたものは消す。実行の結果（出力・終了コード）だけを取り出す＝生成コードは、管理側の作業領域を書き換えられない。
    能力は、プローブの記録（実際に検証した環境・設定に対応するもの）が現在の構成と一致する場合だけ verified。"""
    name = "sandbox-env"

    def __init__(self, launcher, base, check_dir, remote_root="/var/tmp/ans-work", max_age_hours=24, suite_sha=None):
        super().__init__(base, caps={})
        self.launcher, self.check_dir, self.remote_root = launcher, check_dir, remote_root
        self.max_age_hours, self.suite_sha = max_age_hours, suite_sha
        self._markers = []

    def capabilities(self):
        from . import probes
        return probes.valid_capabilities(self.launcher, self.check_dir, self.max_age_hours, self.suite_sha)

    def run(self, ws, command, limits):
        rid = uuid.uuid4().hex[:12]
        remote = f"{self.remote_root}/{rid}"
        self._markers.append(rid)
        files = {}
        for d, _, fs in os.walk(ws.path):
            for f in fs:
                rel = os.path.relpath(os.path.join(d, f), ws.path).replace(os.sep, "/")
                try:
                    with open(os.path.join(d, f), encoding="utf-8", newline="") as fh:
                        files[rel] = fh.read()
                except (UnicodeDecodeError, OSError):
                    pass
        put = self.launcher.run(["sh", "-c", f"mkdir -p {remote} && tar -x -C {remote}"], stdin=pack(files), timeout=60)
        if put["exit"] != 0:
            return {"exit": 125, "stdout": "（環境への受け渡しに失敗しました）" + put["stdout"][-300:], "seconds": 0.0, "timed_out": False}
        secs = int(limits.get("seconds", DEFAULT_LIMITS["seconds"]))
        r = self.launcher.run(sandbox_argv(command, remote, {"seconds": secs}), timeout=secs + 15)
        self.launcher.run(["rm", "-rf", remote], timeout=30)
        r["timed_out"] = r["timed_out"] or r["exit"] in (124, 137)           # timeout -s KILL は 137
        return r

    def stop(self, ws):
        for m in self._markers:
            self.launcher.run(["pkill", "-KILL", "-f", f"{self.remote_root}/{m}"], timeout=30)
        super().stop(ws)

    def teardown(self, ws):
        super().teardown(ws)
