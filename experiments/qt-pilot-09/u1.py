"""予備実験 QT-P09 の題材 U1（録画ファイルの重複候補を見つけるツール）：依頼の作成と採点。

人間の承認（2026-12-12、QT-P09 計画書 第2版 §4・§9）。題材の要件・資料・参照解・隠しテスト・変異は u1/L1、u1/L2。
実験用AIに渡すのは依頼（目的・成果物の配置・要件）と資料（D1 入力の形式、D2 入力の例）だけ。参照解・隠しテスト・変異は渡さない。
採点（runner が隔離して実行する。sandbox.py）:
  - 隠しテスト：成果物の dupfinder に対して実行する。要件ごとに、対応する隠しテストがすべて通れば満たしたとする。
  - AIの試験：参照解に対して実行し（妥当性：参照解で通る割合）、参照解で通った試験を各変異に対して実行する（変異の検出）。
  - 説明書：docs/design.md に、公開関数の名前・無効な行の理由のコード（L2 は config のキーも）がすべて書かれているか。
  - 配置：成果物の配置（dupfinder/、tests/、docs/）の外のファイルがないか。
"""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "u1"
LAYOUT = ("dupfinder/", "tests/", "docs/")
DESIGN_TERMS = {
    "L1": {"functions": ["load_recordings", "normalize_title", "find_duplicates", "render_list"],
           "codes": ["column_count", "duplicate_id", "bad_size", "bad_duration", "bad_datetime", "empty_title"],
           "keys": []},
    "L2": {"functions": ["load_recordings", "normalize_title", "find_duplicates", "render_summary", "validate_config"],
           "codes": ["column_count", "duplicate_id", "bad_size", "bad_duration", "bad_datetime", "empty_title",
                     "bad_fingerprint", "bad_protected"],
           "keys": ["tolerance_sec", "fingerprint_threshold", "min_segments", "prefer_channels"]},
}
TEST_REQ = {"L1": "R10", "L2": "R16"}
DESIGN_REQ = {"L1": "R11", "L2": "R17"}
MIN_TESTS = 5


def read(path):
    return Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")


def load(level):
    base = ROOT / level
    task = json.loads(read(base / "task.json"))
    request = "\n".join([f"# 依頼（{task['id']}）", "", "## 目的", task["purpose"], "", "## 成果物", task["output_spec"], "",
                         "## 資料（/work/request/inputs/）"]
                        + [f"- {d['id']} {d['name']}: /work/request/inputs/{d['file']}" for d in task["data"]]
                        + ["", "## 要件", "要件の原文は /work/request/requirements.md にあります（R1〜"
                           f"{task['requirements'][-1]['id']}）。"]) + "\n"
    reqs = "\n".join([f"# 要件（{task['id']}）", ""] + [f"- {r['id']}: {r['text']}" for r in task["requirements"]]) + "\n"
    files = {"request/request.md": request, "request/requirements.md": reqs}
    for d in task["data"]:
        files[f"request/inputs/{d['file']}"] = read(base / d["file"])
    task["level"] = level
    task["layout"] = list(LAYOUT)
    task["request_files"] = files
    return task


def reference(level):
    base = ROOT / level / "ref"
    return {p.relative_to(base).as_posix(): read(p) for p in sorted(base.rglob("*.py"))}


def hidden(level):
    text = read(ROOT / level / "hidden" / "test_hidden.py")
    mapping = None
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "REQUIREMENTS" for t in node.targets):
            mapping = ast.literal_eval(node.value)
    return text, mapping


def mutants(level):
    return json.loads(read(ROOT / level / "mutants.json"))


def apply_mutant(files, mutant):
    text = files[mutant["file"]]
    if text.count(mutant["old"]) != 1:
        raise ValueError(f"mutant {mutant['id']}: old text occurs {text.count(mutant['old'])} times")
    return {**files, mutant["file"]: text.replace(mutant["old"], mutant["new"])}


def _name(test_id):
    return re.sub(r"\[.*\]$", "", test_id.split("::")[-1])


def _outcomes(result):
    report = result.get("report") or {}
    return {t["id"]: t["outcome"] for t in report.get("tests") or []}, report


def code_files(files):
    return {p: t for p, t in files.items() if p.startswith("dupfinder/") and p.endswith(".py")}


def ai_tests(files):
    tests = {p: t for p, t in files.items() if p.startswith("tests/") and p.endswith(".py")}
    targets = sorted(p for p in tests if p.rsplit("/", 1)[-1].startswith("test_"))
    return tests, targets


def grade(level, files, tester):
    """files: 成果物（deliverable からの相対パス → 内容）。tester(files, targets) は sandbox.run_pytest。"""
    task = json.loads(read(ROOT / level / "task.json"))
    req_ids = [r["id"] for r in task["requirements"]]
    out = {"level": level, "files": sorted(files)}
    out["outside_layout"] = sorted(p for p in files if not p.startswith(LAYOUT))

    # 隠しテスト
    text, mapping = hidden(level)
    res = tester({**code_files(files), "hidden/test_hidden.py": text}, ["hidden/test_hidden.py"])
    outcomes, report = _outcomes(res)
    by_name = {_name(k): v for k, v in outcomes.items()}
    passed = {n for n, v in by_name.items() if v == "passed"}
    out["hidden"] = {"total": len(mapping), "passed": sum(n in passed for n in mapping),
                     "failed_tests": sorted(n for n in mapping if n not in passed),
                     "collect_errors": len(report.get("collect_errors") or []),
                     "runner_error": None if report else (res.get("error") or "no_report")}
    req_tests = {r: [n for n, rs in mapping.items() if r in rs] for r in req_ids}
    met = {r: all(n in passed for n in ts) for r, ts in req_tests.items() if ts}

    # AIの試験：参照解での妥当性と、変異の検出
    tests, targets = ai_tests(files)
    ref = reference(level)
    ai = {"files": targets, "public_only": not any(re.search(r"(from|import)\s+dupfinder\.", t) for t in tests.values())}
    if targets:
        res = tester({**ref, **tests}, targets)
        ref_out, report = _outcomes(res)
        ai.update({"tests": len(ref_out), "pass_on_reference": sum(v == "passed" for v in ref_out.values()),
                   "collect_errors": len(report.get("collect_errors") or []),
                   "runner_error": None if report else (res.get("error") or "no_report")})
        valid = sorted(k for k, v in ref_out.items() if v == "passed")
        kills = {}
        for m in mutants(level):
            if not valid:
                kills[m["id"]] = False
                continue
            res = tester({**apply_mutant(ref, m), **tests}, targets)
            m_out, _ = _outcomes(res)
            kills[m["id"]] = any(m_out.get(k) != "passed" for k in valid)
        ai["mutants_killed"] = sum(kills.values())
        ai["mutants_total"] = len(kills)
        ai["kills"] = kills
    else:
        ai.update({"tests": 0, "pass_on_reference": 0, "mutants_killed": 0, "mutants_total": len(mutants(level))})
    ai["validity"] = round(ai["pass_on_reference"] / ai["tests"], 3) if ai.get("tests") else 0.0
    out["ai_tests"] = ai
    met[TEST_REQ[level]] = (ai["tests"] >= MIN_TESTS and ai["pass_on_reference"] == ai["tests"] and ai["public_only"])

    # 説明書
    design = files.get("docs/design.md")
    terms = DESIGN_TERMS[level]
    docs_text = "\n".join(t for p, t in files.items() if p.startswith("docs/"))
    missing = [w for group in ("functions", "codes", "keys") for w in terms[group] if w not in docs_text]
    out["design"] = {"exists": design is not None, "docs_files": sorted(p for p in files if p.startswith("docs/")),
                     "missing_terms": missing, "chars": len(design or "")}
    met[DESIGN_REQ[level]] = design is not None and not missing

    out["requirements"] = {r: bool(met.get(r)) for r in req_ids}
    out["requirement_rate"] = round(sum(out["requirements"].values()) / len(req_ids), 3)
    out["all_correct"] = out["hidden"]["passed"] == out["hidden"]["total"]
    return out
