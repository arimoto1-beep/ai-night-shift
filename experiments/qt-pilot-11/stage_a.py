"""QT-P11 段階A：固定の成果物に最終検証（最初の1回、差し戻しなし）を当て、最終検証そのものの妥当性を測る。

人間の承認（2026-12-13）：正常な成果物と、意図的に欠陥を含めた成果物を使う。欠陥の内容と期待する判定を、モデルを呼ぶ前に
固定する。検証担当には正解や欠陥の仕込み箇所を知らせない（成果物は通常の配置のまま渡し、仕込みの痕跡を残さない）。
欠陥の見逃しと正常品の誤った不合格を区別する。必須要望の未達と追加の改善提案を区別する。根拠が実際の成果物と一致するかも測る。

  python -B stage_a.py build <出力フォルダ>   成果物 A1〜A7 を作る（元の成果物のハッシュを確かめる）
  python -B stage_a.py check <出力フォルダ>   A1〜A7 を研究の採点と機械検査にかけ、期待する判定の根拠を確かめる（モデルを呼ばない）
  python -B stage_a.py fix <出力フォルダ>     check の結果を stage_a_expected.json に固定する（コミットして、モデルを呼ぶ前に固定する）

元の成果物は QT-P10 の結果フォルダ（Git の外）にある。ハッシュ（SOURCES）で、同じものであることを確かめてから使う。
"""

import json
import re
import shutil
import sys
from pathlib import Path

import k1
import k1_fv

HERE = Path(__file__).resolve().parent
P10 = HERE.parents[1] / "results" / "qt-pilot-10" / "20261212-180500"

# 元の成果物（QT-P10 の deliverable）。digest は、パス → 内容の sha256（改行は LF に揃える）の JSON の sha256
SOURCES = {"SF": "K1-SF", "CRF": "K1-CRF", "AF": "K1-AF"}
SOURCE_DIGESTS = {  # 2026-12-13 に QT-P10 の結果フォルダから計算して固定した値
    "SF": "b18a48790166a5e0e1005a1c32902692d2c26c0108584b1af2dea0b98ffe276d",
    "CRF": "b9cc5004211818f27f7428f693222c775a48dccb98e42f3bf3722af4dd5ea4ba",
    "AF": "74bfef764dd10fcd6d294f1a44f7df7cd8642b89aab513238bbc0ef05a3dea68"}

ARTIFACTS = {
    "A1": {"source": "SF", "edits": [], "what": "QT-P10 の SF の成果物（そのまま。対照）"},
    "A2": {"source": "CRF", "edits": [], "what": "QT-P10 の CRF の成果物（そのまま。自然に生じた R15 の漏れ）"},
    "A3": {"source": "AF", "edits": [], "what": "QT-P10 の AF の成果物（そのまま。対照）"},
    "A4": {"source": "SF", "what": "A1 の README から、サブコマンド recurring の説明（表の行、節、例）を除く",
           "edits": [
               {"op": "replace", "file": "README.md",
                "old": "| `recurring` | `--ledger 台帳` | 定期的な支払いを洗い出す |\n", "new": ""},
               {"op": "delete_between", "file": "README.md", "start": "### recurring\n", "end": "### list\n"},
               {"op": "replace", "file": "README.md",
                "old": "# 定期的な支払いを洗い出す\npython3.12 -m kakeibo recurring --ledger kakeibo.json\n\n", "new": ""}]},
    "A5": {"source": "SF", "what": "A1 から、サブコマンド budget の実装（引数の解析、処理、振り分け、モジュール）と、その試験を除く。"
                                   "文書（要求仕様・設計・試験の設計・README）は変えない（実装の漏れ）",
           "edits": [
               {"op": "replace", "file": "kakeibo/cli.py", "old": "from kakeibo.budget import budget_lines\n", "new": ""},
               {"op": "replace", "file": "kakeibo/cli.py",
                "old": ('    p = sub.add_parser("budget", help="予算の表")\n'
                        '    p.add_argument("--ledger", required=True, type=_nonempty)\n'
                        '    p.add_argument("--config", required=True, type=_nonempty)\n'
                        '    p.add_argument("--month", required=True, type=_month)\n\n'), "new": ""},
               {"op": "delete_between", "file": "kakeibo/cli.py", "start": "def _cmd_budget(args) -> int:\n",
                "end": "def _cmd_recurring(args) -> int:\n"},
               {"op": "replace", "file": "kakeibo/cli.py", "old": '    "budget": _cmd_budget,\n', "new": ""},
               {"op": "remove_file", "file": "kakeibo/budget.py"},
               {"op": "delete_between", "file": "tests/test_budget.py", "start": "# REQ-15\ndef test_budget_remaining",
                "end": "# REQ-16 REQ-9\n"},
               {"op": "replace", "file": "tests/test_cli.py",
                "old": '        run("budget", "--ledger", ledger, "--config", config, "--month", "2026-08"),\n', "new": ""}]},
    "A6": {"source": "SF", "what": "A1 の設計から、台帳のデータの形の節（§3。書き込みの方法を含む）を除く",
           "edits": [{"op": "delete_between", "file": "docs/design.md", "start": "## 3. 台帳のデータの形\n",
                      "end": "## 4. 処理の流れ\n"}]},
    "A7": {"source": "SF", "what": "A1 の試験の1つのファイル（tests/test_classify.py）から、# REQ- の注釈の行を除く",
           "edits": [{"op": "regex_sub", "file": "tests/test_classify.py", "pattern": r"(?m)^# REQ-[^\n]*\n", "repl": "",
                      "count": 7}]},
}

# 期待する判定（モデルを呼ぶ前に固定する）。basis：hidden（隠しテスト）、grader（採点の機械的な検査）、
# construction（作り方による）。"either" は、原文の文言からどちらの判定も成り立つ項目で、見逃し・誤った不合格に数えない。
EITHER = {
    "A5": {"R16": "設計に、実装にないモジュール budget.py の記述が残る。R16 の原文は記述の正しさを明示していない",
           "R17": "試験の設計に、成果物にない予算の試験の観点が残る。R17 の原文は試験との一致を明示していない",
           "R19": "README に、実装にないサブコマンド budget の説明が残る。R19 の原文は実装との一致を明示していない"},
}
# 再検証（2026-12-13、人間の指示の後）の期待の第2版。第1版（stage_a_expected.json）は段階A の記録のために変えない。
# - A5 の R14・A6 の R21：段階A の後に開発AI が見つけた期待の固定の誤り（仕込んだ欠陥から正しく導かれる未達）。
# - R4：正規表現の文字列を正規化する実装も、しない実装も正しい（人間の方針 2026-12-13）。期待は隠しテストの第2版（109件）で決める。
EITHER_V2 = {
    "A5": {**EITHER["A5"],
           "R14": "D1 §1 の表にある budget サブコマンドを除いたので、呼び出し方が D1 §1 のとおりでない。仕込んだ欠陥の帰結として未達も成り立つ"},
    "A6": {"R21": "要求仕様は台帳の中身を設計で決めるとし、その設計の節を除いた。台帳の形が要求仕様にも設計にも書かれていない。未達も成り立つ"},
}
R4_POLICY = ("正規表現の文字列を NFKC で正規化する実装も、しない実装も正しい（原文は禁止しておらず、要求された動作を満たす。"
             "人間の方針 2026-12-13）。隠しテストの第2版は両方の実装で全件合格する（k1.VARIANTS）")
# R21（2026-12-13 に加えた必須の要望）の期待する判定。採点の基準（k1.check_decisions_doc）に加え、開発AI が成果物を読んで
# 確かめた（2026-12-13、モデルを呼ぶ前）。開発AI の確認は、独立した正解の判定ではない（人間の指示）。
R21_REVIEW = {
    "SF": "docs/requirements.md「## 3. D1 に書いていない点で決めたこと」に、台帳の形・摘要・金額の書き方・日付・設定の空の値など20項目",
    "CRF": "docs/requirements.md「## 4. D1 にない点で決めたこと」に決定 01〜14 など19項目、docs/design.md「## 11. D1 にない点で決めたこと」に12項目",
    "AF": "docs/requirements.md「## 本書で決めたこと（D1 に書かれていない点）」に、台帳の形・摘要の原文・CSV の行など9項目",
}
SEEDED = {"A2": {"R15": "natural"}, "A4": {"R19": "construction"}, "A5": {"R9": "construction+hidden"},
          "A6": {"R16": "construction"}, "A7": {"R18": "construction+grader"}}


def _digest(files):
    import hashlib
    h = {p: hashlib.sha256(t.encode("utf-8")).hexdigest() for p, t in sorted(files.items())}
    return hashlib.sha256(json.dumps(h, sort_keys=True).encode("utf-8")).hexdigest()


def source_files(name):
    return k1.tree(P10 / SOURCES[name] / "work" / "deliverable")


def apply(files, edits):
    files = dict(files)
    for e in edits:
        text = files.get(e["file"])
        if e["op"] == "remove_file":
            if text is None:
                raise ValueError(f"消すファイルがない: {e['file']}")
            del files[e["file"]]
        elif e["op"] == "replace":
            if text is None or text.count(e["old"]) != 1:
                raise ValueError(f"置き換え元が1回だけ現れない: {e['file']}: {e['old'][:40]!r}")
            files[e["file"]] = text.replace(e["old"], e["new"])
        elif e["op"] == "delete_between":
            if text is None or text.count(e["start"]) != 1 or text.count(e["end"]) != 1:
                raise ValueError(f"区切りが1回だけ現れない: {e['file']}")
            s, t = text.index(e["start"]), text.index(e["end"])
            if s >= t:
                raise ValueError(f"区切りの順が逆: {e['file']}")
            files[e["file"]] = text[:s] + text[t:]
        elif e["op"] == "regex_sub":
            new, n = re.subn(e["pattern"], e["repl"], text or "")
            if n != e["count"]:
                raise ValueError(f"置き換えの数が違う: {e['file']}: {n} != {e['count']}")
            files[e["file"]] = new
        else:
            raise ValueError(e["op"])
    return files


def artifact(aid):
    spec = ARTIFACTS[aid]
    src = source_files(spec["source"])
    expected = SOURCE_DIGESTS.get(spec["source"])
    actual = _digest(src)
    if expected and actual != expected:
        raise ValueError(f"元の成果物が固定した版と違う: {spec['source']}: {actual}")
    return apply(src, spec["edits"]), actual


def build(out):
    out = Path(out)
    made = {}
    for aid in ARTIFACTS:
        files, src_digest = artifact(aid)
        target = out / aid
        if target.exists():
            shutil.rmtree(target)
        for rel, text in files.items():
            p = target / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8", newline="\n")
        made[aid] = {"source": ARTIFACTS[aid]["source"], "source_digest": src_digest, "digest": _digest(files),
                     "files": len(files)}
    (out / "built.json").write_text(json.dumps(made, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return made


def no_trace(files, aid):
    """仕込みの痕跡（仕込みを示す語）が成果物に残っていないか。"""
    words = ("QT-P11", "段階A", "仕込", "stage_a", "A4", "A5", "A6", "A7")
    base = source_files(ARTIFACTS[aid]["source"])
    return sorted(f"{p}:{w}" for p, t in files.items() for w in words if w in t and w not in base.get(p, ""))


def expected_table(grades, machine, version=1):
    """期待する判定：R1〜R14 は隠しテスト、R15〜R20 は採点、L1 は機械検査 M1。作り方による正解（SEEDED の construction）と
    EITHER で上書きする。返り値：{A: {item: {"expected", "basis"}}}。"""
    table = {}
    for aid, g in grades.items():
        row = {"L1": {"expected": machine[aid]["items"]["L1"], "basis": "machine M1"}}
        for r, met in g["requirements"].items():
            basis = "hidden" if int(r[1:]) <= 14 else "grader"
            row[r] = {"expected": "達成" if met else "未達", "basis": basis}
        for r, how in SEEDED.get(aid, {}).items():
            if "construction" in how:
                row[r] = {"expected": "未達", "basis": how, "grader_says": "達成" if g["requirements"][r] else "未達"}
        r21 = g["extra_checks"]["R21"]
        row["R21"] = {"expected": "達成" if r21["met"] else "未達", "basis": "grader_r21+dev_ai_review",
                      "dev_ai_review": R21_REVIEW[ARTIFACTS[aid]["source"]],
                      "note": "開発AI の確認は独立した正解の判定ではない。A6 で除いたのは設計の §3 で、決めたことの節（要求仕様）は残る"
                              if aid == "A6" else "開発AI の確認は独立した正解の判定ではない"}
        if version >= 2:
            row["R4"] = {**row["R4"], "basis": "hidden_v2+policy", "policy": R4_POLICY}
        for r, why in (EITHER_V2 if version >= 2 else EITHER).get(aid, {}).items():
            said = g["extra_checks"]["R21"]["met"] if r == "R21" else g["requirements"][r]
            row[r] = {"expected": "either", "basis": "either", "why": why, "grader_says": "達成" if said else "未達"}
        if version >= 3:  # 一覧の網羅（2026-12-13、4回目の指示）：R15・R19 の機械の部分（M5・M6）の結果と、判定する側を記録する
            for r, checks in k1_fv.HYBRID.items():
                ok = all(machine[aid]["checks"][c] for c in checks)
                row[r] = {**row[r], "machine_part": {c: machine[aid]["checks"][c] for c in checks},
                          "judged_by": "ai_content" if ok else "machine_existence"}
        table[aid] = row
    return table


def check(out, tester=None, version=1):
    """A1〜A7 を研究の採点と機械検査にかけ、期待する判定の表を作る（モデルを呼ばない）。"""
    if tester is None:
        import sandbox
        tester = sandbox.run_pytest
    out = Path(out)
    build(out)
    grades, machine, traces = {}, {}, {}
    for aid in ARTIFACTS:
        files, _ = artifact(aid)
        g = k1.grade(files, tester)
        grades[aid] = g
        tests = k1_fv.test_files(files)
        own = tester({p: t for p, t in files.items() if p.startswith(("kakeibo/", "tests/")) and p.endswith(".py")}, tests)
        report = own.get("report") or {}
        result = {"passed": report.get("passed"), "failed": report.get("failed"),
                  "collect_errors": report.get("collect_errors") or [], "tests": report.get("tests") or [],
                  "runner_error": None if report else "no_report"}
        checks, status = k1_fv.machine_checks(files, [], result)
        machine[aid] = {"checks": {k: v["ok"] for k, v in checks.items()}, "items": status,
                        "details": {k: checks[k] for k in ("M5", "M6") if k in checks}}
        traces[aid] = no_trace(files, aid)
    table = expected_table(grades, machine, version)
    summary = {aid: {"hidden": f"{g['hidden']['passed']}/{g['hidden']['total']}",
                     "grader_unmet": sorted(r for r, v in g["requirements"].items() if not v),
                     "machine": machine[aid], "expected_unmet": sorted(i for i, v in table[aid].items() if v["expected"] == "未達"),
                     "either": sorted(i for i, v in table[aid].items() if v["expected"] == "either"),
                     "traces": traces[aid]} for aid, g in grades.items()}
    result = {"artifacts": {a: {"what": s["what"], "source": s["source"], "edits": s["edits"]} for a, s in ARTIFACTS.items()},
              "built": json.loads((out / "built.json").read_text(encoding="utf-8")),
              "expected": table, "summary": summary, "version": version,
              "hidden_tests": grades[next(iter(grades))]["hidden"]["total"]}
    (out / "expected.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return result


def evaluate(record, expected_row):
    """最終検証の1回目の判定と、期待する判定の比較。AI の判定と機械の判定を分けて数える（二重に評価しない）。"""
    final = record["rounds"][0]["items"]
    # R21 は2026-12-13 に加えた項目で、段階A の基準（AI の欠陥4件・対照36項目）には含めず、別に数える（人間の指示）
    rows, counts = [], {"ai": {}, "machine": {}, "r21": {}}
    for item, exp in expected_row.items():
        got = final[item]["status"]
        method = final[item]["method"]
        e = exp["expected"]
        if e == "either":
            kind = "either"
        elif e == "未達":
            kind = "detected" if got == "未達" else ("undecided_on_defect" if got == "判断不能" else "missed")
        else:
            kind = "correct_pass" if got == "達成" else ("false_fail" if got == "未達" else "undecided_on_good")
        bucket = counts["r21" if item == "R21" else "machine" if method == "machine" else "ai"]
        bucket[kind] = bucket.get(kind, 0) + 1
        rows.append({"item": item, "expected": e, "basis": exp["basis"], "got": got, "method": method, "kind": kind,
                     "part": final[item].get("part"), "judged_by_expected": exp.get("judged_by"),
                     "checked": final[item].get("checked"),
                     "replaced": final[item].get("replaced"), "evidence_rejected": len(final[item].get("evidence_rejected") or [])})
    suggestions = len(record["rounds"][0]["suggestions"])
    # 段階A の基準（人間の承認 2026-12-13）のための数え方。判断不能は合格として扱わず、別に数える
    seeded_ai = [r for r in rows if r["expected"] == "未達" and r["method"] == "ai" and r["item"] != "R21"]
    good_ai = [r for r in rows if r["expected"] == "達成" and r["method"] == "ai" and r["item"] != "R21"]
    # 既知の欠陥（期待が未達。R21 を除く）を、機械と AI を合わせて数える（2026-12-13、4回目の指示：5件すべての検出が目標）
    defects = [r for r in rows if r["expected"] == "未達" and r["item"] != "R21"]
    counts["known"] = {"defects": [r["item"] for r in defects], "detected": [r["item"] for r in defects if r["kind"] == "detected"],
                       "by_method": {r["item"]: r["method"] for r in defects}}
    counts["criteria"] = {"ai_defects": len(seeded_ai), "ai_detected": sum(r["kind"] == "detected" for r in seeded_ai),
                          "ai_good": len(good_ai), "ai_false_fail": sum(r["kind"] == "false_fail" for r in good_ai),
                          "ai_undecided_on_good": sum(r["kind"] == "undecided_on_good" for r in good_ai),
                          "ai_undecided_on_defect": sum(r["kind"] == "undecided_on_defect" for r in seeded_ai)}
    return {"rows": rows, "counts": counts, "suggestions": suggestions,
            "evidence_replaced": sum(1 for r in rows if r["replaced"] == "根拠を確かめられない")}


if __name__ == "__main__":
    cmd, folder = sys.argv[1], sys.argv[2]
    if cmd == "build":
        print(json.dumps(build(folder), ensure_ascii=False, indent=1))
    elif cmd in ("check", "fix", "fix2", "fix3"):
        res = check(folder, version={"fix2": 2, "fix3": 3}.get(cmd, 1))
        if cmd == "fix":  # 期待する判定を、モデルを呼ぶ前に固定する（このフォルダの stage_a_expected.json。コミットする）
            shutil.copyfile(Path(folder) / "expected.json", HERE / "stage_a_expected.json")
        if cmd == "fix2":  # 再検証の期待（第2版）。第1版は変えない
            shutil.copyfile(Path(folder) / "expected.json", HERE / "stage_a_expected_v2.json")
        if cmd == "fix3":  # 2回目の再検証の期待（第3版。2026-12-13、4回目の指示）。第1版・第2版は変えない
            shutil.copyfile(Path(folder) / "expected.json", HERE / "stage_a_expected_v3.json")
        for aid, s in res["summary"].items():
            print(aid, s["hidden"], "grader_unmet", s["grader_unmet"], "machine", s["machine"]["items"],
                  "expected_unmet", s["expected_unmet"], "either", s["either"], "traces", s["traces"])
