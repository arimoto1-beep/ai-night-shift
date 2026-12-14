"""E-1・E-2（作業領域・コード実行：案P）：Fake の環境と機械検査。実環境・実 AI は使わない。"""
import os
import tempfile
import unittest
from pathlib import Path

from ai_night_shift import workspace as W
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.env import NEED_CAPS, FakeWorkspaceEnv
from ai_night_shift.ledger import Ledger
from ai_night_shift.review import Reviser, Versions
from ai_night_shift.run import RunStore
from tests.test_s4 import Base, J, verdict

APP = {"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"}
TEST = {"path": "test_calc.py", "content": "import calc\nassert calc.add(1, 2) == 3\n"}
OK = {"exit": 0, "stdout": "OK", "seconds": 0.1, "timed_out": False}
NG = {"exit": 1, "stdout": "FAILED: add", "seconds": 0.1, "timed_out": False}


def code(changes, run=("python -m unittest",), status="done", **extra):
    r = {"status": status, "summary": "足し算の関数を作りました", "changes": changes, "run": list(run),
         "criteria": [{"id": "C1", "met": True, "evidence": "確認コマンドが通った"}],
         "global": [{"item": "T001", "criterion": "C1", "result": "not_applicable", "evidence": "文章の対象ではない"}]}
    r.update(extra)
    return J(r)


def rev(*ins, changes=(), run=(), summary="直しました"):
    return J({"instructions": [{"n": n, "kind": k, "question": q} for n, (k, q) in enumerate(ins, 1)],
              "summary": summary, "changes": list(changes), "run": list(run)})


class E1Base(Base):
    def setUp(self):
        super().setUp()
        t = self.item("T003")
        t["needs"] = "code_exec"
        self.bl.save_item(t)
        self.wsdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.wsdir.cleanup)

    def env(self, runs=(), caps=None):
        self.fenv = FakeWorkspaceEnv(self.wsdir.name, caps=caps, run_results=runs)
        return self.fenv

    def go(self, responses, runs=(), caps=None):
        self.allow("T003")
        responses = list(responses) + [verdict(("C1",), glob=[("T001", "C1")])]        # コードの成果物は、R0 でも独立した確認が要る（最後の1回）
        r = self.runner(responses, env=self.env(runs, caps))
        r.run_all(["T003"])
        return r

    def rec(self):
        return RunStore(self.data).last_for("T003")


class Capability(E1Base):
    def test_missing_network_restriction_holds_without_ai_call(self):
        caps = {c: "verified" for c in NEED_CAPS["code_exec"] if c != "network_restriction"}
        self.go([], caps=caps)
        self.assertEqual((self.item("T003")["state"], self.adapter.calls, self.fenv.calls), ("held", [], []))
        self.assertEqual(self.item("T003")["hold"]["kind"], "capability")

    def test_declared_is_not_verified(self):
        caps = {c: "verified" for c in NEED_CAPS["code_exec"]}
        caps["resource_limits"] = "declared"
        self.go([], caps=caps)
        self.assertEqual((self.item("T003")["state"], self.adapter.calls), ("held", []))

    def test_workspace_files_needs_only_workspace_isolation(self):
        t = self.item("T003")
        t["needs"] = "workspace_files"
        self.bl.save_item(t)
        self.go([code([APP], run=())], caps={"workspace_isolation": "verified"})
        self.assertEqual(self.item("T003")["state"], "accepted")


class Run(E1Base):
    def test_happy_path(self):
        self.go([code([APP, TEST])], runs=[OK])
        self.assertEqual(self.item("T003")["state"], "accepted")
        rec = self.rec()
        self.assertEqual((rec["calls"], rec["basis"]), (2, "independent_ai"))        # 実行1＋独立した確認1
        c = rec["result"]["code"]
        self.assertEqual((c["tests_ok"], c["diff"]["added"]), (True, ["calc.py", "test_calc.py"]))
        self.assertIn("def add(a, b)", rec["result"]["deliverable"])
        self.assertIn("成功", rec["result"]["deliverable"])
        cmd, limits = self.fenv.runs[0]
        self.assertEqual((cmd, limits["network"]), ("python -m unittest", "blocked"))      # 生成コードの通信は遮断
        ws = Path(self.wsdir.name) / "T003"
        self.assertTrue((ws / "calc.py").exists())
        self.assertFalse(str(ws).startswith(str(self.data)))                               # 管理領域の外

    def test_failed_check_is_fed_back_and_fixed(self):
        fixed = {"path": "calc.py", "content": "def add(a, b):\n    return a + b  # 直した\n"}
        self.go([code([{"path": "calc.py", "content": "def add(a, b):\n    return a - b\n"}]), code([fixed])], runs=[NG, OK])
        self.assertEqual((self.item("T003")["state"], self.rec()["calls"]), ("accepted", 3))
        self.assertIn("FAILED: add", self.adapter.calls[1].prompt)                          # 2回目には確認の結果が渡る
        self.assertIn("return a - b", self.adapter.calls[1].prompt)                         # 現在のファイルも渡る

    def test_still_failing_is_not_accepted_even_if_ai_claims_met(self):
        self.go([code([APP]), code([APP])], runs=[NG, NG])
        it = self.item("T003")
        self.assertEqual((it["state"], it["hold"]["category"]), ("held", "verification_failed"))
        self.assertEqual(self.rec()["result"]["code"]["tests_ok"], False)

    def test_round_limit(self):
        self.go([code([APP]), code([APP]), code([APP])], runs=[NG, NG, NG])
        self.assertEqual(len(self.adapter.calls), 2)                                         # 往復は max_code_rounds まで

    def test_no_check_command_is_stated_honestly(self):
        self.go([code([APP], run=())])
        self.assertEqual(self.rec()["result"]["code"]["tests_ok"], None)
        self.assertIn("動かして確かめたわけではありません", self.rec()["result"]["deliverable"])

    def test_incomplete_status_passes_through(self):
        self.go([code([], run=(), status="incomplete", incomplete={"kind": "missing_info", "reason": "仕様が不足"})])
        self.assertEqual(self.item("T003")["hold"]["category"], "info_missing")


class Quality(E1Base):
    """確認コマンドの成功だけでは、要求を満たしたとは判断しない（D-E3-4）。"""
    def test_code_item_with_r0_still_gets_independent_check(self):
        self.go([code([APP])], runs=[OK])
        rec = self.rec()
        self.assertEqual((len(self.adapter.calls), rec["independent"] is not None), (2, True))

    def test_passing_checks_but_independent_check_fails_is_not_accepted(self):
        self.allow("T003")
        bad = verdict(("C1",), glob=[("T001", "C1")], ok=False)
        r = self.runner([code([APP]), bad], env=self.env([OK]))
        r.run_all(["T003"])
        it = self.item("T003")
        self.assertEqual((it["state"], it["hold"]["category"]), ("held", "verification_failed"))     # 確認コマンドは成功していても

    def test_ai_generated_checks_are_labeled_and_not_called_proof(self):
        self.go([code([APP])], runs=[OK])
        res = self.rec()["result"]
        self.assertEqual(res["code"]["tests"][0]["origin"], "ai_generated")
        self.assertIn("あらかじめ定めた検証基準への合格ではなく", res["deliverable"])
        self.assertIn("証明にはなりません", res["deliverable"])


class Guard(E1Base):
    BAD = ["../outside.py", "ai_night_shift/core.py", ".env", "/abs.py", "C:/x.py", "a\\b.py", ".git/config", "dir/../x.py", ".claude/settings.json"]

    def test_bad_paths_rejected_and_nothing_written(self):
        for p in self.BAD:
            with self.assertRaises(W.ChangeRejected, msg=p):
                W.validate_changes([{"path": p, "content": "x"}], {})

    def test_secret_content_rejected(self):
        with self.assertRaises(W.ChangeRejected):
            W.validate_changes([{"path": "a.py", "content": "api_key=sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}], {})

    def test_limits(self):
        with self.assertRaises(W.ChangeRejected):
            W.validate_changes([{"path": f"f{i}.py", "content": "x"} for i in range(9)], {})
        with self.assertRaises(W.ChangeRejected):
            W.validate_changes([{"path": "a.py", "content": "x" * 100_001}], {})
        with self.assertRaises(W.ChangeRejected):
            W.validate_changes([{"path": "nope.py", "delete": True}], {})

    def test_rejected_change_retries_once_then_succeeds_nothing_written_outside(self):
        self.go([code([{"path": "../outside.py", "content": "x"}]), code([APP], run=())])
        self.assertEqual((self.item("T003")["state"], self.rec()["calls"]), ("accepted", 3))
        self.assertIn("パスが不正", self.adapter.calls[1].prompt)
        self.assertFalse((Path(self.wsdir.name) / "outside.py").exists())

    def test_rejected_twice_is_incomplete(self):
        bad = code([{"path": "../outside.py", "content": "x"}])
        self.go([bad, bad])
        self.assertEqual(self.item("T003")["hold"]["category"], "ai_ability")

    def test_apply_refuses_outside_root(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(W.ChangeRejected):
                W.apply_changes(d, [{"path": "..", "content": "x"}])

    def test_copy_source_excludes_management_and_secrets(self):
        with tempfile.TemporaryDirectory() as s, tempfile.TemporaryDirectory() as d:
            for p in ["ai_night_shift/data/x.json", ".git/HEAD", ".env", "key.pem", "keep/a.py", "b.py", ".mcp.json", ".claude/s.json"]:
                f = Path(s) / p
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("x", encoding="utf-8")
            skipped = W.copy_source(s, d)
            self.assertEqual(sorted(W.manifest(d)), ["b.py", "keep/a.py"])
            self.assertTrue({".env", "key.pem", ".mcp.json"} <= set(skipped))
            self.assertTrue(any(x.startswith("ai_night_shift") for x in skipped) and ".git/" in skipped)

    def test_diff(self):
        a, b = {"x": "1", "y": "2", "z": "3"}, {"x": "1", "y": "9", "w": "4"}
        self.assertEqual(W.diff(a, b), {"added": ["w"], "deleted": ["z"], "modified": ["y"]})


class Review(E1Base):
    """E-2：コードの成果物の版・確認・修正・採用。"""
    def produce(self, runs=(OK,)):
        self.go([code([APP, TEST])], runs=list(runs))
        self.assertEqual(self.item("T003")["state"], "accepted")

    def reviser(self, responses=(), env=True, caps=None):
        self.adapter = FakeAdapter(responses)
        return Reviser(self.box, self.bl, Ledger(self.data), self.policy, self.adapter, profile="fake",
                       env=self.env([], caps) if env else None)

    def test_v1_carries_files_and_tests(self):
        self.produce()
        Versions(self.data).ensure(self.item("T003"))
        v = Versions(self.data).get("T003", 1)
        self.assertEqual((sorted(v["files"]), v["tests_ok"]), (["calc.py", "test_calc.py"], True))

    def test_revise_code_keeps_unchanged_files_and_old_version(self):
        self.produce()
        item_raw = self.raw("T003")
        new = {"path": "calc.py", "content": "def add(a, b):\n    \"\"\"足し算\"\"\"\n    return a + b\n"}
        r = self.reviser([rev(("deliverable", ""), changes=[new], run=["python -m unittest"])])
        r.env.run_results = [OK]
        rec = r.revise("T003", ["説明を付けて"])
        self.assertEqual((rec["status"], rec["tests_ok"], len(self.adapter.calls)), ("applied", True, 1))
        vs = Versions(self.data)
        v1, v2 = vs.get("T003", 1), vs.get("T003", 2)
        self.assertEqual(v1["files"]["calc.py"], APP["content"])                            # 前の版は残る
        self.assertEqual(v2["files"]["test_calc.py"], TEST["content"])                      # 変えないファイルは同一
        self.assertIn("足し算", v2["files"]["calc.py"])
        self.assertEqual(self.raw("T003"), item_raw)                                       # 仕事は変わらない
        self.assertEqual(self.pm.status(self.item("T003")), "valid")
        self.assertNotIn("2", vs.state("T003")["checks"])                                  # 確認は版ごと

    def test_requirement_not_applied(self):
        self.produce()
        rec = self.reviser([rev(("requirement", ""))]).revise("T003", ["目的を変えて"])
        self.assertEqual(rec["status"], "not_applied")
        self.assertEqual(Versions(self.data).state("T003")["current"], 1)

    def test_changes_without_deliverable_instruction_rejected(self):
        self.produce()
        bad = rev(("new_request", ""), changes=[APP])
        rec = self.reviser([bad, bad]).revise("T003", ["別件"])
        self.assertEqual(rec["status"], "failed")

    def test_guard_applies_to_revision(self):
        self.produce()
        bad = rev(("deliverable", ""), changes=[{"path": "../x.py", "content": "x"}])
        rec = self.reviser([bad, bad]).revise("T003", ["直して"])
        self.assertEqual((rec["status"], Versions(self.data).state("T003")["current"]), ("failed", 1))

    def test_revision_needs_env_and_capabilities(self):
        self.produce()
        with self.assertRaises(Exception):
            self.reviser([], env=False).revise("T003", ["a"])
        caps = {c: "verified" for c in NEED_CAPS["code_exec"] if c != "forced_stop"}
        with self.assertRaises(Exception):
            self.reviser([], caps=caps).revise("T003", ["a"])

    def test_failing_checks_version_cannot_be_adopted_even_anyway(self):
        self.produce()
        r = self.reviser([rev(("deliverable", ""), changes=[{"path": "calc.py", "content": "broken"}], run=["python -m unittest"])])
        r.env.run_results = [NG]
        rec = r.revise("T003", ["壊して"])
        self.assertEqual((rec["status"], rec["tests_ok"]), ("applied", False))
        with self.assertRaises(Exception):
            r.adopt("T003", anyway=True)
        self.assertNotEqual(self.item("T003")["state"], "adopted")
        r.revert("T003")                                                                    # 戻せば採用できる
        self.assertTrue(r.adopt("T003")["adopted"])

    def test_adopt_passing_version(self):
        self.produce()
        self.assertTrue(self.reviser([]).adopt("T003")["adopted"])
        self.assertEqual(self.item("T003")["state"], "adopted")


if __name__ == "__main__":
    unittest.main()
