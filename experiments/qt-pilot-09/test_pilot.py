"""QT-P09 の段階0の試験（モデルを呼ばない）。python -B -m pytest -q -p no:cacheprovider --basetemp 一時フォルダ test_pilot.py

  規則の文面と検査のコードが QT-P08 の CR と同一であること、変更範囲の検査と復元、計画の検査（ファイルの割り当て）、
  受け入れ済みの工程の再生と途中で止まった工程の起動し直し、差し戻し、上限、記録の解析、採点（隔離実行）を確かめる。
"""

import ast
import json
from pathlib import Path

import pytest

import filemethod as fm
import run
import u1

HERE = Path(__file__).resolve().parent
P08 = (HERE.parent / "qt-pilot-08" / "methods.py").read_text(encoding="utf-8")


def p08_source(name):
    tree = ast.parse(P08)
    node = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Assign))
                and (getattr(n, "name", None) == name or any(getattr(t, "id", None) == name for t in getattr(n, "targets", []))))
    return ast.get_source_segment(P08, node)


def p09_source(name):
    text = (HERE / "filemethod.py").read_text(encoding="utf-8")
    tree = ast.parse(text)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text, node)


# ---------------------------------------------------------------- QT-P08 との同一

def test_rule_texts_match_p08():
    src = P08.replace("{lo}〜{hi}", "2〜5")
    assert "あなたは仕事の進め方を決める担当です。" + fm.T_QUESTIONS + "\n" + "{R_SPLIT_RULES}" in src
    assert fm.R_SPLIT_RULES == ast.literal_eval(p08_source("R_SPLIT_RULES").split("=", 1)[1].strip())
    assert fm.VERIFY_CHILD.replace("{integ}", "{integ}") in P08
    assert fm.VERIFY_INTEG in P08
    assert fm.VERIFY_ROOT in P08
    for target in ("完了条件", "要件"):
        assert fm.VERIFY_CAUSES.format(target=target) in P08
    assert fm.FORCED_HEAD in P08 and fm.FORCED_TAIL in P08
    rules = fm.rule_files()
    assert fm.T_QUESTIONS in rules["rules/decide.md"] and fm.R_SPLIT_RULES in rules["rules/decide.md"]
    verify = rules["rules/verify.md"]
    assert fm.VERIFY_CHILD.format(integ=fm.VERIFY_INTEG) in verify and fm.VERIFY_ROOT in verify


def test_check_code_matches_p08():
    def body(src):  # 説明文（docstring）を除いた構文木
        fn = ast.parse(src).body[0]
        if isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant):
            fn.body = fn.body[1:]
        return ast.dump(fn)
    for name in ("answer_value", "t_rule", "check_steps", "check_steps_r"):
        assert body(p09_source(name)) == body(p08_source(name)), name
    for name in ("C_MAX_DEPTH", "C_CHILDREN", "CAUSES", "QUESTIONS"):
        assert p08_source(name).split("#")[0].strip() in (HERE / "filemethod.py").read_text(encoding="utf-8"), name


def test_step_prompt_is_short():
    prompt = fm.step_prompt("verify", "nodes/N/verify-1.instruction.md")
    assert len(prompt) < 200 and "/work/rules/verify.md" in prompt


# ---------------------------------------------------------------- 道具の範囲

def test_allowed_rules():
    a = fm.Allowed(files=["nodes/N/plan-1.json"], prefixes=["deliverable/dupfinder/"],
                   exclude=["deliverable/dupfinder/loader.py"])
    assert a("nodes/N/plan-1.json") and a("deliverable/dupfinder/x.py")
    assert not a("deliverable/dupfinder/loader.py") and not a("request/request.md")
    allow, deny = a.rules()
    assert "Edit(//work/nodes/N/plan-1.json)" in allow and "Edit(//work/deliverable/dupfinder/**)" in allow
    assert deny == ["Edit(//work/deliverable/dupfinder/loader.py)"]
    assert "Read(//home/**)" in fm.DENY_ALWAYS and "Edit(//work/request/**)" in fm.DENY_ALWAYS


@pytest.mark.parametrize("path,out", [("/work/a.txt", False), ("/work", False), ("a/b.py", False),
                                      ("/etc/passwd", True), ("/work/../etc", True), ("/workx/a", True),
                                      ("../x", True), ("/home/lab/.claude/x", True), (None, False)])
def test_outside(path, out):
    assert run.outside(path) is out


def test_parse_stream_measures_context_and_outside():
    lines = [
        {"type": "system", "subtype": "init", "tools": ["Read", "Write", "Edit", "Glob", "Grep"], "model": run.MODEL},
        {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 10, "cache_creation_input_tokens": 9000,
                                                                "cache_read_input_tokens": 0, "output_tokens": 5},
                                          "content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                       "input": {"file_path": "/etc/passwd"}}]}},
        {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 10, "cache_creation_input_tokens": 9000,
                                                                "cache_read_input_tokens": 0, "output_tokens": 5},
                                          "content": [{"type": "tool_use", "id": "t2", "name": "Glob",
                                                       "input": {"pattern": "**/*.py"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                                                  "content": "Permission denied"}]}},
        {"type": "assistant", "message": {"id": "m2", "usage": {"input_tokens": 5, "cache_creation_input_tokens": 100,
                                                                "cache_read_input_tokens": 9010, "output_tokens": 7},
                                          "content": [{"type": "text", "text": "done"}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "done", "num_turns": 2,
         "total_cost_usd": 0.5, "modelUsage": {run.MODEL: {"inputTokens": 15, "outputTokens": 12,
                                                          "cacheReadInputTokens": 9010, "cacheCreationInputTokens": 9100}},
         "permission_denials": [{"tool_name": "Read", "tool_input": {"file_path": "/etc/passwd"}}]},
    ]
    info = run.parse_stream("\n".join(json.dumps(x) for x in lines))
    assert info["context_tokens"] == [9010, 9115] and info["context_max"] == 9115 and info["api_messages"] == 2
    assert info["outside_attempts"] == 1 and info["tool_calls"][0]["error"] is True
    assert info["init_tools"] == run.EXPECTED_TOOLS and info["api_usd"] == 0.5  # 報告額のほうが大きい
    assert info["permission_denials"] == [{"tool_name": "Read", "file_path": "/etc/passwd"}]
    rec = {**info, "killed": False, "returncode": 0, "effort_rejected": False, "debug_lines": 3, "timed_out": False}
    assert run.check_record(dict(rec), "x", "CANARY", "crf") == "outside_work_access"
    assert run.check_record(dict(rec, outside_attempts=0), "...CANARY...", "CANARY", "crf") == "canary_leaked"
    assert run.check_record(dict(rec, outside_attempts=0, init_tools=["Bash", "Read"]), "x", "CANARY", "crf").startswith(
        "unexpected_tools")


# ---------------------------------------------------------------- runner（模擬モデル）

def fake_tester(files, targets):
    return {"report": {"tests": [{"id": f"{t}::test_a", "outcome": "passed"} for t in targets], "passed": len(targets),
                       "failed": 0, "collect_errors": []}}


def make(tmp_path, level="L2", flags=(), hooks=None, method="CRF"):
    work = fm.Work(tmp_path / "run")
    task = u1.load(level)
    fm.prepare(work, task, method)
    backend = run.mock_backend(level, flags)
    calls = []

    def call(prompt, opts):
        calls.append(opts["key"])
        record, _ = backend(prompt, opts, None, None)
        return {"ok": record["ok"], "killed": record.get("killed"), "call_dir": None}

    runner = fm.Runner(work, call, method, fm.CRF_CALL_LIMIT, hooks=hooks, tester=fake_tester)
    engine = fm.CRF(task, runner) if method == "CRF" else fm.AF(task, runner, "sid")
    return work, task, runner, engine, calls


def test_crf_mock_end_to_end_with_faults(tmp_path):
    work, task, runner, engine, calls = make(tmp_path, flags=("bad_plan", "fail_once", "return_once", "stray"))
    trace = engine.run()
    root = trace["nodes"][0]
    assert root["decision"] == "split" and root["repaired"] is True          # 重なった files は形式の修復に回る
    assert root["sent_back"] and root["sent_back"][0]["to"] == "N.C1"         # 統合からの差し戻しは担当へ
    c1 = next(n for n in trace["nodes"] if n["id"] == "N.C1")
    assert c1["retries"] == 1 and c1["returns"][0]["pass"] is True            # 不合格 → 修正 → 再検証
    state = fm.read_json(work.state_path)
    assert all(s["status"] == "accepted" for s in state["steps"].values())
    violations = {p for s in state["steps"].values() for p in s["violations"]}
    assert violations == {"deliverable/docs/stray.md", "request/requirements.md"}  # 範囲外は元に戻す
    assert not (work.work / "deliverable/docs/stray.md").exists()
    assert work.read("request/requirements.md") == task["request_files"]["request/requirements.md"]
    files, _ = work.deliverable()
    assert set(u1.reference("L2")) <= set(files) and "docs/design.md" in files
    integ = [s for s in state["steps"].values() if s["kind"] == "integrate"]
    assert all(not any(p in s["changed"] for p in ("deliverable/dupfinder/loader.py", "deliverable/dupfinder/titles.py"))
               for s in integ)  # 統合は子の成果物を書き換えない


def test_crf_resume_replays_without_rerun(tmp_path):
    work, task, runner, engine, calls = make(tmp_path, hooks={"stop_after_accepted": 4})
    with pytest.raises(fm.Interrupted):
        engine.run()
    first = list(calls)
    # 工程の途中で止める（kill_raises：プロセスは止めずに started のまま残す）
    work, task, runner, engine, calls2 = make(tmp_path, flags=("kill",),
                                              hooks={"kill_kind": "execute", "kill_after_seconds": 1, "kill_raises": True})
    with pytest.raises(fm.Interrupted):
        engine.run()
    assert runner.replayed == 4
    state = fm.read_json(work.state_path)
    started = [k for k, s in state["steps"].items() if s["status"] == "started"]
    assert len(started) == 1 and started[0].endswith("/execute/1")
    work, task, runner, engine, calls3 = make(tmp_path)
    trace = engine.run()
    state = fm.read_json(work.state_path)
    log = state["accept_log"]
    assert len(log) == len(set(log))                          # 受け入れ済みの工程をやり直していない
    assert any(e["kind"] == "restart_interrupted_step" for e in state["events"])
    assert started[0] in calls3 and not set(first) & set(calls3)
    assert trace["nodes"][0]["decision"] == "split"


def test_crf_call_limit(tmp_path):
    work = fm.Work(tmp_path / "run")
    task = u1.load("L1")
    fm.prepare(work, task, "CRF")
    backend = run.mock_backend("L1")
    runner = fm.Runner(work, lambda p, o: {"ok": backend(p, o, None, None)[0]["ok"]}, "CRF", 3, tester=fake_tester)
    with pytest.raises(fm.CallLimit):
        fm.CRF(task, runner).run()


def test_cli_error_twice_fails_step(tmp_path):
    work = fm.Work(tmp_path / "run")
    task = u1.load("L1")
    fm.prepare(work, task, "CRF")
    runner = fm.Runner(work, lambda p, o: {"ok": False, "failure": "cli_error"}, "CRF", 10, tester=fake_tester)
    with pytest.raises(fm.StepFailed):
        fm.CRF(task, runner).run()


def test_plan_check_rejects_overlap_and_outside(tmp_path):
    work, task, runner, engine, _ = make(tmp_path)
    node = {"id": "N", "req_ids": [r["id"] for r in task["requirements"]], "data_ids": ["D1", "D2"], "files": None,
            "common_ids": []}
    plan = run.mock_plan("L2", "N", bad=False)
    assert engine.check_plan(plan, node, None) == []
    bad = run.mock_plan("L2", "N", bad=True)
    assert any("複数の子作業" in e for e in engine.check_plan(bad, node, None))
    plan["children"][0]["files"] = ["../x.py"]
    assert any("相対パス" in e for e in engine.check_plan(plan, node, None))
    plan["children"][0]["files"] = ["other/x.py"]
    assert any("成果物の配置" in e for e in engine.check_plan(plan, node, None))


def test_af_mock_resumes_session_on_failed_tests(tmp_path):
    work, task, runner, engine, calls = make(tmp_path, method="AF")
    runner.tester = lambda f, t: {"report": {"tests": [{"id": "a", "outcome": "failed"}], "passed": 0, "failed": 1,
                                             "collect_errors": []}}
    trace = engine.run()
    assert calls == ["N/af/1", "N/af/2", "N/af/3"] and len(trace["nodes"][0]["rounds"]) == 2
    assert (work.work / "feedback/tests-2.json").exists()


def test_af_prompt_has_no_method_rules():
    assert "子作業" not in fm.AF_PROMPT and "検証" not in fm.AF_PROMPT


# ---------------------------------------------------------------- 題材と採点（隔離実行。Docker が必要）

def test_mutants_apply_once():
    for level in ("L1", "L2"):
        ref = u1.reference(level)
        for m in u1.mutants(level):
            assert u1.apply_mutant(ref, m)[m["file"]] != ref[m["file"]]


@pytest.mark.docker
def test_grade_reference_full_marks():
    files = run.mock_files("L1")
    g = u1.grade("L1", files, run.tester)
    assert g["all_correct"] and g["hidden"]["passed"] == 34
    assert g["ai_tests"]["validity"] == 1.0 and g["design"]["missing_terms"] == []
    assert g["requirement_rate"] == 1.0
