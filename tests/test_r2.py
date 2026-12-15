"""R2（人間のレビュー）の指定操作 `ans allow <仕事> --review`：許可との対応づけ、レビューの省略の防止。Fake と機械検査。"""
import contextlib
import io
import os
import unittest

from ai_night_shift import cli
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.ledger import Ledger
from ai_night_shift.permits import content_hash
from ai_night_shift.review import Reviser
from tests.test_s4 import Base, done, verdict

GLOB = [("T001", "C1")]


class R2(Base):
    def run_cli(self, *argv):
        buf, old = io.StringIO(), os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        try:
            with contextlib.redirect_stdout(buf):
                rc = cli.main(list(argv))
        finally:
            os.environ.pop("ANS_DATA") if old is None else os.environ.__setitem__("ANS_DATA", old)
        return rc, buf.getvalue()

    def reviser(self, responses=()):
        self.adapter2 = FakeAdapter(responses)
        return Reviser(self.box, self.bl, Ledger(self.data), self.policy, self.adapter2, profile="fake")

    def go(self):
        self.runner([done(("C1",), glob=GLOB), verdict(("C1",), glob=GLOB)]).run_all(["T004"])

    def test_allow_review_sets_r2_with_a_valid_permit(self):
        rc, out = self.run_cli("allow", "T004", "--review", "--yes")
        self.assertEqual(rc, 0)
        self.assertIn("人間のレビュー（R2）が必要", out)
        self.assertEqual(self.item("T004")["assurance"], "R2")
        self.assertEqual(self.pm.status(self.item("T004")), "valid")
        self.assertIn("人間のレビューが必要", self.run_cli("backlog")[1])
        self.assertIn("人間のレビュー（R2）", self.run_cli("item", "T004")[1])

    def test_existing_fingerprints_do_not_change_for_r0_r1(self):
        t = self.item("T004")
        base = content_hash(dict(t, assurance="R1"))
        self.assertEqual((content_hash(dict(t, assurance="R0")), content_hash({k: v for k, v in t.items() if k != "assurance"})), (base, base))
        self.assertNotEqual(content_hash(dict(t, assurance="R2")), base)

    def test_run_goes_to_in_review_and_adoption_needs_no_extra_ai_call(self):
        self.run_cli("allow", "T004", "--review", "--yes")
        self.go()
        self.assertEqual(self.item("T004")["state"], "in_review")
        rec = self.store_last("T004")
        self.assertEqual((rec["outcome"], rec["basis"]), ("in_review", "independent_ai"))
        self.assertIn("要確認", self.run_cli("review")[1])
        out = self.reviser().adopt("T004")                                # この操作がレビューの承認を兼ねる
        self.assertTrue(out["adopted"])
        self.assertEqual((self.item("T004")["state"], self.adapter2.calls), ("adopted", []))

    def store_last(self, iid):
        from ai_night_shift.run import RunStore
        return RunStore(self.data).last_for(iid)

    def test_designating_r2_after_a_normal_permit_invalidates_it_and_nothing_runs(self):
        self.allow("T004")
        t = self.item("T004")
        t["assurance"] = "R2"                                              # 許可の後に、R2 に変わった（意図しないレビューの省略・追加を防ぐ）
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.item("T004")), "stale")
        r = self.runner([done(("C1",), glob=GLOB), verdict(("C1",), glob=GLOB)])
        r.run_all(["T004"])
        self.assertEqual(self.adapter.calls, [])
        self.assertNotIn(self.item("T004")["state"], ("accepted", "in_review"))

    def test_removing_r2_after_review_permit_also_invalidates(self):
        self.run_cli("allow", "T004", "--review", "--yes")
        t = self.item("T004")
        t["assurance"] = "R1"
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.item("T004")), "stale")

    def test_allow_without_review_keeps_r2(self):
        self.run_cli("allow", "T004", "--review", "--yes")
        self.run_cli("revoke", "T004")
        rc, out = self.run_cli("allow", "T004", "--yes")
        self.assertEqual(self.item("T004")["assurance"], "R2")
        self.assertEqual(self.pm.status(self.item("T004")), "valid")
        self.assertIn("人間のレビュー（R2）が必要", out)

    def test_review_option_is_refused_for_executed_items_and_changes_nothing(self):
        self.allow("T004")
        self.go()
        self.assertEqual(self.item("T004")["state"], "accepted")
        rc, out = self.run_cli("allow", "T004", "--review", "--yes")
        self.assertEqual(rc, 1)
        self.assertEqual(self.item("T004").get("assurance"), "R0")

    def test_adoption_guard_when_r2_without_passing_review_state(self):
        self.allow("T004")
        self.go()
        t = self.item("T004")
        t["assurance"] = "R2"
        self.bl.save_item(t)
        with self.assertRaises(Exception) as cm:
            self.reviser().adopt("T004")
        self.assertIn("レビュー", str(cm.exception))
        self.assertNotEqual(self.item("T004")["state"], "adopted")


if __name__ == "__main__":
    unittest.main()
