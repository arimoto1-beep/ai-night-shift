"""G4（誤った中断理由の記録）と、それに直接関係する G5（根拠が不十分なときに利用上限と断定しない表示）。Fake・台本つきの応答のみ。実 AI は使わない。
停止の扱い（保存して止まる・再開できる・保留にする保護・HALT）は変えていない。変えたのは、記録する中断の種類と、理由の文言だけ。"""
import unittest

from ai_night_shift import night
from ai_night_shift.ai import Result
from ai_night_shift.fsutil import append_event, read_events
from ai_night_shift.ledger import BudgetStop, Halt, QuotaPause, ResponseFailure
from ai_night_shift.run import RunStore
from tests.test_s4 import Base
from tests.test_s6 import Adapter, rle
from tests.test_s6_night import N, ok


class Interruption(Base):
    def interrupted(self, result, **pol):
        self.allow("T002")
        r = self.runner([result], **pol)
        with self.assertRaises(BudgetStop) as c:
            r.run_item("T002")
        rec = RunStore(self.data).all()[0]
        ev = [e for e in read_events(self.data) if e["event"] == "run_interrupted"]
        return c.exception, rec, ev

    def test_response_failure_is_recorded_as_unknown_not_as_budget(self):
        for res in (Result("error", "", stop_reason="timeout"), Result("error", "", stop_reason="結果が得られません")):
            with self.subTest(res.stop_reason):
                self.setUp()
                e, rec, ev = self.interrupted(res)
                self.assertIsInstance(e, ResponseFailure)
                self.assertIsInstance(e, BudgetStop)                        # 既存の停止の扱い（保存して止まる）は変わらない
                self.assertEqual(rec["interrupted"]["category"], "unknown")
                self.assertEqual(ev[-1]["category"], "unknown")
                self.assertIn("原因は特定できていません", rec["interrupted"]["reason"])
                self.assertNotIn("上限", rec["interrupted"]["reason"].replace("利用上限・認証・安全停止の判定には当たりませんでした", ""))
                self.assertEqual(self.item("T002")["state"], "ready")        # 完了扱いにしない。再開できる
                self.assertEqual(len(self.adapter.calls), 1)

    def test_internal_budget_stop_is_still_budget(self):
        e, rec, ev = self.interrupted(Result("ok", "{}"), max_calls_per_run=0)
        self.assertNotIsInstance(e, ResponseFailure)
        self.assertEqual(rec["interrupted"]["category"], "budget")
        self.assertEqual(ev[-1]["category"], "budget")

    def test_quota_and_halt_categories_are_unchanged(self):
        e, rec, ev = self.interrupted(Result("limit"))
        self.assertIsInstance(e, QuotaPause)
        self.assertEqual(rec["interrupted"]["category"], "quota")
        self.setUp()
        e, rec, ev = self.interrupted(Result("auth"))
        self.assertIsInstance(e, Halt)
        self.assertEqual(rec["interrupted"]["category"], "halt")

    def test_resume_after_response_failure_continues_without_marking_done(self):
        self.interrupted(Result("error", "", stop_reason="timeout"))
        self.assertEqual(RunStore(self.data).all()[0].get("outcome"), None)    # 未完了の記録のまま
        self.assertEqual(self.runner().resumable(), ["T002"])


class LimitWording(Base):
    """利用上限と断定しない（止める判断は変えない）。"""

    def reason(self, result):
        self.allow("T002")
        r = self.runner([result])
        with self.assertRaises(QuotaPause) as c:
            r.run_item("T002")
        return c.exception

    def test_reason_does_not_assert_without_basis(self):
        for basis, must in (("signal_rejected", "拒否"), ("text_match", "文言"), ("", "根拠の種類は記録されていません")):
            with self.subTest(basis):
                self.setUp()
                e = self.reason(Result("limit", basis=basis))
                self.assertIn("原因は確認できていません", e.reason)
                self.assertIn(must, e.reason)
                self.assertNotIn("に達しました", e.reason)
                self.assertEqual(e.scope, "limit")                         # 一時停止（人間の解除は要らない）として扱うのは同じ


class AdapterBasis(unittest.TestCase):
    setUp = Adapter.setUp
    call = Adapter.call

    def test_rejected_signal_is_the_strong_basis(self):
        r = self.call({"events": [rle(status="rejected")], "res": {"is_error": True, "result": "something"}, "rc": 1})
        self.assertEqual((r.status, r.basis), ("limit", "signal_rejected"))
        r = self.call({"events": [rle(status="rejected")], "res": {"is_error": True, "result": "Usage limit reached"}, "rc": 1})
        self.assertEqual((r.status, r.basis), ("limit", "signal_rejected"))

    def test_text_only_is_the_weak_basis(self):
        r = self.call({"events": [rle()], "res": {"is_error": True, "result": "Usage limit reached"}, "rc": 1})
        self.assertEqual((r.status, r.basis), ("limit", "text_match"))

    def test_plain_error_has_no_limit_basis(self):
        r = self.call({"events": [rle()], "res": {"is_error": True, "result": "boom"}, "rc": 1})
        self.assertEqual((r.status, r.basis), ("error", ""))
        self.assertEqual(self.call({"events": [rle()]}).basis, "")


class Night(N):
    def test_response_failure_pauses_the_session_with_its_own_code_and_no_halt(self):
        self.allow("T002")
        rec = self.tick([Result("error", "", stop_reason="timeout")])
        self.assertEqual((rec["stop"]["kind"], rec["stop"]["code"]), ("pause", "response_failure"))
        self.assertIn("原因は特定できていません", rec["stop"]["reason"])
        self.assertIsNone(night.halt_state(self.data))                      # 停止の扱いは budget と同じ（HALT にしない）
        self.assertEqual(self.item("T002")["state"], "ready")

    def test_internal_budget_pause_keeps_its_code(self):
        self.allow("T002")
        rec = self.tick([ok()], max_calls_per_run=0)
        self.assertEqual((rec["stop"]["kind"], rec["stop"]["code"]), ("pause", "budget"))

    def test_protection_against_repeated_interruptions_is_kept_for_unknown_cause_without_calling_it_a_limit(self):
        self.allow("T002")
        for _ in range(2):
            append_event(self.data, "run_interrupted", id="R9", item="T002", category="unknown")
        rec = self.tick([ok(), Result("ok", "{}")], clock=False)
        it = self.item("T002")
        self.assertEqual(it["state"], "held")                                # 保留にする保護は、原因を問わず維持
        self.assertEqual(it["hold"]["category"], "unknown")
        self.assertIn("原因不明", it["hold"]["reason"])
        self.assertNotIn("上限での中断", it["hold"]["reason"])

    def test_mixed_interruptions_report_both_counts_and_budget_only_keeps_the_old_wording(self):
        self.allow("T002", "T003")
        append_event(self.data, "run_interrupted", id="R9", item="T002", category="budget")
        append_event(self.data, "run_interrupted", id="R9", item="T002", category="unknown")
        for _ in range(2):
            append_event(self.data, "run_interrupted", id="R9", item="T003", category="budget")
        self.tick([ok(), Result("ok", "{}")], clock=False)
        h2, h3 = self.item("T002")["hold"], self.item("T003")["hold"]
        self.assertIn("内部の上限 1 回", h2["reason"])
        self.assertIn("原因不明の中断 1 回", h2["reason"])
        self.assertEqual(h3["category"], "budget")
        self.assertIn("上限での中断が許可後 24 時間で 2 回", h3["reason"])

    def test_quota_interruptions_are_still_not_counted(self):
        self.allow("T002")
        for _ in range(3):
            append_event(self.data, "run_interrupted", id="R9", item="T002", category="quota")
        self.tick([ok(), Result("ok", "{}")], clock=False)
        self.assertNotEqual(self.item("T002")["state"], "held")
