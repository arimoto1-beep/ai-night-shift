"""S6-1（利用枠の信号とゲート）：Fake と機械検査。実 AI は使わない。
区別：一時的な利用上限（QuotaPause。枠の回復で続けられる）と、人間が解除すべき停止（Halt）。取れない・古い・単位が未確認の信号は、余裕ありとして扱わない。"""
import json
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timezone
from pathlib import Path

from ai_night_shift.ai import FakeAdapter, Request, Result
from ai_night_shift.claudecode import ClaudeCodeAdapter, parse_quota
from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Halt, Ledger, QuotaPause, clean_quota
from tests.test_s4 import Base

NOW = 1_800_000_000.0
H = 3600.0


def q(five=None, week=None, r5=NOW + 3 * H, r7=NOW + 3 * 86400, overage=False, statuses=("allowed",)):
    w = {}
    if five is not None:
        w["five_hour"] = {"utilization": five, "resets_at": r5}
    if week is not None:
        w["seven_day"] = {"utilization": week, "resets_at": r7}
    return {"statuses": list(statuses), "overage_in_use": overage, "windows": w}


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return datetime.fromtimestamp(self.t, tz=timezone.utc)


class LedgerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.led = Ledger(Path(self.tmp.name), now=self.clock)
        self.pol = dict(DEFAULT_POLICY, quota_unit="fraction")

    def observe(self, quota, advance=0):
        self.clock.t += advance
        cid = self.led.intent("haiku", "run", 10, "r1")
        self.led.result(cid, "ok", {}, "haiku", quota=quota)

    def gate(self, **kw):
        return self.led.gate(self.pol, "r2", 10, "haiku", **kw)


class CleanQuota(unittest.TestCase):
    def test_only_whitelisted_numbers_are_kept(self):
        raw = {"statuses": ["allowed"], "overage_in_use": True, "email": "x@example.com", "org": "o",
               "windows": {"five_hour": {"utilization": 0.4, "resets_at": NOW, "account": "a"}, "other": {"utilization": 1}}}
        c = clean_quota(raw)
        self.assertEqual(set(c), {"statuses", "overage_in_use", "windows"})
        self.assertEqual(set(c["windows"]), {"five_hour"})
        self.assertEqual(set(c["windows"]["five_hour"]), {"utilization", "resets_at"})
        self.assertNotIn("example.com", json.dumps(c))

    def test_implausible_values_become_unknown_not_zero(self):
        c = clean_quota({"windows": {"five_hour": {"utilization": "0.5", "resets_at": 12345},
                                     "seven_day": {"utilization": True, "resets_at": 1.8e12}}})
        for name in ("five_hour", "seven_day"):
            self.assertIsNone(c["windows"][name]["utilization"])
            self.assertIsNone(c["windows"][name]["resets_at"])

    def test_non_dict_is_none(self):
        self.assertIsNone(clean_quota(None))
        self.assertIsNone(clean_quota("x"))


class Gate(LedgerBase):
    def test_default_policy_changes_nothing_for_attended_use(self):
        self.pol = dict(DEFAULT_POLICY)
        self.assertTrue(self.gate().startswith("unknown:"))      # 欠測として記録する。止めない

    def test_unit_unconfirmed_is_unknown_even_with_a_signal(self):
        self.pol = dict(DEFAULT_POLICY, quota_five_hour_stop_at=0.5)
        self.observe(q(five=0.99))
        self.assertTrue(self.gate().startswith("unknown:"))       # 単位が未確認なら、0.99 を使わない
        with self.assertRaises(Halt) as c:
            self.gate(unattended=True)
        self.assertEqual(c.exception.code, "quota_unknown")

    def test_unattended_without_signal_halts(self):
        with self.assertRaises(Halt) as c:
            self.gate(unattended=True)
        self.assertEqual(c.exception.code, "quota_unknown")
        self.assertIsInstance(c.exception, BudgetStop)

    def test_attended_without_signal_continues_with_internal_limits(self):
        self.assertTrue(self.gate().startswith("unknown:"))

    def test_five_hour_pause_has_resume_time(self):
        self.pol["quota_five_hour_stop_at"] = 0.6
        self.observe(q(five=0.7, week=0.1, r5=NOW + 2 * H))
        with self.assertRaises(QuotaPause) as c:
            self.gate()
        self.assertEqual(c.exception.scope, "five_hour")
        self.assertEqual(c.exception.until, NOW + 2 * H + 120)
        self.assertNotIsInstance(c.exception, Halt)

    def test_below_limits_is_ok(self):
        self.pol.update(quota_five_hour_stop_at=0.6, quota_week_ceiling=0.7)
        self.observe(q(five=0.3, week=0.2))
        self.assertEqual(self.gate(unattended=True), "ok")

    def test_week_ceiling(self):
        self.pol["quota_week_ceiling"] = 0.7
        self.observe(q(five=0.1, week=0.75, r7=NOW + 86400))
        with self.assertRaises(QuotaPause) as c:
            self.gate()
        self.assertEqual(c.exception.scope, "seven_day")
        self.assertEqual(c.exception.until, NOW + 86400 + 120)

    def test_percent_unit_is_normalized(self):
        self.pol.update(quota_unit="percent", quota_five_hour_stop_at=0.6)
        self.observe(q(five=57.0, week=5.0))
        self.assertEqual(self.gate(), "ok")
        self.observe(q(five=61.0, week=5.0), advance=10)
        with self.assertRaises(QuotaPause):
            self.gate()

    def test_margin_is_added_to_the_signal_before_comparing_with_a_ceiling(self):
        self.pol.update(quota_five_hour_stop_at=0.6)
        self.observe(q(five=0.57, week=0.1))
        self.assertEqual(self.gate(), "ok")                   # 0.57 ＋ 0.02 ＜ 0.6
        self.observe(q(five=0.59, week=0.1), advance=10)
        with self.assertRaises(QuotaPause):                   # 0.59 ＋ 0.02 ≧ 0.6（信号だけなら通る値でも、余裕を足すと止まる）
            self.gate()
        self.pol["quota_signal_margin"] = 0.0
        self.assertEqual(self.gate(), "ok")

    def test_out_of_range_is_unknown(self):
        self.pol["quota_five_hour_stop_at"] = 0.6
        self.observe(q(five=61.0, week=0.1))           # fraction なのに 61（単位の取り違えの疑い）
        self.assertTrue(self.gate().startswith("unknown:"))
        with self.assertRaises(Halt):
            self.gate(unattended=True)

    def test_stale_signal_is_unknown(self):
        self.pol["quota_five_hour_stop_at"] = 0.6
        self.observe(q(five=0.1, week=0.1))
        self.clock.t += 901
        self.assertTrue(self.gate().startswith("unknown:"))
        with self.assertRaises(Halt):
            self.gate(unattended=True)

    def test_window_reset_invalidates_signal(self):
        self.observe(q(five=0.9, week=0.1, r5=NOW + 60))
        self.clock.t += 120                                  # リセット後。0.9 のままだと信じない
        kind, why, _ = self.led.window_state(self.pol, "five_hour", self.clock().timestamp())
        self.assertEqual(kind, "unknown")

    def test_missing_window_is_unknown(self):
        self.pol["quota_week_ceiling"] = 0.7
        self.observe(q(five=0.1))                            # 週間枠の信号がない
        self.assertTrue(self.gate().startswith("unknown:"))

    def test_overage_halts_even_when_other_values_look_fine(self):
        self.observe(q(five=0.1, week=0.1, overage=True))
        with self.assertRaises(Halt) as c:
            self.gate()
        self.assertEqual(c.exception.code, "overage")

    def test_week_call_cap_is_a_pause_and_default_is_off(self):
        self.pol["max_calls_per_week"] = 2
        self.observe(q(five=0.1, week=0.1))
        self.observe(q(five=0.1, week=0.1), advance=5)
        with self.assertRaises(QuotaPause) as c:
            self.gate()
        self.assertEqual(c.exception.scope, "internal_week")
        self.assertIsNone(DEFAULT_POLICY["max_calls_per_week"])


class OwnWeek(LedgerBase):
    def test_sums_small_gaps_and_counts_unattributed(self):
        self.observe(q(five=0.1, week=0.10))                 # 直前の観測なし：増分に数えない
        self.observe(q(five=0.1, week=0.12), advance=60)     # +0.02
        self.observe(q(five=0.1, week=0.13), advance=60)     # +0.01
        self.observe(q(five=0.1, week=0.20), advance=3000)   # 間隔が長い：人間の利用が混ざりうるので数えない
        own = self.led.own_week(self.pol, self.clock().timestamp())
        self.assertAlmostEqual(own["raw"], 0.03, places=6)             # 補正前の観測差分
        self.assertAlmostEqual(own["share"], 0.04, places=6)           # ＋ 区間 1 個 × 補正 0.01（安全側の推定）
        self.assertEqual(own["chains"], 1)
        self.assertEqual(own["unattributed_calls"], 2)

    def test_gate_stops_at_own_share(self):
        self.pol["quota_own_week_share"] = 0.05
        self.observe(q(five=0.1, week=0.10))
        self.observe(q(five=0.1, week=0.13), advance=60)
        self.assertEqual(self.gate(), "ok")
        self.observe(q(five=0.1, week=0.16), advance=60)
        with self.assertRaises(QuotaPause) as c:
            self.gate()
        self.assertEqual(c.exception.scope, "own_week")

    def test_new_week_window_restarts_the_sum(self):
        self.observe(q(week=0.5, r7=NOW + 100))
        self.observe(q(week=0.9, r7=NOW + 100), advance=30)
        self.observe(q(week=0.01, r7=NOW + 7 * 86400), advance=200)   # 週がリセットされた
        self.observe(q(week=0.02, r7=NOW + 7 * 86400), advance=30)
        own = self.led.own_week(self.pol, self.clock().timestamp())
        self.assertAlmostEqual(own["raw"], 0.01, places=6)            # 先週の分（0.4）は数えない
        self.assertAlmostEqual(own["share"], 0.02, places=6)

    def test_zero_increment_is_not_zero_consumption(self):
        self.observe(q(week=0.50))
        self.observe(q(week=0.50), advance=30)       # 画面の最小単位より小さい消費は、差が 0 に見えうる
        own = self.led.own_week(self.pol, self.clock().timestamp())
        self.assertEqual(own["raw"], 0.0)
        self.assertAlmostEqual(own["share"], 0.01, places=6)          # 消費ゼロとは判断しない

    def test_each_separate_chain_adds_one_correction(self):
        self.observe(q(week=0.50))
        self.observe(q(week=0.51), advance=30)
        self.observe(q(week=0.52), advance=3000)     # 観測の欠落（長い間隔）：ここで区間が切れる
        self.observe(q(week=0.53), advance=30)
        own = self.led.own_week(self.pol, self.clock().timestamp())
        self.assertEqual(own["chains"], 2)
        self.assertAlmostEqual(own["raw"], 0.02, places=6)
        self.assertAlmostEqual(own["share"], 0.04, places=6)

    def test_unit_unknown_gives_none(self):
        self.pol["quota_unit"] = None
        self.assertIsNone(self.led.own_week(self.pol))


STUB = textwrap.dedent('''
    import json, os, sys
    here = os.path.dirname(os.path.abspath(__file__))
    sc = json.load(open(os.path.join(here, "scenario.json")))
    sys.stdin.buffer.read()
    print(json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [], "model": "claude-haiku-x", "apiKeySource": "none"}))
    for e in sc.get("events", []):
        print(json.dumps(e))
    res = {"type": "result", "subtype": "success", "is_error": False, "result": "{}", "usage": {"input_tokens": 1, "output_tokens": 1},
           "total_cost_usd": 0.001, "modelUsage": {"claude-haiku-x": {}}}
    res.update(sc.get("res", {}))
    print(json.dumps(res))
    sys.exit(sc.get("rc", 0))
''')


def rle(status="allowed", overage=False, five=0.2, week=0.1):
    return {"type": "rate_limit_event", "rate_limit_info": {
        "status": status, "isUsingOverage": overage, "email": "x@example.com",
        "unifiedWindows": {"five_hour": {"utilization": five, "resetsAt": NOW + 100}, "seven_day": {"utilization": week, "resetsAt": NOW + 200}}}}


class Adapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "stub.py").write_text(STUB, encoding="utf-8")

    def call(self, sc):
        (self.dir / "scenario.json").write_text(json.dumps(sc), encoding="utf-8")
        return ClaudeCodeAdapter(exe=[sys.executable, str(self.dir / "stub.py")]).invoke(Request("haiku", "check", "x"))

    def test_signal_is_taken_from_the_stream(self):
        r = self.call({"events": [rle()]})
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.quota["windows"]["five_hour"], {"utilization": 0.2, "resets_at": NOW + 100})
        self.assertFalse(r.quota["overage_in_use"])
        self.assertNotIn("example.com", json.dumps(r.quota))

    def test_no_event_means_no_signal_not_zero(self):
        self.assertIsNone(self.call({}).quota)

    def test_overage_flag_is_carried(self):
        self.assertTrue(self.call({"events": [rle(overage=True)]}).quota["overage_in_use"])

    def test_rejected_error_is_a_limit(self):
        r = self.call({"events": [rle(status="rejected")], "res": {"is_error": True, "result": "something"}, "rc": 1})
        self.assertEqual(r.status, "limit")
        self.assertEqual(r.quota["statuses"], ["rejected"])

    def test_parse_quota_ignores_malformed_events(self):
        self.assertIsNone(parse_quota([{"type": "rate_limit_event", "rate_limit_info": "x"}, "x", {"type": "assistant"}]))


class Stops(Base):
    """Organizer.call の停止の区別。Halt も QuotaPause も BudgetStop なので、既存の呼び出し元の扱いは変わらない。"""

    def run_one(self, result, **pol):
        self.allow("T002")
        r = self.runner([result], **pol)
        with self.assertRaises(BudgetStop) as c:
            r.run_item("T002")
        return r, c.exception

    def test_overage_is_halt_and_discards_the_result(self):
        _, e = self.run_one(Result("ok", "{}", quota=q(five=0.1, week=0.1, overage=True)))
        self.assertIsInstance(e, Halt)
        self.assertEqual(e.code, "overage")
        run = json.loads((self.data / "runs" / "R001.json").read_text(encoding="utf-8"))
        self.assertEqual(run["interrupted"]["category"], "halt")
        self.assertIsNone(run.get("result"))
        self.assertEqual(self.item("T002")["state"], "ready")          # 状態は元に戻り、再開できる（再開するかは Halt の解除次第）

    def test_auth_is_halt(self):
        _, e = self.run_one(Result("auth"))
        self.assertIsInstance(e, Halt)
        self.assertEqual(e.code, "auth")

    def test_limit_is_quota_pause_not_halt(self):
        _, e = self.run_one(Result("limit"))
        self.assertIsInstance(e, QuotaPause)
        self.assertNotIsInstance(e, Halt)
        run = json.loads((self.data / "runs" / "R001.json").read_text(encoding="utf-8"))
        self.assertEqual(run["interrupted"]["category"], "quota")

    def test_safety_stays_halt_and_safety_category(self):
        _, e = self.run_one(Result("safety", text="ツールが無効化されていません"))
        self.assertIsInstance(e, Halt)
        run = json.loads((self.data / "runs" / "R001.json").read_text(encoding="utf-8"))
        self.assertEqual(run["interrupted"]["category"], "safety")

    def test_plain_error_is_not_halt(self):
        _, e = self.run_one(Result("error"))
        self.assertNotIsInstance(e, Halt)

    def test_run_all_stops_the_whole_run_on_halt_and_on_quota(self):
        for res in (Result("auth"), Result("limit")):
            self.allow("T002", "T003")
            r = self.runner([res])
            log = r.run_all(["T002", "T003"])
            self.assertEqual(len(r.adapter.calls), 1)                 # 次の仕事へ進まない
            self.assertTrue(any("停止しました" in x for x in log))

    def test_signal_is_recorded_in_the_ledger_without_account_info(self):
        self.allow("T002")
        r = self.runner([Result("ok", "{}", quota=dict(q(five=0.2, week=0.3), email="x@example.com"))])
        try:
            r.run_item("T002")
        except BudgetStop:
            pass
        recs = [x for x in Ledger_records(self.data) if x.get("quota")]
        self.assertTrue(recs)
        self.assertNotIn("example.com", json.dumps(recs))

    def test_unattended_runner_halts_before_the_first_call_without_signal(self):
        self.pm.grant([self.bl.get_item("T002")], [], night=True)
        r = self.runner([])
        r.unattended = True
        with self.assertRaises(Halt) as c:
            r.run_item("T002")
        self.assertEqual(c.exception.code, "quota_unknown")
        self.assertEqual(r.adapter.calls, [])                          # AI を呼んでいない（確認のためだけの呼び出しもしない）

    def test_quota_state_is_recorded_as_missing_value_on_attended_calls(self):
        self.allow("T002")
        r = self.runner([Result("limit")])
        with self.assertRaises(BudgetStop):
            r.run_item("T002")
        intents = [x for x in Ledger_records(self.data) if x["type"] == "intent"]
        self.assertTrue(intents[0]["quota_state"].startswith("unknown:"))


def Ledger_records(data):
    return Ledger(data).records()


if __name__ == "__main__":
    unittest.main()
