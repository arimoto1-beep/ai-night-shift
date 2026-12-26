"""並列実行の土台（段階 1・2）：ロックの修正、呼び出しの枠の確保、番号の排他的作成、仕事ごとの実行権、
実行中でも人間の操作を止めないこと。複数のプロセスによる並行試験（Fake。実 AI は呼ばない）。既定は 1 並列。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from ai_night_shift import fsutil, lease
from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Ledger

ROOT = Path(__file__).resolve().parents[1]
HELPER = str(ROOT / "tests" / "par_helper.py")
PROCS = 8


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ans-par-"))
        self.data = self.root / "data"
        self.data.mkdir()
        self.marks = self.root / "marks"
        self.procs = []
        self.env = {**os.environ, "PYTHONUTF8": "1", "ANS_DATA": str(self.data)}
        self.env.pop("ANS_POLICY", None)
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.communicate()
        shutil.rmtree(self.root, ignore_errors=True)

    def helper(self, *a):
        p = subprocess.Popen([sys.executable, HELPER, *map(str, a)], env=self.env, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self.procs.append(p)
        return p

    def together(self, *a, n=PROCS):
        """同じ時刻に始める n 個のプロセス。[(終了コード, 出力, エラー出力)]"""
        start = time.time() + 2.0
        ps = [self.helper(*[start if x == "@" else x for x in a]) for _ in range(n)]
        out = []
        for p in ps:
            o, e = p.communicate(timeout=300)
            out.append((p.returncode, o.strip(), e.strip()))
        return out

    def ans(self, *a, timeout=120):
        r = subprocess.run([sys.executable, "-m", "ai_night_shift", *a], env=self.env, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, r.stdout + r.stderr

    def setup_items(self, n=2):
        for k in range(1, n + 1):
            self.assertEqual(self.ans("add", f"仕事{k}")[0], 0)
        self.assertEqual(self.ans("plan", "--fake")[0], 0)
        ids = [f"T{k:03d}" for k in range(1, n + 1)]
        rc, o = self.ans("allow", *ids, "--yes")
        self.assertEqual(rc, 0, o)
        return ids

    def slow_run(self, *args, delay=30):
        """Fake の応答を遅らせた実行を、別プロセスで始める。"""
        return self.helper("cli", delay, self.marks, *args)

    def wait_mark(self, name, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            if (self.marks / name).exists():
                return
            time.sleep(0.02)
        self.fail(f"印 {name} が現れませんでした")

    def go(self):
        self.marks.mkdir(parents=True, exist_ok=True)
        (self.marks / "go").write_text("go")

    def item(self, iid):
        return json.loads((self.data / "items" / f"{iid}.json").read_text(encoding="utf-8"))

    def runs(self, iid):
        return [r for r in (json.loads(p.read_text(encoding="utf-8")) for p in sorted((self.data / "runs").glob("R*.json"))) if r["item"] == iid]

    def intents(self, purpose=None):
        return [r for r in Ledger(self.data).records() if r["type"] == "intent" and (purpose is None or r["purpose"] == purpose)]

    def unfinished(self):
        return Ledger(self.data).summary()["unfinished"]


# ---------------------------------------------------------------- 競合
class Contention(Base):
    def test_lock_survives_contention_without_errors(self):
        res = self.together("lock", self.data, 40, "@")
        self.assertEqual([(rc, e) for rc, _, e in res], [(0, "")] * PROCS, res)
        self.assertEqual(int((self.data / "counter.txt").read_text()), PROCS * 40)      # 1 回も失われない＝同時に 2 つが持つことがない
        self.assertFalse((self.data / "lock").exists())

    def test_ledger_and_event_appends_are_not_lost(self):
        res = self.together("append", self.data, 40, "@")
        self.assertEqual([(rc, e) for rc, _, e in res], [(0, "")] * PROCS, res)
        self.assertEqual(len(self.intents()), PROCS * 40)
        raw = (self.data / "ledger" / "ledger.jsonl").read_bytes().splitlines()
        self.assertEqual(len(raw), PROCS * 40)
        self.assertEqual(sum(1 for e in fsutil.read_events(self.data) if e["event"] == "probe"), PROCS * 40)
        self.assertFalse(any(e["event"] == "_corrupt_line" for e in fsutil.read_events(self.data)))

    def test_item_numbers_never_collide(self):
        res = self.together("claim", self.data, 5, "@")
        self.assertEqual([(rc, e) for rc, _, e in res], [(0, "")] * PROCS, res)
        ids = [i for _, o, _ in res for i in json.loads(o)]
        self.assertEqual(len(ids), PROCS * 5)
        self.assertEqual(len(set(ids)), PROCS * 5)
        self.assertEqual(len(list((self.data / "items").glob("T*.json"))), PROCS * 5)

    def test_lock_of_a_killed_process_is_reclaimed(self):
        p = self.helper("holdlock", self.data, 60)
        self.assertEqual(p.stdout.readline().strip(), "held")
        with self.assertRaises(fsutil.StoreError):
            fsutil.Lock(self.data).acquire(timeout=0.3)             # 生きている間は、取れない
        p.kill()
        p.wait()
        fsutil.Lock(self.data).acquire(timeout=5).release()          # 終了した後は、回収して取れる

    def test_same_pid_with_another_start_time_is_not_the_owner(self):
        me = {"pid": os.getpid(), "start": fsutil.proc_start(os.getpid())}
        self.assertTrue(fsutil.owner_alive(me))
        if me["start"] is not None:
            self.assertFalse(fsutil.owner_alive({**me, "start": me["start"] - 1}))      # 番号の使い回し：別のプロセス
        self.assertFalse(fsutil.owner_alive({"pid": 0}))
        (self.data / "lock").write_text(json.dumps({"pid": os.getpid(), "start": (me["start"] or 0) - 1}))
        if me["start"] is not None:
            fsutil.Lock(self.data).acquire(timeout=1).release()

    def test_old_style_lock_without_start_time_is_still_respected(self):
        (self.data / "lock").write_text(json.dumps({"pid": os.getpid(), "ts": "x"}))      # 以前の形（開始時刻なし）で、持ち主が生きている
        with self.assertRaises(fsutil.StoreError):
            fsutil.Lock(self.data).acquire(timeout=0.3)


# ---------------------------------------------------------------- 上限到達
class Caps(Base):
    def test_concurrent_reservations_stop_exactly_at_the_cap(self):
        res = self.together("reserve", self.data, 5, 10, "@")
        self.assertEqual([(rc, e) for rc, _, e in res], [(0, "")] * PROCS, res)
        self.assertEqual(sum(int(o) for _, o, _ in res), 10)
        self.assertEqual(len(self.intents()), 10)                     # 8 プロセス × 5 回が同時に試して、ちょうど上限

    def test_intent_without_result_counts_as_used(self):
        led = Ledger(self.data)
        pol = {**DEFAULT_POLICY, "max_calls_per_day": 2, "max_calls_per_run": 100}
        led.reserve(pol, "r", 10, "fake", "x")                        # 結果を書かない（呼んだかどうか分からない状態）
        cid = led.reserve(pol, "r", 10, "fake", "x")
        led.result(cid, "ok", {}, "fake")
        self.assertEqual(led.summary()["unfinished"], 1)
        with self.assertRaises(BudgetStop):
            led.reserve(pol, "r", 10, "fake", "x")                    # 結果のない意図も、使ったものとして数える
        self.assertEqual(len(self.intents()), 2)                      # 断られた確保は、意図を書かない

    def test_reservation_refused_by_before_hook_writes_nothing(self):
        led = Ledger(self.data)

        def stop():
            raise BudgetStop("止める")
        with self.assertRaises(BudgetStop):
            led.reserve(dict(DEFAULT_POLICY), "r", 10, "fake", "x", before=stop)
        self.assertEqual(self.intents(), [])

    def test_run_stops_at_the_daily_cap_and_other_work_is_not_started(self):
        ids = self.setup_items(2)
        used = len(self.intents())
        pol = self.root / "policy.json"
        pol.write_text(json.dumps({"max_calls_per_day": used + 3}), encoding="utf-8")      # T001 に 2 回、T002 の 1 回目まで
        self.env["ANS_POLICY"] = str(pol)
        rc, o = self.ans("run", "--fake")
        self.assertEqual(rc, 0, o)
        self.assertIn("1日の呼び出し回数の上限", o)
        self.assertEqual(len(self.intents()), used + 3)
        self.assertEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(self.item(ids[1])["state"], "ready")         # 状態を保存して止まる（続きは resume）
        self.assertEqual(lease.all_leases(self.data), [])


# ---------------------------------------------------------------- 二重実行
class DoubleRun(Base):
    def test_only_one_process_gets_the_lease(self):
        res = self.together("lease", self.data, "T001", "@", 1.5)
        self.assertEqual(sorted(o for _, o, _ in res), ["0"] * (PROCS - 1) + ["1"])
        self.assertEqual(lease.all_leases(self.data), [])             # 終わったら放す

    def test_second_run_of_the_same_item_is_refused(self):
        ids = self.setup_items(2)
        before = len(self.intents())
        p = self.slow_run("run", ids[0], "--fake")
        self.wait_mark("call1")
        for args in (("run", ids[0], "--fake"), ("resume", "--fake")):
            rc, o = self.ans(*args)
            self.assertEqual(rc, 2, o)
            self.assertIn("実行中", o)
        rc, o = self.ans("run", ids[1], "--fake")                     # 既定は 1 並列：別の仕事も、同時には始めない
        self.assertEqual(rc, 2, o)
        self.assertIn("同時に実行する仕事は 1 つ", o)
        self.assertEqual(self.item(ids[1])["state"], "ready")
        self.go()
        out, err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(len(self.runs(ids[0])), 1)                   # 実行の記録は 1 つだけ
        self.assertEqual(len(self.intents()) - before, 2)             # 呼び出しは、1 回の実行の分だけ
        self.assertEqual(self.unfinished(), 0)
        rc, o = self.ans("run", ids[1], "--fake")                     # 終わった後は、実行できる
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.item(ids[1])["state"], "accepted")

    def test_two_runs_started_together_execute_the_item_once(self):
        ids = self.setup_items(1)
        before = len(self.intents())
        ps = [self.slow_run("run", ids[0], "--fake", delay=1.0) for _ in range(4)]
        res = [(p.communicate(timeout=180), p.returncode) for p in ps]
        self.assertEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(len(self.runs(ids[0])), 1)
        self.assertEqual(len(self.intents()) - before, 2, res)
        self.assertNotIn("Traceback", "".join(o + e for (o, e), _ in res))


# ---------------------------------------------------------------- 実行中の、人間の操作
class HumanOpsDuringRun(Base):
    def test_other_items_are_not_blocked_and_the_running_item_is_protected(self):
        ids = self.setup_items(3)
        self.assertEqual(self.ans("revoke", ids[2])[0], 0)
        p = self.slow_run("run", ids[0], "--fake")
        self.wait_mark("call1")
        self.assertFalse((self.data / "lock").exists())               # AI の応答を待つ間は、全体のロックを持たない
        t0 = time.time()
        allowed = [("add", "実行中の登録"), ("backlog",), ("allow", ids[2], "--yes"), ("revoke", ids[2]), ("delegate", ids[1], "--to", "x", "--yes"),
                   ("delegations",), ("move", ids[2], "--top"), ("stop",)]
        for args in allowed:
            rc, o = self.ans(*args)
            self.assertEqual(rc, 0, (args, o))
        self.assertLess(time.time() - t0, 30)                         # 待たされない（以前は、実行が終わるまで 5 秒待って失敗した）
        (self.data / "STOP").unlink()                                 # この試験では、止めずに続ける
        refused = [(("cancel", ids[0]), "実行中"), (("adopt", ids[0]), "実行中"), (("delegate", ids[0], "--to", "x", "--yes"), "実行中"),
                   (("allow", ids[0], "--yes"), "実行中"), (("plan", "--fake"), "実行が終わってから"), (("doctor",), "実行が終わってから"),
                   (("allow", "--yes"), "実行中")]
        for args, word in refused:
            rc, o = self.ans(*args)
            self.assertEqual(rc, 2, (args, o))
            self.assertIn(word, o, args)
        self.assertEqual(self.item(ids[0])["state"], "running")
        self.go()
        out, err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(self.unfinished(), 0)
        rc, o = self.ans("plan", "--fake")                            # 終わった後は、全体の操作もできる
        self.assertEqual(rc, 0, o)

    def test_permit_revoked_during_the_call_stops_the_item_at_the_next_boundary(self):
        ids = self.setup_items(1)
        before = len(self.intents())
        p = self.slow_run("run", ids[0], "--fake")
        self.wait_mark("call1")
        self.assertEqual(self.ans("revoke", ids[0])[0], 0)
        self.go()
        out, err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertIn("許可が外れました", out)
        self.assertEqual(len(self.intents()) - before, 1)             # 確認の呼び出しには進まない
        self.assertEqual(self.unfinished(), 0)
        self.assertNotEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(lease.all_leases(self.data), [])

    def test_night_does_nothing_while_another_run_is_in_progress(self):
        ids = self.setup_items(2)
        p = self.slow_run("run", ids[0], "--fake")
        self.wait_mark("call1")
        rc, o = self.ans("night", "--attended", "--fake")
        self.assertEqual(rc, 0, o)
        self.assertIn("他の実行中のため、何もしませんでした", o)
        self.assertEqual(self.item(ids[1])["state"], "ready")
        self.go()
        p.communicate(timeout=120)


# ---------------------------------------------------------------- 停止指示
class Stop(Base):
    def test_stop_waits_for_the_call_in_flight_and_makes_no_new_call(self):
        ids = self.setup_items(2)
        before = len(self.intents())
        p = self.slow_run("run", "--fake", delay=3.0)
        self.wait_mark("call1")
        rc, o = self.ans("stop")
        self.assertEqual(rc, 0, o)
        out, err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertIn("停止の依頼", out)
        self.assertEqual(len(self.intents()) - before, 1)             # 実行中の 1 回だけ。停止の後に、新しい呼び出しはない
        self.assertEqual(self.unfinished(), 0)                        # 実行中だった呼び出しは、完了を待って結果を記録した
        self.assertFalse((self.marks / "call2").exists())
        r = self.runs(ids[0])[-1]
        self.assertEqual(r["interrupted"]["category"], "stop")
        self.assertEqual(r["calls"], 1)
        self.assertEqual(self.item(ids[0])["state"], "ready")
        self.assertEqual(self.item(ids[1])["state"], "ready")         # 次の仕事は始めない
        self.assertEqual(lease.all_leases(self.data), [])
        rc, o = self.ans("resume", "--fake")                          # 続きから（済んだ呼び出しは、やり直さない）
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(len(self.intents()) - before, 2)

    def test_stop_is_not_cleared_by_a_run_that_is_refused(self):
        ids = self.setup_items(2)
        p = self.slow_run("run", ids[0], "--fake")
        self.wait_mark("call1")
        self.assertEqual(self.ans("stop")[0], 0)
        rc, o = self.ans("run", ids[1], "--fake")                     # 断られる実行が、実行中の仕事への停止の依頼を消さない
        self.assertEqual(rc, 2, o)
        self.assertTrue((self.data / "STOP").exists())
        self.go()
        out, err = p.communicate(timeout=120)
        self.assertIn("停止の依頼", out)
        self.assertNotEqual(self.item(ids[0])["state"], "accepted")


# ---------------------------------------------------------------- 異常終了と再起動
class CrashAndRestart(Base):
    def test_killed_run_is_recovered_and_the_unknown_call_stays_counted(self):
        ids = self.setup_items(2)
        before = len(self.intents())
        p = self.slow_run("run", ids[0], "--fake", delay=120)
        self.wait_mark("call1")
        p.kill()
        p.wait()
        self.assertEqual(self.item(ids[0])["state"], "running")       # 強制終了の直後：実行中のまま、実行権も残っている
        self.assertEqual([i for i, _, live, _ in lease.all_leases(self.data)], [ids[0]])
        self.assertEqual(self.unfinished(), 1)                        # 呼んだかどうか分からない呼び出し
        rc, o = self.ans("run", ids[1], "--fake")                     # 次の操作が、回収して知らせる。ほかの仕事は実行できる
        self.assertEqual(rc, 0, o)
        self.assertIn(f"{ids[0]}: 前の実行が途中で終わっていました", o)
        self.assertEqual(self.item(ids[1])["state"], "accepted")
        self.assertEqual(self.item(ids[0])["state"], "ready")
        r = self.runs(ids[0])[-1]
        self.assertEqual(r["interrupted"]["category"], "crash")
        self.assertEqual(lease.all_leases(self.data), [])
        self.assertEqual(self.unfinished(), 1)                        # 回収しても、使ったものとして数えたまま
        rc, o = self.ans("runs")
        self.assertIn("実行していたプロセスが終了しました", o)
        rc, o = self.ans("resume", "--fake")                          # 再起動：同じ実行の記録の続き
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.item(ids[0])["state"], "accepted")
        self.assertEqual(len(self.runs(ids[0])), 1)
        self.assertEqual(len(self.intents()) - before, 1 + 2 + 2)     # 不明の 1 回＋T002 の 2 回＋T001 のやり直し 2 回。不明の分は消えない
        self.assertEqual(self.unfinished(), 1)

    def test_unknown_call_after_a_crash_counts_against_the_cap(self):
        ids = self.setup_items(1)
        used = len(self.intents())
        pol = self.root / "policy.json"
        pol.write_text(json.dumps({"max_calls_per_day": used + 2}), encoding="utf-8")      # ちょうど 1 回の実行の分
        self.env["ANS_POLICY"] = str(pol)
        p = self.slow_run("run", ids[0], "--fake", delay=120)
        self.wait_mark("call1")
        p.kill()
        p.wait()
        rc, o = self.ans("resume", "--fake")
        self.assertEqual(rc, 0, o)
        self.assertIn("1日の呼び出し回数の上限", o)                    # 不明の 1 回を数えるので、やり直しの 2 回目で上限に達する
        self.assertEqual(len(self.intents()), used + 2)
        self.assertNotEqual(self.item(ids[0])["state"], "accepted")

    def test_killed_run_does_not_leave_the_global_lock(self):
        ids = self.setup_items(1)
        p = self.slow_run("run", ids[0], "--fake", delay=120)
        self.wait_mark("call1")
        p.kill()
        p.wait()
        t0 = time.time()
        rc, o = self.ans("backlog")
        self.assertEqual(rc, 0, o)
        rc, o = self.ans("allow", ids[0], "--yes")                    # 回収の後は、その仕事への操作もできる
        self.assertEqual(rc, 0, o)
        self.assertLess(time.time() - t0, 30)

    def test_live_lease_is_never_reclaimed_automatically(self):
        p = self.helper("lease", self.data, "T001", 0, 60)
        self.assertEqual(p.stdout.readline().strip(), "1")
        self.assertEqual(lease.recover(self.data), [])
        self.assertIn("T001", lease.others(self.data))
        with self.assertRaises(fsutil.StoreError):
            lease.acquire(self.data, "T001")
        p.kill()
        p.wait()
        self.assertEqual(len(lease.recover(self.data)), 1)
        self.assertEqual(lease.others(self.data), {})


class CrashPoints(Base):
    """障害注入（プロセスの中）。どの点で落ちても、次の実行で回収して、続きから完了する。呼び出しは数えられたまま。"""

    def setUp(self):
        super().setUp()
        self.old = os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        self.addCleanup(self._restore)

    def _restore(self):
        fsutil.FAULT = None
        if self.old is None:
            os.environ.pop("ANS_DATA", None)
        else:
            os.environ["ANS_DATA"] = self.old

    def cli(self, *a):
        from ai_night_shift import dialogue
        return dialogue.run_cli(list(a))

    def test_every_new_crash_point_recovers(self):
        for point, lost in (("lease:after_acquire", 0), ("call:after_intent", 1), ("call:before_result", 1), ("lease:before_release", 0)):
            with self.subTest(point=point):
                d = self.root / point.replace(":", "_")
                os.environ["ANS_DATA"] = str(d)
                self.data = d
                for c in (["add", "仕事"], ["plan", "--fake"], ["allow", "T001", "--yes"]):
                    self.assertEqual(self.cli(*c)[0], 0)
                before = len(self.intents())
                fsutil.FAULT = point
                with self.assertRaises(fsutil.SimulatedCrash):
                    self.cli("run", "T001", "--fake")
                fsutil.FAULT = None
                self.assertFalse(fsutil.holding(d))                    # 全体のロックは残らない
                self.assertEqual(self.unfinished(), lost)
                rc, o = self.cli("run", "--fake")
                self.assertEqual(rc, 0, o)
                self.assertIn("片づけました" if point.startswith("lease:") else "前の実行が途中で終わっていました", o)
                self.assertEqual(self.item("T001")["state"], "accepted", o)
                self.assertEqual(lease.all_leases(d), [])
                self.assertEqual(self.unfinished(), lost)              # 不明の呼び出しは、数えたまま
                self.assertEqual(len(self.runs("T001")), 1)
                self.assertGreaterEqual(len(self.intents()) - before, 2 + lost)


class LockIsYieldedOnlyByItemRuns(Base):
    def test_plan_keeps_the_lock_and_run_yields_it(self):
        from ai_night_shift import ai
        seen = {}
        orig = ai.RuleFake.invoke

        def spy(s, req):
            seen[req.purpose] = (self.data / "lock").exists()
            return orig(s, req)
        old = os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        ai.RuleFake.invoke = spy
        try:
            from ai_night_shift import dialogue
            for c in (["add", "仕事"], ["plan", "--fake"], ["allow", "T001", "--yes"], ["run", "T001", "--fake"]):
                self.assertEqual(dialogue.run_cli(c)[0], 0)
        finally:
            ai.RuleFake.invoke = orig
            if old is None:
                os.environ.pop("ANS_DATA", None)
            else:
                os.environ["ANS_DATA"] = old
        self.assertTrue(seen["organize"])                             # 全体を作り変える操作は、AI を待つ間もロックを持つ（従来どおり）
        self.assertFalse(seen["code"])                                # 仕事の実行は、AI を待つ間は手放す
        self.assertFalse(seen["verify"])
        self.assertFalse((self.data / "lock").exists())


if __name__ == "__main__":
    unittest.main()
