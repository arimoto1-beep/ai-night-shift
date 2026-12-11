"""予備実験 QT-P08 の採点用の隔離実行（T3a プログラム開発の採点だけに使う）。

人間の承認（2026-12-11、QT-P08 計画書 §13）：QT-P08 に限り、採点を目的とした生成コードの実行を許可する。
ネットワークなし・読み取り専用・認証情報なしの使い捨てのコンテナを使い、ホストのファイルと Docker の管理ソケットへの
アクセスを許可しない。実行時間・CPU・メモリ・プロセス数・出力の大きさに上限を設ける。

起動条件は spikes/docker-checker-isolation（2026-12-06 の技術スパイク）の検査用コンテナの条件を再利用した。
イメージは手元の既存イメージ ai-lab-agent-worker:1（Python 3.12、Claude CLI と認証情報を含まない）を ID で固定する。
コンテナにはファイルを一切接続せず、採点するコードと隠しテストは標準入力で渡す。
モデルの呼び出しとは別に、採点の段階でだけ実行する。実験用AI（Haiku）はコードを実行しない。
"""

import json
import os
import subprocess
import threading
import uuid

IMAGE = "sha256:df55a0750cec45cda014a9269eb980e76a0fb2e29ea37e6186c39f6af64b59d4"  # ai-lab-agent-worker:1
LABEL = "ai-night-shift.qt-p08=grade"
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
TIMEOUT = 60              # コンテナ全体の実行時間の上限（秒）
TEST_TIMEOUT = 2          # 1テストの上限（秒、コンテナ内の SIGALRM）
LOAD_TIMEOUT = 5          # コードの読み込みの上限（秒）
OUTPUT_LIMIT = 256 * 1024  # 受け取る標準出力・標準エラーの上限（バイト）。超えたら打ち切って記録する
FLAGS = ["--pull=never", "--platform", "linux/amd64", "--user", "1000:1000",
         "--network", "none", "--ipc", "private", "--cgroupns", "private",
         "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
         "--cpus", "0.5", "--memory", "128m", "--memory-swap", "128m", "--pids-limit", "32",
         "--shm-size", "1m", "--ulimit", "core=0", "--ulimit", "fsize=1048576:1048576", "--ulimit", "nofile=64:64",
         "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=4m,mode=1777", "--workdir", "/tmp",
         "--restart", "no", "--log-driver", "none", "--label", LABEL]

HARNESS = r"""
import contextlib, io, json, signal, sys
payload = json.loads(sys.stdin.read())
out = {"load_error": None, "results": []}
real_stdout = sys.stdout
def on_alarm(signum, frame):
    raise TimeoutError("timeout")
signal.signal(signal.SIGALRM, on_alarm)
ns = {"__name__": "candidate"}
try:
    signal.alarm(%(load)d)
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(payload["code"], "candidate.py", "exec"), ns)
    signal.alarm(0)
except BaseException as e:
    signal.alarm(0)
    out["load_error"] = (type(e).__name__ + ": " + str(e))[:300]
if out["load_error"] is None:
    for t in payload["tests"]:
        r = {"id": t["id"]}
        try:
            f = ns.get(t["func"])
            if not callable(f):
                raise NameError("missing function " + t["func"])
            signal.alarm(%(test)d)
            with contextlib.redirect_stdout(io.StringIO()):
                value = f(*t["args"])
            signal.alarm(0)
            value = json.loads(json.dumps(value, ensure_ascii=False, default=str))
            r["ok"] = value == t["expect"]
            r["got"] = repr(value)[:300]
        except BaseException as e:
            signal.alarm(0)
            r["ok"] = False
            r["error"] = (type(e).__name__ + ": " + str(e))[:300]
        out["results"].append(r)
real_stdout.write(json.dumps(out, ensure_ascii=False))
real_stdout.flush()
""" % {"load": LOAD_TIMEOUT, "test": TEST_TIMEOUT}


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


def run(code, tests, script=None):
    """コードと隠しテストを使い捨てのコンテナで実行する。script を渡すと、ハーネスの代わりにそれを実行する（動作確認用）。"""
    name = f"qt8-grade-{uuid.uuid4().hex[:12]}"
    cmd = ["docker", "run", "--rm", "-i", "--name", name, *FLAGS, "--entrypoint", "/usr/local/bin/python3",
           IMAGE, "-I", "-c", script or HARNESS]
    payload = json.dumps({"code": code, "tests": tests}, ensure_ascii=False).encode("utf-8")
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
              "stdout_bytes": out_total, "stderr_bytes": err_total,
              "output_truncated": out_total > OUTPUT_LIMIT or err_total > OUTPUT_LIMIT,
              "container_left_after_run": bool(left),
              "stderr_head": b"".join(x for x in err if isinstance(x, bytes)).decode("utf-8", "replace")[:500]}
    try:
        result["report"] = json.loads(stdout) if not result["output_truncated"] else None
    except json.JSONDecodeError:
        result["report"] = None
    result["stdout_head"] = stdout[:300] if result["report"] is None else None
    return result
