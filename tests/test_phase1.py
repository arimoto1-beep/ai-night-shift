import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai_night_shift.checks import CheckResult
from ai_night_shift.contracts import MODEL, Invalid, Request, digest
from ai_night_shift.demo import example
from ai_night_shift.engine import Engine, Limits
from ai_night_shift.mock import ScriptedAdapter, Step, Usage


ROOT = "root"
ASSET = {"name": "fixture.txt", "source": "asset:fixture.txt"}
REQUEST = Request("fixture-01", "Produce the requested result.", ("fixture inputs only",),
                  (("fixture.txt", "approved fact"),))


def contract(objective="Root objective", path="result.txt", *, parent=False, kind="semantic",
             inputs=(), depends_on=(), output_format="text"):
    return {"objective": objective, "outputs": [{"name": "out", "path": path, "format": output_format}],
            "criteria": [{"id": "c", "description": objective, "kind": kind}],
            "inputs": list(inputs), "depends_on": list(depends_on), "covers": ["c"] if parent else []}


def step(task, role, **payload):
    return Step.response(task, role, payload)


def interpret(**kwargs):
    return step(ROOT, "interpret", contract=contract(**kwargs))


def decide(task=ROOT, action="execute", **kwargs):
    return step(task, "decide", action=action, reason="decision fixture", **kwargs)


def work(task=ROOT, outcome="ok", body="result"):
    outputs = {"out": body} if outcome == "ok" else {}
    return step(task, "execute", outcome=outcome, reason="execution fixture", outputs=outputs)


def verify(task=ROOT, outcome="pass", parent=False, support=None, mechanical=None):
    return step(task, "verify_parent" if parent else "verify", outcome=outcome, reason="verification fixture",
                criteria={"c": "pass" if outcome == "pass" else "fail"},
                **({"check_support": support} if support is not None else {}),
                **({"mechanical_support": mechanical} if mechanical is not None else {}))


def reviewed(task=ROOT, passed=True):
    return step(task, "review_split", passed=passed, reason="review fixture")


def leaf(task, body="result"):
    return [decide(task), work(task, body=body), verify(task)]


def child(key, path=None, **kwargs):
    return {"key": key, "contract": contract(key, path or f"{key}.txt", parent=True, **kwargs)}


def split(*children, owner="b", task=ROOT, role="split"):
    return step(task, role, children=list(children), output_map={"out": {"child": owner, "slot": "out"}})


def investigation():
    return [decide(action="investigate", gap="Missing fact", sources=["fixture.txt"]),
            step(ROOT, "investigate", contract=contract("Read approved fact", "fact.txt", inputs=[ASSET]))]


def check(check_id, args, name="original"):
    return {"id": name, "check_id": check_id, "criterion_id": "c", "args": args}


class PhaseOneTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def run_script(self, steps, limits=None, request=REQUEST, schemas=None):
        engine = Engine(request, ScriptedAdapter(steps), self.folder.name, limits=limits, schemas=schemas)
        return self.collect(engine)

    def collect(self, engine):
        result = engine.run()
        self.path = engine.journal.path
        self.assertEqual(0, result["actual_ai_calls"])
        self.assertEqual("mock", result["mode"])
        self.assertIsNone(result["external_evaluation"])
        self.assertEqual(result["status"], self.read("result.json")["status"])
        return result

    def read(self, name):
        return json.loads((self.path / name).read_text(encoding="utf-8"))

    def events(self, name):
        records = (self.path / "events.jsonl").read_text(encoding="utf-8").splitlines()
        return [record for record in map(json.loads, records) if record["event"] == name]

    def task(self, result, label=ROOT):
        return next(task for task in result["tasks"] if task["label"] == label)

    def assert_completed(self, result):
        self.assertEqual("mock_completed", result["status"], result)
        self.assertEqual(0, result["remaining_script_steps"])
        self.assertEqual("DONE", self.task(result)["state"])

    def test_01_direct_execution(self):
        result = self.run_script([interpret(), *leaf(ROOT)])
        self.assert_completed(result)
        self.assertEqual(4, result["mock_calls"])
        recorded = self.read("experiment.json")
        self.assertEqual(REQUEST.text, recorded["request"]["text"])
        self.assertIn("engine.py", recorded["harness_source_sha256"])
        artifact = self.task(result)["artifacts"]["out"]
        self.assertEqual("result", (self.path / "artifacts" / artifact["sha256"]).read_text(encoding="utf-8"))

    def test_02_recursive_demo_and_planned_integration(self):
        request, adapter = example()
        result = self.collect(Engine(request, adapter, self.folder.name))
        self.assert_completed(result)
        self.assertEqual(18, result["mock_calls"])
        self.assertEqual(5, len(result["tasks"]))
        self.assertEqual("t5", self.task(result)["artifacts"]["out"]["producer"])
        self.assertEqual(0, result["limits_consumed"].get("replans", 0))
        self.assertEqual(["t3", "t1"], [event["task_id"] for event in self.events("semantic_verification")
                                        if event["task_id"] in {"t1", "t3"}])

    def test_03_sibling_dependency(self):
        source = {"name": "from-a.txt", "source": "a", "slot": "out"}
        result = self.run_script([interpret(), decide(action="split"),
                                  split(child("b", inputs=[source]), child("a")), reviewed(),
                                  *leaf("root/a", "upstream"), *leaf("root/b"), verify(parent=True)])
        self.assert_completed(result)
        [(before, after)] = [(event["wait"], event["state"]) for event in self.events("transition")
                             if event["task_id"] == "t2" and event["previous"] == "WAIT"]
        self.assertEqual(("inputs", "DECIDE"), (before["reason"], after))
        self.assertEqual({"from-a.txt": "upstream"}, self.read("calls/0008.json")["prompt"]["data"]["inputs"])

    def test_04_investigation_and_redecision(self):
        result = self.run_script([interpret(), *investigation(), *leaf("root/investigation-1", "approved fact"), *leaf(ROOT)])
        self.assert_completed(result)
        self.assertEqual(1, result["limits_consumed"]["investigations"])
        self.assertEqual(0, result["limits_consumed"].get("replans", 0))
        self.assertEqual("approved fact", self.read("calls/0007.json")["prompt"]["data"]["investigation_results"][0]["content"])
        self.assertTrue(any(event["previous"] == "WAIT" and event["state"] == "DECIDE"
                            and event["wait"]["reason"] == "investigation" for event in self.events("transition")))

    def test_05_reject_and_revise_split(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(passed=False),
                                  split(child("a"), child("b", path="revised.txt"), role="revise_split"), reviewed(),
                                  *leaf("root/a"), *leaf("root/b"), verify(parent=True)])
        self.assert_completed(result)
        self.assertEqual(1, result["limits_consumed"]["split_revisions"])
        self.assertEqual(0, result["limits_consumed"].get("replans", 0))

    def test_06_execution_failure_and_retry(self):
        result = self.run_script([interpret(), decide(), work(outcome="retry"), work(), verify()])
        self.assert_completed(result)
        self.assertEqual(1, result["limits_consumed"]["execution_retries"])
        self.assertEqual(2, self.task(result)["artifacts"]["out"]["version"])

    def test_07_parent_verification_requires_extra_work(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  *leaf("root/a"), *leaf("root/b"), verify(outcome="fail", parent=True),
                                  step(ROOT, "replan", action="split", reason="missing output aspect", retain=["t2", "t3"]),
                                  split(child("fix"), owner="fix"), reviewed(), *leaf("root/fix"), verify(parent=True)])
        self.assert_completed(result)
        self.assertEqual(1, result["limits_consumed"]["replans"])
        self.assertEqual("t4", self.task(result)["artifacts"]["out"]["producer"])

    def test_08_review_f_root_failure_or_hold_stops_independent_sibling(self):
        for outcome, state in (("failed", "FAILED"), ("blocked", "HELD")):
            with self.subTest(outcome=outcome):
                result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                          decide("root/a"), work("root/a", outcome), *leaf("root/b")],
                                         Limits(replans=0))
                self.assertEqual(state, self.task(result)["state"])
                self.assertEqual("DECIDE", self.task(result, "root/b")["state"])
                self.assertEqual("incomplete", result["status"])
                self.assertTrue(result["reason"].startswith(f"root {state}:"))
                self.assertEqual(3, result["remaining_script_steps"])
                self.assertIn("t3", result["uncompleted"])

    def test_09_launch_limit_and_last_slot(self):
        steps = [interpret(), *leaf(ROOT)]
        result = self.run_script(steps, Limits(calls=3))
        self.assertEqual("AI launch limit", result["reason"])
        self.assertEqual("VERIFY", self.task(result)["state"])
        self.assertEqual(3, result["mock_calls"])
        result = self.run_script(steps, Limits(calls=4))
        self.assert_completed(result)

    def test_mechanical_cases_precede_work_and_additions_preserve_baseline(self):
        original = check("text.match", {"path": "result.txt", "mode": "exact", "expected": "result"})
        addition = check("file.exists", {"path": "result.txt"}, "extra")
        result = self.run_script([interpret(kind="mechanical"), decide(), step(ROOT, "checks", checks=[original]),
                                  work(), verify(outcome="needs_checks", support={"original": "supports"}),
                                  step(ROOT, "additional_checks", checks=[addition], reason="cross-check presence"),
                                  verify(support={"original": "supports", "extra": "partial"},
                                         mechanical={"c": {"checks": ["original"], "reason": "Exact text matched."}})])
        self.assert_completed(result)
        self.assertEqual("checks", self.read("calls/0003.json")["role"])
        self.assertEqual("execute", self.read("calls/0004.json")["role"])
        self.assertNotIn("artifacts", self.read("calls/0003.json")["prompt"]["data"])
        self.assertNotIn("request", self.read("calls/0003.json")["prompt"]["data"])
        before, after = self.events("checks_planned")
        self.assertEqual("result", json.loads(before["checks"][0]["args_json"])["expected"])
        self.assertEqual("cross-check presence", after["reason"])
        self.assertEqual(1, after["artifacts"][0]["version"])
        self.assertEqual(["original", "extra"], [c["id"] for c in self.events("mechanical_verification")[-1]["checks"]])

    def test_existing_expectation_cannot_be_replaced(self):
        original = check("text.match", {"path": "result.txt", "mode": "exact", "expected": "result"})
        replacement = check("text.match", {"path": "result.txt", "mode": "exact", "expected": "different"})
        result = self.run_script([interpret(kind="mechanical"), decide(), step(ROOT, "checks", checks=[original]),
                                  work(), verify(outcome="needs_checks", support={"original": "supports"}),
                                  step(ROOT, "additional_checks", checks=[replacement], reason="replace original")],
                                 Limits(replans=0))
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertIn("duplicate check ID", self.task(result)["reason"])
        self.assertEqual(1, len(self.events("checks_planned")))

    def test_format_repair_and_execution_retry_have_separate_limits(self):
        malformed = Step(ROOT, "execute", '{"outcome":"retry","outcome":"ok"}')
        result = self.run_script([interpret(), decide(), malformed, work(outcome="retry"), work(), verify()],
                                 Limits(calls=6, format_repairs=1, execution_retries=1))
        self.assert_completed(result)
        counters = result["limits_consumed"]
        self.assertEqual((1, 1, 6), (counters["format_repairs"], counters["execution_retries"], counters["calls"]))
        self.assertIn("duplicate key", self.events("invalid_response")[0]["reason"])

    def test_investigation_registration_bounds(self):
        for limits, reason in ((Limits(depth=0), "depth"), (Limits(tasks=1), "count"),
                               (Limits(investigations=0), "investigation budget")):
            with self.subTest(reason=reason):
                result = self.run_script([interpret(), investigation()[0]], limits)
                self.assertEqual("FAILED", self.task(result)["state"])
                self.assertIn(reason, self.task(result)["reason"])
                self.assertIsNone(self.task(result)["wait"])
                self.assertEqual(1, len(result["tasks"]))

    def test_investigation_failure_and_hold(self):
        for outcome, state in (("failed", "FAILED"), ("blocked", "HELD")):
            with self.subTest(outcome=outcome):
                result = self.run_script([interpret(), *investigation(), decide("root/investigation-1"),
                                          work("root/investigation-1", outcome)], Limits(replans=0))
                self.assertEqual(state, self.task(result)["state"])
                self.assertEqual("investigation", self.task(result)["wait"]["reason"])
        result = self.run_script([interpret(), decide(action="investigate", gap="Missing fact", sources=["private.txt"])])
        self.assertEqual("HELD", self.task(result)["state"])
        self.assertEqual(1, len(result["tasks"]))

    def test_repeated_investigation_rejected(self):
        result = self.run_script([interpret(), *investigation(), *leaf("root/investigation-1"),
                                  decide(action="investigate", gap="  missing  FACT ", sources=["fixture.txt"])])
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertIn("repeated investigation", self.task(result)["reason"])
        self.assertEqual(2, len(result["tasks"]))

    def test_replanned_wait_ignores_old_failed_child(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  decide("root/a"), work("root/a", "failed"),
                                  step(ROOT, "replan", action="split", reason="replace failed branch", retain=["t3"]),
                                  split(child("fix"), owner="fix"), reviewed(), *leaf("root/b"), *leaf("root/fix"),
                                  verify(parent=True)])
        self.assert_completed(result)
        self.assertEqual("FAILED", self.task(result, "root/a")["state"])
        self.assertEqual(("t3", "t4"), self.task(result)["active_children"])
        self.assertEqual(1, result["limits_consumed"]["replans"])

    def test_cycle_and_invalid_output_ownership(self):
        invalid_plans = ((split(child("a", depends_on=["b"]), child("b", depends_on=["a"])), "cycle"),
                         (split(child("a", "result.txt"), child("b", "RESULT.txt")), "duplicate producer"),
                         (split(child("a"), child("b"), owner="missing"), "owner"),
                         (step(ROOT, "split", children=[child("a"), child("b")], output_map={}), "ownership"))
        for plan, reason in invalid_plans:
            with self.subTest(reason=reason):
                result = self.run_script([interpret(), decide(action="split"), plan], Limits(replans=0))
                self.assertEqual("FAILED", self.task(result)["state"])
                self.assertIn(reason, self.task(result)["reason"])
                self.assertEqual(1, len(result["tasks"]))

    def test_held_dependency_propagates_and_skips_dependent(self):
        result = self.run_script([interpret(), decide(action="split"),
                                  split(child("b", depends_on=["a"]), child("a")), reviewed(),
                                  decide("root/b"), decide("root/a", "blocked")])
        self.assertEqual("WAIT", self.task(result, "root/b")["state"])
        self.assertEqual("inputs", self.task(result, "root/b")["wait"]["reason"])
        self.assertEqual("HELD", self.task(result)["state"])
        self.assertEqual(0, result["limits_consumed"].get("replans", 0))

    def test_decomposition_cannot_bypass_held_dependency(self):
        result = self.run_script([interpret(), decide(action="split"),
                                  split(child("b", depends_on=["a"]), child("a")), reviewed(),
                                  decide("root/b", "split"), decide("root/a", "blocked")])
        self.assertEqual("WAIT", self.task(result, "root/b")["state"])
        self.assertEqual({}, self.task(result, "root/b")["artifacts"])
        self.assertEqual(3, len(result["tasks"]))

    def test_cross_branch_cycle_with_parent_wait_edge(self):
        branch = split(child("dependent", depends_on=["t3"]), child("extra"), owner="dependent", task="root/a")
        result = self.run_script([interpret(), decide(action="split"),
                                  split(child("a"), child("b", depends_on=["a"])), reviewed(),
                                  decide("root/a", "split"), branch, decide("root/b")], Limits(replans=0))
        self.assertEqual("FAILED", self.task(result, "root/a")["state"])
        self.assertIn("cycle in wait graph", self.task(result, "root/a")["reason"])
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertEqual("DECIDE", self.task(result, "root/b")["state"])
        self.assertEqual(1, result["remaining_script_steps"])

    def test_split_revision_second_rejection_stops_without_registration(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")),
                                  reviewed(passed=False), split(child("a"), child("b", "revised.txt"), role="revise_split"),
                                  reviewed(passed=False)], Limits(replans=0))
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertEqual(1, len(result["tasks"]))
        self.assertEqual(1, result["limits_consumed"]["split_revisions"])

    def test_python_run_blocked_end_to_end(self):
        case = check("python.run", {"path": "result.py", "expected_exit": 0, "argv": ["test"],
                                    "expected_stdout": {"format": "text", "value": "ok"}})
        result = self.run_script([interpret(path="result.py", kind="mechanical", output_format="python"), decide(),
                                  step(ROOT, "checks", checks=[case]), work(body="# inert fixture\n")])
        self.assertEqual("HELD", self.task(result)["state"])
        self.assertEqual("blocked", self.events("mechanical_verification")[0]["checks"][0]["status"])

    def test_wrong_model_missing_evidence_and_global_stop(self):
        options = (({"models": (MODEL, "claude-opus-fixture")}, "experiment_violation"),
                   ({"models": None}, "unassessable"), ({"models": ("<unknown>",)}, "unassessable"),
                   ({"usage": None}, "unassessable"), ({"unsafe": True}, "experiment_violation"))
        for evidence, expected in options:
            with self.subTest(evidence=evidence):
                abort = Step.response(ROOT, "decide", {"action": "execute", "reason": "fixed"}, **evidence)
                result = self.run_script([interpret(), abort, work(), verify()])
                self.assertEqual(expected, result["status"])
                self.assertEqual(2, result["remaining_script_steps"])
                self.assertEqual({}, self.task(result)["artifacts"])

    def test_out_of_contract_output_stops_the_experiment(self):
        step_outside = step(ROOT, "execute", outcome="ok", reason="outside contract", outputs={"escape": "fixed"})
        result = self.run_script([interpret(), decide(), step_outside, verify()])
        self.assertEqual("experiment_violation", result["status"])
        self.assertEqual([], list((self.path / "artifacts").iterdir()))

    def test_timeout_and_usage_boundaries(self):
        timeout = Step.response(ROOT, "execute", {"outcome": "ok", "reason": "fixture"}, timed_out=True)
        result = self.run_script([interpret(), decide(), timeout, work(), verify()])
        self.assert_completed(result)
        self.assertEqual(1, result["limits_consumed"]["execution_retries"])
        expensive = Step.response(ROOT, "interpret", {"contract": contract()}, usage=Usage(input_tokens=2, cache_read=500000))
        result = self.run_script([expensive, *leaf(ROOT)], Limits(tokens=2))
        self.assertEqual("input/output token limit", result["reason"])
        result = self.run_script([expensive, *leaf(ROOT)], Limits(tokens=3))
        self.assert_completed(result)
        self.assertEqual(500000, result["usage_mock"]["cache_read"])

    def test_evidence_location_and_adapter_are_restricted(self):
        with self.assertRaisesRegex(Invalid, "outside the checkout"):
            Engine(REQUEST, ScriptedAdapter([]), Path(__file__).resolve().parent)
        with self.assertRaisesRegex(Invalid, "only ScriptedAdapter"):
            Engine(REQUEST, object(), self.folder.name)

    def test_schema_registry_rejects_unsupported_nested_constraints(self):
        schema = {"type": "object", "properties": {"x": {"pattern": "[0-9]"}}}
        with self.assertRaisesRegex(Invalid, "unsupported registered schema"):
            Engine(REQUEST, ScriptedAdapter([]), self.folder.name, schemas={"fixed": schema})

    def test_review_a_replan_without_retain_retires_old_child(self):
        usage = Usage(input_tokens=8, output_tokens=3)
        failed = Step.response("root/a", "execute", {"outcome": "failed", "reason": "fixture"}, usage=usage)
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  decide("root/a"), failed,
                                  step(ROOT, "replan", action="split", reason="replace", retain=[]),
                                  split(child("fix", "b.txt"), owner="fix"), reviewed(),
                                  *leaf("root/fix"), verify(parent=True)])
        self.assert_completed(result)
        self.assertEqual("SUPERSEDED", self.task(result, "root/b")["state"])
        self.assertFalse(self.task(result, "root/b")["in_current_plan"])
        self.assertEqual("FAILED", self.task(result, "root/a")["state"])
        self.assertEqual(8, result["usage_mock"]["input_tokens"])
        calls = self.events("call_reserved")
        self.assertTrue(any(c["task_id"] == "t2" and c["role"] == "execute" for c in calls))
        self.assertFalse(any(c["task_id"] == "t3" for c in calls))
        plan = self.events("plan")[-1]
        self.assertEqual(["t2", "t3"], plan["previous_children"])
        self.assertEqual(["t4"], plan["children"])
        self.assertEqual(["t3"], plan["superseded"])
        self.assertEqual(1, result["limits_consumed"]["replans"])

    def test_review_d_redecide_retires_old_child(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  decide("root/a"), work("root/a", "failed"),
                                  step(ROOT, "replan", action="decide", reason="try directly", retain=[]), *leaf(ROOT)])
        self.assert_completed(result)
        self.assertEqual("SUPERSEDED", self.task(result, "root/b")["state"])
        self.assertNotIn("t3", [e["task_id"] for e in self.events("call_reserved")])
        self.assertEqual((), self.task(result)["active_children"])
        self.assertEqual(1, result["limits_consumed"]["replans"])

    def test_replacement_retires_waiting_descendants(self):
        children_wait = split(child("c", depends_on=["t4"]), child("d", depends_on=["t4"]),
                              owner="d", task="root/old")
        result = self.run_script([interpret(), decide(action="split"),
                                  split(child("old"), child("bad"), child("gate"), owner="old"), reviewed(),
                                  decide("root/old", "split"), children_wait, reviewed("root/old"),
                                  decide("root/old/c"), decide("root/old/d"), decide("root/bad"), work("root/bad", "failed"),
                                  step(ROOT, "replan", action="split", reason="replace", retain=[]),
                                  split(child("fix"), owner="fix"), reviewed(), *leaf("root/fix"), verify(parent=True)])
        self.assert_completed(result)
        for label in ("root/old", "root/old/c", "root/old/d", "root/gate"):
            self.assertEqual("SUPERSEDED", self.task(result, label)["state"])
            self.assertFalse(self.task(result, label)["in_current_plan"])
        self.assertEqual(1, result["limits_consumed"]["replans"])
        self.assertFalse(any(e["task_id"] in {"t4", "t5", "t6"} and e["role"] == "execute"
                             for e in self.events("call_reserved")))

    def test_replacement_keeps_branch_referenced_by_new_input(self):
        source = {"name": "prior.txt", "source": "t3", "slot": "out"}
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  decide("root/a"), work("root/a", "failed"),
                                  step(ROOT, "replan", action="split", reason="replace", retain=[]),
                                  split(child("fix", inputs=[source]), owner="fix"), reviewed(),
                                  *leaf("root/b", "needed evidence"), *leaf("root/fix"), verify(parent=True)])
        self.assert_completed(result)
        self.assertTrue(self.task(result, "root/b")["in_current_plan"])
        self.assertEqual("DONE", self.task(result, "root/b")["state"])
        self.assertNotIn("t3", self.events("plan")[-1]["retired"])

    def test_review_e_redecide_retires_unused_retained_child_at_last_call(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  decide("root/a"), work("root/a", "failed"),
                                  step(ROOT, "replan", action="decide", reason="direct plus retain", retain=["t3"]),
                                  *leaf(ROOT), *leaf("root/b")], Limits(calls=10))
        self.assertEqual("mock_completed", result["status"])
        self.assertEqual(3, result["remaining_script_steps"])
        self.assertEqual(10, result["mock_calls"])
        self.assertEqual((), self.task(result)["retained_children"])
        self.assertFalse(self.task(result, "root/b")["in_current_plan"])
        self.assertEqual("SUPERSEDED", self.task(result, "root/b")["state"])
        self.assertNotIn("t3", [e["task_id"] for e in self.events("call_reserved")])

    def test_redecide_to_hold_retires_unused_retained_child(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  decide("root/a"), work("root/a", "failed"),
                                  step(ROOT, "replan", action="decide", reason="reconsider", retain=["t3"]),
                                  decide(action="blocked"), *leaf("root/b")])
        self.assertEqual("HELD", self.task(result)["state"])
        self.assertEqual("SUPERSEDED", self.task(result, "root/b")["state"])
        self.assertEqual(3, result["remaining_script_steps"])

    def test_replacement_preserves_retired_done_state_and_artifact(self):
        result = self.run_script([interpret(), decide(action="split"), split(child("a"), child("b")), reviewed(),
                                  *leaf("root/a", "historical artifact"), decide("root/b"), work("root/b", "failed"),
                                  step(ROOT, "replan", action="decide", reason="replace original plan"), *leaf(ROOT)])
        self.assert_completed(result)
        old = self.task(result, "root/a")
        self.assertFalse(old["in_current_plan"])
        self.assertEqual("DONE", old["state"])
        self.assertEqual("completion criteria verified", old["reason"])
        artifact = old["artifacts"]["out"]
        self.assertEqual("historical artifact", (self.path / "artifacts" / artifact["sha256"]).read_text(encoding="utf-8"))
        self.assertEqual([], self.events("plan")[-1]["superseded"])

    def test_rejected_replacement_preserves_current_plan_and_adopted_history(self):
        for reject in ("structure", "review"):
            with self.subTest(reject=reject):
                candidate = [split(child("new"), owner="unregistered")] if reject == "structure" else [
                    split(child("new"), owner="new"), reviewed(passed=False),
                    split(child("new", "revised.txt"), owner="new", role="revise_split"), reviewed(passed=False)]
                result = self.run_script([interpret(), decide(action="split"),
                                          split(child("a"), child("bad"), child("b")), reviewed(), *leaf("root/a"),
                                          decide("root/bad"), work("root/bad", "failed"),
                                          step(ROOT, "replan", action="split", reason="replace", retain=[]),
                                          *candidate, *leaf("root/b")])
                self.assertEqual("incomplete", result["status"])
                self.assertEqual(3, result["remaining_script_steps"])
                self.assertEqual(("t2", "t3", "t4"), self.task(result)["active_children"])
                self.assertEqual(1, self.task(result)["plan_version"])
                self.assertEqual(1, len(self.events("plan")))
                self.assertEqual("DONE", self.task(result, "root/a")["state"])
                self.assertTrue(self.task(result, "root/a")["artifacts"])
                self.assertEqual("DECIDE", self.task(result, "root/b")["state"])
                self.assertTrue(self.task(result, "root/b")["in_current_plan"])

    def test_verifier_sees_same_input_versions_as_executor_and_mechanical_evidence(self):
        result = self.run_script([interpret(inputs=[ASSET]), *leaf(ROOT)])
        self.assert_completed(result)
        execute = self.read("calls/0003.json")["prompt"]["data"]
        review = self.read("calls/0004.json")["prompt"]["data"]
        self.assertEqual({"fixture.txt": "approved fact"}, review["inputs"])
        self.assertEqual(execute["inputs"], review["inputs"])
        self.assertEqual(execute["input_versions"], review["input_versions"])
        self.assertEqual({"source": "asset:fixture.txt", "version": 1, "sha256": digest("approved fact")},
                         review["input_versions"]["fixture.txt"])
        self.assertEqual(REQUEST.text, review["request"])
        self.assertEqual(review["input_versions"], self.events("mechanical_verification")[0]["inputs"])
        self.assertEqual(review["input_versions"], self.events("semantic_verification")[0]["inputs"])
        self.assertEqual(review["artifacts"][0]["sha256"], self.events("semantic_verification")[0]["artifacts"][0]["sha256"])

    def test_parent_verification_has_own_input_and_current_child_artifacts(self):
        source = {"name": "from-a.txt", "source": "a", "slot": "out"}
        result = self.run_script([interpret(inputs=[ASSET]), decide(action="split"),
                                  split(child("a"), child("b", inputs=[source])), reviewed(),
                                  *leaf("root/a", "source detail"), *leaf("root/b", "final evidence"), verify(parent=True)])
        self.assert_completed(result)
        leaf_review = self.read("calls/0010.json")["prompt"]["data"]
        parent_review = self.read("calls/0011.json")["prompt"]["data"]
        self.assertEqual("source detail", leaf_review["inputs"]["from-a.txt"])
        self.assertEqual(1, leaf_review["input_versions"]["from-a.txt"]["version"])
        self.assertEqual({"fixture.txt": "approved fact"}, parent_review["inputs"])
        self.assertEqual(["source detail", "final evidence"],
                         [child["artifacts"][0]["content"] for child in parent_review["children"]])
        self.assertEqual(self.task(result)["artifacts"]["out"]["sha256"], parent_review["artifacts"][0]["sha256"])

    def test_verification_includes_investigation_evidence_used_in_execution(self):
        result = self.run_script([interpret(), *investigation(), *leaf("root/investigation-1", "approved fact"), *leaf(ROOT)])
        self.assert_completed(result)
        execute = self.read("calls/0008.json")["prompt"]["data"]["investigation_results"]
        verify_data = self.read("calls/0009.json")["prompt"]["data"]["investigation_results"]
        self.assertEqual(execute, verify_data)
        self.assertEqual("approved fact", verify_data[0]["content"])
        self.assertEqual(verify_data[0]["sha256"], self.events("semantic_verification")[-1]["investigation"][0]["sha256"])

    def test_missing_verification_input_holds_before_verification_call(self):
        engine = Engine(REQUEST, ScriptedAdapter([interpret(inputs=[ASSET]), *leaf(ROOT)]), self.folder.name)
        verify_task = engine._verify

        def lose_input(task):
            task.verification_inputs.pop("fixture.txt")
            verify_task(task)

        with patch.object(engine, "_verify", side_effect=lose_input):
            result = self.collect(engine)
        self.assertEqual("HELD", self.task(result)["state"])
        self.assertIn("input evidence unavailable", self.task(result)["reason"])
        self.assertEqual({}, self.task(result)["artifacts"])
        self.assertEqual(1, result["remaining_script_steps"])

    def test_review_b_file_presence_does_not_adopt_wrong_leaf_content(self):
        presence = check("file.exists", {"path": "a.txt"})
        result = self.run_script([interpret(), decide(action="split"), split(child("a", kind="mechanical"), child("b")),
                                  reviewed(), decide("root/a"), step("root/a", "checks", checks=[presence]),
                                  work("root/a", body="WRONG"), verify("root/a", "fail", support={"original": "insufficient"}),
                                  *leaf("root/b")], Limits(replans=0))
        a = self.task(result, "root/a")
        self.assertEqual("FAILED", a["state"])
        self.assertEqual({}, a["artifacts"])
        self.assertEqual("pass", self.events("mechanical_verification")[0]["checks"][0]["status"])
        self.assertEqual("insufficient", self.events("semantic_verification")[0]["verdict"]["check_support"]["original"])
        self.assertEqual("DECIDE", self.task(result, "root/b")["state"])

    def test_mechanical_failure_or_error_cannot_be_overridden(self):
        match = check("text.match", {"path": "result.txt", "mode": "exact", "expected": "result"})
        fixture = [interpret(kind="mechanical"), decide(), step(ROOT, "checks", checks=[match]),
                   work(body="wrong"), verify(support={"original": "supports"})]
        for status in ("fail", "error"):
            with self.subTest(status=status):
                if status == "error":
                    error_result = CheckResult("original", "c", "text.match", "error", "forced fixture error")
                    with patch("ai_night_shift.engine.run_check", return_value=error_result):
                        result = self.run_script(fixture, Limits(replans=0))
                else:
                    result = self.run_script(fixture, Limits(replans=0))
                self.assertEqual(status, self.events("mechanical_verification")[0]["checks"][0]["status"])
                self.assertEqual([], self.events("semantic_verification"))
                self.assertEqual(1, result["remaining_script_steps"])
                self.assertEqual({}, self.task(result)["artifacts"])

    def test_unknown_semantic_evidence_cannot_pass(self):
        presence = check("file.exists", {"path": "result.txt"})
        result = self.run_script([interpret(kind="mechanical"), decide(), step(ROOT, "checks", checks=[presence]),
                                  work(), verify(support={"original": "unknown"})], Limits(replans=0, checks_per_task=1))
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertEqual({}, self.task(result)["artifacts"])

    def test_review_j_semantic_pass_cannot_override_insufficient_mechanical_support(self):
        presence = check("file.exists", {"path": "result.txt"})
        for rating, proof in (("insufficient", {"c": {"checks": ["original"], "reason": "File exists."}}),
                              ("supports", None)):
            with self.subTest(rating=rating):
                result = self.run_script([interpret(kind="mechanical"), decide(),
                                          step(ROOT, "checks", checks=[presence]), work(body="WRONG"),
                                          verify(support={"original": rating}, mechanical=proof)],
                                         Limits(replans=0, checks_per_task=1))
                self.assertEqual("FAILED", self.task(result)["state"])
                self.assertEqual({}, self.task(result)["artifacts"])
                [event] = self.events("semantic_verification")
                self.assertEqual("pass", event["verdict"]["outcome"])
                self.assertEqual("needs_checks", event["effective_outcome"])
                self.assertEqual(["c"], event["missing_mechanical_support"])
                self.assertEqual("insufficient mechanical support: c", self.task(result)["reason"])

    def test_combined_mechanical_support_after_additional_check(self):
        prefix = check("text.match", {"path": "result.txt", "mode": "contains", "expected": "start"})
        suffix = check("text.match", {"path": "result.txt", "mode": "contains", "expected": "end"}, "suffix")
        fixture = [interpret(kind="mechanical", objective="The output contains both start and end."), decide(),
                   step(ROOT, "checks", checks=[prefix]), work(body="start to end"),
                   verify(support={"original": "partial"}),
                   step(ROOT, "additional_checks", checks=[suffix], reason="Check the missing word.")]
        verdict = verify(support={"original": "partial", "suffix": "partial"},
                         mechanical={"c": {"checks": ["original", "suffix"], "reason": "Both required words were found."}})
        result = self.run_script([*fixture, verdict], Limits(replans=0))
        self.assert_completed(result)
        self.assertEqual(["needs_checks", "pass"], [e["effective_outcome"] for e in self.events("semantic_verification")])
        self.assertEqual(["c"], self.read("calls/0006.json")["prompt"]["data"]["missing_mechanical_support"])
        self.assertEqual([], self.events("semantic_verification")[-1]["missing_mechanical_support"])

        result = self.run_script([*fixture, verify(support={"original": "partial", "suffix": "insufficient"})],
                                 Limits(replans=0))
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertEqual({}, self.task(result)["artifacts"])
        self.assertEqual(1, sum(e["role"] == "additional_checks" for e in self.events("call_reserved")))

    def test_mechanical_support_cannot_cite_a_check_from_another_criterion(self):
        root = contract(kind="mechanical")
        root["criteria"].append({"id": "other", "description": "The result exists.", "kind": "mechanical"})
        body = check("text.match", {"path": "result.txt", "mode": "exact", "expected": "result"})
        presence = check("file.exists", {"path": "result.txt"}, "presence") | {"criterion_id": "other"}
        verdict = step(ROOT, "verify", outcome="pass", reason="fixture", criteria={"c": "pass", "other": "pass"},
                       check_support={"original": "supports", "presence": "supports"},
                       mechanical_support={"c": {"checks": ["presence"], "reason": "The file exists."}})
        result = self.run_script([step(ROOT, "interpret", contract=root), decide(),
                                  step(ROOT, "checks", checks=[body, presence]), work(), verdict], Limits(replans=0))
        self.assertEqual("FAILED", self.task(result)["state"])
        self.assertIn("same criterion", self.task(result)["reason"])

    def test_unexpected_exception_persists_terminal_evidence_and_stops_calls(self):
        adapter = ScriptedAdapter([interpret(), *leaf(ROOT)])
        engine = Engine(REQUEST, adapter, self.folder.name)
        reply = adapter.reply

        def fail_in_verify(label, role):
            if role == "verify":
                raise RuntimeError("forced fixture error")
            return reply(label, role)

        with patch.object(adapter, "reply", side_effect=fail_in_verify) as invoked:
            result = self.collect(engine)
        self.assertEqual("harness_error", result["status"])
        self.assertEqual({"exception_type": "RuntimeError", "operation": "invoke:verify", "task_id": "t1"},
                         result["harness_error"])
        self.assertEqual("VERIFY", result["last_normal_state"][0]["state"])
        self.assertEqual(4, result["limits_consumed"]["calls"])
        self.assertEqual(4, invoked.call_count)
        self.assertEqual(1, result["remaining_script_steps"])
        self.assertEqual("harness_error", self.events("finish")[0]["status"])
        artifact = self.task(result)["candidates"]["out"]
        self.assertTrue((self.path / "artifacts" / artifact["sha256"]).is_file())

    def test_finish_event_failure_keeps_best_effort_result(self):
        engine = Engine(REQUEST, ScriptedAdapter([interpret(), *leaf(ROOT)]), self.folder.name)
        event = engine.journal.event

        def fail_finish(name, **fields):
            if name == "finish":
                raise OSError("log unavailable")
            event(name, **fields)

        with patch.object(engine.journal, "event", side_effect=fail_finish):
            result = self.collect(engine)
        self.assertEqual("harness_error", result["status"])
        self.assertEqual("save_finish_event", self.read("result.json")["persistence_errors"][0]["operation"])

    def test_result_write_failure_keeps_best_effort_finish_event(self):
        engine = Engine(REQUEST, ScriptedAdapter([interpret(), *leaf(ROOT)]), self.folder.name)
        save = engine.journal.save

        def fail_result(name, data):
            if name == "result.json":
                raise OSError("result unavailable")
            save(name, data)

        with patch.object(engine.journal, "save", side_effect=fail_result):
            result = engine.run()
        self.path = engine.journal.path
        self.assertEqual("harness_error", result["status"])
        self.assertFalse((self.path / "result.json").exists())
        self.assertEqual("save_result", self.events("finish")[0]["error"]["operation"])

    def test_oversized_verification_is_held_without_truncation(self):
        source = "i" * 15000 + "END OF INPUT"
        output = "o" * 12000 + "END OF OUTPUT"
        request = Request("large", "Check the full input", assets=(("fixture.txt", source),))
        result = self.run_script([interpret(), decide(action="split"), split(child("a", inputs=[ASSET]), child("b")),
                                  reviewed(), decide("root/a"), work("root/a", body=output), *leaf("root/b")], request=request)
        self.assertEqual("HELD", self.task(result, "root/a")["state"])
        self.assertEqual("DECIDE", self.task(result, "root/b")["state"])
        self.assertEqual(3, result["remaining_script_steps"])
        self.assertEqual(source, self.read("calls/0006.json")["prompt"]["data"]["inputs"]["fixture.txt"])
        candidate = self.task(result, "root/a")["candidates"]["out"]
        self.assertEqual(output, (self.path / "artifacts" / candidate["sha256"]).read_text(encoding="utf-8"))
        [held] = self.events("context_limit")
        self.assertEqual("verify", held["role"])
        self.assertGreater(held["prompt_bytes"], held["limit_bytes"])
        self.assertFalse(any(event["task_id"] == "t2" and event["role"] == "verify" for event in self.events("call_reserved")))
