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
        end = time.time() + timeout
        while time.time() < end:
            if self.marks.exists() and all(list(self.marks.glob(p)) for p in patterns):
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
        rc, o = self.ans("parallel", "2", "--yes")
        self.assertEqual(rc, 2, o)
        self.go()
        p.communicate(timeout=120)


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
        lease.batch_begin(self.data, "b1", 2)                         # この試験のプロセスが、調整役の役をする
        try:
            ps = [self.bg("run-worker", "T001", "--batch", "b1", "--t0", repr(time.time()), "--fake", ANS_PAR_DELAY="1.0") for _ in range(4)]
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


class LaunchStructure(unittest.TestCase):
    """同時実行が起動するのは、このプログラム自身の決まったコマンドだけ（生成コード・提案コマンドを実行する経路にならない）。"""

    def test_only_one_fixed_launch_without_shell(self):
        import ast
        from ai_night_shift import parallel
        src = Path(parallel.__file__).read_text(encoding="utf-8")
        calls = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess"]
        self.assertEqual([c.func.attr for c in calls], ["Popen"])                       # 起動は 1 か所だけ
        c = calls[0]
        self.assertTrue(isinstance(c.args[0], ast.Call) and c.args[0].func.id == "worker_cmd")       # コマンドは worker_cmd が作るものだけ
        self.assertNotIn("shell", [k.arg for k in c.keywords])                          # シェルを通さない
        for word in ("os.system", "os.popen", "exec(", "eval(", "multiprocessing"):
            self.assertNotIn(word, src)

    def test_command_is_this_program_with_fixed_words(self):
        import sys
        from ai_night_shift import parallel
        cmd = parallel.worker_cmd("T001", "R0001", 1.5, True, "haiku", None)
        self.assertEqual(cmd[:4], [sys.executable, "-m", "ai_night_shift", "run-worker"])
        self.assertEqual(cmd[4:], ["T001", "--batch", "R0001", "--t0", "1.5", "--fake"])
        cmd = parallel.worker_cmd("T001", "R0001", 1.5, False, "haiku", "ref.txt")
        self.assertEqual(cmd[4:], ["T001", "--batch", "R0001", "--t0", "1.5", "--profile", "haiku", "--reference", "ref.txt"])

if __name__ == "__main__":
    unittest.main()
