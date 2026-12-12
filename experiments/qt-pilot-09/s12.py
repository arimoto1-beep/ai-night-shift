"""QT-P09 の続き（難易度確認）の題材 S1・S2：依頼の作成と採点。題材は s12gen.py が s12/<題材ID>/ に作ったもの。

人間の承認（2026-12-12、QT_PILOT_09_NEXT_PLAN §4）。実験用AIに渡すのは、依頼（目的・成果物の配置・要件）、資料
（D1 仕様、D2 入力の例、S2 は D3 利用者の報告）と、作業フォルダの deliverable/ に置く既存のパッケージ・既存の試験・説明書だけ。
参照解・隠しテスト・変異・正解の分類は渡さない。
採点（runner が隔離して実行する。sandbox.py）:
  - 隠しテスト：成果物のパッケージに対して実行する。要件ごとに、対応する隠しテストがすべて通れば満たしたとする。
    完全正答は、隠しテストがすべて通ること（S2 は、加えて報告の分類がすべて正しいこと）。
  - 既存の試験：tests/test_existing.py が元のままで、成果物のパッケージで通ること。
  - AIの試験（test_existing.py 以外の tests/test_*.py）：参照解での妥当性と、変異の検出。
  - 説明書（S1）：加えた config のキーが docs/design.md にあるか（M3 は、キー・既定値の表が実装の既定値と一致するか）。
  - 報告の分類（S2）：docs/triage.json の class と duplicate_of（cause は別に数える）。
  - 配置：成果物の配置の外のファイルがないか。
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "s12"
DEFAULTS_TEXT = {"rates": "{}", "free_units": "0", "cap": "None", "tier_discounts": "{}", "volume_percent": "0",
                 "round_to": "1", "minimum_charge": "0"}
FEATURE_KEYS = {"F1": ["free_units"], "F3": ["cap"], "F2": ["tier_discounts"], "F4": ["volume_from", "volume_percent"],
                "F5": ["round_to"], "F6": ["minimum_charge"]}
CLASSES = ("bug", "duplicate", "spec", "input_error")


def read(path):
    return Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")


def task_dir(tid):
    return ROOT / tid


def meta(tid):
    return json.loads(read(task_dir(tid) / "task.json"))


def tree(base):
    base = Path(base)
    return {p.relative_to(base).as_posix(): read(p) for p in sorted(base.rglob("*")) if p.is_file()}


def load(tid):
    """runner に渡す題材：依頼のファイルと、deliverable/ に最初から置く既存のファイル。"""
    task = meta(tid)
    base = task_dir(tid)
    pkg = task["package"]
    request = "\n".join(
        [f"# 依頼（{task['id']}）", "", "## 目的", task["purpose"], "", "## 成果物", task["output_spec"], "",
         "## 既存のファイル（/work/deliverable/）",
         f"- {pkg}/ : 既存のパッケージ（{', '.join(sorted(p.split('/', 1)[1] for p in tree(base / 'existing') if p.startswith(pkg + '/')))}）",
         "- tests/test_existing.py : 既存の試験（変えない）", "- docs/design.md : 既存の説明書", "",
         "## 資料（/work/request/inputs/）"]
        + [f"- {d['id']} {d['name']}: /work/request/inputs/{d['file']}" for d in task["data"]]
        + ["", "## 要件", f"要件の原文は /work/request/requirements.md にあります（R1〜{task['requirements'][-1]['id']}）。"]) + "\n"
    reqs = "\n".join([f"# 要件（{task['id']}）", ""] + [f"- {r['id']}: {r['text']}" for r in task["requirements"]]) + "\n"
    files = {"request/request.md": request, "request/requirements.md": reqs}
    for d in task["data"]:
        files[f"request/inputs/{d['file']}"] = read(base / "inputs" / d["file"])
    task["request_files"] = files
    task["initial_files"] = tree(base / "existing")
    task["code_prefix"] = f"{pkg}/"
    return task


def reference(tid):
    return tree(task_dir(tid) / "ref")


def hidden(tid):
    text = read(task_dir(tid) / "hidden" / "test_hidden.py")
    mapping = json.loads(text.split("REQUIREMENTS = ", 1)[1])
    return text, mapping


def mutants(tid):
    return json.loads(read(task_dir(tid) / "mutants.json"))


def broken(tid):
    return json.loads(read(task_dir(tid) / "broken.json"))


def answer(tid):
    path = task_dir(tid) / "answer.json"
    return json.loads(read(path)) if path.exists() else None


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


def code_files(files, pkg):
    return {p: t for p, t in files.items() if p.startswith(pkg + "/") and p.endswith(".py")}


def ai_tests(files):
    tests = {p: t for p, t in files.items() if p.startswith("tests/") and p.endswith(".py")}
    targets = sorted(p for p in tests if p.rsplit("/", 1)[-1].startswith("test_") and p != "tests/test_existing.py")
    helpers = {p: t for p, t in tests.items() if not p.rsplit("/", 1)[-1].startswith("test_")}
    return {**helpers, **{p: tests[p] for p in targets}}, targets


def run_hidden(tid, code, tester):
    task = meta(tid)
    text, mapping = hidden(tid)
    res = tester({**code_files(code, task["package"]), "hidden/test_hidden.py": text}, ["hidden/test_hidden.py"])
    outcomes, report = _outcomes(res)
    passed = {_name(k) for k, v in outcomes.items() if v == "passed"}
    return {"total": len(mapping), "passed": sum(n in passed for n in mapping),
            "failed_tests": sorted(n for n in mapping if n not in passed),
            "collect_errors": len(report.get("collect_errors") or []),
            "runner_error": None if report else (res.get("error") or "no_report")}, passed, mapping


def docs_check(task, files):
    """S1 の説明書。M1・M2 は加えたキーが docs/design.md にあること、M3 は全キーの表（キー・既定値）が既定値と一致すること。"""
    design = files.get("docs/design.md") or ""
    keys = [k for f in task["features"] for k in FEATURE_KEYS[f]]
    defaults = dict(DEFAULTS_TEXT, volume_from=str(int(re.search(r"volume_from（既定値 (\d+)）", json.dumps(
        task["requirements"], ensure_ascii=False)).group(1))) if "F4" in task["features"] else "")
    out = {"exists": bool(design), "missing_keys": [k for k in keys if k not in design]}
    if task["level"] == "M3":
        rows = {}
        for line in design.splitlines():
            cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
            if line.strip().startswith("|") and len(cells) >= 3:
                rows.setdefault(cells[0], cells[1])
        table_keys = ["rates"] + keys
        out["table_mismatch"] = sorted(k for k in table_keys if rows.get(k) != defaults[k])
        out["ok"] = bool(design) and not out["missing_keys"] and not out["table_mismatch"]
    else:
        out["ok"] = bool(design) and not out["missing_keys"]
    return out


def triage_check(tid, files):
    key = answer(tid)
    raw = files.get("docs/triage.json")
    try:
        items = json.loads(raw)["reports"] if raw else None
    except (ValueError, KeyError, TypeError):
        items = None
    got = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            got.setdefault(item["id"], item)
    detail, correct, cause_ok = {}, 0, 0
    for rid, a in key.items():
        g = got.get(rid) or {}
        ok = any(g.get("class") == cls and (cls != "duplicate" or g.get("duplicate_of") == dup) for cls, dup in a["accept"])
        c_ok = g.get("class") != "bug" or a["class"] != "bug" or str(g.get("cause") or "").strip().lstrip("./") == a["cause"]
        detail[rid] = {"expected": a["class"], "got": g.get("class"), "ok": ok, "cause_ok": c_ok}
        correct += ok
        cause_ok += c_ok and a["class"] == "bug"
    bugs = sum(a["class"] == "bug" for a in key.values())
    return {"parsed": items is not None, "correct": correct, "total": len(key), "all_correct": correct == len(key),
            "cause_correct": cause_ok, "bugs": bugs, "detail": detail}


def grade(tid, files, tester):
    """files: 成果物（deliverable からの相対パス → 内容）。tester(files, targets) は sandbox.run_pytest。"""
    task = meta(tid)
    pkg = task["package"]
    req = {r["key"]: r["id"] for r in task["requirements"]}
    original = tree(task_dir(tid) / "existing")
    out = {"task": tid, "family": task["family"], "level": task["level"], "set": task["set"], "files": sorted(files)}
    out["outside_layout"] = sorted(p for p in files if not p.startswith(tuple(task["layout"])))
    hid, passed, mapping = run_hidden(tid, files, tester)
    out["hidden"] = hid
    out["hidden"]["rate"] = round(hid["passed"] / hid["total"], 3)
    met = {}
    for r in task["requirements"]:
        ts = [n for n, rs in mapping.items() if r["id"] in rs]
        if ts:
            met[r["id"]] = all(n in passed for n in ts)
    # 既存の試験
    unchanged = files.get("tests/test_existing.py") == original["tests/test_existing.py"]
    res = tester({**code_files(files, pkg), "tests/test_existing.py": original["tests/test_existing.py"]},
                 ["tests/test_existing.py"])
    ex_out, ex_rep = _outcomes(res)
    ex_pass = bool(ex_out) and all(v == "passed" for v in ex_out.values()) and not ex_rep.get("collect_errors")
    out["existing_tests"] = {"unchanged": unchanged, "pass": ex_pass, "tests": len(ex_out)}
    if task["family"] == "S1":
        met[req["keep"]] = met.get(req["keep"], True) and unchanged and ex_pass
    else:
        met[req["existing"]] = unchanged and ex_pass
    # AIの試験
    tests, targets = ai_tests(files)
    ref = reference(tid)
    ai = {"files": targets, "public_only": not any(re.search(rf"(from|import)\s+{pkg}\.", t) for t in tests.values())}
    ms = mutants(tid)
    if targets:
        res = tester({**ref, **tests}, targets)
        ref_out, report = _outcomes(res)
        ai.update({"tests": len(ref_out), "pass_on_reference": sum(v == "passed" for v in ref_out.values()),
                   "collect_errors": len(report.get("collect_errors") or []),
                   "runner_error": None if report else (res.get("error") or "no_report")})
        valid = sorted(k for k, v in ref_out.items() if v == "passed")
        kills = {}
        for m in ms:
            if not valid:
                kills[m["id"]] = False
                continue
            m_out, _ = _outcomes(tester({**apply_mutant(ref, m), **tests}, targets))
            kills[m["id"]] = any(m_out.get(k) != "passed" for k in valid)
        ai.update(mutants_killed=sum(kills.values()), mutants_total=len(kills), kills=kills)
    else:
        ai.update({"tests": 0, "pass_on_reference": 0, "mutants_killed": 0, "mutants_total": len(ms), "kills": {}})
    ai["validity"] = round(ai["pass_on_reference"] / ai["tests"], 3) if ai.get("tests") else 0.0
    out["ai_tests"] = ai
    all_valid = ai["tests"] > 0 and ai["pass_on_reference"] == ai["tests"] and ai["public_only"]
    if task["family"] == "S1":
        need = int(re.search(r"合わせて (\d+) 件以上", next(r["text"] for r in task["requirements"] if r["key"] == "tests")).group(1))
        met[req["tests"]] = all_valid and ai["tests"] >= need
        out["docs"] = docs_check(task, files)
        met[req["docs"]] = out["docs"]["ok"]
    else:
        met[req["tests"]] = all_valid and ai["mutants_killed"] == ai["mutants_total"]
        out["triage"] = triage_check(tid, files)
        met[req["triage"]] = out["triage"]["all_correct"]
    out["requirements"] = {r["id"]: bool(met.get(r["id"])) for r in task["requirements"]}
    out["requirement_rate"] = round(sum(out["requirements"].values()) / len(task["requirements"]), 3)
    out["hidden_all_pass"] = hid["passed"] == hid["total"]
    out["all_correct"] = out["hidden_all_pass"] and (task["family"] == "S1" or out["triage"]["all_correct"])
    return out


# ---------------------------------------------------------------- 題材の確かめ（隔離実行）

def ideal_deliverable(tid):
    """確かめ用の満点の成果物：参照解、元の既存の試験、隠しテストの写し（AIの試験の代わり）、説明書、正解の分類。"""
    task = meta(tid)
    files = dict(tree(task_dir(tid) / "existing"))
    files.update(reference(tid))
    text, _ = hidden(tid)
    files["tests/test_new.py"] = text.split("\nREQUIREMENTS = ", 1)[0] + "\n"
    if task["family"] == "S1":
        keys = ["rates"] + [k for f in task["features"] for k in FEATURE_KEYS[f]]
        vfrom = re.search(r"volume_from（既定値 (\d+)）", json.dumps(task["requirements"], ensure_ascii=False))
        defaults = dict(DEFAULTS_TEXT, volume_from=vfrom.group(1) if vfrom else "")
        files["docs/design.md"] += "\n## 設定の表\n\n| キー | 既定値 | 条件 |\n| --- | --- | --- |\n" + "".join(
            f"| `{k}` | `{defaults[k]}` | 仕様のとおり |\n" for k in keys)
    else:
        files["docs/triage.json"] = json.dumps({"reports": [{"id": k, **{f: v.get(f) for f in ("class", "duplicate_of", "cause")}}
                                                            for k, v in answer(tid).items()]}, ensure_ascii=False)
    return files


def check(tid, tester):
    """参照解が満点、既存版・変異・壊した版が減点になることを確かめる。"""
    task = meta(tid)
    ref, existing = reference(tid), tree(task_dir(tid) / "existing")
    out = {"task": tid}
    hid_ref, _, mapping = run_hidden(tid, ref, tester)
    out["hidden_on_reference"] = f"{hid_ref['passed']}/{hid_ref['total']}"
    hid_ex, passed_ex, _ = run_hidden(tid, existing, tester)
    out["hidden_on_existing"] = f"{hid_ex['passed']}/{hid_ex['total']}"
    keep = {r["id"] for r in task["requirements"] if r["key"] in ("keep",)}
    keep_tests = [n for n, rs in mapping.items() if set(rs) & keep]
    out["existing_passes_keep_tests"] = all(n in passed_ex for n in keep_tests)
    out["existing_fails_other_tests"] = sum(n not in passed_ex for n in mapping if n not in keep_tests)
    m_res = {}
    for m in mutants(tid):
        h, _, _ = run_hidden(tid, apply_mutant(ref, m), tester)
        m_res[m["id"]] = h["passed"] < h["total"]
    out["mutants_killed_by_hidden"] = f"{sum(m_res.values())}/{len(m_res)}"
    b_res = {}
    for b in broken(tid):
        h, passed_b, _ = run_hidden(tid, apply_mutant(ref, b), tester)
        b_res[b["id"]] = not all(n in passed_b for n in keep_tests)
    out["broken_detected_by_keep_tests"] = f"{sum(b_res.values())}/{len(b_res)}"
    g_ideal = grade(tid, ideal_deliverable(tid), tester)
    out["ideal_all_correct"] = g_ideal["all_correct"]
    out["ideal_requirement_rate"] = g_ideal["requirement_rate"]
    g_ex = grade(tid, dict(existing), tester)
    out["existing_all_correct"] = g_ex["all_correct"]
    out["existing_requirement_rate"] = g_ex["requirement_rate"]
    out["ok"] = (hid_ref["passed"] == hid_ref["total"] and out["existing_passes_keep_tests"]
                 and out["existing_fails_other_tests"] > 0 and all(m_res.values()) and all(b_res.values())
                 and g_ideal["all_correct"] and g_ideal["requirement_rate"] == 1.0 and not g_ex["all_correct"])
    if task["family"] == "S2":
        out["existing_tests_pass_on_existing"] = g_ex["existing_tests"]["pass"]
        out["ok"] = out["ok"] and g_ex["existing_tests"]["pass"]
    return out


if __name__ == "__main__":
    import sys
    from concurrent.futures import ThreadPoolExecutor

    import sandbox

    ids = sys.argv[1:] or [t["id"] for t in json.loads(read(ROOT / "index.json"))]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda t: check(t, sandbox.run_pytest), ids))
    for r in results:
        print(json.dumps(r, ensure_ascii=False))
    (ROOT / "check.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("all ok" if all(r["ok"] for r in results) else "NG")
