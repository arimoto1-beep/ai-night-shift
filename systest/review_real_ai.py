"""review-assist・review-exceptions のシステム試験を、決まった順に続けて行う（T017 の実行器 systest.runner を呼ぶだけ）。

  python -m systest.review_real_ai                # リハーサル：Fake だけ（実 AI を呼ばない）
  python -m systest.review_real_ai --real-ai      # Fake の事前確認 → 実 AI（haiku）。各シナリオの開始前に、利用者が端末で y と答える

順序: ①本体のデータの指紋 → ②Fake で 3 本（1 本でも不合格なら、実 AI に進まない）→ ③実 AI で 2 本（1 本でも合格でなければ、そこで止める）
      → ④本体のデータの指紋の照合 → ⑤まとめ（summary.md・summary.json）

安全策は、実行器のものをそのまま使う（ここでは足しも緩めもしない）:
- 実 AI の事前承認（端末で y。端末でない入力では断る）は、実行器が、シナリオごとに行う。このスクリプトは y を代わりに答えない。
- 呼び出しの上限（--max-ai-calls。シナリオごと）、試験データの分離、各ステップでの本体のデータの照合も、実行器が行う。
終了コード: 0＝すべて合格、1＝不合格または本体のデータが変わった、2＝中断（承認しなかった・起動できない）。
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from . import runner

FAKE = ("review_assist", "review_exceptions", "review_contradiction")     # 事前確認（Fake）
REAL = ("review_assist", "review_exceptions")                              # 実 AI を使うシナリオ（ai: interpret）
DEFAULT_CAP = 6         # 実 AI の呼び出し上限（シナリオごと・暫定）。AI を呼ぶのは確認の途中の質問だけで、Fake では 2 回と 1 回。再試行の分の余裕を含める


def run_one(name, session, protect, real=False, cap=DEFAULT_CAP, call=subprocess.call):
    """実行器を別プロセスで 1 回動かす。画面と入力はそのまま渡す（事前承認は、実行器が端末で聞く）。戻り値：(終了コード, 結果 or None)"""
    cmd = [sys.executable, "-m", "systest.runner", name, "--out", str(session)]
    for p in protect:
        cmd += ["--protect", str(p)]
    if real:
        cmd += ["--real-ai", "--max-ai-calls", str(cap)]
    rc = call(cmd, cwd=str(runner.REPO), env={**os.environ, "PYTHONUTF8": "1"})
    dirs = sorted(Path(session).glob(f"{name}-*-{'real' if real else 'fake'}"))
    res = None
    if dirs and (dirs[-1] / "result.json").exists():
        res = json.loads((dirs[-1] / "result.json").read_text(encoding="utf-8"))
        res["dir"] = str(dirs[-1])
    return rc, res


def row(name, mode, rc, res):
    m = (res or {}).get("metrics", {})
    return {"scenario": name, "mode": mode, "rc": rc, "verdict": (res or {}).get("verdict", "結果なし"),
            "steps": f"{(res or {}).get('passed', 0)}/{(res or {}).get('steps_total', 0)}", "failed": (res or {}).get("failed"),
            "failed_steps": [s["id"] for s in (res or {}).get("steps", []) if s.get("verdict") == "fail"],
            "stopped": (res or {}).get("stopped"), "real_calls": m.get("real", {}).get("calls", 0), "fake_calls": m.get("fake", {}).get("calls", 0),
            "seconds": m.get("real", {}).get("seconds", 0), "cost_usd": m.get("real", {}).get("cost_usd"),
            "cap": m.get("cap"), "cap_reached": m.get("cap_reached"), "dir": (res or {}).get("dir")}


def render(s):
    L = [f"# review-assist・review-exceptions のシステム試験のまとめ（{s['mode']}）", "",
         f"- 開始：{s['started']}　コード：{s['commit']}（{s['branch']}）" + ("　※作業ツリーに未コミットの変更あり" if s["dirty"] else ""),
         f"- 判定：**{s['verdict']}**" + (f"（{s['why']}）" if s["why"] else ""),
         f"- 実 AI の呼び出し：合計 {sum(r['real_calls'] for r in s['runs'])} 回（上限はシナリオごとに {s['cap']} 回）", "",
         "| シナリオ | AI | 判定 | 合格/ステップ | 不一致のステップ | 実 AI の回数 | 秒 | 概算 USD | 上限に達した |", "|---|---|---|---|---|---|---|---|---|"]
    for r in s["runs"]:
        L.append(f"| {r['scenario']} | {r['mode']} | {r['verdict']} | {r['steps']} | {'、'.join(r['failed_steps']) or '-'} | {r['real_calls']} | {r['seconds']} | "
                 f"{r['cost_usd'] if r['cost_usd'] is not None else '-'} | {'はい' if r['cap_reached'] else '-'} |")
    L += ["", "## 本体のデータ（試験の前後の指紋）", "", "| 場所 | 前 | 後 | 一致 |", "|---|---|---|---|"]
    L += [f"| `{p}` | {v['before']} | {v['after']} | {'○' if v['before'] == v['after'] else '**×**'} |" for p, v in s["protect"].items()]
    L += ["", "個々の結果（result.md・transcript.txt・試験データ）は、次のフォルダにあります。", ""] + [f"- `{r['dir']}`" for r in s["runs"] if r["dir"]]
    L += ["", "この試験が確かめるのは、シナリオに書いた期待と実際の一致だけです。試験の中の y と合否は試験データへの入力で、正式な承認・採用ではありません。"]
    return "\n".join(L) + "\n"


def git(*a):
    try:
        return subprocess.run(["git", *a], cwd=str(runner.REPO), capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main(argv=None, call=subprocess.call, tty=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.review_real_ai", description="review-assist・review-exceptions のシステム試験を続けて行う（既定は Fake だけのリハーサル）")
    ap.add_argument("--real-ai", action="store_true", help="Fake の事前確認の後、実 AI（haiku）で 2 本を行う。各シナリオの開始前に、端末で y と答える")
    ap.add_argument("--max-ai-calls", type=int, default=DEFAULT_CAP, help=f"実 AI の呼び出し上限（シナリオごと。既定 {DEFAULT_CAP}。再試行も数える）")
    ap.add_argument("--out", help="結果を置く場所（既定: リポジトリの results/systest。Git の管理外）")
    ap.add_argument("--protect", action="append", default=[], metavar="フォルダ", help="変わっていないことを確かめる場所を足す（複数可）")
    a = ap.parse_args(argv)
    if a.max_ai_calls < 1:
        print("エラー: --max-ai-calls は 1 以上です", file=sys.stderr)
        return 2
    if a.real_ai and not (sys.stdin.isatty() if tty is None else tty):
        print("実 AI を使う試験は、利用者が端末で y と答えて事前承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return 2
    t0 = runner.now()
    session = Path(a.out or runner.REPO / "results" / "systest") / f"review-{'real' if a.real_ai else 'rehearsal'}-{t0.astimezone(runner.JST):%Y%m%d-%H%M%S}"
    session.mkdir(parents=True, exist_ok=True)
    protect = list(dict.fromkeys(Path(p).resolve() for p in runner.default_protect() + a.protect))
    before = {str(p): runner.fingerprint(p) for p in protect}
    s = {"mode": "実 AI を含む" if a.real_ai else "リハーサル（Fake だけ）", "started": runner.jst(t0), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
         "commit": git("rev-parse", "--short", "HEAD"), "dirty": bool(git("status", "--porcelain")), "cap": a.max_ai_calls, "runs": [], "verdict": "合格", "why": ""}
    code = 0

    def stage(names, real):
        for n in names:
            print(f"\n===== {n}（{'実 AI' if real else 'Fake'}）=====", flush=True)
            rc, res = run_one(n, session, a.protect, real=real, cap=a.max_ai_calls, call=call)
            s["runs"].append(row(n, "実 AI" if real else "Fake", rc, res))
            if rc != 0:
                return n, rc
        return None, 0

    bad, rc = stage(FAKE, False)
    if bad:
        s["verdict"], s["why"], code = "不合格", f"Fake の事前確認で {bad} が合格しませんでした。実 AI は呼んでいません", 1
    elif a.real_ai:
        bad, rc = stage(REAL, True)
        if bad:
            s["verdict"], code = ("不合格", 1) if rc == 1 else ("中断", 2)
            s["why"] = f"{bad} が合格しませんでした（終了コード {rc}）。後のシナリオは実行していません"
    s["protect"] = {p: {"before": before[p], "after": runner.fingerprint(p)} for p in before}
    if any(v["before"] != v["after"] for v in s["protect"].values()):
        s["verdict"], s["why"], code = "不合格", "本体のデータの指紋が、試験の前後で違います。原因が分かるまで、次の試験をしないでください", 1
    (session / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (session / "summary.md").write_text(render(s), encoding="utf-8")
    print(f"\n判定: {s['verdict']}" + (f"（{s['why']}）" if s["why"] else ""))
    print(f"実 AI の呼び出し: 合計 {sum(r['real_calls'] for r in s['runs'])} 回")
    print(f"まとめ: {session / 'summary.md'}")
    return code


if __name__ == "__main__":
    sys.exit(main())
