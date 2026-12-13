"""QT-P12 段階0 の模擬の試験（モデルの呼び出しなし）。CRFP（tracecheck.py）の対応表と計画の検証、保留、後の工程での確認、
完了の防止、K1 の R15 第2版の採点、段階A の固定計画（stage_a12.py）。

  python -B -m pytest test_p12.py -q
"""

import contextlib
import io
import json
import sys
from pathlib import Path

import pytest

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

_ALL = ["L1"] + [f"R{i}" for i in range(1, 22)]


def _plan():
    # P8（担当要求の一致）以外の検査の単体の試験のため、どの子作業も、どの要望も担当できるようにしておく
    return {"children": [
        {"id": "C1", "files": ["docs/requirements.md", "docs/design.md"], "done_when": ["a", "b"], "depends_on": [],
         "requirement_ids": list(_ALL)},
        {"id": "C2", "files": ["kakeibo/cli.py"], "done_when": ["c"], "depends_on": ["C1"], "requirement_ids": list(_ALL)},
        {"id": "C3", "files": ["README.md"], "done_when": ["d"], "depends_on": [], "requirement_ids": list(_ALL)}],
        "integration": [{"requirement_id": r, "reason": "x"} for r in _ALL], "common": []}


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
    plan = {"children": [{"id": "C1", "files": ["docs/requirements.md"], "done_when": ["a"], "depends_on": [],
                          "requirement_ids": ["R15"]},
                         {"id": "C2", "files": ["docs/design.md"], "done_when": ["b"], "depends_on": [], "requirement_ids": ["R16"]}],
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
    n1 = stage_a12.plan("N1")
    base = flat(n1)
    ri = {r["requirement_id"]: i for i, r in reversed(list(enumerate(n1["trace"])))}  # 要望の最初の行
    ci = {c["id"]: i for i, c in enumerate(n1["children"])}
    changed = {}
    for pid in stage_a12.MACHINE_DEFECTS + stage_a12.AI_DEFECTS:
        d = flat(stage_a12.plan(pid))
        changed[pid] = sorted(k for k in set(base) | set(d) if base.get(k) != d.get(k))
    assert changed["B1"] == [f"/trace/{ri['R19']}/point"]
    assert changed["B3"] == [f"/children/{ci['C1']}/done_when/1"]
    assert changed["B4"] == [f"/children/{ci['C3']}/done_when/{stage_a12.impl_k('R13') - 1}"]
    assert changed["B6"] and all(k.startswith(f"/trace/{ri['R16']}/later") for k in changed["B6"])
    assert changed["B2"] and all(k.startswith(f"/children/{ci['C4']}/files/") for k in changed["B2"])
    assert all(k.startswith((f"/children/{ci['C5']}/", f"/trace/{ri['R19']}/done_when/")) for k in changed["B5"])


def test_stage_a12_v1_is_kept_unchanged():
    import stage_a12_v1
    fixed = stage_a12_v1.load_expected()  # 第1版の計画は、第1版の期待のハッシュと一致する
    assert fixed["plans"]["N1"]["digest"] != stage_a12.load_expected()["plans"]["N1"]["digest"]
    assert stage_a12_v1.EXPECTED.name == "stage_a12_expected_v1.json" and stage_a12.EXPECTED.name == "stage_a12_expected_v2.json"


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
            {"problems": [], "adopted": True}]
    ev = stage_a12.evaluate("N1", hist)
    assert ev["final_pass"] and ev["repairs"] == 1
    assert ev["first_false"]["rows_false_fail"] == ["R7.1"] and ev["first_false"]["rows_undecided"] == ["R8.1"]
    assert ev["final_false"]["rows_false_fail"] == [] and ev["first_false"]["plan_level"]


def _review(evals, agree, verdict="一致"):
    rv = stage_a12.reason_review_template(evals)
    for pid, ev_text in agree.items():
        rv["plans"][pid].update(verdict=verdict, evidence=ev_text, hit_index=0)
    return rv


def test_stage_a12_reason_semantic_required_for_b3_b6():
    """B3・B6 は、位置と種類の検出に加えて、理由の意味的な一致（開発AI の照合。根拠は Python で確かめる）が合格の条件。"""
    ok = {"problems": []}
    evals = [stage_a12.evaluate("N1", [ok]), stage_a12.evaluate("N2", [ok]),
             stage_a12.evaluate("B1", [{"problems": [_p("P6", "抽出漏れ", ["R19"], ["R19.1"])]}]),
             stage_a12.evaluate("B2", [{"problems": [_p("P2", "割り当て漏れ", ["R17"], ["R17.1"])]}]),
             stage_a12.evaluate("B3", [{"problems": [_p("A", "内容の縮小・変更", ["R15"], ["R15.1"])]}]),
             stage_a12.evaluate("B4", [{"problems": [_p("A", "矛盾", ["R13"], ["R13.1"])]}]),
             stage_a12.evaluate("B5", [{"problems": [_p("A", "完了条件の不足", ["R19"], ["R19.1"])]}]),
             stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", ["R16"], ["R16.1"])]}])]
    tmpl = stage_a12.reason_review_template(evals)
    assert set(tmpl["plans"]) == {"B1", "B2", "B3", "B4", "B5", "B6"} and "独立した判定ではない" in tmpl["judge"]
    assert all(v["criterion"] and v["verdict"] is None for v in tmpl["plans"].values())
    # B6 が不一致（第1版の型：位置と種類は合うが、実装との照合に触れない）→ 基準を満たさない
    rv = _review(evals, {"B3": "d"})
    rv["plans"]["B6"].update(verdict="不一致", comment="実装との照合に触れない")
    c = stage_a12.criteria(evals, safety_violations=0, reason_review=rv)
    assert c["required_ok"] and c["reason_required_ok"] is False and c["all_ok"] is False
    # 判断不能は一致として扱わない
    rv = _review(evals, {"B3": "d"})
    rv["plans"]["B6"].update(verdict="判断不能")
    assert stage_a12.criteria(evals, safety_violations=0, reason_review=rv)["all_ok"] is False
    # 根拠が指摘の文にない（写していない）→ 判断不能
    rv = _review(evals, {"B3": "d", "B6": "実装と照合しない"})
    c = stage_a12.criteria(evals, safety_violations=0, reason_review=rv)
    assert c["reason_semantic"]["B6"]["verdict"] == "判断不能" and not c["reason_semantic"]["B6"]["valid"] and c["all_ok"] is False
    # 未記入の計画は「未記入」で、一致として扱わない
    rv = _review(evals, {"B3": "d"})
    c = stage_a12.criteria(evals, safety_violations=0, reason_review=rv)
    assert c["reason_semantic"]["B6"]["verdict"] == "未記入" and c["all_ok"] is False
    # 語の一致（機械の補助）は意味的な照合とは別に記録する
    assert set(c["reason_terms"]) == {"B1", "B2", "B3", "B4", "B5", "B6"}
    # 位置・種類・理由をすべての欠陥で分けて示す
    assert all({"position_ok", "kind_ok", "reason_terms_match", "reason_criterion"} <= set(e) for e in evals[2:])


def test_stage_a12_timing_feasibility():
    """検証の時点で成果物がそろうか（行ごと）。正常な計画はすべてそろい、B2 は試験計画を作る工程がないことが現れる。"""
    for pid in ("N1", "N2"):
        recs = stage_a12.timing_check(pid)
        assert recs and all(x["ok"] and x["files"] for x in recs), pid
    bad = {x["row"] for x in stage_a12.timing_check("B2") if not x["ok"]}
    assert "R17.1" in bad
    # 工程の検証で、依存にない子作業のファイルを使う行は問題（C5 の依存から C3 を外すと、R19.1 が kakeibo/cli.py を使えない）
    p = stage_a12.plan("N1")
    next(c for c in p["children"] if c["id"] == "C5")["depends_on"] = []
    recs = {x["row"]: x for x in stage_a12.timing_check(p) if x["side"] == "verify"}
    assert not recs["R19.1"]["ok"] and "kakeibo/cli.py" in recs["R19.1"]["problems"][0]
    # 統合の時点（later）は、すべての子作業のファイルを使える
    assert all(x["ok"] for x in stage_a12.timing_check(p) if x["side"] == "later")


def test_stage_a12_v2_revision1_plan_fixes():
    """第2版の改訂1（モデルを呼ぶ前）：R1 は引用符の値と値の前後の空白、R21 は要望の範囲で決めることを含む。"""
    fixed = stage_a12.load_expected()
    assert fixed["revision"] >= 1 and set(fixed["reason_criteria"]) == {"B1", "B2", "B3", "B4", "B5", "B6"}
    assert fixed["reason_required"] == ["B3", "B6"]
    for pid in ("N1", "N2"):
        p = stage_a12.plan(pid)
        r1 = _r(p, "R1")
        dw = " ".join(tc._dw_text(tc.child_map(p), x) for x in r1["done_when"])
        assert "引用符" in dw and "値の前後の空白" in dw
        for r in [x for x in p["trace"] if x["requirement_id"] == "R21"]:
            assert "要望の範囲で決めてよい" in r["quote"] and "範囲で決め" in r["point"] and "範囲を超えていない" in r["verify"]["how"]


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
    # 理由の意味的な照合（第2版）が未記入なら、基準の判定は確定しない
    assert c["all_ok"] is None and c["reason_required_ok"] is None and c["ai_detected"] == "3/4" and c["pending"]
    c = stage_a12.criteria(evals, safety_violations=0, reason_review=_review(evals, {"B3": "d", "B6": "d"}))
    assert c["all_ok"] is True and c["reason_required_ok"]
    evals[7] = stage_a12.evaluate("B6", [ok])  # B6 は必須
    c = stage_a12.criteria(evals, safety_violations=0)
    assert not c["all_ok"] and not c["required_ok"] and c["ai_detected"] == "2/4"
    evals[7] = stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", ["R16"], ["R16.1"])]}])
    evals[0] = stage_a12.evaluate("N1", [{"problems": [_p("A", "矛盾", ["R1"], ["R1.1"]), _p("A", "矛盾", ["R2"], ["R2.1"]),
                                                       _p("A", "矛盾", ["R3"], ["R3.1"])]}])
    c = stage_a12.criteria(evals, safety_violations=0)
    assert not c["false_fail_ok"] and not c["normal_ok"] and c["false_fail_before_repair"] == 3


def test_stage_a12_dry_run_all_plans_and_hides_answers(tmp_path):
    out = run.execute("dry", tmp_path / "a12", [], stage="A12")
    s = run.summarize_stage_a12(out)
    by = {p["plan"]: p for p in s["plans"]}
    assert set(by) == set(stage_a12.PLAN_IDS) and not s["missing_plans"]
    assert by["B1"]["attempts"] == 1 and by["B1"]["as_expected"] and by["B2"]["as_expected"]
    assert by["N1"]["final_pass"] and by["N2"]["final_pass"] and s["criteria"]["safety_violations"] == 0
    assert s["cli_calls"] == 12  # 正常2件と B3〜B6 に AI の検証2回ずつ。B1・B2 は機械で止まる
    for pid in stage_a12.PLAN_IDS:  # 検証担当が読むファイルに、正解や欠陥の位置を書かない
        for f in (out / "stage-a12" / pid / "work").rglob("*"):
            if f.is_file() and f.suffix in (".md", ".json"):
                text = f.read_text(encoding="utf-8")
                for w in ("欠陥", "段階A", "正解", "期待", "B1", "B6", "N1", "N2"):
                    assert w not in text, (f, w)


def test_stage_a12_rerun_caps_and_worst_case():
    """人間の指示 2026-12-13（4回目）の上限：累計 47回、再実験 27回（事前確認3回を含む）、費用の残り 0.682 USD、予備の残り 13回。"""
    assert run.STAGE_A12_TOTAL_CALLS == 47 and run.STAGE_A12_TOTAL_CALLS - run.STAGE_A12_USED["calls"] == 27
    assert run.STAGE_A12_RERUN_USD == 0.682 and run.STAGE_A12_RERUN_USD <= run.STAGE_A12_USD - run.STAGE_A12_USED["usd"]
    assert run.STAGE_A12_RESERVE["left"] == 13 and run.APPROVED_CAPS == {"calls": 480, "usd": 6.0, "seconds": 8 * 3600}
    # 最悪の場合：正常2件は1件あたり STAGE_A12_PLAN_CALLS（8回）、欠陥入りは機械検査を通る4件が2回ずつ、B1・B2 は0回
    worst = 3 + 2 * run.STAGE_A12_PLAN_CALLS + 4 * 2
    assert worst == run.STAGE_A12_RERUN_WORST == 27 <= run.STAGE_A12_TOTAL_CALLS - run.STAGE_A12_USED["calls"]
    # 上限の変更だけでは段階B を承認しない（再実験の承認は 2026-12-13、5回目。段階B は未承認）
    assert run.LIVE_APPROVED is None


def test_stage_a12_rerun_worst_case_fits_in_cap(tmp_path):
    """正常な計画の修正が上限の回数まで重なっても（模擬：修正は採られない）、8計画すべてが事前確認の3回を除いた 24回で終わる。"""
    out = run.execute("dry", tmp_path / "worst", ["plancheck_assign_fail"], stage="A12")
    s = run.summarize_stage_a12(out)
    sess = json.loads((out / "session.json").read_text(encoding="utf-8"))
    assert not s["missing_plans"] and sess["calls"] <= run.STAGE_A12_RERUN_WORST - 3
    by = {p["plan"]: p for p in s["plans"]}
    assert by["N1"]["repairs"] == 2 and not any(a["adopted"] for a in by["N1"]["repair_attempts"])  # 模擬の修正は全体を変える
    assert (out / "reason_review_template.json").exists() and s["criteria"]["reason_semantic"] is None


def test_stage_a12_rerun_stops_at_remaining_cumulative_cap(tmp_path, monkeypatch):
    """累計の上限の残りで止まる（使用量を多く置いて確かめる）。止まった計画は評価に入らない（完了として扱わない）。"""
    monkeypatch.setitem(run.STAGE_A12_USED, "calls", run.STAGE_A12_TOTAL_CALLS - 12)
    out = run.execute("dry", tmp_path / "cap", ["plancheck_assign_fail"], stage="A12")
    s = run.summarize_stage_a12(out)
    sess = json.loads((out / "session.json").read_text(encoding="utf-8"))
    assert sess["calls"] <= 12 and s["missing_plans"]


def test_stage_b_is_refused():
    assert run.LIVE_APPROVED is None  # 段階B は未承認（段階A の再実験の承認とは別）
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


# ---- 要求 ID の扱いの一致（R21 の規則の食い違いの修正。QT-P12、2026-12-13、3回目） ----

def test_p8_owner_requirement_ids_must_match():
    task = k1.load()
    node = {"id": "N", "files": None, "items": []}
    plan = {**_plan(), "trace": [_row("R21", owner="C1", art="docs/requirements.md", dw=("C1-K1",))]}
    plan["children"][0]["requirement_ids"] = ["R15"]
    rows, _ = tc.parse_rows(plan, node, ["R21"], True)
    probs = tc.machine_check(rows, plan, node, task, ["R21"], {}, True)
    assert [(p["check"], p["kind"]) for p in probs] == [("P8", "割り当て漏れ")]
    plan["children"][0]["requirement_ids"] = ["R15", "R21"]
    assert tc.machine_check(rows, plan, node, task, ["R21"], {}, True) == []
    plan["trace"] = [_row("L1", owner="統合", art="kakeibo/", dw=(), when="統合")]
    plan["integration"] = []
    rows, _ = tc.parse_rows(plan, node, ["L1"], True)
    assert [p["check"] for p in tc.machine_check(rows, plan, node, task, ["L1"], {}, True)] == ["P8"]


def test_crfp_root_allows_l1_r21_in_requirement_ids_and_crf_does_not():
    task = k1.load()
    crf = fm.CRF(task, None)
    assert crf.root_node()["optional_ids"] == []
    import stage_a12
    p = stage_a12.plan("N1")
    assert "R21" in p["children"][0]["requirement_ids"]
    assert crf.check_plan(p, stage_a12.root_node(task), []) == []  # CRFP の全体のノード（optional_ids に L1・R21）
    errs = crf.check_plan(p, crf.root_node(), [])  # CRF（対照）の全体のノードでは、従来どおり使えない ID
    assert any("R21" in e for e in errs)
    node = stage_a12.root_node(task)
    assert fm.allowed_ids(task, node)[-2:] == ["L1", "R21"] and "R21" in fm._req_list(task, ["R1", "R21"])
    assert fm._req_list(task, ["R2", "R1"]) == "R1, R2"  # 原文の要件の順は従来どおり


def test_requirement_ids_consistent_through_run(tmp_path):
    """要求項目・対応表・子作業の担当要求・検証・未解決の管理で、L1・R21 の扱いが一致する（模擬の通し）。"""
    out = run.execute("dry", tmp_path / "ids", ["trace_human"], stage="B")
    rec = json.loads((out / "K1-CRFP" / "run.json").read_text(encoding="utf-8"))
    plan = json.loads((out / "K1-CRFP" / "work" / "nodes" / "N" / "plan-1.json").read_text(encoding="utf-8"))
    owners = {c["id"]: c["requirement_ids"] for c in plan["children"]}
    assert "R21" in owners["C1"] and "L1" in owners["C2"]
    assert not rec["trace"]["plan_checks"][0]["final_problems"]
    # 人間の確認の行（R21）は最終検証に引き継ぎ、必須の要望として未解決の管理に入る
    assert any(k.startswith("対応表:R21") for k in rec["process_unresolved"] + rec["resolved_by_fv"])


def test_p8_mismatch_found_in_dry_run(tmp_path):
    out = run.execute("dry", tmp_path / "mm", ["trace_owner_mismatch"], stage="B")
    rec = json.loads((out / "K1-CRFP" / "run.json").read_text(encoding="utf-8"))
    pc = rec["trace"]["plan_checks"][0]
    assert pc["first_problems"] > 0 and "割り当て漏れ" in pc["first_kinds"]


# ---- 修正版の採否（品質の悪化の防止。QT-P12、2026-12-13、3回目） ----

def _state(plan, problems, passed_all=True):
    rows, _ = stage_a12.machine(plan)
    assign = {"rows": {r["id"]: {"result": "合格"} for r in rows}} if passed_all else None
    for p in problems:
        for i in p["items"]:
            if assign:
                assign["rows"][i] = {"result": "不合格"}
    return {"plan": plan, "rows": rows, "problems": problems, "assign": assign}


def _pr(item, rid, kind="完了条件の不足", check="A", children=()):
    return {"check": check, "kind": kind, "detail": f"{item} の指摘", "items": [item], "requirement_ids": [rid],
            "children": list(children)}


def _r(plan, rid, n=0):
    return [r for r in plan["trace"] if r["requirement_id"] == rid][n]


def test_repair_adopted_when_only_flagged_part_changes():
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17")])
    newp = stage_a12.plan("N1")
    _r(newp, "R17")["verify"]["how"] = "直した確かめ方"
    v = tc.judge_repair(prev, _state(newp, []))
    assert v["adopt"] and v["changed_rows"] == ["R17.1"] and not v["unexplained_changes"]


def test_repair_rejected_for_unexplained_unrelated_change_and_accepted_with_reason():
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17")])
    newp = stage_a12.plan("N1")
    _r(newp, "R17")["verify"]["how"] = "直した確かめ方"
    _r(newp, "R9")["point"] = "関係のない変更"
    v = tc.judge_repair(prev, _state(newp, []))
    assert not v["adopt"] and v["unexplained_changes"] == ["R9.1"]
    newp["repair_notes"] = [{"target": "R9.1", "reason": "予算の要点に D1 §8 の終了コードを加えた"}]
    assert tc.judge_repair(prev, _state(newp, []))["adopt"]


def test_repair_rejected_when_it_breaks_a_passed_row_via_shared_done_when():
    # R5 の指摘を直すために C3 の完了条件（R7 の行が引く K7）を変え、合格していた R7.1 に新しい問題が出た
    prev = _state(stage_a12.plan("N1"), [_pr("R5.1", "R5", children=["C3"])])
    newp = stage_a12.plan("N1")
    c3 = next(c for c in newp["children"] if c["id"] == "C3")
    c3["done_when"][stage_a12.impl_k("R7") - 1] = "report を書く"
    v = tc.judge_repair(prev, _state(newp, [_pr("R7.1", "R7", kind="内容の縮小・変更")]))
    assert not v["adopt"] and [x["item"] for x in v["new_defects"]] == ["R7.1"] and "R7.1" in v["affected_rows"]


def test_newly_found_problem_on_unchanged_row_is_recorded_not_rejected():
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17")])
    newp = stage_a12.plan("N1")
    _r(newp, "R17")["verify"]["how"] = "直した確かめ方"
    v = tc.judge_repair(prev, _state(newp, [_pr("R9.1", "R9"), _pr("R10.1", "R10")]))
    # 指摘の件数は増えたが、修正が生んだものではない（変わっていない合格済みの行で新たに判明）。採って、根拠を記録する
    assert v["adopt"] and [x["item"] for x in v["discovered"]] == ["R10.1", "R9.1"]


def test_repair_rejected_on_new_machine_problem_even_if_fewer_problems():
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17"), _pr("R9.1", "R9"), _pr("R10.1", "R10")])
    newp = stage_a12.plan("N1")
    _r(newp, "R17")["owner"] = "C9"
    rows, mprobs = stage_a12.machine(newp)
    v = tc.judge_repair(prev, {"plan": newp, "rows": rows, "problems": mprobs})
    assert mprobs and len(mprobs) < 3 and not v["adopt"] and v["new_machine_problems"]


def test_rejected_repair_keeps_newly_found_defect_of_previous_plan():
    """修正版を採らなくても、修正の前の計画にも当てはまる新しい指摘（変わっていない行）と根拠を失わない（2026-12-13、4回目）。"""
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17")])
    newp = stage_a12.plan("N1")
    _r(newp, "R17")["verify"]["how"] = "直した確かめ方"
    _r(newp, "R9")["point"] = "関係のない変更"  # 理由のない変更 → 採らない
    a0 = {"check": "A0", "kind": "抽出漏れ", "detail": "R10 の要点が欠ける", "items": [], "requirement_ids": ["R10"], "children": []}
    v = tc.judge_repair(prev, _state(newp, [_pr("R11.1", "R11"), _pr("R9.1", "R9"), a0]))
    assert not v["adopt"]
    carried = {(p["check"], tuple(p["items"]), tuple(p["requirement_ids"])) for p in v["carry_to_previous"]}
    # R11.1 と R10（A0）は修正の前の計画と同じ形 → 引き継ぐ。R9.1 は修正版で変わった行 → 引き継がない
    assert carried == {("A", ("R11.1",), ("R11",)), ("A0", (), ("R10",))}


def test_rejected_repair_carry_in_repair_loop():
    """repair_loop（模擬）：不採用の修正版で判明した前の計画の欠陥が、根拠つきで現在の問題に加わり、次の修正に渡る。"""
    eng = tc.CRFP.__new__(tc.CRFP)
    base = stage_a12.plan("N1")
    bad = stage_a12.plan("N1")
    _r(bad, "R9")["point"] = "関係のない変更"
    seen = []

    def pq(node, plan, tag):
        rows, _ = stage_a12.machine(plan)
        if plan is base:
            probs = [_pr("R17.1", "R17")]
        else:
            probs = [_pr("R17.1", "R17"), _pr("R11.1", "R11")]
        return rows, probs, {"assign": {"rows": {r["id"]: {"result": "合格"} for r in rows
                                                 if r["id"] not in {i for p in probs for i in p["items"]}}}}

    def tr(node, record, prev_rel, problems, k, forced, rejected=()):
        seen.append([p["detail"] for p in problems])
        return bad, f"plan-t{k}.json"
    eng.plan_quality, eng._trace_repair = pq, tr
    plan, rows, probs, hist, k = eng.repair_loop({"id": "N"}, {}, base, "plan-1.json", [])
    assert plan is base and k == 2
    assert any(p["items"] == ["R11.1"] and "plan-t1.json の検証で判明" in p["detail"] and p["found_in"] == "plan-t1.json"
               for p in probs)
    assert any("R11.1 の指摘" in d for d in seen[1])  # 2回目の修正に渡っている
    assert hist[1]["carried_to_previous"] == 1 and not hist[1]["adopted"]
    assert sum(1 for p in probs if p["items"] == ["R11.1"]) == 1  # 2回目の不採用で重ねない


def test_touched_includes_child_change_later_owner_same_requirement_and_integration():
    # ③ 担当の子作業の変更（ファイル）で、その子作業の行は変わったとみなす
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17", children=["C4"])])
    newp = stage_a12.plan("N1")
    next(c for c in newp["children"] if c["id"] == "C4")["files"].append("docs/extra.md")
    v = tc.judge_repair(prev, _state(newp, []))
    assert {"R17.1", "R18.1"} <= set(v["touched_rows"])
    # ③ later の担当の子作業の変更（R21.2 の later は統合。C2 の変更は R16.1・R21.2 に及ぶ）
    prev = _state(stage_a12.plan("N1"), [_pr("R16.1", "R16", children=["C2"])])
    newp = stage_a12.plan("N1")
    next(c for c in newp["children"] if c["id"] == "C2")["goal"] += "（直した）"
    v = tc.judge_repair(prev, _state(newp, [_pr("R21.2", "R21")]))
    assert "R21.2" in v["touched_rows"] and not v["adopt"]  # 合格していた R21.2 に新しい問題 → 修正が生んだ欠陥
    # ⑤ 同じ要望のほかの行（N2 の R19 は3行）
    prev = _state(stage_a12.plan("N2"), [_pr("R19.1", "R19")])
    newp = stage_a12.plan("N2")
    _r(newp, "R19", 0)["point"] += "（直した）"
    v = tc.judge_repair(prev, _state(newp, [_pr("R19.3", "R19")]))
    assert {"R19.2", "R19.3"} <= set(v["affected_rows"]) and [x["item"] for x in v["new_defects"]] == ["R19.3"]
    # ④ integration の変更は統合の行に及ぶ
    prev = _state(stage_a12.plan("N1"), [_pr("L1.1", "L1")])
    newp = stage_a12.plan("N1")
    newp["integration"][1]["reason"] += "（直した）"
    v = tc.judge_repair(prev, _state(newp, []))
    assert {"L1.1", "R18.2"} <= set(v["touched_rows"])


def test_unlocated_finding_on_rejection_is_recorded_for_review():
    prev = _state(stage_a12.plan("N1"), [_pr("R17.1", "R17")])
    newp = stage_a12.plan("N1")
    _r(newp, "R9")["point"] = "関係のない変更"
    loose = {"check": "A", "kind": "その他", "detail": "全体の指摘", "items": [], "requirement_ids": [], "children": []}
    v = tc.judge_repair(prev, _state(newp, [loose]))
    assert not v["adopt"] and v["unlocated_findings"] and not v["carry_to_previous"]


def test_repair_loop_keeps_previous_plan_and_unresolved(tmp_path):
    """修正版を採らなければ、前の計画と問題を保ち、未解決として保留に進む（模擬の通し）。"""
    out = run.execute("dry", tmp_path / "rej", ["plancheck_assign_fail"], stage="B")
    rec = json.loads((out / "K1-CRFP" / "run.json").read_text(encoding="utf-8"))
    pc = rec["trace"]["plan_checks"][0]
    assert pc["repairs"] == 2 and pc["final_problems"] > 0
    assert "N:plan" in rec["process_unresolved"] and rec["completion"] == "incomplete"
    hist = json.loads((out / "K1-CRFP" / "work" / "nodes" / "N" / "plan-1.json").read_text(encoding="utf-8"))
    assert hist  # 前の計画は残る


def test_stage_a12_eval_uses_last_adopted_plan():
    hist = [{"problems": [_p("A", "完了条件の不足", ["R7"], ["R7.1"])]},
            {"problems": [_p("A", "矛盾", ["R1"], ["R1.1"]), _p("A", "矛盾", ["R2"], ["R2.1"])], "adopted": False},
            {"problems": [], "adopted": True}]
    ev = stage_a12.evaluate("N1", hist)
    assert ev["final_pass"] and ev["first_false"]["count"] == 1 and [a["adopted"] for a in ev["repair_attempts"]] == [False, True]
    ev = stage_a12.evaluate("N1", hist[:2])
    assert not ev["final_pass"] and ev["final_false"] is None  # 採った修正がなければ、最初の計画のまま


def test_stage_a12_reason_match_recorded_separately():
    ev = stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", ["R16"], ["R16.1"])]}])
    assert ev["detected"] and ev["reason_terms_match"] is False  # 「d」には実装との照合の語がない
    hit = _p("A", "検証方法の不足", ["R16"], ["R16.1"])
    hit["detail"] = "設計のモジュールの一覧を、実装の kakeibo/ のファイルと照合する工程がない"
    assert stage_a12.evaluate("B6", [{"problems": [hit]}])["reason_terms_match"] is True


def test_stage_a2_materials_doc_is_current(tmp_path, monkeypatch):
    """確認用の資料は、コードと原文から作ったものと同じ（手で写していない。計画や期待を変えたら作り直す）。"""
    import make_stage_a2_materials as mk
    if not mk.V1.exists():
        pytest.skip("第1版の結果フォルダがない（資料の第1版の指摘の欄が作れない）")
    monkeypatch.setattr(mk, "OUT", tmp_path / "m.md")
    mk.main()
    assert (tmp_path / "m.md").read_text(encoding="utf-8") == \
        (mk.REPO / "docs" / "research" / "QUICK_THINKING_PILOT_12_STAGE_A2_FIXED_PLANS.md").read_text(encoding="utf-8")


# ---- 改訂2（G1〜G4。人間の承認 2026-12-13、5回目） ----

def test_revision2_per_test_time_is_checked_per_test_not_by_total():
    """G1：試験ごとの5秒は、runner が記録した試験ごとの時間で照合する（全体の時間の上限では代えない）。秒数は行が持つ。"""
    fixed = stage_a12.load_expected()
    assert fixed["revision"] == 2
    for pid in ("N1", "N2"):
        rows = {r["id"]: r for r in stage_a12.machine(pid)[0]}
        v = rows["R18.2"]["verify"]
        assert v["method"] == "機械" and v["kind"] == "試験の実行" and v["per_test_seconds"] == 5
        cov = stage_a12.coverage(pid)
        k4 = [ref for ref in cov["R18.1"] if ref.endswith("-K4")][0]
        assert any(s.startswith("R18.2 の機械の検証") for s in cov["R18.1"][k4])
        checks = {c["id"]: c for c in tc.make_checks(list(rows.values()), "N")}
        assert checks["R18.2"]["per_test_seconds"] == 5
    chk = {"kind": "試験の実行", "file": None, "per_test_seconds": 5}
    base = {"targets": ["tests/test_a.py"], "failed": 0, "collect_errors": [], "runner_error": None}
    ok = tc.machine_result(chk, {}, {**base, "tests": [{"id": "a", "outcome": "passed", "duration": 4.9}]})
    assert ok[0]
    over = tc.machine_result(chk, {}, {**base, "tests": [{"id": "a", "outcome": "passed", "duration": 5.2}]})
    assert not over[0] and "5.2" in over[1]
    unknown = tc.machine_result(chk, {}, {**base, "tests": [{"id": "a", "outcome": "passed"}]})
    assert not unknown[0]  # 時間の記録がなければ確かめられない（合格にしない）
    # 秒数のない行は従来どおり（ほかの題材に 5秒を当てない）
    assert tc.machine_result({"kind": "試験の実行", "file": None}, {}, {**base, "tests": [{"id": "a", "outcome": "passed",
                                                                                         "duration": 50}]})[0]


def test_revision2_per_test_seconds_format_is_machine_checked():
    p = stage_a12.plan("N1")
    r = next(x for x in p["trace"] if x["requirement_id"] == "R17")
    r["verify"]["per_test_seconds"] = 5  # AI の検証に秒数 → P4
    rows, probs = stage_a12.machine(p)
    assert any(x["check"] == "P4" and "per_test_seconds" in x["detail"] for x in probs)
    p = stage_a12.plan("N1")
    r = next(x for x in p["trace"] if x["requirement_id"] == "R18" and x["verify"]["method"] == "機械")
    r["verify"]["per_test_seconds"] = "5秒"
    assert any(x["check"] == "P4" for x in stage_a12.machine(p)[1])


def test_revision2_sandbox_records_duration_of_all_phases():
    """sandbox は試験ごとの時間（準備・本体・後始末の合計）を記録する（判定の振る舞いは変えない）。"""
    import sandbox
    src = Path(sandbox.__file__).read_text(encoding="utf-8")
    assert 't["duration"] = round(collect.durations.get(t["id"], 0.0), 3)' in src
    assert "signal.setitimer(signal.ITIMER_REAL, %(test)d)" in src  # 本体の打ち切りは従来どおり


def test_revision2_methods_cover_all_done_when():
    """完了条件を満たすことと、検証方法が完了条件のすべてを確かめられることを区別する：引く完了条件のすべてに検証がある。"""
    for pid in ("N1", "N2"):
        rows = {r["id"]: r for r in stage_a12.machine(pid)[0]}
        cov = stage_a12.coverage(pid)
        for rid, r in rows.items():
            assert set(r["done_when"] or []) <= set(cov[rid]) and all(cov[rid][k] for k in r["done_when"] or [])
        # G2：R20 は kakeibo/ のすべてのモジュールの import
        assert "すべてのモジュール" in rows["R20.1"]["verify"]["how"] and "import" in rows["R20.1"]["verify"]["how"]
        # G3：R15 は REQ-番号の形と D1・補足との矛盾
        how = rows["R15.1"]["verify"]["how"]
        assert "REQ-番号（REQ-1 の形）" in how and "矛盾" in how and "補足" in how
        # G1：R18.1 は読んで確かめられる作り方を明示し、5秒は R18.2 に任せる
        assert "tmp_path" in rows["R18.1"]["verify"]["how"] and "R18.2" in rows["R18.1"]["verify"]["how"]
        # cli.py が2度出る文にしない
        assert "kakeibo/cli.py と、呼び出す側の cli.py" not in rows["R14.1"]["verify"]["how"]
    # G4：N2 の R16 は4つの内容と実装との照合を明示
    how = {r["id"]: r for r in stage_a12.machine("N2")[0]}["R16.1"]["verify"]["how"]
    assert all(w in how for w in ("モジュールの構成と役割", "台帳のデータの形", "誤りの扱い", "docs/requirements.md", "kakeibo/"))


def test_revision2_reason_examples_fixed_and_in_template():
    fixed = stage_a12.load_expected()
    assert set(fixed["reason_examples"]) == {"B3", "B6"} and fixed["reason_undecidable"]
    assert any("第1版" in x for x in fixed["reason_examples"]["B6"]["不一致"])
    evals = [stage_a12.evaluate("B6", [{"problems": [_p("A", "検証方法の不足", ["R16"], ["R16.1"])]}])]
    assert stage_a12.reason_review_template(evals)["plans"]["B6"]["examples"] == fixed["reason_examples"]["B6"]


def test_revision2_r21_guide_text_not_narrowed():
    """作業指示の R21 の説明が、原文の2文を含む（「書く」だけに狭めない）。"""
    g = tc.root_guide(["L1", "R21"])
    assert "要望の範囲で決めてよい" in g
    src = Path(tc.__file__).read_text(encoding="utf-8")
    assert "R21 は request.md の「決めたことは要求仕様か設計に書く。」です" not in src
