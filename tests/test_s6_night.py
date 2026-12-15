"""S6-2（夜勤セッション）：Fake と機械検査。実 AI は使わない。
停止の分類（QuotaPause＝回復で続く／Halt＝人間が解除するまで続く）、HALT の持続、STOP を消さない、J8(a) の初回呼び出しの条件、朝の読み取り。"""
import contextlib
import io
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from ai_night_shift import cli, fsutil, night
from ai_night_shift.ai import FakeAdapter, Result
from ai_night_shift.fsutil import append_event
from ai_night_shift.ledger import Ledger, QuotaPause
from ai_night_shift.run import Runner
from tests.test_s4 import Base, done
from tests.test_s6 import NOW, Clock, H, q

T2 = ("C1", "C2")


def ok(**kw):
    return Result("ok", done(T2, glob=[("T001", "C1")]), model="fake", **kw)


def ok4(**kw):
    return Result("ok", done(("C1",)), model="fake", **kw)


class N(Base):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.policy.update(quota_unit="fraction", max_calls_per_run=20)

    def nrunner(self, responses=(), clock=True, **pol):
        self.adapter = FakeAdapter(responses)
        led = Ledger(self.data, now=self.clock) if clock else Ledger(self.data)
        return Runner(self.box, self.bl, led, dict(self.policy, **pol), self.adapter, profile="fake")

    def allow(self, *ids):                      # 夜勤の許可つき（通常の許可との区別は Night の試験で確かめる）
        rec, refused = self.pm.grant([self.bl.get_item(i) for i in ids], [], night=True)
        self.assertFalse(refused, refused)
        return rec

    def enable(self, **over):
        pol = dict(self.policy, hd3_decision={"date": "2026-12-15", "text": "試験用の判断"})
        c = dict(max_calls_per_week=1000, quota_own_week_share=1.0, quota_own_session_share=1.0, quota_week_ceiling=1.0, quota_five_hour_stop_at=1.0)
        c.update(over.pop("ceilings", {}))
        kw = dict(profile="fake", ceilings=c, days=30, first_call_allowed=True, overage_checked=True, confirmed=True, now=self.clock())
        kw.update(over)
        return night.create_enablement(self.data, pol, **kw)

    def tick(self, responses=(), unattended=False, clock=True, **kw):
        if unattended and "enablement" not in kw:
            kw["enablement"] = self.enable()
        r = self.nrunner(responses, clock=clock, **{k: kw.pop(k) for k in list(kw) if k.startswith(("quota_", "night_", "max_"))})
        return night.run_night(r, unattended=unattended, now=self.clock if clock else None, **kw)

    def calls(self):
        return len(self.adapter.calls)


class Halt_(N):
    def test_halt_persists_and_blocks_without_calling_ai(self):
        self.allow("T002")
        night.set_halt(self.data, "auth", "認証切れ")
        rec = self.tick([ok()])
        self.assertEqual(rec["stop"]["code"], "halt")
        self.assertEqual(self.calls(), 0)
        again = self.tick([ok()])                                   # プロセスの再起動後（新しい Runner）も、HALT のまま
        self.assertEqual(again["stop"]["code"], "halt")
        self.assertEqual(self.calls(), 0)
        self.assertEqual(night.halt_state(self.data)["code"], "auth")

    def test_first_cause_is_kept(self):
        night.set_halt(self.data, "overage", "a")
        night.set_halt(self.data, "auth", "b")
        self.assertEqual(night.halt_state(self.data)["code"], "overage")

    def test_clear_needs_a_reason_and_removes_stop_too(self):
        night.set_halt(self.data, "auth", "x")
        (self.data / "STOP").write_text("stop")
        with self.assertRaises(ValueError):
            night.clear_halt(self.data, "  ")
        self.assertIsNotNone(night.halt_state(self.data))
        night.clear_halt(self.data, "ログインし直した")
        self.assertIsNone(night.halt_state(self.data))
        self.assertFalse((self.data / "STOP").exists())

    def test_quota_recovery_does_not_clear_halt(self):
        self.allow("T002")
        night.set_halt(self.data, "overage", "x")
        self.clock.t += 30 * H                                      # 枠が回復するほど時間が経っても、自動では再開しない
        self.assertEqual(self.tick([ok()])["stop"]["code"], "halt")
        self.assertEqual(self.calls(), 0)

    def test_halt_from_run_is_recorded_with_its_code(self):
        self.allow("T002")
        rec = self.tick([Result("auth")])
        self.assertEqual(rec["stop"]["kind"], "halt")
        self.assertEqual(rec["stop"]["code"], "auth")
        self.assertEqual(night.halt_state(self.data)["code"], "auth")
        self.assertEqual(self.tick([ok()])["stop"]["code"], "halt")

    def test_preflight_failure_halts_before_any_call(self):
        self.allow("T002")
        rec = self.tick([ok()], preflight={"ok": False, "why": "サブスクリプション認証ではありません"})
        self.assertEqual(rec["stop"]["code"], "auth")
        self.assertEqual(self.calls(), 0)

    def test_error_streak_halts(self):
        self.allow("T002")
        for i in range(3):
            rec = self.tick([Result("error")])
        self.assertEqual(rec["stop"]["code"], "error_streak")
        self.assertIsNotNone(night.halt_state(self.data))

    def test_success_resets_error_streak(self):
        self.allow("T002")
        self.tick([Result("error")])
        self.tick([Result("error")])
        self.tick([ok()])
        self.assertEqual(Ledger(self.data).error_streak(), 0)


class Stop(N):
    def test_stop_request_is_kept_not_deleted(self):
        self.allow("T002")
        (self.data / "STOP").write_text("stop")
        rec = self.tick([ok()])
        self.assertEqual(rec["stop"]["code"], "stop")
        self.assertTrue((self.data / "STOP").exists())
        self.assertEqual(self.calls(), 0)

    def test_attended_run_all_still_clears_old_stop(self):
        self.allow("T002")
        (self.data / "STOP").write_text("stop")
        r = self.nrunner([ok(), Result("ok", "{}")])
        r.run_all(["T002"])                                         # 有人の `ans run` の動作は変えない
        self.assertFalse((self.data / "STOP").exists())


class Pause(N):
    def test_quota_pause_sets_not_before_then_resumes(self):
        self.allow("T002")
        rec = self.tick([Result("limit")])
        self.assertEqual(rec["stop"]["kind"], "pause")
        self.assertEqual(rec["stop"]["until"], NOW + 3600)           # 回復の時刻が不明なら、待ちの既定
        self.assertIsNone(night.halt_state(self.data))              # 利用上限は HALT ではない
        again = self.tick([ok()])
        self.assertEqual(again["stop"]["code"], "waiting")
        self.assertEqual(self.calls(), 0)                           # 待ち中は AI を呼ばない
        self.clock.t += 3601
        self.assertEqual(self.tick([ok()])["stop"]["kind"], "done")  # 自動で再開（人間の操作なし）
        self.assertIsNone(night.load_state(self.data).get("not_before"))

    def test_known_signal_gives_resume_time(self):
        self.allow("T002")
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.9, week=0.1, r5=NOW + 2 * H))
        rec = self.tick([ok()], quota_five_hour_stop_at=0.6)
        self.assertEqual(rec["stop"]["until"], NOW + 2 * H + 120)
        self.assertEqual(self.calls(), 0)

    def test_idle_when_nothing_is_permitted(self):
        rec = self.tick([ok()])
        self.assertEqual(rec["stop"]["code"], "no_work")
        self.assertEqual(self.calls(), 0)

    def test_session_record_is_saved(self):
        self.allow("T002")
        rec = self.tick([ok(), Result("ok", "{}")])
        saved = json.loads((self.data / "night" / "sessions" / f"{rec['id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["id"], rec["id"])
        self.assertTrue(saved["runs"])
        self.assertGreaterEqual(saved["calls"], 1)

    def test_resume_cap_holds_only_that_item(self):
        self.allow("T002", "T003")
        for _ in range(2):
            append_event(self.data, "run_interrupted", id="R9", item="T002", category="budget")
        append_event(self.data, "run_interrupted", id="R9", item="T003", category="quota")     # 利用枠による中断は数えない
        rec = self.tick([ok(), Result("ok", "{}")], clock=False)
        self.assertEqual(self.item("T002")["state"], "held")
        self.assertEqual(self.item("T002")["hold"]["kind"], "direct_incomplete")
        self.assertNotEqual(self.item("T003")["state"], "held")
        self.assertTrue(any("T002" in x for x in rec["log"]))


class Window(unittest.TestCase):
    def local(self, h, m=0):
        return datetime(2026, 12, 15, h, m)

    def test_empty_is_all_day(self):
        self.assertTrue(night.in_window({}, self.local(12)))
        self.assertTrue(night.in_window({"night_windows": []}, self.local(3)))

    def test_wraps_midnight(self):
        p = {"night_windows": ["23:00-06:30"]}
        for h, m, want in [(23, 0, True), (2, 0, True), (6, 29, True), (6, 30, False), (12, 0, False), (22, 59, False)]:
            self.assertEqual(night.in_window(p, self.local(h, m)), want, (h, m))

    def test_same_day_and_multiple(self):
        p = {"night_windows": ["09:00-12:00", "22:00-23:00"]}
        self.assertTrue(night.in_window(p, self.local(10)))
        self.assertFalse(night.in_window(p, self.local(13)))
        self.assertTrue(night.in_window(p, self.local(22, 30)))

    def test_until_is_the_next_occurrence(self):
        now = self.local(23, 0).replace(tzinfo=timezone.utc)
        self.assertEqual(night.until_epoch("06:30", now) - now.timestamp(), 7.5 * 3600)
        self.assertEqual(night.until_epoch("23:00", now) - now.timestamp(), 24 * 3600)


class WindowGate(N):
    def test_outside_window_does_not_run(self):
        self.allow("T002")
        local = datetime.fromtimestamp(NOW).astimezone()
        away = (local + timedelta(hours=6)).strftime("%H:%M")
        end = (local + timedelta(hours=7)).strftime("%H:%M")
        rec = self.tick([ok()], night_windows=[f"{away}-{end}"])
        self.assertEqual(rec["stop"]["code"], "window")
        self.assertEqual(self.calls(), 0)


class FirstCall(N):
    """J8(a)：無人で信号が不明なとき、実際の仕事の最初の 1 回だけを許す。それ以外の安全条件は迂回しない。"""

    def sig(self):
        return q(five=0.2, week=0.1, r5=NOW + 3 * H, r7=NOW + 3 * 86400)

    def test_first_call_allowed_once_and_work_completes_when_signal_arrives(self):
        self.allow("T002")
        rec = self.tick([ok(quota=self.sig()), Result("ok", "{}")], unattended=True)
        self.assertGreaterEqual(self.calls(), 1)
        self.assertNotEqual(rec["stop"]["kind"], "halt")
        self.assertIsNone(night.halt_state(self.data))
        intents = [r for r in Ledger(self.data).records() if r["type"] == "intent"]
        self.assertIn("初回の呼び出し", intents[0]["quota_state"])

    def test_no_signal_after_first_call_halts(self):
        self.allow("T002")
        rec = self.tick([ok()], unattended=True)                    # 信号が付いていない
        self.assertEqual(self.calls(), 1)
        self.assertEqual(rec["stop"]["code"], "first_call_no_signal")
        self.assertEqual(night.halt_state(self.data)["code"], "first_call_no_signal")

    def test_unusable_signal_counts_as_no_signal(self):
        self.allow("T002")
        self.policy["quota_unit"] = None                            # 単位が未確認：信号があっても使えない
        rec = self.tick([ok(quota=self.sig())], unattended=True, quota_unit=None)
        self.assertEqual(rec["stop"]["code"], "first_call_no_signal")

    def test_grant_does_not_come_back_after_halt_or_restart(self):
        self.allow("T002", "T004")                                  # 2 つ目の仕事が、まだ残る
        rec = self.tick([ok()], unattended=True)                    # 1 つ目の呼び出しに信号が付かず、2 つ目の前で止まる
        self.assertEqual(self.calls(), 1)
        self.assertEqual(rec["stop"]["kind"], "halt")
        self.assertTrue(night.FirstCallGrant(self.data).used())     # ファイルに残っている（プロセスの再起動で失わない）
        night.clear_halt(self.data, "原因を確認した")               # 解除しても、初回の枠は戻らない
        rec = self.tick([ok4()], unattended=True)
        self.assertEqual(rec["stop"]["code"], "quota_unknown")
        self.assertEqual(len(self.adapter.calls), 0)                # AI を呼んでいない
        self.assertIsNotNone(night.halt_state(self.data))

    def test_explicit_regrant(self):
        self.allow("T002", "T004")
        self.tick([ok()], unattended=True)
        night.clear_halt(self.data, "確認した", regrant_first_call=True)
        rec = self.tick([ok4(quota=self.sig())], unattended=True)
        self.assertEqual(self.calls(), 1)
        self.assertNotEqual(rec["stop"]["kind"], "halt")

    def test_grant_is_recorded_before_the_call(self):
        self.allow("T002")
        seen = []
        r = self.nrunner([lambda req: (seen.append(night.FirstCallGrant(self.data).used()), ok(quota=self.sig()))[1], Result("ok", "{}")])
        night.run_night(r, unattended=True, now=self.clock, enablement=self.enable())
        self.assertEqual(seen[0], True)                             # 呼び出しの最中に落ちても、使った記録は残る

    def test_no_permitted_work_does_not_use_the_grant(self):
        rec = self.tick([ok()], unattended=True)
        self.assertEqual(rec["stop"]["code"], "no_work")
        self.assertFalse(night.FirstCallGrant(self.data).used())

    def test_known_limit_is_not_bypassed(self):
        self.allow("T002")
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.9, r5=NOW + 2 * H))      # 週間枠は不明、5 時間枠は上限超え
        rec = self.tick([ok()], unattended=True, quota_five_hour_stop_at=0.6)
        self.assertEqual(rec["stop"]["kind"], "pause")
        self.assertEqual(self.calls(), 0)

    def test_overage_is_not_bypassed(self):
        self.allow("T002")
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.1, overage=True))
        rec = self.tick([ok()], unattended=True)
        self.assertEqual(rec["stop"]["code"], "overage")
        self.assertEqual(self.calls(), 0)
        self.assertFalse(night.FirstCallGrant(self.data).used())

    def test_auth_failure_on_first_call_halts_as_auth(self):
        self.allow("T002")
        rec = self.tick([Result("auth")], unattended=True)
        self.assertEqual(rec["stop"]["code"], "auth")

    def test_other_limits_still_apply_to_the_first_call(self):
        self.allow("T002")
        rec = self.tick([ok()], unattended=True, max_calls_total_by_profile={"fake": 0})
        self.assertEqual(self.calls(), 0)
        self.assertFalse(night.FirstCallGrant(self.data).used())      # 他の上限で止まった呼び出しは、枠を使わない

    def test_attended_never_uses_the_grant(self):
        self.allow("T002")
        self.tick([ok()], unattended=False)
        self.assertFalse(night.FirstCallGrant(self.data).used())


class MorningReadOnly(N):
    def out(self, fn, *a):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fn(*a)
        return buf.getvalue()

    def snapshot(self):
        return sorted((str(p.relative_to(self.data)), p.stat().st_size) for p in self.data.rglob("*") if p.is_file())

    def test_morning_and_review_work_while_the_lock_is_held_and_write_nothing(self):
        self.allow("T002")
        self.nrunner([ok(), Result("ok", "{}")]).run_all(["T002"])
        before = self.snapshot()
        lock = fsutil.Lock(self.data).acquire()                    # 夜勤の実行中を模す（同じプロセスでも、ロックは生きている扱い）
        try:
            with cli._read_lock(self.box) as rl:
                self.assertTrue(rl.readonly)
                m = self.out(cli._morning, self.box, True)
                r = self.out(cli._review, self.box, True)
        finally:
            lock.release()
        self.assertIn("T002", m)
        self.assertIn("読み取り専用", m)
        self.assertIn("T002", r)
        self.assertEqual(self.snapshot(), before)

    def test_without_contention_it_is_normal_and_releases_the_lock(self):
        with cli._read_lock(self.box) as rl:
            self.assertFalse(rl.readonly)
        fsutil.Lock(self.data).acquire(timeout=0).release()

    def test_morning_shows_halt_banner(self):
        night.set_halt(self.data, "overage", "追加利用の兆候")
        m = self.out(cli._morning, self.box, True)
        self.assertIn("HALT", m)
        self.assertIn("overage", m)
        self.assertIn("--clear-halt", m)


class Cli(N):
    def run_cli(self, *argv):
        buf, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "Inbox", lambda: self.box), mock.patch.object(cli, "data_dir", lambda: self.data), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = cli.main(list(argv))
        return rc, buf.getvalue(), err.getvalue()

    def test_unattended_start_without_enablement_does_nothing(self):
        self.allow("T002")
        rc, out, err = self.run_cli("night", "--fake")
        self.assertEqual(rc, 0)
        self.assertIn("有効化", out)
        self.assertEqual(Ledger(self.data).count_calls(), 0)

    def test_halt_status_and_clear(self):
        self.assertEqual(self.run_cli("night", "--halt", "手動")[0], 0)
        self.assertIn("手動", self.run_cli("night", "--status")[1])
        rc, _, err = self.run_cli("night", "--clear-halt")
        self.assertEqual(rc, 2)                                     # 理由なしでは解除できない
        self.assertIsNotNone(night.halt_state(self.data))
        self.assertEqual(self.run_cli("night", "--clear-halt", "確認した")[0], 0)
        self.assertIsNone(night.halt_state(self.data))

    def test_busy_lock_is_a_quiet_noop(self):
        lock = fsutil.Lock(self.data).acquire()
        try:
            rc, out, _ = self.run_cli("night", "--attended", "--fake")
        finally:
            lock.release()
        self.assertEqual(rc, 0)
        self.assertIn("何もしませんでした", out)
        self.assertEqual(Ledger(self.data).count_calls(), 0)

    def test_attended_fake_session_runs_permitted_work(self):
        self.allow("T002")
        rc, out, _ = self.run_cli("night", "--attended", "--fake")
        self.assertEqual(rc, 0)
        self.assertIn("夜勤の記録", out)
        self.assertTrue(list((self.data / "night" / "sessions").glob("S*.json")))


class Permit(N):
    """J3：夜勤の許可は、通常の許可と別。自動では広がらず、内容が変われば既存の仕組みで外れる。"""

    def plain(self, iid):
        self.pm.grant([self.bl.get_item(iid)], [])

    def test_plain_permit_does_not_run_at_night(self):
        self.plain("T002")
        rec = self.tick([ok(quota=q(five=0.1, week=0.1))], unattended=True)
        self.assertEqual(rec["stop"]["code"], "no_work")
        self.assertEqual(self.calls(), 0)
        self.assertFalse(self.pm.night_ok(self.item("T002")))

    def test_night_permit_runs_and_still_counts_as_a_normal_permit(self):
        self.allow("T002")
        self.assertTrue(self.pm.night_ok(self.item("T002")))
        self.assertEqual(self.pm.status(self.item("T002")), "valid")

    def test_regranting_plainly_narrows_back(self):
        self.allow("T002")
        self.plain("T002")
        self.assertFalse(self.pm.night_ok(self.item("T002")))
        self.assertEqual(self.pm.status(self.item("T002")), "valid")

    def test_content_change_invalidates_the_night_permit(self):
        self.allow("T002")
        it = self.item("T002")
        it["criteria"][0]["text"] = "変えた条件"
        self.bl.save_item(it)
        self.assertEqual(self.pm.status(self.item("T002")), "stale")
        self.assertFalse(self.pm.night_ok(self.item("T002")))
        self.assertEqual(self.tick([ok()], unattended=True)["stop"]["code"], "no_work")

    def test_revoke_removes_night_too(self):
        self.allow("T002")
        self.pm.revoke("T002")
        self.assertFalse(self.pm.night_ok(self.item("T002")))

    def test_night_permit_lost_during_a_run_stops_that_item(self):
        self.allow("T002")
        r = self.nrunner([lambda req: (self.pm.revoke("T002"), ok(quota=q(five=0.1, week=0.1)))[1]])
        r.unattended = True
        r.first_call = None
        r.policy["quota_unit"] = "fraction"
        from ai_night_shift.run import PermitLost
        with self.assertRaises((PermitLost, Exception)):
            r.run_item("T002")
        self.assertNotEqual(self.item("T002")["state"], "accepted")

    def test_allow_cli_marks_night(self):
        buf = io.StringIO()
        with mock.patch.object(cli, "Inbox", lambda: self.box), mock.patch.object(cli, "data_dir", lambda: self.data), contextlib.redirect_stdout(buf):
            cli.main(["allow", "T002", "--night", "--yes"])
        self.assertTrue(self.pm.night_ok(self.item("T002")))
        self.assertIn("夜勤", buf.getvalue())


class Enablement(N):
    def hd3(self, **o):
        return dict(self.policy, hd3_decision={"date": "2026-12-15", "text": "判断した"}, **o)

    CE = dict(max_calls_per_week=50, quota_own_week_share=0.1, quota_own_session_share=0.03, quota_week_ceiling=0.7, quota_five_hour_stop_at=0.6)

    def make(self, **kw):
        a = dict(profile="fake", ceilings=dict(self.CE), overage_checked=True, confirmed=True, now=self.clock())
        a.update(kw)
        return night.create_enablement(self.data, a.pop("policy", self.hd3()), **a)

    def test_refused_without_hd3_decision_confirmation_overage_check_or_ceilings(self):
        for kw in [dict(policy=dict(self.policy)), dict(policy=dict(self.policy, hd3_decision={"text": " "})), dict(confirmed=False),
                   dict(overage_checked=False), dict(ceilings={k: v for k, v in self.CE.items() if k != "quota_week_ceiling"}),
                   dict(ceilings=dict(self.CE, max_calls_per_week=0)), dict(days=0), dict(policy=self.hd3(exec_mode="docker"))]:
            with self.assertRaises(ValueError, msg=str(list(kw))):
                self.make(**kw)
        self.assertIsNone(night.load_enablement(self.data))

    def test_default_expiry_30_days_and_record_content(self):
        rec = self.make()
        self.assertEqual(rec["expires"], NOW + 30 * 86400)
        self.assertEqual((rec["exec_mode"], rec["auth"], rec["first_call_allowed"]), ("no_exec", "claude.ai", False))
        self.assertEqual(rec["hd3"]["text"], "判断した")
        self.assertEqual(night.load_enablement(self.data)["id"], rec["id"])

    def test_unattended_refused_without_record_expired_or_mismatch(self):
        pol = self.policy
        self.assertFalse(night.check_enablement(None, pol, "fake")[0])
        rec = self.make()
        self.assertTrue(night.check_enablement(rec, pol, "fake", now=self.clock())[0])
        self.clock.t += 31 * 86400
        self.assertIn("期限", night.check_enablement(rec, pol, "fake", now=self.clock())[1])
        self.clock.t = NOW
        self.assertFalse(night.check_enablement(rec, pol, "haiku", now=self.clock())[0])
        self.assertFalse(night.check_enablement(rec, dict(pol, exec_mode="docker"), "fake", now=self.clock())[0])
        self.assertFalse(night.check_enablement(rec, pol, "fake", preflight={"auth": "apiKey"}, now=self.clock())[0])
        rec2 = self.make(windows=["01:00-02:00"])
        local = datetime.fromtimestamp(NOW).astimezone()
        if not (1 <= local.hour < 2):
            self.assertIn("時間帯", night.check_enablement(rec2, pol, "fake", now=self.clock())[1])

    def test_session_skips_when_expired_and_records_why(self):
        self.allow("T002")
        en = self.make()
        self.clock.t += 31 * 86400
        rec = self.tick([ok()], unattended=True, enablement=en)
        self.assertEqual(rec["stop"]["code"], "enablement")
        self.assertEqual(self.calls(), 0)
        self.assertIsNone(night.halt_state(self.data))              # HALT ではない（期限切れは再有効化で戻る）

    def test_looser_settings_are_clamped_and_tighter_are_kept(self):
        rec = self.make()
        eff, clamped = night.effective_policy(dict(self.policy, quota_week_ceiling=0.95, quota_five_hour_stop_at=0.4, max_calls_per_week=None), rec)
        self.assertEqual(eff["quota_week_ceiling"], 0.7)            # 緩い → 天井へ
        self.assertEqual(eff["quota_five_hour_stop_at"], 0.4)       # 厳しい → そのまま
        self.assertEqual(eff["max_calls_per_week"], 50)             # 判定なし（None）は天井より緩い扱い
        self.assertEqual(eff["quota_own_session_share"], 0.03)
        self.assertIn("quota_week_ceiling", clamped)
        self.assertNotIn("quota_five_hour_stop_at", clamped)

    def test_shorter_session_window_is_clamped_longer_is_free(self):
        rec = self.make()
        self.assertEqual(rec["session_hours"], 12)
        eff, clamped = night.effective_policy(dict(self.policy, quota_own_session_hours=1), rec)
        self.assertEqual(eff["quota_own_session_hours"], 12)
        self.assertIn("quota_own_session_hours", clamped)
        eff, clamped = night.effective_policy(dict(self.policy, quota_own_session_hours=24), rec)
        self.assertEqual(eff["quota_own_session_hours"], 24)
        self.assertNotIn("quota_own_session_hours", clamped)
        self.assertEqual(self.make(session_hours=6, now=self.clock() + timedelta(seconds=9))["session_hours"], 6)
        with self.assertRaises(ValueError):
            self.make(session_hours=0)

    def test_run_uses_the_ceiling_when_policy_is_looser(self):
        self.allow("T002")
        en = self.make()
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.65, week=0.1, r5=NOW + 2 * H))
        rec = self.tick([ok()], unattended=True, enablement=en, quota_five_hour_stop_at=0.95)    # policy は緩いが、天井 0.6 で止まる
        self.assertEqual(rec["stop"]["kind"], "pause")
        self.assertEqual(self.calls(), 0)
        self.assertTrue(any("切り詰め" in x for x in rec["log"]))

    def test_first_call_is_off_unless_the_enablement_says_so(self):
        self.allow("T002")
        en = self.make()                                            # first_call_allowed=False
        rec = self.tick([ok(quota=q(five=0.1, week=0.1))], unattended=True, enablement=en)
        self.assertEqual(rec["stop"]["code"], "quota_unknown")
        self.assertEqual(self.calls(), 0)

    def test_reenable_replaces_and_keeps_history(self):
        a = self.make()
        b = self.make(days=10, now=self.clock() + timedelta(seconds=5))
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(night.load_enablement(self.data)["id"], b["id"])
        self.assertEqual(b["expires"], NOW + 5 + 10 * 86400)
        self.assertTrue((self.data / "enablement" / "history" / f"{a['id']}.json").exists())

    def test_disable_needs_a_reason_and_removes_it(self):
        self.make()
        with self.assertRaises(ValueError):
            night.disable_enablement(self.data, " ")
        night.disable_enablement(self.data, "やめる")
        self.assertIsNone(night.load_enablement(self.data))

    def test_cli_refuses_non_interactive_creation(self):
        buf, err = io.StringIO(), io.StringIO()
        pol = self.hd3()
        with mock.patch.object(cli, "Inbox", lambda: self.box), mock.patch.object(cli, "data_dir", lambda: self.data), \
                mock.patch("ai_night_shift.ledger.load_policy", lambda _: pol), mock.patch.object(cli.sys.stdin, "isatty", lambda: False), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = cli.main(["enable-unattended", "--profile", "fake", "--max-calls-per-week", "50", "--own-week-share", "0.1",
                           "--own-session-share", "0.03", "--week-ceiling", "0.7", "--five-hour-stop-at", "0.6", "--overage-checked"])
        self.assertEqual(rc, 2)                                     # 対話の端末ではない（自動の処理は作れない）
        self.assertIsNone(night.load_enablement(self.data))

    def test_cli_creates_with_the_typed_phrase_on_a_terminal(self):
        pol = self.hd3()
        buf = io.StringIO()
        args = ["enable-unattended", "--profile", "fake", "--max-calls-per-week", "50", "--own-week-share", "0.1", "--own-session-share", "0.03",
                "--week-ceiling", "0.7", "--five-hour-stop-at", "0.6", "--overage-checked"]
        for typed, want in [("違う文言", None), (night.CONFIRM_PHRASE, "ok")]:
            with mock.patch.object(cli, "Inbox", lambda: self.box), mock.patch.object(cli, "data_dir", lambda: self.data), \
                    mock.patch("ai_night_shift.ledger.load_policy", lambda _: pol), mock.patch("sys.stdin.isatty", lambda: True), \
                    mock.patch("builtins.input", lambda _: typed), contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                cli.main(list(args))
            self.assertEqual(night.load_enablement(self.data) is not None, want == "ok")

    def test_hd3_is_still_refused_by_default_policy(self):
        # 既定の政策には hd3_decision がない：どんな引数でも有効化できない（HD-3 が未確定の間は、実際の無人起動ができない）
        with self.assertRaises(ValueError):
            night.create_enablement(self.data, dict(self.policy), profile="haiku", ceilings=dict(self.CE), overage_checked=True, confirmed=True)


class SessionCap(N):
    """G5：直近 quota_own_session_hours の、AI夜勤自身の消費（推定）の上限。"""

    def obs(self, week, adv=60):
        led = Ledger(self.data, now=self.clock)
        self.clock.t += adv
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.1, week=week, r5=NOW + 5 * H))
        return led

    def test_session_cap_pauses_and_old_consumption_ages_out(self):
        pol = dict(self.policy, quota_own_session_share=0.03, quota_own_session_hours=1)
        led = self.obs(0.10)
        self.obs(0.14)
        with self.assertRaises(QuotaPause) as c:
            led.gate(pol, "r", 1, "fake")
        self.assertEqual(c.exception.scope, "own_session")
        self.clock.t += 2 * H                                       # 1 時間の窓の外：数えない
        self.obs(0.14, adv=0)
        self.assertEqual(led.gate(pol, "r", 1, "fake"), "ok")

    def test_session_cap_is_independent_of_the_week_total(self):
        pol = dict(self.policy, quota_own_session_share=0.5, quota_own_session_hours=12)
        led = self.obs(0.10)
        self.obs(0.14)
        self.assertEqual(led.gate(pol, "r", 1, "fake"), "ok")


if __name__ == "__main__":
    unittest.main()


class SingleCall(N):
    """較正の段階 A：既存の品質基準を緩めずに、AI 呼び出しを 1 回で止める（方針の厳格化のみ）。"""

    def test_cap_of_one_call_runs_once_and_holds_the_independent_review(self):
        self.allow("T004")
        r = self.nrunner([ok4(), ok4()], clock=False, max_calls_per_item=1, max_calls_per_week=None)
        r.run_all(["T004"])
        self.assertEqual(self.calls(), 1)
        self.assertNotEqual(self.bl.get_item("T004")["state"], "accepted")      # 独立した確認なしでは採用しない


class PolicyBom(N):
    """段階 A で見つかった問題：BOM つきの方針ファイル、設定が読めないときに許可だけが残ること。"""

    def write(self, text, bom):
        import os
        import tempfile
        f = tempfile.NamedTemporaryFile("wb", suffix=".json", delete=False)
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_bom_policy_is_read_and_layered_on_defaults(self):
        from ai_night_shift.ledger import DEFAULT_POLICY, load_policy
        for bom in (True, False):
            with mock.patch.dict("os.environ", {"ANS_POLICY": self.write('{"profiles": ["fake", "haiku"], "max_calls_per_item": 1}', bom)}):
                p = load_policy(self.data)
            self.assertEqual(p["profiles"], ["fake", "haiku"])
            self.assertEqual(p["max_calls_per_item"], 1)
            self.assertEqual(p["max_calls_per_run"], DEFAULT_POLICY["max_calls_per_run"])

    def test_broken_policy_stops_allow_without_leaving_a_permit(self):
        before = self.pm.status(self.bl.get_item("T004"))
        with mock.patch.dict("os.environ", {"ANS_POLICY": self.write("{not json", True)}):
            with self.assertRaises(Exception):
                cli.cmd_allow(mock.Mock(all=False, ids=["T004"], review=False, note="", night=False), self.box)
        self.assertEqual(self.pm.status(self.bl.get_item("T004")), before)
        self.assertNotEqual(before, "valid")
