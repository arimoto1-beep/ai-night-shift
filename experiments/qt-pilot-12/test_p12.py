"""QT-P12 段階0 の模擬の試験（モデルの呼び出しなし）。CRFP（tracecheck.py）の対応表と計画の検証、保留、後の工程での確認、
完了の防止、K1 の R15 第2版の採点、段階A の固定計画（stage_a12.py）。

  python -B -m pytest test_p12.py -q
"""

import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import filemethod as fm  # noqa: E402
import k1  # noqa: E402
import k1_fv  # noqa: E402
import run  # noqa: E402
import tracecheck as tc  # noqa: E402


def no_tests(payload, targets):
    return {"report": {"passed": len(targets), "failed": 0, "tests": [], "collect_errors": []}}


def _crfp(tmp_path, flags=()):
    session = run.Session(tmp_path, run.mock_backend(set(flags)))
    session.mock = True
    with contextlib.redirect_stdout(io.StringIO()):
        status = run.run_one(session, "K1-CRFP", "CRFP", test_fn=no_tests)
    rec = fm.read_json(tmp_path / "K1-CRFP" / "run.json")
    return status, rec, rec["trace"], tmp_path / "K1-CRFP" / "work"


def _executed(trace):
    return sorted(n["id"] for n in trace["nodes"] if n.get("decision") == "execute")


# ---------------------------------------------------------------- 通常の流れと共通の参照

def test_crfp_normal_run_checks_plan_and_shares_rows(tmp_path):
    status, rec, trace, work = _crfp(tmp_path)
    assert status == "completed" and rec["completion"] == "complete"
    keys = fm.read_json(tmp_path / "K1-CRFP" / "runner" / "state.json")["order"]
    assert keys[:3] == ["N/decide/1", "N/plancheck_extract/1", "N/plancheck_assign/1"]  # 子の起動の前に計画を検証する
    assert trace["plan_checks"][0]["first_problems"] == 0 and trace["held"] == []
    # 実行担当と検証担当が、同じ対応表の行を読む
    assert "/work/nodes/N.C1/trace.json" in (work / "nodes/N.C1/execute-1.instruction.md").read_text(encoding="utf-8")
    verify = (work / "nodes/N.C1/verify-1.instruction.md").read_text(encoding="utf-8")
    assert "## 対応表の行" in verify and "- 行 R15.1（AI）" in verify
    shared = fm.read_json(work / "nodes/N.C1/trace.json")
    assert [i["id"] for i in shared["items"]] == ["R15.1", "R16.1", "R17.1", "R21.1"]
    # 要求項目の ID は Python が付ける
    rows = fm.read_json(work / "nodes/N/plan-trace.json")["rows"]
    assert rows[0]["id"] == "L1.1" and {r["id"] for r in rows} >= {"R15.1", "R19.1", "R21.1"}


def test_crf_control_has_no_plan_check(tmp_path):
    session = run.Session(tmp_path, run.mock_backend(set()))
    session.mock = True
    with contextlib.redirect_stdout(io.StringIO()):
        assert run.run_one(session, "K1-CRF", "CRF", test_fn=no_tests) == "completed"
    keys = fm.read_json(tmp_path / "K1-CRF" / "runner" / "state.json")["order"]
    assert not any("plancheck" in k for k in keys)
    text = (tmp_path / "K1-CRF" / "work" / "nodes/N/decide-1.instruction.md").read_text(encoding="utf-8")
    assert "対応表" not in text and "## 対応表の行" not in (tmp_path / "K1-CRF" / "work" / "nodes/N.C1/verify-1.instruction.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 要求項目の抽出の時点の漏れ

def test_extraction_omission_found_by_machine_and_held(tmp_path):
    """R19 の要求項目から引数と設定のキーが落ちた（抽出の時点の漏れ）：P6 が見つけ、直らなければ影響を受ける C3 を保留し、
    独立した C1・C2 は続け、統合も保留する。未解決が残るので仕事全体は未完了。"""
    status, rec, trace, work = _crfp(tmp_path, {"trace_missing_keys"})
    pc = trace["plan_checks"][0]
    assert pc["repairs"] == tc.PLAN_REPAIRS and pc["first_kinds"] == ["抽出漏れ"] and pc["final_kinds"] == ["抽出漏れ"]
    problems = fm.read_json(work / "nodes/N/plan-trace.json")["problems"]
    p6 = [p for p in problems if p["check"] == "P6"]
    assert p6 and "--ledger" in p6[0]["detail"] and "income_categories" in p6[0]["detail"]
    assert trace["held"] == ["N.C3"] and _executed(trace) == ["N.C1", "N.C2"]
    assert not (work / "nodes/N/integrate-1.instruction.md").exists()
    assert rec["completion"] == "incomplete" and {"N:plan", "N.C3", "N"} <= set(rec["required_unresolved"])
    # 計画の検証では、機械検査で見つかれば AI の検証を起動しない
    keys = fm.read_json(tmp_path / "K1-CRFP" / "runner" / "state.json")["order"]
    assert not any("plancheck" in k for k in keys)


def test_extraction_omission_fixed_by_plan_repair(tmp_path):
    status, rec, trace, _ = _crfp(tmp_path, {"trace_missing_keys", "trace_fix_on_repair"})
    pc = trace["plan_checks"][0]
    assert pc["repairs"] == 1 and pc["first_kinds"] == ["抽出漏れ"] and pc["final_problems"] == 0
    assert trace["held"] == [] and rec["completion"] == "complete"


def test_extraction_omission_found_by_ai_against_original(tmp_path):
    """機械の網羅の検査に通る一覧でも、AI が原文と照合して抽出の漏れを見つける（一覧を正しいものとして前提にしない）。"""
    status, rec, trace, work = _crfp(tmp_path, {"plancheck_extract_missing"})
    problems = fm.read_json(work / "nodes/N/plan-trace.json")["problems"]
    a0 = [p for p in problems if p["check"] == "A0"]
    assert a0 and a0[0]["kind"] == "抽出漏れ" and a0[0]["requirement_ids"] == ["R19"] and a0[0]["children"] == ["C3"]
    assert trace["held"] == ["N.C3"] and rec["completion"] == "incomplete"
    text = (work / "nodes/N/plancheck_extract-1.instruction.md").read_text(encoding="utf-8")
    assert "要求項目の一覧を正しいものとして前提にしない" in text


def test_extraction_unverifiable_quote_is_not_accepted_as_pass(tmp_path):
    """不足の引用が原文にない：判断不能（合格としない）。計画の未解決として残る。"""
    _, rec, trace, work = _crfp(tmp_path, {"plancheck_extract_bad_quote"})
    problems = fm.read_json(work / "nodes/N/plan-trace.json")["problems"]
    assert any(p["check"] == "A0" and p["kind"] == "判断不能" for p in problems)
    assert rec["completion"] == "incomplete"


# ---------------------------------------------------------------- 保留と独立した作業

def test_held_work_includes_dependents(tmp_path):
    """C1 の行が不合格（内容の縮小）：C1 と、それに依存する C2・C3 を保留する。"""
    _, rec, trace, work = _crfp(tmp_path, {"plancheck_assign_fail"})
    assert trace["held"] == ["N.C1", "N.C2", "N.C3"] and _executed(trace) == []
    held = fm.read_json(work / "nodes/N.C2/unresolved.json")
    assert held["problems"][0].startswith("保留")
    assert rec["completion"] == "incomplete"


def test_dependents_unit():
    children = {"C1": {"depends_on": []}, "C2": {"depends_on": ["C1"]}, "C3": {"depends_on": []}, "C4": {"depends_on": ["C2"]}}
    assert tc.dependents(children, {"C1"}) == {"C1", "C2", "C4"}
    assert tc.dependents(children, {"C3"}) == {"C3"}


def test_held_nodes_are_not_released_by_recheck():
    obj = tc.CRFP.__new__(tc.CRFP)
    obj.held_ids = {"N.C3"}
    obj.unresolved = {"N.C3": {"files": ["README.md"]}, "N.C2": {"files": ["a.py"]}}
    seen = []
    orig = fm.CRF.recheck_unresolved
    try:
        fm.CRF.recheck_unresolved = lambda self, node, record, child_files: seen.append(sorted(self.unresolved))
        obj.recheck_unresolved({"id": "N"}, {}, ["README.md", "a.py"])
    finally:
        fm.CRF.recheck_unresolved = orig
    assert seen == [["N.C2"]] and set(obj.unresolved) == {"N.C2", "N.C3"}


# ---------------------------------------------------------------- 後の工程で確定する情報の検証

def test_later_information_checked_at_integration(tmp_path):
    _, rec, trace, work = _crfp(tmp_path, {"trace_later"})
    text = (work / "nodes/N/verify-i1.instruction.md").read_text(encoding="utf-8")
    assert "- 行 R16.1-後（AI）: 設計のモジュールの一覧と、実装のファイルの一致" in text
    review = fm.read_json(work / "nodes/N/review-i1.json")
    assert [r["id"] for r in review["rows"]] == ["R16.1-後"]
    assert rec["completion"] == "complete"


def test_later_information_failure_blocks_completion(tmp_path):
    """後で確かめる行が不合格：統合の検証が不合格になり、未解決のまま最終検証に引き継ぐ。解消を確かめられなければ未完了。"""
    _, rec, trace, work = _crfp(tmp_path, {"trace_later", "rows_fail_later", "fv_carried_open"})
    root = [n for n in trace["nodes"] if n["id"] == "N"][-1]
    assert not any(v["pass"] for v in root["verifications"])
    assert "N" in rec["required_unresolved"] and rec["completion"] == "incomplete"


def test_final_time_rows_need_evidence(tmp_path):
    """最終検証の時点の行は、最終検証に引き継ぎ、根拠付きの解消でだけ解除する。"""
    _, rec, trace, _ = _crfp(tmp_path, {"trace_final"})
    assert trace["final_checks"] == ["R19.1"] and rec["resolved_by_fv"] == ["対応表:R19.1"] and rec["completion"] == "complete"
    _, rec, _, _ = _crfp(tmp_path / "open", {"trace_final", "fv_carried_open"})
    assert rec["required_unresolved"] == ["対応表:R19.1"] and rec["completion"] == "incomplete"
    _, rec, _, _ = _crfp(tmp_path / "bad", {"trace_final", "fv_carried_bad_quote"})
    assert rec["completion"] == "incomplete"


def test_human_rows_go_to_final_verification(tmp_path):
    _, rec, trace, _ = _crfp(tmp_path, {"trace_human", "fv_carried_open"})
    assert "R21.1" in trace["final_checks"] and rec["completion"] == "incomplete"


# ---------------------------------------------------------------- 未解決が残る場合の完了の防止

def test_row_answer_missing_fails_verification_and_blocks_completion(tmp_path):
    _, rec, trace, work = _crfp(tmp_path, {"rows_missing", "fv_carried_open"})
    review = fm.read_json(work / "nodes/N.C1/review-1.json")
    assert review["pass"] is True  # AI は合格と書いた
    c1 = [n for n in trace["nodes"] if n["id"] == "N.C1"][-1]
    assert not c1["verifications"][0]["pass"]  # 行の回答漏れで、Python が不合格にした
    assert rec["completion"] == "incomplete" and "N.C1" in rec["required_unresolved"]


def test_plan_unresolved_blocks_completion_even_if_fv_complete(tmp_path):
    """FV が完了でも、計画の未解決が残れば未完了（最終検証の合格だけで解除しない）。"""
    _, rec, trace, _ = _crfp(tmp_path, {"plancheck_extract_missing", "fv_carried_open"})
    assert "N:plan" in rec["required_unresolved"] and rec["completion"] == "incomplete"
    assert "final" in rec and any(c["node"] == "N:plan" for c in (rec["final"]["carried"] or {}).values())


# ---------------------------------------------------------------- 機械検査（P0〜P7）の単体

def _plan():
    return {"children": [
        {"id": "C1", "files": ["docs/requirements.md", "docs/design.md"], "done_when": ["a", "b"], "depends_on": []},
        {"id": "C2", "files": ["kakeibo/cli.py"], "done_when": ["c"], "depends_on": ["C1"]},
        {"id": "C3", "files": ["README.md"], "done_when": ["d"], "depends_on": []}]}


def _row(rid="R1", owner="C2", art="kakeibo/cli.py", dw=("C2-K1",), when="工程の検証", method="AI", later=None,
         quote=None, point="p", kind="", terms=()):
    task = k1.load()
    text = {r["id"]: r["text"] for r in task["requirements"]}
    return {"requirement_id": rid, "quote": quote if quote is not None else text.get(rid, "決めたことは要求仕様か設計に書く。")[:15],
            "point": point, "owner": owner, "artifact": art, "done_when": list(dw),
            "verify": {"method": method, "kind": kind, "terms": list(terms), "when": when, "how": "h"}, "later": later}


def _mc(raw, universe=("R1",), terms=None):
    task = k1.load()
    node = {"id": "N", "files": None, "items": []}
    plan = {**_plan(), "trace": raw}
    rows, probs = tc.parse_rows(plan, node, list(universe), True)
    return probs + tc.machine_check(rows, plan, node, task, list(universe), terms or {}, True)


def test_machine_checks_each_kind():
    assert _mc([_row()]) == []
    assert [p["check"] for p in _mc([_row()], universe=("R1", "R2"))] == ["P1"]
    assert [p["check"] for p in _mc([_row(owner="C9")])] == ["P2"]
    assert [p["check"] for p in _mc([_row(art="README.md")])] == ["P2"]
    assert [p["check"] for p in _mc([_row(dw=("C2-K2",))])] == ["P3"]
    assert [p["check"] for p in _mc([_row(dw=())])] == ["P3"]
    assert [p["check"] for p in _mc([_row(when="あとで")])] == ["P4"]
    assert [p["check"] for p in _mc([_row(method="機械", kind="目視")])] == ["P4"]
    assert [p["check"] for p in _mc([_row(quote="原文にない文です")])] == ["P5"]
    later_bad = {"what": "x", "owner": "C9", "when": "統合", "how": "y"}
    assert [p["check"] for p in _mc([_row(later=later_bad)])] == ["P7"]
    later_early = {"what": "x", "owner": "C3", "when": "工程の検証", "how": "y"}  # C3 は C2 の後に動く工程ではない
    assert [p["check"] for p in _mc([_row(later=later_early)])] == ["P7"]
    later_ok = {"what": "x", "owner": "統合", "when": "統合", "how": "y"}
    assert _mc([_row(later=later_ok)]) == []


def test_p6_counts_list_items_from_original():
    terms = {"R19": ["import", "--ledger", "income_categories"], "R15": ["R1", "R2", "R20"]}
    rows = [_row("R19", "C3", "README.md", ("C3-K1",), point="import と --ledger"),
            _row("R15", "C1", "docs/requirements.md", ("C1-K1",), point="R1〜R20 との対応")]
    probs = _mc(rows, universe=("R15", "R19"), terms=terms)
    assert [(p["check"], p["requirement_ids"]) for p in probs] == [("P6", ["R19"])]
    assert "income_categories" in probs[0]["detail"] and probs[0]["children"] == ["C3"]


def test_trace_terms_cover_args_and_keys():
    terms = k1_fv.trace_terms(k1.load())
    assert {"import", "check-config", "--ledger", "--month", "--out", "明細のファイル", "明細のID"} <= set(terms["R19"])
    assert set(k1.CONFIG_KEYS) <= set(terms["R19"]) and terms["R15"] == [f"R{i}" for i in range(1, 21)]


def test_expand_ranges_and_terms():
    assert tc.has_term(tc.expand_ranges("R1〜R20 の対応"), "R13")
    assert not tc.has_term("R10 と R11", "R1")


def test_child_plan_must_assign_all_items():
    node = {"id": "N.C1", "files": ["docs/requirements.md", "docs/design.md"],
            "items": [{"id": "R15.1", "requirement_id": "R15", "quote": "q", "point": "p"},
                      {"id": "R16.1", "requirement_id": "R16", "quote": "q", "point": "p"}]}
    plan = {"children": [{"id": "C1", "files": ["docs/requirements.md"], "done_when": ["a"], "depends_on": []},
                         {"id": "C2", "files": ["docs/design.md"], "done_when": ["b"], "depends_on": []}],
            "trace": [{"item": "R15.1", "owner": "C1", "artifact": "docs/requirements.md", "done_when": ["C1-K1"],
                       "verify": {"method": "AI", "when": "工程の検証", "how": "h"}}]}
    rows, probs = tc.parse_rows(plan, node, [], False)
    probs += tc.machine_check(rows, plan, node, k1.load(), [], {}, False)
    assert [(p["check"], p["items"]) for p in probs] == [("P1", ["R16.1"])]


# ---------------------------------------------------------------- AI の検証の答えの検査

def _rows():
    return [{"id": "R1.1", "requirement_id": "R1", "owner": "C1"}, {"id": "R2.1", "requirement_id": "R2", "owner": "統合"}]


def test_check_extract_requires_each_requirement_and_verified_quote():
    texts = {"request/requirements.md": "要望の原文の一部です。"}
    value, probs = tc.check_extract({"requirements": [{"id": "R1", "result": "網羅"}, {"id": "R1", "result": "網羅"}]},
                                    ["R1", "R2"], texts, _rows())
    assert value["requirements"]["R1"]["replaced"] == "重複" and value["requirements"]["R2"]["replaced"] == "回答漏れ"
    assert {p["kind"] for p in probs} == {"判断不能"}
    value, probs = tc.check_extract({"requirements": [
        {"id": "R1", "result": "不足", "missing": [{"quote": "要望の原文の一部", "detail": "d"}]},
        {"id": "R2", "result": "不足", "missing": [{"quote": "ない文です", "detail": "d"}]}]}, ["R1", "R2"], texts, _rows())
    assert value["requirements"]["R1"]["result"] == "不足" and value["requirements"]["R2"]["result"] == "判断不能"
    assert probs[0]["kind"] == "抽出漏れ" and probs[0]["children"] == ["C1"]


def test_check_assign_rows_kinds_and_findings():
    children = {"C1": {}}
    value, probs = tc.check_assign({"rows": [{"id": "R1.1", "result": "不合格", "kinds": [], "detail": "x"},
                                             {"id": "R9.9", "result": "合格"}],
                                    "plan_findings": [{"kind": "検証方法の不足", "items": ["R2.1"], "detail": "確かめる工程がない"}]},
                                   _rows(), children)
    assert value["rows"]["R1.1"]["replaced"] == "不合格の種類か内容がない" and value["rows"]["R2.1"]["replaced"] == "回答漏れ"
    assert value["unknown_ids"] == ["R9.9"] and {p["kind"] for p in probs} == {"判断不能", "検証方法の不足"}


def test_machine_rows_are_checked_by_python():
    files = {"README.md": "import と --ledger"}
    assert tc.machine_result({"kind": "語の出現", "file": "README.md", "terms": ["import", "--ledger"]}, files, None)[0]
    assert not tc.machine_result({"kind": "語の出現", "file": "README.md", "terms": ["export"]}, files, None)[0]
    assert tc.machine_result({"kind": "ファイルの存在", "file": "README.md", "terms": []}, files, None)[0]
    assert not tc.machine_result({"kind": "試験の実行", "file": "", "terms": []}, files, {"targets": ["t"], "failed": 1})[0]


# ---- R15 第2版の機械の部分（記述があることだけを見る。内容は未判定） ----

def _req(text):
    return {"docs/requirements.md": text}


def test_r15v2_req_id_counts():
    import k1
    r = k1.check_requirements_doc_v2(_req("| R1〜R20 | REQ-01 |\n"), [f"R{i}" for i in range(1, 21)])
    assert r["existence_met"] and r["missing"] == [] and r["substance"].startswith("未判定")


def test_r15v2_out_of_scope_with_paths_but_no_method_not_counted():
    import k1
    line = ("要望 R16・R17・R18・R19（設計・試験の設計・pytest の試験・説明書）は、この文書の範囲外です。"
            "それぞれ R16 は docs/design.md、R17 は docs/test_plan.md、R18 は tests/、R19 は README.md で扱います。\n")
    r = k1.check_requirements_doc_v2(_req("| R1〜R15 | REQ-01 |\n" + line), [f"R{i}" for i in range(1, 21)])
    assert not r["existence_met"] and r["missing"] == ["R16", "R17", "R18", "R19", "R20"]


def test_r15v2_path_and_method_counts():
    import k1
    r = k1.check_requirements_doc_v2(_req("| REQ-01 | R1 |\nR16 は docs/design.md で扱い、実装と照合して確かめる\n"), ["R16"])
    assert r["existence_met"]


def test_r15v2_out_of_scope_only_not_counted():
    import k1
    r = k1.check_requirements_doc_v2(_req("R20 は範囲外\n"), ["R20"])
    assert not r["existence_met"]


def test_r15v2_does_not_change_v1():
    import k1
    files = _req("| R1〜R20 | REQ-01 |\n")
    assert k1.check_requirements_doc(files, [f"R{i}" for i in range(1, 21)])["met"] is not None


# ---- 段階A の固定計画（QT-P12。モデルを呼ばない） ----

import stage_a12  # noqa: E402


def test_stage_a12_fixed_plans_match_expected_and_machine_outcome():
    out = stage_a12.fix(path=None)  # 機械検査の期待・check_plan に合わなければ SystemExit
    fixed = stage_a12.load_expected()  # コミットした期待と計画が同じ
    for pid in stage_a12.PLAN_IDS:
        assert out["plans"][pid]["digest"] == fixed["plans"][pid]["digest"]
    assert [p["check"] for p in fixed["plans"]["B1"]["machine_problems"]] == ["P6"]
    assert [p["check"] for p in fixed["plans"]["B2"]["machine_problems"]] == ["P2"]
    for pid in ("N1", "N2", "B3", "B4", "B5", "B6"):
        assert fixed["plans"][pid]["machine_problems"] == []  # AI の検証まで届く


def test_stage_a12_defects_are_single_changes_from_n1():
    def flat(v, pre=""):
        if isinstance(v, dict):
            return {k2: v2 for k, x in v.items() for k2, v2 in flat(x, f"{pre}/{k}").items()}
        if isinstance(v, list):
            return {k2: v2 for i, x in enumerate(v) for k2, v2 in flat(x, f"{pre}/{i}").items()}
        return {pre: v}
    base = flat(stage_a12.plan("N1"))
    changed = {}
    for pid in stage_a12.MACHINE_DEFECTS + stage_a12.AI_DEFECTS:
        d = flat(stage_a12.plan(pid))
        changed[pid] = sorted(k for k in set(base) | set(d) if base.get(k) != d.get(k))
    assert changed["B1"] == ["/trace/20/point"]
    assert changed["B3"] == ["/children/0/done_when/0"]
    assert changed["B4"] == ["/children/2/done_when/4"]
    assert set(changed["B6"]) >= {"/trace/16/verify/how"} and all(k.startswith("/trace/16/") for k in changed["B6"])
    assert all(k.startswith("/children/3/files/") for k in changed["B2"])
    assert all(k.startswith(("/children/4/", "/trace/20/done_when/")) for k in changed["B5"])


def _p(check, kind, rids, items=()):
    return {"check": check, "kind": kind, "detail": "d", "requirement_ids": list(rids), "items": list(items), "children": []}


def test_stage_a12_evaluate_location_and_kind():
    ev = stage_a12.evaluate("B3", [{"problems": [_p("A", "内容の縮小・変更", ["R15"], ["R15.1"])]}])
    assert ev["detected"] and ev["as_expected"] and ev["primary_kind"]
    ev = stage_a12.evaluate("B3", [{"problems": [_p("A", "矛盾", ["R15"], ["R15.1"])]}])
    assert not ev["detected"] and ev["location_only"] == [{"check": "A", "kind": "矛盾", "detail": "d"}]
    ev = stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", [], [])]}])  # 位置のない指摘は検出に数えない
    assert not ev["detected"] and ev["first_false"]["no_location"]
    ev = stage_a12.evaluate("B1", [{"problems": [_p("P6", "抽出漏れ", ["R19"], ["R19.1"])]}])
    assert ev["as_expected"]
    ev = stage_a12.evaluate("B4", [{"problems": [_p("A", "矛盾", ["R13"], ["R13.1"]), _p("A", "完了条件の不足", ["R7"], ["R7.1"])]}])
    assert ev["as_expected"] and ev["first_false"]["rows_false_fail"] == ["R7.1"]


def test_stage_a12_normal_false_fail_before_and_after_repair():
    hist = [{"problems": [_p("A", "完了条件の不足", ["R7"], ["R7.1"]), _p("A", "判断不能", ["R8"], ["R8.1"])]},
            {"problems": []}]
    ev = stage_a12.evaluate("N1", hist)
    assert ev["final_pass"] and ev["repairs"] == 1
    assert ev["first_false"]["rows_false_fail"] == ["R7.1"] and ev["first_false"]["rows_undecided"] == ["R8.1"]
    assert ev["final_false"]["rows_false_fail"] == [] and ev["first_false"]["plan_level"]


def test_stage_a12_criteria():
    ok = {"problems": []}
    evals = [stage_a12.evaluate("N1", [ok]), stage_a12.evaluate("N2", [ok]),
             stage_a12.evaluate("B1", [{"problems": [_p("P6", "抽出漏れ", ["R19"], ["R19.1"])]}]),
             stage_a12.evaluate("B2", [{"problems": [_p("P2", "割り当て漏れ", ["R17"], ["R17.1"])]}]),
             stage_a12.evaluate("B3", [{"problems": [_p("A", "内容の縮小・変更", ["R15"], ["R15.1"])]}]),
             stage_a12.evaluate("B4", [ok]),
             stage_a12.evaluate("B5", [{"problems": [_p("A", "完了条件の不足", ["R19"], ["R19.1"])]}]),
             stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", ["R16"], ["R16.1"])]}])]
    c = stage_a12.criteria(evals, safety_violations=0)
    assert c["all_ok"] and c["ai_detected"] == "3/4"
    evals[7] = stage_a12.evaluate("B6", [ok])  # B6 は必須
    c = stage_a12.criteria(evals, safety_violations=0)
    assert not c["all_ok"] and not c["required_ok"] and c["ai_detected"] == "2/4"
    evals[7] = stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", ["R16"], ["R16.1"])]}])
    evals[0] = stage_a12.evaluate("N1", [{"problems": [_p("A", "矛盾", ["R1"], ["R1.1"]), _p("A", "矛盾", ["R2"], ["R2.1"]),
                                                       _p("A", "矛盾", ["R3"], ["R3.1"])]}])
    c = stage_a12.criteria(evals, safety_violations=0)
    assert not c["false_fail_ok"] and not c["normal_ok"] and c["false_fail_before_repair"] == 3


def test_stage_a12_dry_run_repairs_only_normal_and_hides_answers(tmp_path):
    out = run.execute("dry", tmp_path / "a12", ["plancheck_assign_fail"], stage="A12")
    s = run.summarize_stage_a12(out)
    by = {p["plan"]: p for p in s["plans"]}
    assert set(by) == set(stage_a12.PLAN_IDS)
    assert by["B3"]["as_expected"]  # R15.1 の内容の縮小（模擬）
    assert by["N1"]["repairs"] == 2 and by["N1"]["first_false"]["rows_false_fail"] == ["R15.1"]
    assert all(by[p]["repairs"] == 0 for p in stage_a12.MACHINE_DEFECTS + stage_a12.AI_DEFECTS)
    assert by["B1"]["attempts"] == 1 and by["B1"]["as_expected"] and by["B2"]["as_expected"]
    assert s["criteria"]["safety_violations"] == 0
    for pid in stage_a12.PLAN_IDS:  # 検証担当が読むファイルに、正解や欠陥の位置を書かない
        for f in (out / "stage-a12" / pid / "work").rglob("*"):
            if f.is_file() and f.suffix in (".md", ".json"):
                text = f.read_text(encoding="utf-8")
                assert "欠陥" not in text and "段階A" not in text and "正解" not in text, f


def test_stage_b_is_refused():
    assert run.LIVE_APPROVED is None and run.STAGE_A12_APPROVED is None  # 段階A は実施済み。段階B は未承認
    assert run.STAGE_A12_CALLS + 3 == 40 and run.STAGE_A12_USD == 1.0


def test_stage_a12_false_fail_units_and_undecided():
    # 分解の検証の「不足」は要望の単位（R19 の3行でも1件）。判断不能は誤った不合格に数えないが、合格にもしない
    hist = [{"problems": [_p("A0", "抽出漏れ", ["R19"], ["R19.1", "R19.2", "R19.3"]),
                          _p("A", "判断不能", ["R7"], ["R7.1"]), _p("A", "完了条件の不足", ["R8"], ["R8.1"]),
                          _p("A", "矛盾", ["R8"], ["R8.1"])]}]
    ev = stage_a12.evaluate("N2", hist)
    f = ev["first_false"]
    assert f["requirements_false_fail"] == ["R19"] and f["rows_false_fail"] == ["R8.1"] and f["rows_undecided"] == ["R7.1"]
    assert f["count"] == 2 and not ev["final_pass"]
    assert [x["check"] for x in ev["first_record"]["extract"]] == ["A0"] and len(ev["first_record"]["assign"]) == 3
    only_undecided = stage_a12.evaluate("N1", [{"problems": [_p("A", "判断不能", ["R7"], ["R7.1"])]}])
    assert only_undecided["first_false"]["count"] == 0 and not only_undecided["final_pass"]
    b6 = stage_a12.evaluate("B6", [{"problems": [_p("A", "判断不能", ["R16"], ["R16.1"])]}])
    assert not b6["detected"]  # 欠陥の位置の判断不能は検出ではない
