"""比較試験（compare.py）の応答の原文を、いまの製品の読み取り（run.read_verification）で読み直す。AI は呼ばない。試験の結果のフォルダは、読むだけ。

    python -m systest.verify_compare.rejudge <試験の結果のフォルダ>

当初の判定・集計・基準は書き換えない。読み直した結果は、新しいフォルダ（results/systest/verify-rejudge-日時）に書く。確かめること：
  ① 当初の読み方（compare.judge）で読み直すと、当初の記録と一致する
  ② いまの製品の読み方で、受け入れが変わる応答と、構造上の矛盾がある応答
  ③ 確認 AI への入力が、試験のときと同じ（違えば、試験の結果を、いまの製品に当てはめられない。実 AI での確かめ直しが要る）
  ④ 試験の結果のフォルダが、読み直しの前後で変わっていない
終了コード: 0＝①③④を満たす（②は結果で、合否ではない）、1＝満たさない、2＝使い方の誤り・読めない。
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from systest import evidence, runner
from systest.verify_compare import cases, compare


def reread(stage):
    """試験の 1 段階（real か fake のフォルダ）の応答を読み直す。応答ごとの行：recorded＝当初の記録、again＝当初の読み方、product＝いまの製品。"""
    from ai_night_shift import run
    lines = lambda p: [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows, calls = lines(stage / "results.jsonl"), [r for r in lines(stage / "data" / "ledger" / "ledger.jsonl") if r["type"] == "intent"]
    if [r["input_chars"] for r in rows] != [c["input_chars"] for c in calls]:
        raise ValueError("結果の行と、台帳の呼び出しが対応しません")
    items = {c["id"]: cases.item_of(c) for c in cases.CASES}
    out = []
    for r, c in zip(rows, calls):
        f, it = stage / "data" / "ailog" / f"{c['call_id']}.txt", items[r["case"]]
        text = f.read_text(encoding="utf-8") if r["status"] == "ok" else ""
        v = run.read_verification(text, {"item": it, "global": []}, {})
        out.append({**{k: r[k] for k in ("n", "trial", "case", "kind", "arm")}, "call_id": c["call_id"], "recorded": r["outcome"], "again": compare.judge(text, it)["outcome"],
                    "product": "held" if v["unmet"] or v["global_unmet"] else "accepted", "contradictions": run.contradiction_text(v)})
    return rows, out


def changed_inputs(rows):
    """試験のときと違う入力の一覧（空なら、確認 AI への入力は同じ）。"""
    was = {(r["case"], r["arm"]): r["input_sha"] for r in rows}
    with tempfile.TemporaryDirectory() as d:
        now = {k: hashlib.sha256(t.encode("utf-8")).hexdigest()[:16] for k, t in compare.build_inputs(Path(d)).items()}
    return sorted(f"{c}（{compare.ARM_JA[a]}）" for (c, a), h in was.items() if now.get((c, a)) != h)


def render(s):
    yes = lambda b: "○" if b else "×"
    L = ["# 比較試験の応答の読み直し（いまの製品の読み取り。AI は呼んでいない）", "", f"- 対象: {s['source']}（{s['stage']}、{len(s['rows'])} 応答。全体の指紋 {s['source_sha256'][:16]}）", f"- 日時: {s['at']}",
         f"- 読み取りのコード: ai_night_shift/run.py（SHA-256 {s['run_py_sha256'][:16]}）", "- 当初の判定・集計・基準は、変えていない", "",
         "| 受け入れた数 | 変更前：当初 | 変更前：読み直し | 変更後：当初 | 変更後：読み直し |", "|---|---|---|---|---|"]
    for name, kinds in (("正しい成果物", ("correct",)), ("誤った成果物", ("machine", "semantic"))):
        cell = lambda arm, key: (lambda R: f"{sum(r[key] == 'accepted' for r in R)}/{len(R)}")([r for r in s["rows"] if r["arm"] == arm and r["kind"] in kinds])
        L.append(f"| {name} | " + " | ".join(cell(a, k) for a in compare.ARMS for k in ("recorded", "product")) + " |")
    L += ["", f"- 受け入れが変わった応答: {len(s['changed'])} 件" + "".join(f"\n  - {x}" for x in s["changed"]), f"- 構造上の矛盾がある応答: {len(s['contradictory'])} 件" + "".join(f"\n  - {x}" for x in s["contradictory"]),
          f"- 誤った成果物を、いまの製品でも受け入れる応答: {len(s['wrong_accepted'])} 件" + "".join(f"\n  - {x}" for x in s["wrong_accepted"]), "",
          "| 確認 | 結果 |", "|---|---|", f"| 当初の読み方で読み直すと、当初の記録と一致する | {yes(not s['mismatch'])}" + (f"（違う応答: {s['mismatch']}）" if s["mismatch"] else "") + " |",
          f"| 確認 AI への入力が、試験のときと同じ | {yes(not s['changed_inputs'])}" + (f"（違う入力: {'、'.join(s['changed_inputs'])}。試験の結果は、いまの製品に当てはめられない。実 AI での確かめ直しが要る）" if s["changed_inputs"] else "") + " |",
          f"| 試験の結果のフォルダが、前後で変わっていない | {yes(s['source_unchanged'])} |"]
    return "\n".join(L) + "\n"


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.verify_compare.rejudge", description="比較試験の応答の原文を、いまの製品の読み取りで読み直す（AI は呼ばない。原本は読むだけ）")
    ap.add_argument("folder", help="試験の結果のフォルダ")
    ap.add_argument("--stage", choices=("real", "fake"), default="real")
    ap.add_argument("--out", help="結果を置く場所（既定: リポジトリの results/systest。Git の管理外）")
    a = ap.parse_args(argv)
    src, t = Path(a.folder).resolve(), runner.now()
    out = (Path(a.out or runner.REPO / "results" / "systest") / f"verify-rejudge-{t.astimezone(runner.JST):%Y%m%d-%H%M%S}").resolve()
    if src == out or src in out.parents:
        print("エラー: 結果は、試験の結果のフォルダの外に書きます（原本を変えないため）。何もしていません", file=sys.stderr)
        return 2
    try:
        before = evidence.manifest(src)["sha256_of_list"]
        rows, R = reread(src / a.stage)
        diff = changed_inputs(rows)
    except (OSError, ValueError, KeyError) as e:
        print(f"エラー: 読み直せませんでした（何も書いていません）: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    name = lambda r: f"{r['n']} 回目（{r['case']}、{r['trial']} 回り目、{compare.ARM_JA[r['arm']]}、{r['call_id']}）"
    s = {"source": src.name, "stage": a.stage, "source_sha256": before, "at": runner.jst(t), "run_py_sha256": evidence.digest(runner.REPO / "ai_night_shift" / "run.py"),
         "mismatch": [r["n"] for r in R if r["again"] != r["recorded"]], "changed": [name(r) for r in R if (r["recorded"] == "accepted") != (r["product"] == "accepted")],
         "contradictory": [f"{name(r)}: {r['contradictions']}" for r in R if r["contradictions"]], "wrong_accepted": [name(r) for r in R if r["kind"] != "correct" and r["product"] == "accepted"],
         "changed_inputs": diff, "source_unchanged": evidence.manifest(src)["sha256_of_list"] == before, "rows": R}
    out.mkdir(parents=True)
    (out / "rejudge.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "rejudge.md").write_text(render(s), encoding="utf-8")
    print(render(s) + f"\nまとめ: {out / 'rejudge.md'}")
    return 0 if not s["mismatch"] and not diff and s["source_unchanged"] else 1


if __name__ == "__main__":
    sys.exit(main())
