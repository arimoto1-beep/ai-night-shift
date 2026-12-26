"""複数の仕事の同時実行（段階 3）。調整役（ans run）が起動する実行のプロセスを、実際に複数動かす並行試験（Fake。実 AI は呼ばない）。
Fake の応答の遅延・印・障害注入は、tests/par_site/sitecustomize.py（PYTHONPATH で読み込む。製品のコードには手を入れない）。"""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from ai_night_shift import fsutil, lease, parallel
from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Ledger
from tests.test_parallel_foundation import PROCS, ROOT, Base

SITE = str(ROOT / "tests" / "par_site")


class PBase(Base):
    def setUp(self):
        super().setUp()
        self.env.update(PYTHONPATH=SITE + os.pathsep + str(ROOT), ANS_PAR_MARKS=str(self.marks), ANS_PAR_DELAY="0")
        self.left = set()
        self.policy(max_calls_per_run=100)

    def policy(self, **kw):
        p = self.root / "policy.json"
        cur = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        cur.update(kw)
        p.write_text(json.dumps(cur), encoding="utf-8")
        self.env["ANS_POLICY"] = str(p)

    def prepare(self, n, par, edit=None):
        for k in range(1, n + 1):
            self.assertEqual(self.ans("add", f"仕事{k}")[0], 0)
        self.assertEqual(self.ans("plan", "--fake")[0], 0)
        ids = [f"T{k:03d}" for k in range(1, n + 1)]
        if edit:
            for iid in ids:
                p = self.data / "items" / f"{iid}.json"
                it = json.loads(p.read_text(encoding="utf-8"))
                edit(it)
                p.write_text(json.dumps(it, ensure_ascii=False), encoding="utf-8")
        rc, o = self.ans("allow", *ids, "--yes")
        self.assertEqual(rc, 0, o)
        if par > 1:
            rc, o = self.ans("parallel", str(par), "--yes")
            self.assertEqual(rc, 0, o)
        self.base = len(self.intents())
        self.left = {x.name for x in self.marks.glob("*")} if self.marks.exists() else set()      # 準備の plan が残した印
        return ids

    def bg(self, *a, **env):
        p = subprocess.Popen([sys.executable, "-m", "ai_night_shift", *a], env={**self.env, **env}, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace")
        self.procs.append(p)
        return p

    def run_ans(self, *a, **env):
        r = subprocess.run([sys.executable, "-m", "ai_night_shift", *a], env={**self.env, **env}, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        return r.returncode, r.stdout + r.stderr

    def wait_marks(self, *patterns, timeout=90):
        """準備（prepare）の後に現れた印を待つ。準備の plan が残した印は数えない（数えると、実行が始まる前に先へ進む）。"""
        end = time.time() + timeout
        while time.time() < end:
            if self.marks.exists() and all(any(x.name not in self.left for x in self.marks.glob(p)) for p in patterns):
                return
            time.sleep(0.02)
        self.fail(f"印 {patterns} が現れませんでした: {sorted(p.name for p in self.marks.glob('*')) if self.marks.exists() else []}")

    def spans(self):
        """{印の名前: (開始, 終了 or None)}"""
        out = {}
        for s in self.marks.glob("*.start"):
            e = s.with_suffix(".end")
            out[s.stem] = (float(s.read_text()), float(e.read_text()) if e.exists() else None)
        return out

    def span_of(self, item):
        v = [x for k, x in self.spans().items() if k.startswith(item + "_")]
        return min(a for a, _ in v), max(b for _, b in v)

    def max_concurrency(self):
        ev = []
        for a, b in self.spans().values():
            ev += [(a, 1), (b if b is not None else a, -1)]
        cur = best = 0
        for _, d in sorted(ev, key=lambda x: (x[0], x[1])):
            cur += d
            best = max(best, cur)
        return best

    def new_intents(self):
        return len(self.intents()) - self.base

    def states(self, ids):
        return [self.item(i)["state"] for i in ids]


# ---------------------------------------------------------------- 設定
class Setting(PBase):
    def test_default_is_one_and_the_user_can_change_it(self):
        self.assertEqual(parallel.setting(self.data), 1)
        rc, o = self.ans("parallel")
        self.assertIn("設定 1", o)
        rc, o = self.ans("parallel", "3", "--yes")
        self.assertEqual(rc, 0, o)
        self.assertIn("あと 2 回が完了しえます", o)                    # 止まる条件の後に完了しうる呼び出しを、設定のときに示す
        self.assertEqual(parallel.setting(self.data), 3)
        rc, o = self.ans("parallel", "1", "--yes")
        self.assertEqual(parallel.setting(self.data), 1)

    def test_limits(self):
        for bad in ("0", str(parallel.HARD_MAX + 1)):
            rc, o = self.ans("parallel", bad, "--yes")
            self.assertEqual(rc, 2, o)
        rc, o = self.ans("parallel", "2")                             # 端末でなく、--yes もない：変えない
        self.assertEqual(rc, 2, o)
        self.assertEqual(parallel.setting(self.data), 1)
        self.policy(max_parallel_runs=1)                              # 方針ファイルで禁止できる
        rc, o = self.ans("parallel", "2", "--yes")
        self.assertEqual(rc, 2, o)

    def test_effective_number_falls_back_to_one(self):
        pol = dict(DEFAULT_POLICY)
        parallel.set_setting(self.data, 3, pol)
        self.assertEqual(parallel.effective(self.data, pol), (3, ""))
        self.assertEqual(parallel.effective(self.data, pol, unattended=True)[0], 1)              # 無人運用は 1 つずつ
        self.assertEqual(parallel.effective(self.data, {**pol, "quota_week_ceiling": 0.8})[0], 1)   # 利用枠の天井を設定している環境
        self.assertEqual(parallel.effective(self.data, {**pol, "max_parallel_runs": 2})[0], 2)
        (self.data / "parallel.json").write_text("{broken")
        self.assertEqual(parallel.setting(self.data), 1)              # 壊れた設定は 1（安全側）

    def test_setting_is_refused_while_a_run_is_in_progress(self):
        ids = self.prepare(1, 1)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("*.start")
        self.assertEqual(self.new_intents(), 1)                       # 実行は始まっていて、AI の呼び出しの最中
        rc, o = self.ans("parallel", "2", "--yes")
        self.assertEqual(rc, 2, o)
        self.assertEqual(parallel.setting(self.data), 1)              # 設定は変わっていない
        self.assertIsNone(p.poll())                                   # 断られたのは、実行の最中
        self.go()
        out, _ = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out)


class Conflicts(unittest.TestCase):
    def test_related_items_do_not_run_together(self):
        items = {"A": {}, "B": {"depends_on": ["A"]}, "C": {"depends_on": ["B"]}, "D": {"relates_to": ["A"]}, "E": {"blocked_by": ["A"]},
                 "W": {"scope": "product_wide"}, "X": {}}
        c = parallel.conflicts
        self.assertFalse(c(items, "A", []))
        self.assertFalse(c(items, "X", ["A"]))
        self.assertTrue(c(items, "B", ["A"]))
        self.assertTrue(c(items, "A", ["B"]))
        self.assertTrue(c(items, "C", ["A"]))                         # 間接の依存
        self.assertTrue(c(items, "D", ["A"]))
        self.assertTrue(c(items, "A", ["D"]))
        self.assertTrue(c(items, "E", ["A"]))
        self.assertTrue(c(items, "W", ["X"]))                         # 製品全体の条件を持つ仕事は、単独
        self.assertTrue(c(items, "X", ["W"]))
        self.assertTrue(c(items, "A", ["A"]))


# ---------------------------------------------------------------- 同時実行
class Execution(PBase):
    def test_items_run_at_the_same_time_in_separate_work_areas(self):
        ids = self.prepare(4, 2)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="1.0")
        self.assertEqual(rc, 0, o)
        self.assertIn("同時に実行する仕事の数: 最大 2", o)
        self.assertEqual(self.states(ids), ["accepted"] * 4)
        self.assertEqual(self.max_concurrency(), 2)                   # 同時に 2 つまで（3 つ以上にはならない）
        self.assertEqual(self.new_intents(), 8)
        self.assertEqual(self.unfinished(), 0)
        self.assertEqual([len(self.runs(i)) for i in ids], [1] * 4)
        work = Path(str(self.data) + "_work")
        self.assertEqual(sorted(p.name for p in work.iterdir()), ids)     # 作業領域は、仕事ごと
        self.assertEqual(lease.all_leases(self.data), [])
        self.assertIsNone(lease.batch_live(self.data))
        self.assertEqual(len({r["run"] for r in self.intents()[self.base:]}), 1)      # 呼び出しは、1 つのまとめた実行として数える

    def test_default_setting_runs_one_at_a_time_without_workers(self):
        ids = self.prepare(3, 1)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.3")
        self.assertEqual(rc, 0, o)
        self.assertNotIn("同時に実行する仕事の数", o)
        self.assertEqual(self.states(ids), ["accepted"] * 3)
        self.assertEqual(self.max_concurrency(), 1)
        self.assertFalse(any(k.startswith("T0") for k in self.spans()))   # 実行のプロセス（run-worker）は使っていない

    def test_dependent_item_waits_and_unrelated_item_runs_alongside(self):
        def edit(it):
            if it["id"] == "T002":
                it["depends_on"] = ["T001"]
        ids = self.prepare(3, 3, edit)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="1.0")
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.states(ids), ["accepted"] * 3)
        a, b, c = (self.span_of(i) for i in ids)
        self.assertGreaterEqual(b[0], a[1])                           # T002 は、T001 が終わってから
        self.assertLess(c[0], a[1])                                   # T003 は、T001 と同時に
        self.assertEqual(self.max_concurrency(), 2)

    def test_related_and_product_wide_items_do_not_overlap(self):
        def edit(it):
            if it["id"] == "T002":
                it["relates_to"] = ["T001"]
            if it["id"] == "T003":
                it["scope"] = "product_wide"
        ids = self.prepare(3, 3, edit)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.7")
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.states(ids), ["accepted"] * 3)
        self.assertEqual(self.max_concurrency(), 1)


# ---------------------------------------------------------------- 上限の共有
class SharedCaps(PBase):
    def test_per_run_cap_is_shared_by_all_workers(self):
        ids = self.prepare(4, 4)
        self.policy(max_calls_per_run=6)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.5")
        self.assertEqual(rc, 0, o)
        self.assertIn("今回の実行の呼び出し回数の上限", o)
        self.assertEqual(self.new_intents(), 6)                       # 4 つの実行の合計で 6 回（実行ごとに 6 回ではない）
        self.assertEqual(self.unfinished(), 0)
        self.assertEqual(lease.all_leases(self.data), [])
        self.assertTrue(all(s in ("accepted", "ready") for s in self.states(ids)), self.states(ids))

    def test_daily_cap_is_never_exceeded_and_resume_completes(self):
        ids = self.prepare(4, 4)
        self.policy(max_calls_per_day=len(self.intents()) + 5)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.5")
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.new_intents(), 5)
        self.assertEqual(self.unfinished(), 0)
        self.policy(max_calls_per_day=1000)
        for _ in range(3):
            rc, o = self.run_ans("resume", "--fake")
            self.assertEqual(rc, 0, o)
            rc, o = self.run_ans("run", "--fake")
        self.assertEqual(self.states(ids), ["accepted"] * 4, o)
        self.assertEqual([len(self.runs(i)) for i in ids], [1] * 4)   # 途中の実行は、同じ記録の続き
        self.assertEqual(self.new_intents(), 8)                       # 済んだ呼び出しは、やり直さない

    def test_safety_stop_in_one_item_stops_new_calls_in_the_others(self):
        ids = self.prepare(4, 2)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.5", ANS_PAR_DELAYS="T002=3", ANS_PAR_STATUS="safety@T001")
        self.assertEqual(rc, 0, o)
        self.assertIn("安全停止", o)
        self.assertIn("同時に実行していたほかの仕事が止まったため", o)
        self.assertEqual(self.new_intents(), 2)                       # T001 の 1 回と、そのとき実行中だった T002 の 1 回だけ
        self.assertEqual(self.unfinished(), 0)                        # 実行中の呼び出しは、完了を待って記録した
        self.assertEqual(self.states(ids[2:]), ["ready", "ready"])    # 新しい仕事は始めない
        self.assertEqual(self.runs("T001")[-1]["interrupted"]["category"], "safety")


# ---------------------------------------------------------------- 二重実行
class DoubleRun(PBase):
    def test_second_run_is_refused_while_a_batch_is_in_progress(self):
        ids = self.prepare(3, 2)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        for args in (("run", "--fake"), ("run", "T003", "--fake"), ("run", "T001", "--fake"), ("resume", "--fake")):
            rc, o = self.ans(*args)
            self.assertEqual(rc, 2, (args, o))
        rc, o = self.ans("run-worker", "T003", "--batch", "nope", "--t0", "0", "--fake")      # 調整役のいない実行のプロセスは、実行しない
        self.assertEqual(rc, 2, o)
        rc, o = self.ans("night", "--attended", "--fake")
        self.assertIn("他の実行中のため、何もしませんでした", o)
        self.assertEqual(self.item("T003")["state"], "ready")
        self.go()
        out, _ = p.communicate(timeout=180)
        self.assertEqual(p.returncode, 0, out)
        self.assertEqual(self.states(ids), ["accepted"] * 3)
        self.assertEqual(self.new_intents(), 6)
        self.assertEqual([len(self.runs(i)) for i in ids], [1] * 3)

    def test_two_workers_for_the_same_item_execute_it_once(self):
        ids = self.prepare(1, 1)
        lease.batch_begin(self.data, "b1", 4, t0=time.time(), fake=True)                         # この試験のプロセスが、調整役の役をする
        try:
            ps = [self.bg("run-worker", "T001", "--batch", "b1", ANS_PAR_DELAY="1.0") for _ in range(4)]
            res = [(p.communicate(timeout=180)[0], p.returncode) for p in ps]
        finally:
            lease.batch_end(self.data, "b1")
        self.assertEqual(self.item("T001")["state"], "accepted", res)
        self.assertEqual(len(self.runs("T001")), 1)
        self.assertEqual(self.new_intents(), 2, res)
        self.assertNotIn("Traceback", "".join(o for o, _ in res))


# ---------------------------------------------------------------- 停止・許可の取り消し
class StopAndRevoke(PBase):
    def test_stop_waits_for_all_calls_in_flight_and_starts_nothing_new(self):
        ids = self.prepare(4, 2)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="3")
        self.wait_marks("T001_*.start", "T002_*.start")
        rc, o = self.ans("stop")
        self.assertEqual(rc, 0, o)
        t_stop = fsutil.iso(fsutil.utc_now())
        out, _ = p.communicate(timeout=180)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("停止の依頼", out)
        self.assertEqual(self.new_intents(), 2)                       # 実行中だった 2 回だけ
        self.assertEqual(self.unfinished(), 0)                        # どちらも、完了を待って結果を記録した
        self.assertTrue(all(r["ts"] <= t_stop for r in self.intents()))   # 停止の依頼の後に始まった呼び出しはない
        self.assertEqual(self.states(ids), ["ready"] * 4)
        self.assertEqual([self.runs(i)[-1]["interrupted"]["category"] for i in ids[:2]], ["stop", "stop"])
        self.assertEqual(lease.all_leases(self.data), [])
        rc, o = self.run_ans("resume", "--fake")
        rc, o = self.run_ans("run", "--fake")
        self.assertEqual(self.states(ids), ["accepted"] * 4, o)
        self.assertEqual(self.new_intents(), 8)

    def test_revoked_item_stops_and_the_other_continues(self):
        ids = self.prepare(2, 2)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        self.assertEqual(self.ans("revoke", "T002")[0], 0)
        self.go()
        out, _ = p.communicate(timeout=180)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("T002: 許可が外れました", out)
        self.assertEqual(self.item("T001")["state"], "accepted")
        self.assertNotEqual(self.item("T002")["state"], "accepted")
        self.assertEqual(self.new_intents(), 3)                       # T001 の 2 回と、T002 の実行中だった 1 回
        self.assertEqual(self.unfinished(), 0)

    def test_human_operations_are_not_blocked_during_a_batch(self):
        ids = self.prepare(3, 2)
        self.assertEqual(self.ans("revoke", "T003")[0], 0)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        self.assertFalse((self.data / "lock").exists())               # 調整役も、実行のプロセスも、待つ間はロックを持たない
        for args in (("add", "登録"), ("backlog",), ("delegate", "T003", "--to", "x", "--yes"), ("delegations",)):
            rc, o = self.ans(*args)
            self.assertEqual(rc, 0, (args, o))
        for args in (("adopt", "T001"), ("cancel", "T002"), ("plan", "--fake")):
            rc, o = self.ans(*args)
            self.assertEqual(rc, 2, (args, o))
        self.go()
        out, _ = p.communicate(timeout=180)
        self.assertEqual(self.states(ids[:2]), ["accepted"] * 2, out)


class StopRace(PBase):
    """停止の依頼と、呼び出しの開始（枠の確保）の競合。停止の依頼を書いた後に、新しい意図が 1 つも書かれないこと。"""

    def test_no_reservation_is_written_after_the_stop_request(self):
        code = ("import sys,time; sys.path.insert(0, sys.argv[1])\n"
                "from pathlib import Path\n"
                "from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Ledger\n"
                "d = Path(sys.argv[2]); pol = {**DEFAULT_POLICY, 'max_calls_per_day': 10**6, 'max_calls_per_run': 10**6}\n"
                "def before():\n"
                "    if (d / 'STOP').exists(): raise BudgetStop('stop')\n"
                "while time.time() < float(sys.argv[3]): time.sleep(0.001)\n"
                "n = 0\n"
                "try:\n"
                "    while True:\n"
                "        Ledger(d).reserve(pol, 'b', 10, 'fake', 'race', before=before); n += 1\n"
                "except BudgetStop:\n"
                "    print(n)\n")
        for rnd in range(3):
            d = self.root / f"race{rnd}"
            d.mkdir()
            start = time.time() + 1.5
            ps = [subprocess.Popen([sys.executable, "-c", code, str(ROOT), str(d), str(start)], stdout=subprocess.PIPE, text=True, env=self.env) for _ in range(PROCS)]
            self.procs += ps
            time.sleep(1.5 + 0.4 + 0.1 * rnd)
            env = {**self.env, "ANS_DATA": str(d)}
            r = subprocess.run([sys.executable, "-m", "ai_night_shift", "stop"], env=env, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            with fsutil.hold(d, fsutil.APPEND_LOCK, timeout=60):      # ans stop が返った直後の数
                at_stop = Ledger(d).count_calls()
            got = [int(p.communicate(timeout=120)[0].strip()) for p in ps]
            total = Ledger(d).count_calls()
            self.assertGreater(at_stop, 0)
            self.assertEqual(total, at_stop, f"停止の依頼の後に {total - at_stop} 件の意図が書かれた")
            self.assertEqual(sum(got), total)                         # 各プロセスが確保できた数と、台帳が一致


class StopRaceReal(PBase):
    """停止の依頼と、実際の呼び出しの開始の競合（調整役と実行のプロセスを実際に動かす）。依頼の時刻は、枠の確保と同じロックの中で取るので、
    台帳の意図の時刻と前後を比べられる。停止の依頼より後に確保された呼び出しがなく、始まった呼び出しはすべて、確保済みで、結果まで記録されること。"""

    def test_no_call_is_reserved_or_started_unreserved_after_ans_stop(self):
        mid = 0
        for rnd, wait in enumerate((0.0, 0.12, 0.3, 0.55)):
            with self.subTest(wait=wait):
                self.data = self.root / f"sr{rnd}"
                self.data.mkdir()
                self.env["ANS_DATA"] = str(self.data)
                self.marks = self.root / f"sr_m{rnd}"
                self.env["ANS_PAR_MARKS"] = str(self.marks)
                ids = self.prepare(8, 4)
                p = self.bg("run", "--fake", ANS_PAR_DELAY="0.15")
                self.wait_marks("T00*_code_*.start")
                time.sleep(wait)
                rc, o = self.ans("stop")
                self.assertEqual(rc, 0, o)
                stop_ts = (self.data / "STOP").read_text(encoding="utf-8").split()[1]
                out = p.communicate(timeout=180)[0]
                self.assertEqual(p.returncode, 0, out)
                new = self.intents()[self.base:]
                late = [r for r in new if r["ts"] > stop_ts]
                self.assertEqual(late, [], f"停止の依頼（{stop_ts}）の後に確保された呼び出し: {[r['ts'] for r in late]}")
                starts = list(self.marks.glob("T0*.start"))
                self.assertEqual(len(starts), len(new))               # 始まった呼び出しは、すべて確保済み（確保のない呼び出しはない）
                self.assertEqual(len(list(self.marks.glob("T0*.end"))), len(new))       # 実行中だった呼び出しは、完了を待った
                self.assertEqual(self.unfinished(), 0)
                self.assertEqual(lease.all_leases(self.data), [])
                self.assertIsNone(lease.batch_live(self.data))
                self.assertTrue(all(s in ("accepted", "ready") for s in self.states(ids)), self.states(ids))
                if len(new) < 16:
                    mid += 1
                    self.assertIn("停止", out)
        self.assertGreaterEqual(mid, 3)                               # 実行の途中に当たった回が、十分ある


# ---------------------------------------------------------------- 異常終了と再起動
class Crash(PBase):
    def finish(self, ids, lost):
        for _ in range(2):
            rc, o = self.run_ans("resume", "--fake")
            self.assertEqual(rc, 0, o)
            rc, o = self.run_ans("run", "--fake")
        self.assertEqual(self.states(ids), ["accepted"] * len(ids), o)
        self.assertEqual([len(self.runs(i)) for i in ids], [1] * len(ids))
        self.assertEqual(self.unfinished(), lost)                     # 不明の呼び出しは、数えたまま
        self.assertEqual(lease.all_leases(self.data), [])

    def test_worker_killed_during_a_call(self):
        ids = self.prepare(3, 2)
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.5", ANS_PAR_KILL="code@T002")
        self.assertEqual(rc, 0, o)
        self.assertIn("T002: 実行のプロセスが異常終了しました", o)
        self.assertIn("T002: 前の実行が途中で終わっていました", o)       # 調整役が、その場で回収する
        self.assertEqual(self.item("T001")["state"], "accepted")
        self.assertEqual(self.item("T003")["state"], "accepted")       # ほかの仕事は続ける
        self.assertEqual(self.item("T002")["state"], "ready")
        self.assertEqual(self.runs("T002")[-1]["interrupted"]["category"], "crash")
        self.assertEqual(self.unfinished(), 1)
        self.assertEqual(self.new_intents(), 5)
        self.finish(ids, 1)
        self.assertEqual(self.new_intents(), 7)                       # 不明の 1 回＋やり直しの 2 回

    def test_fault_injection_in_a_worker(self):
        for point, lost in (("lease:after_acquire", 0), ("call:after_intent", 1), ("call:before_result", 1), ("run:after_exec", 0), ("run:after_verify", 0),
                            ("lease:before_release", 0)):
            with self.subTest(point=point):
                self.data = self.root / point.replace(":", "_")
                self.data.mkdir()
                self.env["ANS_DATA"] = str(self.data)
                self.marks = self.root / ("m_" + point.replace(":", "_"))
                self.env["ANS_PAR_MARKS"] = str(self.marks)
                ids = self.prepare(3, 2)
                rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.3", ANS_PAR_FAULT=f"{point}@T002")
                self.assertEqual(rc, 0, o)
                self.assertIn("T002: 実行のプロセスが異常終了しました", o)
                self.assertEqual(self.item("T001")["state"], "accepted", o)
                self.assertEqual(self.item("T003")["state"], "accepted", o)
                self.assertEqual(lease.all_leases(self.data), [])
                self.assertEqual(self.unfinished(), lost)
                self.finish(ids, lost)

    def test_coordinator_killed_workers_finish_their_own_item_only(self):
        ids = self.prepare(4, 2)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        p.kill()
        p.wait()
        rc, o = self.ans("run", "--fake")                             # 実行のプロセスが生きている間は、次の実行を始めない
        self.assertEqual(rc, 2, o)
        self.go()
        end = time.time() + 90
        while time.time() < end and lease.all_leases(self.data):
            time.sleep(0.1)
        self.assertEqual(lease.all_leases(self.data), [])
        self.assertEqual(self.states(ids), ["accepted", "accepted", "ready", "ready"])      # 自分の仕事だけを終え、新しい仕事は始まらない
        self.assertEqual(self.new_intents(), 4)
        self.assertEqual(self.unfinished(), 0)
        self.assertIsNone(lease.batch_live(self.data))
        rc, o = self.run_ans("run", "--fake")                         # 再起動
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.states(ids), ["accepted"] * 4)
        self.assertEqual(self.new_intents(), 8)


class TimeCap(PBase):
    """1 回の実行の時間の上限は、まとめた実行の開始から数える（実行のプロセスごとに数え直さない）。"""

    def test_time_cap_is_counted_from_the_start_of_the_batch(self):
        cap = 4
        ids = self.prepare(6, 2)
        self.policy(max_run_seconds=cap)
        t = time.time()
        rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="1.5")
        self.assertEqual(rc, 0, o)
        self.assertIn("今回の実行の全体の時間の上限に達しました", o)
        new = self.intents()[self.base:]
        ep = lambda s: time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")) + float(s[19:23])       # noqa: E731
        self.assertLess(ep(new[-1]["ts"]) - ep(new[0]["ts"]), cap)    # 最初の呼び出しから上限の秒数を過ぎた後に、確保された呼び出しはない
        self.assertEqual(self.states(ids[:2]), ["accepted", "accepted"])
        self.assertTrue(all(s == "ready" for s in self.states(ids[2:])), self.states(ids))      # 後から始まった実行のプロセスも、同じ開始時刻で止まる
        # 実行のプロセスごとに数え直していたら、2 巡目・3 巡目の仕事（それぞれ 3 秒）も上限の中で終わり、12 回になる
        self.assertLessEqual(len(new), 6)
        self.assertGreaterEqual(len(new), 4)
        self.assertEqual(self.unfinished(), 0)
        self.assertEqual(lease.all_leases(self.data), [])
        self.policy(max_run_seconds=900)
        for _ in range(3):
            rc, o = self.run_ans("resume", "--fake")
            self.assertEqual(rc, 0, o)
            rc, o = self.run_ans("run", "--fake")
        self.assertEqual(self.states(ids), ["accepted"] * 6, o)


class CrashConsistency(PBase):
    """異常終了の後の、利用回数と状態の整合性。"""

    def consistent(self, ids):
        recs = Ledger(self.data).records()
        intents = [r["call_id"] for r in recs if r["type"] == "intent"]
        results = [r["call_id"] for r in recs if r["type"] == "result"]
        self.assertEqual(len(set(intents)), len(intents))
        self.assertEqual(len(set(results)), len(results))             # 結果は、呼び出しごとに 1 つまで
        self.assertTrue(set(results) <= set(intents))                 # 意図のない結果はない
        self.assertEqual(Ledger(self.data).count_calls(), len(intents))        # 結果のない呼び出しも、回数に数える
        self.assertEqual(self.unfinished(), len(intents) - len(results))
        self.assertEqual(lease.all_leases(self.data), [])
        self.assertIsNone(lease.batch_live(self.data))
        for i in ids:
            it, rs = self.item(i), self.runs(i)
            self.assertNotEqual(it["state"], "running", i)
            self.assertLessEqual(sum(1 for r in rs if r.get("outcome") == "accepted"), 1, i)       # 完了は 1 回まで
            self.assertEqual(it["state"] == "accepted", any(r.get("outcome") == "accepted" for r in rs), i)
            for r in rs[:-1]:
                self.assertTrue(r.get("outcome") or r.get("interrupted"), r["id"])       # 開いたままの古い記録はない
        return len(intents) - len(results)

    def test_everything_killed_at_once_then_counts_and_states_agree(self):
        """調整役と、実行のプロセスのすべてを、呼び出しの最中に強制終了する（電源断に近い）。"""
        ids = self.prepare(4, 2)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60", ANS_PAR_KILL="code@T002")       # T002 は呼び出しの最中に落ちる → 調整役が回収して T003 を始める
        self.wait_marks("T001_*.start", "T002_*.start", "T003_*.start")
        pids = [info["pid"] for _, info, live, _ in lease.all_leases(self.data) if live]
        self.assertEqual(len(pids), 2)
        p.kill()
        p.wait()
        for pid in pids:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True) if os.name == "nt" else os.kill(pid, 9)
        end = time.time() + 30
        while time.time() < end and any(live for _, _, live, _ in lease.all_leases(self.data)):
            time.sleep(0.05)
        self.assertEqual(self.new_intents(), 3)
        rc, o = self.ans("list")                                      # 再起動後の最初の操作で、片づく
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.consistent(ids), 3)                     # 結果の分からない 3 回は、数えたまま
        self.assertEqual(self.states(ids), ["ready"] * 4)
        self.assertEqual([self.runs(i)[-1]["interrupted"]["category"] for i in ids[:3]], ["crash"] * 3)
        # 分からない 3 回は、1 日の上限から引かれている：残りの 8 回に 1 回足りない上限では、終わらない
        self.policy(max_calls_per_day=len(self.intents()) + 7)
        for _ in range(2):
            rc, o = self.run_ans("resume", "--fake")
            self.assertEqual(rc, 0, o)
            rc, o = self.run_ans("run", "--fake")
            self.assertEqual(rc, 0, o)
        self.assertEqual(self.new_intents(), 3 + 7)
        self.assertLess(self.states(ids).count("accepted"), 4)
        self.assertEqual(self.consistent(ids), 3)
        self.policy(max_calls_per_day=1000)
        for _ in range(3):
            rc, o = self.run_ans("resume", "--fake")
            self.assertEqual(rc, 0, o)
            rc, o = self.run_ans("run", "--fake")
            self.assertEqual(rc, 0, o)
        self.assertEqual(self.states(ids), ["accepted"] * 4, o)
        self.assertEqual(self.new_intents(), 3 + 8)                   # 分からない 3 回＋やり直しを含む 8 回。済んだ呼び出しは、やり直さない
        self.assertEqual(self.consistent(ids), 3)

    def test_each_fault_point_leaves_counts_and_states_consistent(self):
        for k, (point, lost) in enumerate((("lease:after_acquire", 0), ("call:after_intent", 1), ("call:before_result", 1), ("run:after_exec", 0),
                                           ("run:after_verify", 0), ("lease:before_release", 0))):
            with self.subTest(point=point):
                self.data = self.root / f"cc{k}"
                self.data.mkdir()
                self.env["ANS_DATA"] = str(self.data)
                self.marks = self.root / f"cc_m{k}"
                self.env["ANS_PAR_MARKS"] = str(self.marks)
                ids = self.prepare(3, 3)
                rc, o = self.run_ans("run", "--fake", ANS_PAR_DELAY="0.3", ANS_PAR_FAULT=f"{point}@T002")
                self.assertEqual(rc, 0, o)
                self.assertEqual(self.consistent(ids), lost)
                for _ in range(2):
                    self.run_ans("resume", "--fake")
                    self.run_ans("run", "--fake")
                self.assertEqual(self.states(ids), ["accepted"] * 3)
                self.assertEqual(self.consistent(ids), lost)


class LaunchStructure(unittest.TestCase):
    """同時実行が起動するのは、このプログラム自身の決まったコマンドだけ。構造の検査の本体は tests/test_hd4.py（NoExecStructure）。
    ここでは、実際の起動を記録して、コマンドに入った語を確かめる。"""

    def test_launched_commands_contain_only_ids_even_with_hostile_text_in_the_data(self):
        """仕事の記録（題・目的・完了条件）や AI の応答に、コマンドに見える文字列があっても、起動コマンドには入らない。"""
        import io
        import shutil
        import tempfile
        from unittest import mock
        from ai_night_shift import cli
        root = Path(tempfile.mkdtemp(prefix="ans-launch-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        data = root / "data"
        old = {k: os.environ.get(k) for k in ("ANS_DATA", "ANS_POLICY")}
        os.environ["ANS_DATA"] = str(data)
        os.environ.pop("ANS_POLICY", None)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])
        evil = '"; calc & rm -rf / #  --profile opus --fake $(whoami) `id` -c "import os"'

        def ans(*a):
            out = io.StringIO()
            with mock.patch("sys.stdout", out), mock.patch("sys.stderr", out):
                rc = cli.main(list(a))
            return rc, out.getvalue()
        for k in range(3):
            self.assertEqual(ans("add", f"仕事{k} {evil}")[0], 0)
        self.assertEqual(ans("plan", "--fake")[0], 0)
        for k in range(1, 4):
            p = data / "items" / f"T{k:03d}.json"
            it = json.loads(p.read_text(encoding="utf-8"))
            it["title"] = it["purpose"] = evil
            p.write_text(json.dumps(it, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(ans("allow", "T001", "T002", "T003", "--yes")[0], 0)
        self.assertEqual(ans("parallel", "2", "--yes")[0], 0)
        seen = []
        real = subprocess.Popen

        def spy(cmd, **kw):
            seen.append((list(cmd), dict(kw)))
            return real(cmd, **kw)
        with mock.patch.object(parallel.subprocess, "Popen", spy):
            rc, o = ans("run", "--fake")
        self.assertEqual(rc, 0, o)
        self.assertEqual(len(seen), 3, o)
        batch = seen[0][0][6]
        self.assertRegex(batch, r"^[0-9a-f]{8}$")
        self.assertEqual(sorted(c for c, _ in seen), [[sys.executable, "-m", "ai_night_shift", "run-worker", f"T{k:03d}", "--batch", batch] for k in (1, 2, 3)])
        for _, kw in seen:
            self.assertEqual(set(kw), {"env", "stdin", "stdout", "stderr"})
            self.assertFalse(kw.get("shell"))
        self.assertEqual([json.loads((data / "items" / f"T{k:03d}.json").read_text(encoding="utf-8"))["state"] for k in (1, 2, 3)], ["accepted"] * 3)


# ---------------------------------------------------------------- 実行のプロセスの直接起動
class DirectWorker(PBase):
    """run-worker を、調整役を通さずに直接起動しても、承認・実行権・上限・同時実行の規則を迂回できない。"""

    def batch(self):
        return lease.batch_live(self.data)["id"]

    def test_refused_without_a_live_coordinator(self):
        ids = self.prepare(2, 2)
        for a in (("run-worker", "T001", "--batch", "deadbeef"), ("run-worker", "T001", "--batch", "R001")):
            rc, o = self.run_ans(*a)
            self.assertEqual(rc, 2, o)
            self.assertIn("調整役が見つかりません", o)
        (self.data / "runs").mkdir(exist_ok=True)                     # 調整役の記録を偽造しても、そのプロセスが生きていなければ動かない
        (self.data / "runs" / "batch.json").write_text(json.dumps({"id": "deadbeef", "pid": 999999, "start": 1.0, "max": 4, "t0": time.time(), "fake": True}), encoding="utf-8")
        rc, o = self.run_ans("run-worker", "T001", "--batch", "deadbeef")
        self.assertEqual(rc, 2, o)
        self.assertEqual(self.new_intents(), 0)
        self.assertEqual(self.states(ids), ["ready", "ready"])
        self.assertFalse(self.marks.exists() and list(self.marks.glob("T0*.start")))

    def test_execution_method_and_start_time_cannot_be_given_on_the_command_line(self):
        ids = self.prepare(3, 3)
        p = self.bg("run", "T001", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start")
        b = self.batch()
        for extra in (["--t0", str(time.time() + 10 ** 6)], ["--profile", "haiku"], ["--profile", "opus"], ["--fake"], ["--reference", "x.txt"], ["--max", "9"]):
            rc, o = self.run_ans("run-worker", "T002", "--batch", b, *extra)
            self.assertEqual(rc, 2, o)                                # 引数として受け付けない
        self.assertEqual(self.new_intents(), 1)
        self.assertEqual(self.item("T002")["state"], "ready")
        self.go()
        self.assertEqual(p.wait(timeout=120), 0)
        self.assertEqual(self.intents()[-1]["profile"], "fake")

    def test_approval_lease_and_wrong_batch_are_still_enforced(self):
        ids = self.prepare(3, 3)
        rc, o = self.ans("revoke", "T003")
        self.assertEqual(rc, 0, o)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        b = self.batch()
        rc, o = self.run_ans("run-worker", "T003", "--batch", b)      # 許可のない仕事
        self.assertNotIn("Traceback", o)
        self.assertEqual(self.item("T003")["state"], "ready", o)
        self.assertEqual(self.runs("T003"), [])
        rc, o = self.run_ans("run-worker", "T001", "--batch", b)      # 実行中の仕事（実行権は 1 つ）
        self.assertNotIn("Traceback", o)
        rc, o = self.run_ans("run-worker", "T002", "--batch", "0000beef")       # 別の番号
        self.assertEqual(rc, 2, o)
        self.assertEqual(self.new_intents(), 2)                       # 直接起動で増えた呼び出しはない
        self.go()
        self.assertEqual(p.wait(timeout=120), 0)
        self.assertEqual(self.states(ids), ["accepted", "accepted", "ready"])
        self.assertEqual([len(self.runs(i)) for i in ids], [1, 1, 0])
        self.assertEqual(self.new_intents(), 4)
        self.assertEqual(len(list(self.marks.glob("T003_*"))), 0)

    def test_max_parallel_cannot_be_exceeded_by_extra_workers(self):
        ids = self.prepare(3, 2)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        rc, o = self.run_ans("run-worker", "T003", "--batch", self.batch())
        self.assertEqual(rc, 2, o)
        self.assertIn("設定の最大に達しています", o)
        self.assertEqual(len(list(self.marks.glob("T003_*"))), 0)
        self.go()
        self.assertEqual(p.wait(timeout=120), 0)
        self.assertEqual(self.max_concurrency(), 2)
        self.assertEqual(self.states(ids), ["accepted"] * 3)          # T003 は、調整役が後で実行した
        self.assertEqual([len(self.runs(i)) for i in ids], [1, 1, 1])

    def test_related_item_cannot_be_started_alongside(self):
        def rel(it):
            if it["id"] == "T002":
                it["relates_to"] = ["T001"]
        ids = self.prepare(2, 3, edit=rel)
        p = self.bg("run", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start")
        rc, o = self.run_ans("run-worker", "T002", "--batch", self.batch())
        self.assertEqual(rc, 2, o)
        self.assertIn("関係があるため", o)
        self.assertEqual(len(list(self.marks.glob("T002_*"))), 0)
        self.go()
        self.assertEqual(p.wait(timeout=120), 0)
        self.assertEqual(self.states(ids), ["accepted"] * 2)

    def test_directly_started_worker_shares_the_caps_of_the_batch(self):
        ids = self.prepare(3, 3)
        self.policy(max_calls_per_run=3)
        p = self.bg("run", "T001", "T002", "--fake", ANS_PAR_DELAY="60")
        self.wait_marks("T001_*.start", "T002_*.start")
        q = self.bg("run-worker", "T003", "--batch", self.batch(), ANS_PAR_DELAY="60")      # 許可のある仕事を、直接起動（3 つ目として動く）
        self.wait_marks("T003_*.start")
        self.go()
        self.assertEqual(p.wait(timeout=120), 0)
        q.wait(timeout=120)
        self.assertEqual(self.new_intents(), 3)                       # 直接起動の分も、同じ「1 回の実行の上限」で数える
        self.assertEqual(self.unfinished(), 0)
        self.assertEqual(lease.all_leases(self.data), [])
        self.assertTrue(all(s != "running" for s in self.states(ids)))

if __name__ == "__main__":
    unittest.main()
