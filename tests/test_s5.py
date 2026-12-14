"""S5（成果物の確認・自然言語の修正・採用）：Fake と機械検査。実 AI は使わない。"""
import contextlib
import io
import json
import unittest
from unittest import mock

from ai_night_shift import cli
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.ledger import BudgetStop, Ledger
from ai_night_shift.review import Reviser, Versions, apply_ops, join_doc, split_doc
from ai_night_shift.run import RunStore
from tests.test_s4 import Base, J, done, verdict

DOC = "\n\n".join(f"段落{i}です" for i in range(1, 11))


def rev(*ins):
    return J({"instructions": [{"n": n, "kind": k, "ops": ops, "question": q} for n, (k, ops, q) in enumerate(ins, 1)]})


def rep(p, t):
    return {"op": "replace", "para": p, "text": t}


class S5Base(Base):
    def produce(self, text=DOC, iid="T002"):
        self.allow(iid)
        self.runner([done(("C1", "C2"), glob=[("T001", "C1")], deliverable=text)]).run_all([iid])
        self.assertEqual(self.item(iid)["state"], "accepted")

    def reviser(self, responses=(), **pol):
        self.adapter = FakeAdapter(responses)
        return Reviser(self.box, self.bl, Ledger(self.data), dict(self.policy, **pol), self.adapter, profile="fake")


class Paragraphs(unittest.TestCase):
    def test_split_join_roundtrip(self):
        for t in ["a\n\nb\n\n\nc", "a\n \nb\n", "単一", "a\n\n\n\nb\n\n"]:
            self.assertEqual(join_doc(split_doc(t)), t)

    def test_untouched_paragraphs_identical(self):
        d = split_doc("A\n\nB\n\nC")
        out = join_doc(apply_ops(d, [{"op": "replace", "para": "P2", "text": "BB"}]))
        self.assertEqual(out, "A\n\nBB\n\nC")

    def test_delete_last_and_insert(self):
        d = split_doc("A\n\nB\n\nC")
        self.assertEqual(join_doc(apply_ops(d, [{"op": "delete", "para": "P3"}])), "A\n\nB")
        self.assertEqual(join_doc(apply_ops(d, [{"op": "insert_after", "para": "P3", "text": "D"}])), "A\n\nB\n\nC\n\nD")


class Revise(S5Base):
    def test_revise_changes_only_target(self):
        self.produce()
        item_raw, perm = self.raw("T002"), (self.data / "permits").read_bytes() if (self.data / "permits").is_file() else None
        r = self.reviser([rev(("deliverable", [rep("P2", "新しい段落")], ""))])
        rec = r.revise("T002", ["2番目を直して"])
        self.assertEqual(rec["status"], "applied")
        vs = Versions(self.data)
        v1, v2 = vs.get("T002", 1), vs.get("T002", 2)
        self.assertEqual(v1["text"], DOC)                      # 前の版は残る
        a, b = split_doc(v1["text"]), split_doc(v2["text"])
        self.assertEqual([x for i, x in enumerate(a) if i != 1], [x for i, x in enumerate(b) if i != 1])
        self.assertEqual(b[1][0], "新しい段落")
        self.assertEqual(vs.state("T002")["current"], 2)
        self.assertEqual(self.raw("T002"), item_raw)           # 仕事そのものは変わらない
        self.assertEqual(self.pm.status(self.item("T002")), "valid")

    def test_multiple_instructions_one_call(self):
        self.produce()
        r = self.reviser([rev(("deliverable", [rep("P1", "x")], ""), ("deliverable", [rep("P3", "y")], ""),
                              ("deliverable", [{"op": "delete", "para": "P5"}], ""))])
        rec = r.revise("T002", ["a", "b", "c"])
        self.assertEqual((rec["status"], len(self.adapter.calls)), ("applied", 1))
        self.assertEqual(len(split_doc(Versions(self.data).get("T002", 2)["text"])), 9)

    def test_requirement_and_new_request_not_applied(self):
        self.produce()
        r = self.reviser([rev(("requirement", [], ""), ("new_request", [], ""))])
        rec = r.revise("T002", ["目的を変えて", "別件です"])
        self.assertEqual(rec["status"], "not_applied")
        self.assertTrue(any("ans fix" in m for m in rec["messages"]))
        self.assertTrue(any("ans add" in m for m in rec["messages"]))
        self.assertEqual(Versions(self.data).state("T002")["current"], 1)

    def test_mixed_only_deliverable_applied(self):
        self.produce()
        r = self.reviser([rev(("deliverable", [rep("P1", "x")], ""), ("requirement", [], ""))])
        rec = r.revise("T002", ["a", "目的を変えて"])
        self.assertEqual(rec["status"], "applied")
        self.assertEqual(len(rec["messages"]), 1)

    def test_unclear_asks_back(self):
        self.produce()
        rec = self.reviser([rev(("unclear", [], "どの部分ですか"))]).revise("T002", ["なんとなく"])
        self.assertEqual(rec["status"], "needs_info")
        self.assertIn("どの部分ですか", rec["messages"][0])

    def test_range_limit_and_short_doc(self):
        self.produce()
        many = [rep(f"P{i}", "z") for i in range(1, 6)]            # 10段落中5段落 > max(3, 4)
        rec = self.reviser([rev(("deliverable", many, ""))]).revise("T002", ["全部"])
        self.assertEqual(rec["status"], "not_applied")
        self.assertTrue(rec.get("too_broad"))
        self.assertEqual(Versions(self.data).state("T002")["current"], 1)

    def test_short_doc_three_paragraphs_allowed(self):
        self.produce("A\n\nB\n\nC")
        ops = [rep("P1", "a"), rep("P2", "b"), rep("P3", "c")]
        rec = self.reviser([rev(("deliverable", ops, ""))]).revise("T002", ["全部"])
        self.assertEqual(rec["status"], "applied")

    def test_invalid_response_retried_then_failed_without_change(self):
        self.produce()
        bad = rev(("deliverable", [rep("P99", "x")], ""))
        r = self.reviser([bad, bad])
        rec = r.revise("T002", ["a"])
        self.assertEqual((rec["status"], len(self.adapter.calls)), ("failed", 2))
        self.assertEqual(Versions(self.data).state("T002")["current"], 1)

    def test_same_paragraph_twice_invalid(self):
        self.produce()
        bad = rev(("deliverable", [rep("P1", "x")], ""), ("deliverable", [rep("P1", "y")], ""))
        rec = self.reviser([bad, bad]).revise("T002", ["a", "b"])
        self.assertEqual(rec["status"], "failed")

    def test_secret_in_new_text_refused(self):
        self.produce()
        rec = self.reviser([rev(("deliverable", [rep("P1", "api_key=sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")], ""))]).revise("T002", ["a"])
        self.assertIn(rec["status"], ("failed",))

    def test_revert(self):
        self.produce()
        r = self.reviser([rev(("deliverable", [rep("P1", "x")], ""))])
        r.revise("T002", ["a"])
        r.revert("T002")
        self.assertEqual(Versions(self.data).state("T002")["current"], 1)
        with self.assertRaises(Exception):
            r.revert("T002")

    def test_stale_blocks_revise(self):
        self.produce()
        t = self.item("T002")
        t["purpose"] = "変わった目的"
        self.bl.save_item(t)
        with self.assertRaises(Exception):
            self.reviser([]).revise("T002", ["a"])
        self.assertEqual(self.adapter.calls, [])

    def test_revise_without_permit_allowed_and_no_revival(self):
        self.produce()
        self.pm.revoke("T002")
        rec = self.reviser([rev(("deliverable", [rep("P1", "x")], ""))]).revise("T002", ["a"])
        self.assertEqual(rec["status"], "applied")
        self.assertEqual(self.pm.status(self.item("T002")), "none")

    def test_limits_apply_to_revision(self):
        self.produce()
        r = self.reviser([], max_calls_per_run=0)
        with self.assertRaises(BudgetStop):
            r.revise("T002", ["a"])
        self.assertEqual(Versions(self.data).state("T002")["current"], 1)

    def test_feedback_carried_to_reexecution(self):
        self.produce()
        self.reviser([rev(("deliverable", [rep("P1", "x")], ""))]).revise("T002", ["画面という言葉を消して"])
        from ai_night_shift.run import deliverable_feedback
        self.assertEqual(deliverable_feedback(self.data, "T002"), ["画面という言葉を消して"])


class Adopt(S5Base):
    def test_adopt_r0_no_ai(self):
        self.produce()
        r = self.reviser([])
        out = r.adopt("T002")
        self.assertTrue(out["adopted"])
        self.assertEqual((self.item("T002")["state"], self.adapter.calls), ("adopted", []))
        with self.assertRaises(Exception):
            r.adopt("T002")

    def r1(self):
        t = self.item("T002")
        t["assurance"] = "R1"
        self.bl.save_item(t)

    def test_adopt_r1_runs_check_once(self):
        self.produce()
        self.r1()
        r = self.reviser([verdict(("C1", "C2"), glob=[("T001", "C1")])])
        out = r.adopt("T002")
        self.assertEqual((out["adopted"], out["ai"], len(self.adapter.calls)), (True, "pass", 1))

    def test_adopt_check_fail_needs_anyway_and_records_both(self):
        self.produce()
        self.r1()
        bad = verdict(("C1", "C2"), glob=[("T001", "C1")], ok=False)
        r = self.reviser([bad])
        out = r.adopt("T002")
        self.assertFalse(out["adopted"])
        self.assertNotEqual(self.item("T002")["state"], "adopted")
        out = r.adopt("T002", anyway=True)                    # 確認は再利用（AI は再び呼ばない）
        self.assertEqual((out["adopted"], out["overridden"], len(self.adapter.calls)), (True, True, 1))
        a = Versions(self.data).state("T002")["adoptions"][-1]
        self.assertEqual((a["ai_check"], a["overridden"], a["by"]), ("fail", True, "human"))

    def test_anyway_cannot_bypass_stale_secret_or_limits(self):
        self.produce()
        self.r1()
        # 上限：確認が呼べない
        r = self.reviser([], max_calls_per_run=0)
        with self.assertRaises(BudgetStop):
            r.adopt("T002", anyway=True)
        self.assertNotEqual(self.item("T002")["state"], "adopted")
        # 古い版
        t = self.item("T002")
        t["purpose"] = "変わった目的"
        self.bl.save_item(t)
        with self.assertRaises(Exception):
            self.reviser([]).adopt("T002", anyway=True)

    def test_anyway_cannot_bypass_secret(self):
        self.produce("普通の文章\n\napi_key=sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
        with self.assertRaises(Exception):
            self.reviser([]).adopt("T002", anyway=True)

    def test_no_adapter_for_required_check(self):
        self.produce()
        self.r1()
        r = Reviser(self.box, self.bl, Ledger(self.data), self.policy, None, profile="none")
        with self.assertRaises(Exception):
            r.adopt("T002")

    def test_global_change_makes_stale(self):
        self.produce()
        g = self.item("T001")
        g["purpose"] = "製品全体の目的を変えた"
        self.bl.save_item(g)
        with self.assertRaises(Exception):
            self.reviser([]).adopt("T002")

    def test_revise_after_adopt_returns_to_accepted_and_keeps_permit(self):
        self.produce()
        r = self.reviser([rev(("deliverable", [rep("P1", "x")], ""))])
        r.adopt("T002")
        r.revise("T002", ["a"])
        self.assertEqual(self.item("T002")["state"], "accepted")
        self.assertEqual(self.pm.status(self.item("T002")), "valid")
        self.assertEqual(Versions(self.data).state("T002")["adopted"], 1)

    def test_check_and_adoption_are_tied_to_version(self):
        self.produce()
        self.r1()
        ok = verdict(("C1", "C2"), glob=[("T001", "C1")])
        r = self.reviser([ok, rev(("deliverable", [rep("P1", "x")], "")), ok])
        r.adopt("T002")                                   # v1 を確認して採用
        r.revise("T002", ["a"])                           # v2
        st = Versions(self.data).state("T002")
        self.assertEqual((st["current"], st["adopted"]), (2, 1))
        self.assertNotIn("2", st["checks"])               # v1 の確認は v2 に引き継がれない
        n = len(self.adapter.calls)
        out = r.adopt("T002")                             # v2 は、あらためて確認される
        self.assertEqual((out["adopted"], len(self.adapter.calls)), (True, n + 1))
        st = Versions(self.data).state("T002")
        self.assertEqual([a["version"] for a in st["adoptions"]], [1, 2])
        self.assertEqual(set(st["checks"]), {"1", "2"})

    def test_adopt_after_expired_permit_allowed(self):
        self.produce()
        self.pm.revoke("T002")
        self.assertTrue(self.reviser([]).adopt("T002")["adopted"])


class Cli(S5Base):
    def run_cli(self, *argv):
        buf = io.StringIO()
        with mock.patch.object(cli, "Inbox", lambda: self.box), mock.patch.object(cli, "data_dir", lambda: self.data), contextlib.redirect_stdout(buf):
            rc = cli.main(list(argv))
        return rc, buf.getvalue()

    def test_flow(self):
        self.produce()
        rc, out = self.run_cli("result", "T002")
        self.assertIn("[P1]", out)
        rc, out = self.run_cli("revise", "T002", "P2を「直した文」に", "--fake")
        self.assertEqual(rc, 0)
        self.assertIn("直した文", out)
        rc, out = self.run_cli("review")
        self.assertIn("T002", out)
        rc, out = self.run_cli("morning")
        self.assertIn("確認してほしい成果物", out)
        rc, out = self.run_cli("revert", "T002")
        rc, out = self.run_cli("adopt", "T002")
        self.assertIn("採用", out)
        self.assertEqual(self.item("T002")["state"], "adopted")


if __name__ == "__main__":
    unittest.main()
