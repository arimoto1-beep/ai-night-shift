"""1 つずつの実行と、複数の同時実行の、処理時間の比較。Fake・AI 0 回・一時フォルダ。

使い方: PYTHONUTF8=1 python experiments/same_data_parallel/timing.py [仕事の数=6] [1 回の呼び出しの待ち秒=2.0] [結果.md]

Fake の応答を、1 回あたり決まった秒数だけ遅らせる（tests/par_site の仕掛け。実 AI の応答待ちの代わり）。仕事 1 つは、実行 1 回＋確認 1 回の 2 回の呼び出し。
同時実行数 1〜4 で、同じ数の仕事を実行して、ans run の開始から終了までの時間を測る。上限（1 回の実行の回数）は、測定のために十分大きくする。
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
K = int(sys.argv[1]) if len(sys.argv) > 1 else 6
D = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0


def measure(n):
    tmp = Path(tempfile.mkdtemp(prefix=f"par_time{n}_"))
    pol = tmp / "policy.json"
    pol.write_text(json.dumps({"max_calls_per_run": 1000}), encoding="utf-8")
    env = {**os.environ, "PYTHONUTF8": "1", "ANS_DATA": str(tmp / "data"), "ANS_POLICY": str(pol)}

    def ans(*a, **extra):
        r = subprocess.run([sys.executable, "-m", "ai_night_shift", *a], cwd=str(ROOT), env={**env, **extra}, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout
    for k in range(K):
        ans("add", f"仕事{k + 1}")
    ans("plan", "--fake")
    ids = [f"T{k + 1:03d}" for k in range(K)]
    ans("allow", *ids, "--yes")
    if n > 1:
        ans("parallel", str(n), "--yes")
    t = time.time()
    ans("run", "--fake", PYTHONPATH=str(ROOT / "tests" / "par_site") + os.pathsep + str(ROOT), ANS_PAR_MARKS=str(tmp / "marks"), ANS_PAR_DELAY=str(D))
    sec = time.time() - t
    states = [json.loads((tmp / "data" / "items" / f"{i}.json").read_text(encoding="utf-8"))["state"] for i in ids]
    assert states == ["accepted"] * K, states
    led = [json.loads(l) for l in (tmp / "data" / "ledger" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    calls = sum(1 for r in led if r["type"] == "intent" and r["purpose"] != "organize")
    return sec, calls


def main():
    rows = [(n, *measure(n)) for n in (1, 2, 3, 4)]
    base = rows[0][1]
    wait = K * 2 * D
    L = [f"# 処理時間の比較（仕事 {K} 件・1 回の呼び出しの待ち {D:g} 秒・Fake）", "",
         f"仕事 1 件は 2 回の呼び出し（実行＋確認）。待ちの合計は {wait:g} 秒（{K} 件 × 2 回 × {D:g} 秒）。", "",
         "| 最大同時実行数 | 実行の時間（秒） | 1 つずつとの比 | 待ちだけの理論値（秒） | 理論値との差（秒） | 呼び出し回数 |", "|---|---|---|---|---|---|"]
    for n, sec, calls in rows:
        ideal = -(-K // n) * 2 * D
        L.append(f"| {n} | {sec:.1f} | {sec / base:.2f} | {ideal:g} | {sec - ideal:+.1f} | {calls} |")
    L += ["", "- 理論値は、待ちだけを数えた値（同時実行数ごとに、仕事を均等に並べたとき）。差は、プロセスの起動・記録の読み書き・ロックの待ちの分。",
          "- 呼び出し回数は、同時実行数によらず同じ（上限の合計は増えない。同じ時間に使う量が増える）。",
          "- 測定は各 1 回。ほかの処理の影響を受ける。実 AI では、1 回の呼び出しは数秒〜数十秒かかり、応答の時間もばらつく。"]
    text = "\n".join(L) + "\n"
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa
        pass
    main()
