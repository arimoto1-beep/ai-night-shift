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
from ai_night_shift.ledger import Ledger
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

    def tick(self, responses=(), unattended=False, clock=True, **kw):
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
        night.run_night(r, unattended=True, now=self.clock)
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

    def test_unattended_start_is_refused_for_now(self):
        self.allow("T002")
        rc, out, err = self.run_cli("night", "--fake")
        self.assertEqual(rc, 2)
        self.assertIn("有効化", err)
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


if __name__ == "__main__":
    unittest.main()
