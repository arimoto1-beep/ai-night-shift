"""分割規則の最小修正の試験（模擬モデル。QT_PILOT_09_NEXT_PLAN §3.4、人間の承認 2026-12-12）。

  ファイルが1つのノードで修復の起動が起きないこと、理由が記録されること、T の答えが残ること。
  ファイルが2つ以上のノードで、修復の後のファイルの割り当ての誤りだけが切り替えになり、それ以外は形式の失敗になること。
  分割できないノードが再検証でも不合格なら、強制分割をせず、合格済みとして扱わず（未解決）、親の統合に渡すこと。
  最後まで解決しなければ実行を未完了とし、差し戻しで直って検証に合格すれば解決とすること。
"""

import json
from pathlib import Path

import filemethod as fm
import run
import u1

YES = {"answer": "yes", "reason": "模擬"}
NO = {"answer": "no", "reason": "模擬の理由"}


def answers(split):
    return {"q_input": YES, "q_output": YES, "q_simple": NO if split else YES, "q_capacity": YES}


def child(cid, files, reqs, deps=()):
    return {"id": cid, "goal": "目的", "data_ids": ["D1"], "depends_on": list(deps), "output": "モジュール",
            "done_when": ["条件"], "requirement_ids": reqs, "files": files}


def root_plan(ids):
    return {"answers": answers(True), "many_items": False, "input_shortage": "",
            "children": [child("C1", ["dupfinder/loader.py"], ids[1:5]),
                         child("C2", ["dupfinder/grouping.py", "dupfinder/titles.py"], ids[5:], ["C1"])],
            "integration": [{"requirement_id": ids[0], "reason": "全体"}], "common": []}


class Script:
    """工程の種類・ノード・回数ごとに答えを決める模擬モデル。"""

    def __init__(self, task, c2_plans=None, fail=None, returns=None):
        self.ids = [r["id"] for r in task["requirements"]]
        self.files = run.mock_files("L2")
        self.c2_plans = c2_plans or {}
        self.fail = fail or {}          # 検証の工程のキー → 不合格にする
        self.returns = returns or {}    # 統合の工程のキー → 差し戻し
        self.keys, self.prompts = [], {}

    def __call__(self, prompt, opts):
        work, kind, node, key = Path(opts["work"]), opts["kind"], opts["node"], opts["key"]
        self.keys.append(key)
        allowed = fm.Allowed(**opts["allowed"])
        mine = [r for r in opts["allowed"]["files"] if not r.startswith("deliverable/")]

        def write(rel, value):
            path = work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), encoding="utf-8")

        if kind.startswith("decide"):
            attempt = int(key.rsplit("/", 1)[1])
            if node == "N":
                plan = root_plan(self.ids)
            elif node == "N.C1":  # ファイルが1つで「分ける」と答える
                plan = {"answers": answers(True), "many_items": False, "input_shortage": "",
                        "children": [child("C1", ["dupfinder/loader.py"], []), child("C2", ["dupfinder/loader.py"], [])],
                        "integration": [], "common": []}
            else:
                plan = (self.c2_plans.get(attempt) if node == "N.C2" else None) or {"answers": answers(False), "children": [], "integration": [],
                                                      "common": []}
            write(mine[0], plan)
        elif kind in ("execute", "fix", "integrate"):
            for rel, text in self.files.items():
                if allowed(f"deliverable/{rel}"):
                    write(f"deliverable/{rel}", text)
            for rel in mine:
                if rel.endswith(".md"):
                    write(rel, "- 模擬\n")
                elif rel.endswith(".json"):
                    write(rel, {"returns": self.returns.get(key, [])})
            self.prompts[key] = prompt
        elif kind == "verify":
            bad = self.fail.get(key)
            write(mine[0], {"pass": not bad, "problems": [
                {"requirement_id": "K1", "cause": "内容", "file": bad, "detail": "模擬の指摘"}] if bad else []})
        return {"ok": True, "failure": None, "killed": False, "call_dir": None}


def make(tmp_path, **kw):
    work = fm.Work(tmp_path / "run")
    task = u1.load("L2")
    fm.prepare(work, task, "CRF")
    script = Script(task, **kw)
    runner = fm.Runner(work, script, "CRF", fm.CRF_CALL_LIMIT,
                       tester=lambda f, t: {"report": {"tests": [], "passed": 0, "failed": 0, "collect_errors": []}})
    return work, fm.CRF(task, runner), script


def node(trace, nid):
    return [x for x in trace["nodes"] if x["id"] == nid]


def test_single_file_split_answer_switches_without_repair(tmp_path):
    work, crf, script = make(tmp_path)
    trace = crf.run()
    c1 = node(trace, "N.C1")
    assert len(c1) == 1 and c1[0]["decision"] == "direct_unsplittable"
    assert c1[0]["unsplittable"]["reason"] == "split_impossible_under_file_rule"
    assert c1[0]["questions"]["q_simple"] is False and c1[0]["rule"] == "split"   # T の答えは書き換えない
    assert c1[0]["question_reasons"]["q_simple"] == "模擬の理由" and c1[0]["file_count"] == 1
    assert "N.C1/decide/1" in script.keys and not any(k.startswith("N.C1/decide_repair") for k in script.keys)
    assert "N.C1/execute/1" in script.keys and not c1[0].get("plan_problems")
    assert trace["completion"] == "complete" and trace["unresolved"] == []


def test_unsplittable_failure_is_unresolved_and_passed_to_parent(tmp_path):
    fail = {"N.C1/verify/1": "dupfinder/loader.py", "N.C1/verify/2": "dupfinder/loader.py"}
    work, crf, script = make(tmp_path, fail=fail)
    trace = crf.run()
    c1 = node(trace, "N.C1")
    assert len(c1) == 1 and "unresolved" in c1[0] and not c1[0]["accepted_unverified"]
    assert not any(k.startswith("N.C1/decide_forced") for k in script.keys)       # 強制分割をしない
    info = json.loads(work.read("nodes/N.C1/unresolved.json"))
    assert info["files"] == ["dupfinder/loader.py"] and info["requirement_ids"] and info["problems"] == ["模擬の指摘"]
    text = work.read("nodes/N/integrate-1.instruction.md")
    assert "未解決の子作業" in text and "/work/nodes/N.C1/unresolved.json" in text
    # 統合の検証に合格した後の再検証（直しはしない）も合格したので解決
    assert "N.C1/verify/u-N" in script.keys and c1[0]["resolved_by"] == "N:recheck"
    assert trace["completion"] == "complete"


def test_unsplittable_left_unresolved_makes_run_incomplete(tmp_path):
    fail = {k: "dupfinder/loader.py" for k in ("N.C1/verify/1", "N.C1/verify/2", "N.C1/verify/u-N")}
    work, crf, script = make(tmp_path, fail=fail)
    trace = crf.run()
    assert trace["completion"] == "incomplete" and trace["incomplete_reasons"] == ["unresolved:N.C1"]
    assert trace["unresolved"][0]["id"] == "N.C1"


def test_send_back_resolves_unresolved_child(tmp_path):
    fail = {"N.C1/verify/1": "dupfinder/loader.py", "N.C1/verify/2": "dupfinder/loader.py"}
    returns = {"N/integrate/1": [{"file": "dupfinder/loader.py", "requirement_id": "R2", "detail": "直す"}]}
    work, crf, script = make(tmp_path, fail=fail, returns=returns)
    trace = crf.run()
    c1 = node(trace, "N.C1")[0]
    assert "N.C1/fix/r1" in script.keys and c1["resolved_by"] == "N:integrate-1"
    assert "N.C1/verify/u-N" not in script.keys and trace["completion"] == "complete"


def overlap_plan(ids):
    return {"answers": answers(True), "many_items": False, "input_shortage": "",
            "children": [child("C1", ["dupfinder/grouping.py"], ids[5:]), child("C2", ["dupfinder/grouping.py"], [])],
            "integration": [], "common": []}


def test_multi_file_file_errors_after_repair_switch(tmp_path):
    task = u1.load("L2")
    ids = [r["id"] for r in task["requirements"]]
    work, crf, script = make(tmp_path, c2_plans={1: overlap_plan(ids), 2: overlap_plan(ids)})
    trace = crf.run()
    c2 = node(trace, "N.C2")[0]
    assert "N.C2/decide_repair/2" in script.keys                       # 2つ以上なら1回だけ修復する
    assert c2["decision"] == "direct_unsplittable" and c2["fallback"] is None and c2["file_count"] == 2
    assert any("複数の子作業" in e for e in c2["unsplittable"]["file_errors"])
    assert "N.C2/execute/1" in script.keys


def test_multi_file_other_errors_stay_format_failure(tmp_path):
    task = u1.load("L2")
    ids = [r["id"] for r in task["requirements"]]
    missing = overlap_plan(ids)
    missing["children"][1]["files"] = ["dupfinder/titles.py"]
    missing["children"][0]["requirement_ids"] = []                    # 要件の漏れ（ファイルの割り当てではない）
    work, crf, script = make(tmp_path, c2_plans={1: overlap_plan(ids), 2: missing})
    trace = crf.run()
    c2 = node(trace, "N.C2")[0]
    assert c2["fallback"] == "invalid_decision" and not c2.get("unsplittable") and c2["decision"] == "execute"


def test_single_file_execute_failure_skips_forced_split(tmp_path):
    fail = {"N.C2.C1/verify/1": "dupfinder/grouping.py", "N.C2.C1/verify/2": "dupfinder/grouping.py"}
    task = u1.load("L2")
    ids = [r["id"] for r in task["requirements"]]
    plan = {"answers": answers(True), "many_items": False, "input_shortage": "",
            "children": [child("C1", ["dupfinder/grouping.py"], ids[5:]), child("C2", ["dupfinder/titles.py"], [])],
            "integration": [], "common": []}
    work, crf, script = make(tmp_path, c2_plans={1: plan}, fail=fail)
    # N.C2.C1 はファイル1つで、判断は「そのまま実行」（模擬の既定）→ 不合格でも強制分割をしない
    trace = crf.run()
    leaf = node(trace, "N.C2.C1")
    assert len(leaf) == 1 and leaf[0]["resplit_skipped"] == "split_impossible_under_file_rule"
    assert not any(k.startswith("N.C2.C1/decide_forced") for k in script.keys)
    assert leaf[0]["unresolved"] in (True, False) and "unresolved" in leaf[0]


def test_resume_replays_unsplittable_state(tmp_path):
    fail = {k: "dupfinder/loader.py" for k in ("N.C1/verify/1", "N.C1/verify/2", "N.C1/verify/u-N")}
    work, crf, script = make(tmp_path, fail=fail)
    first = crf.run()
    task = u1.load("L2")
    script2 = Script(task, fail=fail)
    runner = fm.Runner(work, script2, "CRF", fm.CRF_CALL_LIMIT,
                       tester=lambda f, t: {"report": {"tests": [], "passed": 0, "failed": 0, "collect_errors": []}})
    second = fm.CRF(task, runner).run()
    assert script2.keys == [] and second["completion"] == first["completion"] == "incomplete"
