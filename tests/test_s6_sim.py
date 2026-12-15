"""S6-5 後の利用枠管理（余裕・補正・警告・状態名・古い信号）と、S6-6：障害注入と模擬の 1 週間。Fake のみ。実 AI は使わない。"""
import unittest
from unittest import mock

from ai_night_shift import cli, fsutil, night
from ai_night_shift.ai import Result
from ai_night_shift.claudecode import parse_quota
from ai_night_shift.ledger import Ledger, QuotaPause, clean_quota
from tests.test_s4 import done
from tests.test_s6 import NOW, H, q
from tests.test_s6_night import N, ok, ok4


class Names(unittest.TestCase):
    def info(self, **over):
        i = {"status": "allowed_warning", "isUsingOverage": False, "overageStatus": "rejected", "rateLimitType": "seven_day",
             "overageDisabledReason": "org_level_disabled", "unifiedWindows": {}}
        i.update(over)
        return {"type": "rate_limit_event", "rate_limit_info": i}

    def test_only_confirmed_values_are_kept(self):
        c = clean_quota(parse_quota([self.info()]))
        self.assertEqual(c["statuses"], ["allowed_warning"])                  # 確認済みの値だけ
        self.assertEqual(c["names"], {"overage_status": ["unknown"], "rate_limit_type": ["unknown"], "overage_disabled_reason": ["unknown"]})   # 未確認は unknown

    def test_unknown_shapes_become_unknown_and_nothing_else_is_kept(self):
        c = clean_quota(parse_quota([self.info(status="User@Example.com", overageStatus="a long sentence with spaces",
                                               rateLimitType="0123456789-abcdef-uuid", overageDisabledReason=None, accountUuid="ZZZ-SECRET")]))
        self.assertEqual(c["statuses"], ["unknown"])
        self.assertEqual(c["names"]["overage_status"], ["unknown"])
        self.assertEqual(c["names"]["rate_limit_type"], ["unknown"])
        self.assertEqual(c["names"]["overage_disabled_reason"], ["unknown"])
        self.assertNotIn("ZZZ-SECRET", repr(c))
        self.assertNotIn("example", repr(c).lower())

    def test_unconfirmed_candidates_are_unknown(self):
        for st in ("allowed", "rejected", "allowed_warningx", "Allowed_Warning"):
            self.assertEqual(clean_quota(parse_quota([self.info(status=st)]))["statuses"], ["unknown"], st)

    def test_names_do_not_change_decisions(self):
        a = clean_quota(parse_quota([self.info(rateLimitType="x", overageStatus="y")]))
        b = clean_quota(parse_quota([self.info(rateLimitType="seven_day", overageStatus="rejected")]))
        self.assertEqual(a["windows"], b["windows"])
        self.assertEqual(a["overage_in_use"], b["overage_in_use"])


class Warning_(N):
    def prime(self, **kw):
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(**kw))

    def test_unattended_pauses_in_warning_until_all_windows_reset_and_calls_nothing(self):
        self.allow("T002")
        self.prime(five=0.5, week=0.5, r5=NOW + 2 * H, statuses=("allowed_warning",))
        self.clock.t += 3600                                         # 毎時の起動：信号は古い。それでも止める方向には使う
        rec = self.tick([ok()], unattended=True)
        self.assertEqual(rec["stop"]["kind"], "pause")
        self.assertEqual(self.calls(), 0)
        self.assertEqual(rec["stop"]["until"], NOW + 3 * 86400 + 120)      # 原因の枠が分からないので、すべての枠のリセットの後
        self.assertIsNone(night.halt_state(self.data))              # HALT ではない（リセット後に自動で次へ）

    def test_attended_continues_and_records_the_state(self):
        self.allow("T002")
        self.prime(five=0.5, week=0.5, statuses=("allowed_warning",))
        rec = self.tick([ok()])
        self.assertEqual(rec["stop"]["kind"], "done")
        self.assertEqual(self.calls(), 1)

    def test_unknown_status_names_are_not_used_for_decisions(self):
        self.allow("T002")
        self.prime(five=0.5, week=0.5, statuses=("something_new",))
        self.assertEqual(self.tick([ok()], unattended=True)["stop"]["kind"], "done")

    def test_one_window_reset_does_not_resolve_the_warning(self):
        self.allow("T002")
        self.prime(five=0.5, week=0.5, r5=NOW + 2 * H, r7=NOW + 3 * 86400, statuses=("allowed_warning",))
        self.clock.t += 5 * H                                        # 5 時間枠はリセット済み。週間枠はまだ
        rec = self.tick([ok()], unattended=True)
        self.assertEqual(rec["stop"]["kind"], "pause")
        self.assertEqual(self.calls(), 0)

    def test_after_the_reset_the_pause_ends(self):
        self.allow("T002")
        self.prime(five=0.5, week=0.5, r5=NOW + 2 * H, r7=NOW + 3 * H, statuses=("allowed_warning",))
        self.clock.t += 4 * H                                        # 両方の枠がリセット済み：警告の根拠がなくなる（信号は「不明」→初回の呼び出しの規則）
        self.assertEqual(self.tick([ok(quota=q(five=0.1, week=0.1, r5=NOW + 9 * H, r7=NOW + 9 * 86400))], unattended=True)["stop"]["kind"], "done")


class Rearm(N):
    """初回呼び出しの枠を戻す条件（毎回の起動で、利用枠が不明な状態から最大 1 回の呼び出しを許す仕組み）。"""

    def one_tick(self, **sig):
        self.allow("T002") if self.bl.get_item("T002")["state"] != "accepted" else None
        base = dict(five=0.1, week=0.1, r5=self.clock.t + 4 * H, r7=NOW + 30 * 86400)
        base.update(sig)
        return self.tick([ok(quota=q(**base))], unattended=True, **{k: v for k, v in self._pol.items()})

    def setUp(self):
        super().setUp()
        self._pol = {}

    def grant_used(self):
        return night.FirstCallGrant(self.data).used()

    def test_rearmed_after_a_normal_call_so_the_next_stale_start_may_call_once(self):
        self.one_tick()
        self.assertFalse(self.grant_used())

    def test_not_rearmed_in_warning(self):
        self.one_tick(statuses=("allowed_warning",))
        self.assertTrue(self.grant_used())

    def test_not_rearmed_when_a_ceiling_is_reached_after_the_call(self):
        self._pol = {"quota_week_ceiling": 0.5}
        self.one_tick(week=0.49)                                     # 0.49 ＋ 余裕 0.02 ≧ 0.5
        self.assertTrue(self.grant_used())

    def test_not_rearmed_without_a_usable_signal_and_halts(self):
        self.allow("T002")
        rec = self.tick([ok()], unattended=True)                     # 信号なし
        self.assertEqual(rec["stop"]["code"], "first_call_no_signal")
        self.assertTrue(self.grant_used())

    def test_not_rearmed_with_overage_or_while_halted(self):
        rec = self.one_tick(overage=True)
        self.assertEqual(rec["stop"]["code"], "overage")
        self.assertTrue(self.grant_used())
        self.assertEqual(self.tick([ok()], unattended=True)["stop"]["code"], "halt")   # HALT は枠が戻らないまま続く

    def test_not_rearmed_when_stop_is_requested(self):
        self.allow("T002")
        (self.data / "STOP").write_text("stop")
        self.tick([ok()], unattended=True)
        self.assertFalse(self.grant_used())                          # 呼び出しがなければ、枠は使われない

    def test_not_rearmed_without_a_real_call(self):
        rec = self.tick([ok()], unattended=True)                     # 許可された仕事がない
        self.assertEqual(rec["stop"]["code"], "no_work")
        self.assertFalse(self.grant_used())

    def test_second_stale_start_is_allowed_once_more(self):
        self.one_tick(week=0.30)
        self.clock.t += 3 * H                                        # 次の起動：信号は古い。枠が戻っているので、もう 1 回だけ呼べる
        self.allow("T004")
        rec = self.tick([Result("ok", done(("C1",), glob=[("T001", "C1")]), model="fake", quota=q(five=0.1, week=0.31, r5=self.clock.t + 4 * H, r7=NOW + 30 * 86400))],
                        unattended=True, quota_week_ceiling=0.9)
        self.assertEqual(rec["stop"]["kind"], "done")
        self.assertEqual(self.calls(), 1)

    def test_a_rearmed_grant_does_not_bypass_a_stale_value_at_the_ceiling(self):
        self._pol = {"quota_week_ceiling": 0.9}
        self.one_tick(week=0.95)                                     # 最初の 1 回は信号が不明で呼べる。呼び出しの後の値が天井以上なので、枠は戻らない
        self.assertTrue(self.grant_used())
        self.clock.t += 3 * H
        self.allow("T004")
        rec = self.tick([ok4()], unattended=True, quota_week_ceiling=0.9)
        self.assertEqual(rec["stop"]["kind"], "pause")               # 古い値（0.95）が天井以上：枠の有無にかかわらず止まる
        self.assertEqual(self.calls(), 0)


class StaleHigh(N):
    def test_stale_value_at_or_above_the_ceiling_still_stops(self):
        self.allow("T002")
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.1, week=0.90, r7=NOW + 3 * 86400))
        self.clock.t += 3 * H
        rec = self.tick([ok()], unattended=True, quota_week_ceiling=0.9)
        self.assertEqual(rec["stop"]["kind"], "pause")
        self.assertEqual(self.calls(), 0)

    def test_margin_is_applied_to_stale_values_too(self):
        self.allow("T002")
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.1, week=0.89, r7=NOW + 3 * 86400))     # 0.89 ＋ 余裕 0.02 ≧ 0.9
        self.clock.t += 3 * H
        self.assertEqual(self.tick([ok()], unattended=True, quota_week_ceiling=0.9)["stop"]["kind"], "pause")
        self.assertEqual(self.calls(), 0)

    def test_stale_low_value_is_not_treated_as_slack(self):
        self.allow("T002")
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.1, week=0.10))
        self.clock.t += 3 * H
        st = led.quota_check(dict(self.policy, quota_week_ceiling=0.9), unattended=False, now=self.clock.t)
        self.assertTrue(st.startswith("unknown:"))                   # 古い低い値は「余裕あり」ではなく「不明」


class EnablementMargin(N):
    def test_smaller_margin_is_clamped_to_the_enablement_value(self):
        rec = self.enable()
        self.assertEqual(rec["signal_margin"], 0.02)
        pol, clamped = night.effective_policy(dict(self.policy, quota_signal_margin=0.0), rec)
        self.assertEqual(pol["quota_signal_margin"], 0.02)
        self.assertIn("quota_signal_margin", clamped)
        pol, clamped = night.effective_policy(dict(self.policy, quota_signal_margin=0.05), rec)
        self.assertEqual(pol["quota_signal_margin"], 0.05)           # 大きくするのは自由
        self.assertNotIn("quota_signal_margin", clamped)


class MockWeek(N):
    """S6-6：毎時の起動を 7 日分（168 回）、模擬の時計と台本どおりの信号で再現する。AI は呼ばない（Fake）。"""

    def setUp(self):
        super().setUp()
        for n in range(5, 25):                                      # 夜勤の許可を付ける仕事を増やす（text_only・完了条件 1 つ）
            iid = self.bl.new_item_id()
            self.bl.save_item({"id": iid, "title": f"模擬の仕事{n}", "purpose": "模擬", "kind": "investigate", "state": "ready", "needs": "text_only",
                               "criteria": [{"id": "C1", "text": "調べる", "fragments": [{"id": "E#1", "entry": "E", "text": "もとの言葉"}]}],
                               "sources": ["E"], "depends_on": [], "relates_to": [], "rev": 1, "assurance": "R0"})
        self.ids = [i["id"] for i in self.bl.items() if i["id"] not in ("T001", "T002", "T003", "T004")]
        self.total = 0

    def okq(self, five=0.2, week=0.3, statuses=("allowed",), overage=False, r5=None, r7=None):
        """呼び出しの時点の時計に合わせた信号を返す（リセット時刻が過ぎないように）"""
        def make(req):
            return Result("ok", done(("C1",), glob=[("T001", "C1")]), model="fake",
                          quota=q(five=five, week=week, r5=r5 or self.clock.t + 4 * H, r7=r7 or NOW + 30 * 86400, statuses=statuses, overage=overage))
        return make

    def hourly(self, hours, responses=(), **kw):
        """毎時の起動を hours 回。戻り値：[(停止の種類, 理由の符号, ここまでの呼び出しの合計)]"""
        out, resp = [], list(responses)
        for _ in range(hours):
            rec = self.tick(resp, unattended=True, **kw)
            self.total += self.calls()
            out.append((rec["stop"]["kind"], rec["stop"].get("code"), self.total))
            resp = list(self.adapter.responses)
            self.clock.t += 3600
        return out

    def test_a_simulated_week(self):
        stop = self.data / "STOP"
        wk = NOW + 6.5 * 86400                                        # 週間枠のリセットは 6 日と 12 時間後
        sig = lambda w, **kw: self.okq(week=w, r7=wk, **kw)
        # 1 日目：3 件を夜勤に許可。信号は週間 0.30 台。すべて終わり、残りの時間は何もしない
        self.allow(*self.ids[:3])
        r = self.hourly(24, [sig(0.30 + 0.01 * k, five=0.1) for k in range(3)], quota_week_ceiling=0.9, quota_five_hour_stop_at=0.8)
        self.assertEqual(r[-1][2], 3)
        self.assertEqual([x[0] for x in r[1:]], ["idle"] * 23)
        self.assertEqual([self.bl.get_item(i)["state"] for i in self.ids[:3]], ["accepted"] * 3)
        # 2 日目：追加利用の兆候 → HALT。夜通し何も呼ばない
        self.allow(*self.ids[3:6])
        self.hourly(1, [sig(0.45, overage=True)], quota_week_ceiling=0.9)
        self.assertEqual(night.halt_state(self.data)["code"], "overage")
        n = self.total
        r = self.hourly(23, [sig(0.46)] * 3)
        self.assertEqual(self.total, n)                               # HALT の間は 0 回（枠が回復する時間が経っても、自動では再開しない）
        self.assertTrue(all(code == "halt" for _, code, _ in r))
        # 3 日目：人間が確認して解除（理由つき）。そのあと再開
        night.clear_halt(self.data, "アカウントの追加利用の設定がOFFであることを確認した", True)     # 初回呼び出しの枠は、人間が明示したときだけ戻る
        self.hourly(3, [sig(0.47)] * 3, quota_week_ceiling=0.9)
        self.assertGreater(self.total, n)
        # 4 日目：人間の停止の依頼（STOP）。夜勤は消さず、何も呼ばない
        self.clock.t += 20 * 3600
        self.allow(*self.ids[6:9])
        stop.write_text("stop")
        n = self.total
        self.hourly(12, [sig(0.48)] * 3)
        self.assertTrue(stop.exists())
        self.assertEqual(self.total, n)
        night.clear_halt(self.data, "停止の依頼を取り消す")
        self.assertFalse(stop.exists())
        # 5 日目：有効化の期限切れ → 何もしない（HALT でもない）。人間が再有効化すれば再開
        rec = self.enable(days=0.01)
        self.clock.t += 24 * 3600
        n = self.total
        self.hourly(3, [sig(0.5)] * 3, enablement=rec)
        self.assertEqual(self.total, n)
        self.assertIsNone(night.halt_state(self.data))
        self.hourly(1, [sig(0.5)] * 3)                                 # 新しい有効化（tick が自動で作る）
        self.assertGreater(self.total, n)
        # 6 日目：警告状態の呼び出し → 週間枠のリセットまで、無人では新しい呼び出しをしない（人間の確認か、リセットを待つ）
        self.clock.t += 6 * 3600
        self.allow(*self.ids[9:11])
        self.hourly(1, [sig(0.80, statuses=("allowed_warning",))] * 2)
        n = self.total
        r = self.hourly(24, [sig(0.81)] * 3)
        self.assertEqual(self.total, n, r)
        self.assertTrue(all(code == "waiting" or code == "warning" for _, code, _ in r), r)
        # 週間枠のリセットの後、自動で再開する（信号は「不明」→初回の呼び出し。信号が取れれば続ける）
        self.clock.t = wk + 600
        n = self.total
        r = self.hourly(1, [self.okq(week=0.01, r7=wk + 7 * 86400)] * 3)
        self.assertEqual(self.total, n, r)                           # 警告で止まった回は枠を戻さないので、リセット後も人間の確認が要る（信号は「不明」）
        self.assertEqual(night.halt_state(self.data)["code"], "quota_unknown")
        night.clear_halt(self.data, "画面で週間枠がリセットされたことを確認した", True)
        r = self.hourly(2, [self.okq(week=0.01, r7=wk + 7 * 86400)] * 3)
        self.assertGreater(self.total, n, r)                         # 人間が確認して枠を戻せば再開
        # 全体：夜の記録とモーニングが書かれ、書き込みは data の中だけ
        self.assertTrue(list((self.data / "night" / "sessions").glob("*.json")))
        self.assertTrue((self.data / "night" / "LATEST.md").exists())


class CrashInjection(N):
    """各書き込み点での強制終了のあと、同じ許可・記録で続きが実行でき、二重に呼ばれない。"""

    def test_crash_points_during_a_night_session_resume_without_double_calls(self):
        for point, new_calls in [("run:after_start", 1), ("run:after_exec", 0), ("run:after_verify", 0)]:
            self.setUp()
            self.allow("T004")
            fsutil.FAULT = point
            with self.assertRaises(fsutil.SimulatedCrash):
                self.tick([Result("ok", done(("C1",), glob=[("T001", "C1")]), model="fake", quota=q(five=0.1, week=0.1, r5=NOW + 4 * H, r7=NOW + 30 * 86400))], unattended=True)
            fsutil.FAULT = None
            rec = self.tick([Result("ok", done(("C1",), glob=[("T001", "C1")]), model="fake", quota=q(five=0.1, week=0.1, r5=NOW + 4 * H, r7=NOW + 30 * 86400))], unattended=True)
            self.assertEqual(self.calls(), new_calls, point)
            self.assertEqual(self.bl.get_item("T004")["state"], "accepted", point)


if __name__ == "__main__":
    unittest.main()
