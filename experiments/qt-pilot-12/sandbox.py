"""予備実験 QT-P10 の試験の隔離実行（runner が実行する。実験用AIはコードを実行しない）。

QT-P09 の sandbox.py（タグ research/qt-pilot-09）を写し、全体の時間の上限（TIMEOUT）だけを 90 秒から 300 秒に変えた
（人間の承認 2026-12-12、QT-P10）。ほかの隔離の条件（ネットワークなし、読み取り専用、権限の削除など）は変えていない。
以下は QT-P09 の説明。


人間の承認（2026-12-12、QT-P09 計画書 第2版 §11）：runner による生成コードと試験の隔離実行を許可する。
QT-P08 の sandbox.py（タグ research/qt-pilot-08）の起動条件をそのまま使い、コンテナの中のハーネスだけを
pytest でファイル一式を実行するものに替えた。
  ネットワークなし、読み取り専用のルート、利用者 1000、権限の削除、CPU 0.5・メモリ 128 MiB・プロセス32、
  一時領域 4 MiB（実行不可）、書き込みの大きさ 1 MiB、ファイル記述子64、ホストのファイルと Docker の管理ソケットの接続なし、
  コンテナには環境変数を渡さない。ファイルは標準入力で渡し、コンテナの一時領域に置く。
イメージは ai-lab-agent-worker:1（Python 3.12.15、pytest 8.4.2、Claude CLI と認証情報を含まない）を ID で固定する。
上限：コンテナ全体 90 秒、1テスト 5 秒（コンテナ内のタイマー）、受け取る出力 256 KiB。
"""

import json
import os
import posixpath
import subprocess
import threading
import uuid

IMAGE = "sha256:df55a0750cec45cda014a9269eb980e76a0fb2e29ea37e6186c39f6af64b59d4"  # ai-lab-agent-worker:1
LABEL = "ai-night-shift.qt-p11=test"
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
TIMEOUT = 300  # QT-P10：人間の承認（2026-12-12）で 90 秒から変更。ほかの隔離の条件は変えない
TEST_TIMEOUT = 5
OUTPUT_LIMIT = 256 * 1024
PAYLOAD_LIMIT = 2 * 1024 * 1024   # 渡すファイル一式の上限（一時領域 4 MiB に収める）
FLAGS = ["--pull=never", "--platform", "linux/amd64", "--user", "1000:1000",
         "--network", "none", "--ipc", "private", "--cgroupns", "private",
         "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
         "--cpus", "0.5", "--memory", "128m", "--memory-swap", "128m", "--pids-limit", "32",
         "--shm-size", "1m", "--ulimit", "core=0", "--ulimit", "fsize=1048576:1048576", "--ulimit", "nofile=64:64",
         "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=4m,mode=1777", "--workdir", "/tmp",
         "--restart", "no", "--log-driver", "none", "--label", LABEL]

HARNESS = r"""
import io, json, os, signal, sys
sys.dont_write_bytecode = True
payload = json.loads(sys.stdin.read())
root = "/tmp/w"
for rel, text in payload["files"].items():
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
sys.path.insert(0, root)
os.chdir(root)
import pytest

def on_alarm(signum, frame):
    raise TimeoutError("test timeout")
signal.signal(signal.SIGALRM, on_alarm)

class Collect:
    def __init__(self):
        self.tests, self.errors, self.durations = {}, [], {}
    def pytest_runtest_logreport(self, report):
        # 試験ごとの時間（準備・本体・後始末の合計。QT-P12 改訂2：記録だけで、判定の振る舞いは変えない）
        self.durations[report.nodeid] = self.durations.get(report.nodeid, 0.0) + float(getattr(report, "duration", 0.0) or 0.0)
        if report.when != "call" and report.outcome == "passed":
            return
        entry = self.tests.setdefault(report.nodeid, {"id": report.nodeid, "outcome": "passed"})
        if report.outcome != "passed" and entry["outcome"] == "passed":
            entry["outcome"] = ("failed" if report.when == "call" else "error") if report.outcome == "failed" else report.outcome
            entry["detail"] = str(report.longrepr)[-600:]
    def pytest_collectreport(self, report):
        if report.outcome == "failed":
            self.errors.append({"id": report.nodeid, "detail": str(report.longrepr)[-800:]})
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        signal.setitimer(signal.ITIMER_REAL, %(test)d)
        try:
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

real = sys.stdout
sys.stdout = io.StringIO()
collect = Collect()
try:
    code = int(pytest.main([*payload["targets"], "-q", "-p", "no:cacheprovider", "--import-mode=importlib",
                            "-o", "addopts=", "--rootdir", root], plugins=[collect]))
except BaseException as e:
    code = -1
    collect.errors.append({"id": "<pytest>", "detail": (type(e).__name__ + ": " + str(e))[:500]})
tests = list(collect.tests.values())
for t in tests:
    t["duration"] = round(collect.durations.get(t["id"], 0.0), 3)
out = {"exit": code, "tests": tests, "collect_errors": collect.errors,
       "passed": sum(t["outcome"] == "passed" for t in tests),
       "failed": sum(t["outcome"] in ("failed", "error") for t in tests),
       "skipped": sum(t["outcome"] == "skipped" for t in tests),
       "terminal_tail": sys.stdout.getvalue()[-1500:]}
real.write(json.dumps(out, ensure_ascii=False))
real.flush()
""" % {"test": TEST_TIMEOUT}


def safe_path(rel):
    """コンテナの一時領域の中に置ける相対パスか（絶対パス・上の階層・空の部分を拒否する）。"""
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")) or "\\" in rel or ":" in rel:
        return False
    parts = rel.split("/")
    return all(p not in ("", ".", "..") for p in parts) and posixpath.normpath(rel) == rel


def _docker(args, timeout=30):
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, check=False)


def _read_capped(stream, sink):
    total = 0
    while True:
        chunk = stream.read(65536)
        if not chunk:
            break
        if total < OUTPUT_LIMIT:
            sink.append(chunk[:OUTPUT_LIMIT - total])
        total += len(chunk)
    sink.append(total)


def run_pytest(files, targets, script=None):
    """files（相対パス → 内容）を使い捨てのコンテナに置き、targets を pytest で実行する。
    script を渡すと、ハーネスの代わりにそれを実行する（動作確認用）。"""
    bad = [p for p in list(files) + list(targets) if not safe_path(p)]
    if bad:
        raise ValueError(f"unsafe path: {bad[:3]}")
    payload = json.dumps({"files": files, "targets": list(targets)}, ensure_ascii=False).encode("utf-8")
    if len(payload) > PAYLOAD_LIMIT:
        return {"exit_code": None, "timed_out": False, "report": None, "error": "payload_too_large",
                "payload_bytes": len(payload)}
    name = f"qt10-test-{uuid.uuid4().hex[:12]}"
    cmd = ["docker", "run", "--rm", "-i", "--name", name, *FLAGS, "--entrypoint", "/usr/local/bin/python3",
           IMAGE, "-I", "-c", script or HARNESS]
    # Docker CLI にだけ渡す環境。コンテナには --env を一切渡さないため、ホストの環境変数はコンテナに入らない。
    env = {k: v for k, v in os.environ.items() if k not in BILLING_ENV}
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    out, err = [], []
    readers = [threading.Thread(target=_read_capped, args=(proc.stdout, out)),
               threading.Thread(target=_read_capped, args=(proc.stderr, err))]
    for r in readers:
        r.start()
    try:
        proc.stdin.write(payload)
        proc.stdin.close()
    except OSError:
        pass
    timed_out = False
    try:
        proc.wait(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        timed_out = True
        _docker(["rm", "-f", name])
        proc.kill()
        proc.wait(timeout=30)
    for r in readers:
        r.join(timeout=30)
    proc.stdout.close()
    proc.stderr.close()
    left = _docker(["ps", "-a", "--filter", f"name={name}", "--format", "{{.Names}}"]).stdout.strip()
    if left:
        _docker(["rm", "-f", name])
    stdout = b"".join(x for x in out if isinstance(x, bytes)).decode("utf-8", "replace")
    out_total = out[-1] if out and isinstance(out[-1], int) else 0
    err_total = err[-1] if err and isinstance(err[-1], int) else 0
    result = {"container": name, "exit_code": proc.returncode, "timed_out": timed_out,
              "stdout_bytes": out_total, "stderr_bytes": err_total, "payload_bytes": len(payload),
              "output_truncated": out_total > OUTPUT_LIMIT or err_total > OUTPUT_LIMIT,
              "container_left_after_run": bool(left),
              "stderr_head": b"".join(x for x in err if isinstance(x, bytes)).decode("utf-8", "replace")[:500]}
    try:
        result["report"] = json.loads(stdout) if not result["output_truncated"] else None
    except json.JSONDecodeError:
        result["report"] = None
    result["stdout_head"] = stdout[:300] if result["report"] is None else None
    return result
