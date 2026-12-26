"""複数の仕事の同時実行の、最小限のシステム試験（実 AI を含められる）。小さな仕事 2 つを、最大同時実行数 2 で実行する。

  python -m systest.parallel_real_ai               # リハーサル：Fake だけ（実 AI を呼ばない）
  python -m systest.parallel_real_ai --real-ai     # Fake の事前確認 → 実 AI（haiku）。開始前に、利用者が端末で y と答える

順序: ①本体のデータの指紋 → ②Fake で実行して判定（合格しなければ、実 AI に進まない）→ ③事前承認（端末で y）→ ④実 AI で実行 → ⑤判定
      → ⑥本体のデータの指紋の照合 → ⑦まとめ（summary.md・summary.json）

- 試験データは、毎回新しい場所（<結果フォルダ>/<fake|real>/data）。本体のデータとは別。作業領域も、その隣にできる。
- 仕事の整理は Fake（plan --fake）で行い、実 AI を使うのは、仕事の実行とその確認だけ。
- 実 AI の上限：この試験の実行で --max-ai-calls 回（既定 8）。既存の同意記録（settings.grant）に、試験データの累計の上限として書く
  （T017 の実行器と同じ仕組み）。既存の、より厳しい上限（方針・1 回の実行・1 日・利用枠の信号）は、そのまま効く。
- 事前承認は、端末で y と答えたときだけ。端末でない入力（ほかのプログラム・AI からの起動）では、何もしない。
判定の項目 P1〜P5（と、本体のデータの照合）は、実行の前に決めたもの（docs/product/PARALLEL_REAL_AI_PROCEDURE.md）。仕事が AI の確認に通ったかどうかは、判定に含めない（観察として記録する）。
終了コード: 0＝合格、1＝不合格または本体のデータが変わった、2＝中断（承認しなかった・起動できない）。
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import runner

DEFAULT_CAP = 8
ITEMS = ("挨拶を 1 行書いたテキストファイル hello.txt を作る", "数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る")
PARALLEL = 2
SITE = runner.REPO / "tests" / "par_site"        # リハーサルで、Fake の応答を遅らせる（瞬時に返ると、同時に進んだことを確かめられないため）


def ans(data, *a, extra=None, timeout=1800):
    env = {**os.environ, "PYTHONUTF8": "1", "ANS_DATA": str(data), **(extra or {})}
    r = subprocess.run([sys.executable, "-m", "ai_night_shift", *a], cwd=str(runner.REPO), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def _epoch(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%f%z").timestamp() if ts.endswith("+0000") else datetime.strptime(ts.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()


def call_spans(records, since=0):
    """台帳から、呼び出しごとの（開始, 終了 or None, プロファイル）。since 件目の意図から後だけ。"""
    intents = [r for r in records if r.get("type") == "intent"][since:]
    results = {r["call_id"]: r for r in records if r.get("type") == "result"}
    return [(_epoch(i["ts"]), _epoch(results[i["call_id"]]["ts"]) if i["call_id"] in results else None, i.get("profile"), i.get("purpose")) for i in intents]


def overlapped(spans):
    """同時に進んでいた呼び出しの組があるか（1 つの仕事の中の呼び出しは順番なので、重なりがあれば、別々の仕事が同時に進んでいた）。"""
    done = [(a, b) for a, b, *_ in spans if b is not None]
    return any(a1 < b2 and a2 < b1 for k, (a1, b1) in enumerate(done) for (a2, b2) in done[k + 1:])


def judge(data, rc, out, base, cap, real):
    """[(項目, 合否, 説明)] と、観察。"""
    from ai_night_shift import lease
    from ai_night_shift.ledger import Ledger
    spans = call_spans(Ledger(data).records(), base)
    ids = [f"T{k:03d}" for k in range(1, len(ITEMS) + 1)]
    items = {i: json.loads((Path(data) / "items" / f"{i}.json").read_text(encoding="utf-8")) for i in ids}
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((Path(data) / "runs").glob("R*.json"))]
    work = Path(str(data) + "_work")
    prof = "haiku" if real else "fake"
    P = [("P1 実行が正常に終わった（終了コード 0・異常終了の表示なし）", rc == 0 and "Traceback" not in out and "異常終了" not in out, f"終了コード {rc}"),
         ("P2 呼び出しが上限の中で、すべて結果が記録されている", 0 < len(spans) <= cap and all(b is not None for _, b, *_ in spans) and all(p == prof for _, _, p, _ in spans),
          f"{len(spans)} 回（上限 {cap}）。結果のない呼び出し {sum(1 for _, b, *_ in spans if b is None)} 回。プロファイル {sorted({p for _, _, p, _ in spans})}"),
         ("P3 2 つの仕事の呼び出しが、同時に進んでいた", overlapped(spans), "重なりあり" if overlapped(spans) else "重なりなし（1 つずつ進んだ）"),
         ("P4 実行の記録が仕事ごとに 1 つで、実行中のまま残った仕事・実行権がない",
          sorted(r["item"] for r in runs) == ids and all(it["state"] != "running" for it in items.values()) and not lease.all_leases(data) and not lease.batch_live(data),
          "実行の記録 " + ", ".join(f"{r['id']}={r['item']}" for r in runs) + "／状態 " + ", ".join(f"{i}={it['state']}" for i, it in items.items())),
         ("P5 作業領域が、仕事ごとに分かれている", work.exists() and sorted(p.name for p in work.iterdir()) == ids, f"{work.name}: " + (", ".join(sorted(p.name for p in work.iterdir())) if work.exists() else "なし"))]
    obs = [f"{i}: {it['state']}" + (f"（{(it.get('hold') or {}).get('reason', '')[:80]}）" if it.get("hold") else "") for i, it in items.items()]
    obs.append("呼び出し: " + "、".join(f"{p}({(b - a):.1f}秒)" if b else f"{p}(結果なし)" for a, b, _, p in spans))
    return P, obs, len(spans)


def stage(session, real, cap, log):
    """試験データを作って、実行して、判定する。(合否の一覧, 観察, 呼び出し回数, 出力)"""
    from ai_night_shift import settings
    from ai_night_shift.ledger import Ledger, load_policy
    from ai_night_shift.inbox import package_dir
    data = session / ("real" if real else "fake") / "data"
    data.parent.mkdir(parents=True)
    for t in ITEMS:
        rc, o = ans(data, "add", t)
        assert rc == 0, o
    for a in (("plan", "--fake"), ("allow", *[f"T{k:03d}" for k in range(1, len(ITEMS) + 1)], "--yes"), ("parallel", str(PARALLEL), "--yes")):
        rc, o = ans(data, *a)
        if rc != 0:
            raise RuntimeError(f"準備（ans {' '.join(a)}）ができませんでした: {o.strip()[:300]}")
    base = Ledger(data).count_calls()
    extra = None
    if real:
        settings.grant(data, Ledger(data).count_profile("haiku"), profile="haiku", add=cap)       # 既存の同意記録：累計の上限＝この試験の上限
        if settings.default_profile(data, load_policy(package_dir(), data=data)) != "haiku":
            raise RuntimeError("実 AI の同意が方針に反映されませんでした（方針ファイルの許可リストを確認してください）。AI は呼んでいません")
        args = ("run",)
    else:
        args = ("run", "--fake")
        extra = {"PYTHONPATH": str(SITE) + os.pathsep + str(runner.REPO), "ANS_PAR_MARKS": str(data.parent / "marks"), "ANS_PAR_DELAY": "1.0"}
    log(f"\n===== 実行（{'実 AI（haiku）' if real else 'Fake'}。仕事 {len(ITEMS)} つ・最大同時実行数 {PARALLEL}）=====")
    rc, out = ans(data, *args, extra=extra)
    log(out.rstrip())
    P, obs, n = judge(data, rc, out, base, cap, real)
    (data.parent / "run_output.txt").write_text(out, encoding="utf-8")
    return P, obs, n


def ask(cap, session, inp=input, tty=None):
    print("実 AI（haiku）を使う、同時実行のシステム試験を始めます。")
    print(f"  内容：小さな仕事 {len(ITEMS)} つを、最大同時実行数 {PARALLEL} で実行します（実行と確認で、目安 4〜6 回の呼び出し）")
    print(f"  上限：この試験の実行で {cap} 回（再試行も数える。上限に達したら、追加の呼び出しはしません。既存の、より厳しい上限も効きます）")
    print(f"  止まる条件に当たった後も、実行中の呼び出しは完了を待ちます（最大で、あと {PARALLEL - 1} 回が完了しえます。上限の {cap} 回は超えません）")
    print(f"  試験データ：{session / 'real' / 'data'}（本体のデータには触れません）")
    if not (sys.stdin.isatty() if tty is None else tty):
        print("実 AI を使う試験は、利用者が端末で y と答えて事前承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return False
    try:
        a = inp("実 AI を使う試験を始めますか？ y で開始（それ以外は中止）: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        a = ""
    if a not in ("y", "yes"):
        print("中止しました。何もしていません。")
        return False
    return True


def render(s):
    L = [f"# 同時実行のシステム試験のまとめ（{s['mode']}）", "", f"- 開始：{s['started']}　判定：**{s['verdict']}**" + (f"（{s['why']}）" if s["why"] else ""),
         f"- 実 AI の呼び出し：{s['real_calls']} 回（上限 {s['cap']} 回）", ""]
    for name, st in s["stages"].items():
        L += [f"## {name}", "", "| 項目 | 結果 | 説明 |", "|---|---|---|"]
        L += [f"| {a} | {'○' if b else '**×**'} | {c} |" for a, b, c in st["checks"]]
        L += ["", "観察（判定には含めない）：", ""] + [f"- {o}" for o in st["obs"]] + [""]
    L += ["## 本体のデータ（試験の前後の指紋）", "", "| 場所 | 前 | 後 | 一致 |", "|---|---|---|---|"]
    L += [f"| `{p}` | {v['before']} | {v['after']} | {'○' if v['before'] == v['after'] else '**×**'} |" for p, v in s["protect"].items()]
    L += ["", "この試験が確かめるのは、同時に実行したときの動き（上限・記録・作業領域・後始末）です。仕事の成果物の内容は確かめていません。採用はしていません。"]
    return "\n".join(L) + "\n"


def main(argv=None, tty=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.parallel_real_ai", description="複数の仕事の同時実行の、最小限のシステム試験（既定は Fake だけのリハーサル）")
    ap.add_argument("--real-ai", action="store_true", help="Fake の事前確認の後、実 AI（haiku）で行う。開始前に、端末で y と答える")
    ap.add_argument("--max-ai-calls", type=int, default=DEFAULT_CAP, help=f"実 AI の呼び出し上限（この試験の実行。既定 {DEFAULT_CAP}。再試行も数える）")
    ap.add_argument("--out", help="結果を置く場所（既定: リポジトリの results/systest。Git の管理外）")
    ap.add_argument("--protect", action="append", default=[], metavar="フォルダ", help="変わっていないことを確かめる場所を足す（複数可）")
    a = ap.parse_args(argv)
    if a.max_ai_calls < 4:
        print("エラー: --max-ai-calls は 4 以上です（仕事 2 つの実行と確認に、少なくとも 4 回）", file=sys.stderr)
        return 2
    if a.real_ai and not (sys.stdin.isatty() if tty is None else tty):
        print("実 AI を使う試験は、利用者が端末で y と答えて事前承認したときだけ行います（いまの入力は端末ではありません）。何もしていません。")
        return 2
    t0 = runner.now()
    session = (Path(a.out or runner.REPO / "results" / "systest") / f"parallel-{'real' if a.real_ai else 'rehearsal'}-{t0.astimezone(runner.JST):%Y%m%d-%H%M%S}").resolve()
    protect = list(dict.fromkeys(Path(p).resolve() for p in runner.default_protect() + a.protect))
    for p in protect:
        if session == p or p in session.parents or session in p.parents:
            print(f"エラー: 結果フォルダの場所が、本体のデータと重なります（{p}）。何もしていません", file=sys.stderr)
            return 2
    session.mkdir(parents=True)
    before = {str(p): runner.fingerprint(p) for p in protect}
    s = {"mode": "実 AI を含む" if a.real_ai else "リハーサル（Fake だけ）", "started": runner.jst(t0), "cap": a.max_ai_calls, "stages": {}, "verdict": "合格", "why": "", "real_calls": 0}
    code = 0
    try:
        P, obs, _ = stage(session, False, a.max_ai_calls, print)
        s["stages"]["Fake"] = {"checks": P, "obs": obs}
        if not all(b for _, b, _ in P):
            s["verdict"], s["why"], code = "不合格", "Fake の事前確認が合格しませんでした。実 AI は呼んでいません", 1
        elif a.real_ai:
            if not ask(a.max_ai_calls, session, tty=tty):
                s["verdict"], s["why"], code = "中断", "事前承認がありませんでした。実 AI は呼んでいません", 2
            else:
                P, obs, n = stage(session, True, a.max_ai_calls, print)
                s["stages"]["実 AI"], s["real_calls"] = {"checks": P, "obs": obs}, n
                if not all(b for _, b, _ in P):
                    s["verdict"], s["why"], code = "不合格", "実 AI の試験で、合格しない項目がありました", 1
    except (RuntimeError, AssertionError, subprocess.TimeoutExpired) as e:
        s["verdict"], s["why"], code = "中断", str(e)[:300], 2
    s["protect"] = {p: {"before": before[p], "after": runner.fingerprint(p)} for p in before}
    if any(v["before"] != v["after"] for v in s["protect"].values()):
        s["verdict"], s["why"], code = "不合格", "本体のデータの指紋が、試験の前後で違います。原因が分かるまで、次の試験をしないでください", 1
    (session / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (session / "summary.md").write_text(render(s), encoding="utf-8")
    for name, st in s["stages"].items():
        print(f"\n[{name}] " + "　".join(f"{c[0].split()[0]}{'○' if c[1] else '×'}" for c in st["checks"]))
    print(f"\n判定: {s['verdict']}" + (f"（{s['why']}）" if s["why"] else ""))
    print(f"実 AI の呼び出し: {s['real_calls']} 回")
    print(f"まとめ: {session / 'summary.md'}")
    return code


if __name__ == "__main__":
    sys.exit(main())
