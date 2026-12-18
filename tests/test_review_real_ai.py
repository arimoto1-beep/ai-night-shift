"""review-assist・review-exceptions のシステム試験を続けて行うスクリプト（systest.review_real_ai）。実 AI は呼ばない。"""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from systest import review_real_ai as rr


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ans-rr-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.cmds = []

    def fake_call(self, rcs):
        """実行器の代わり。呼ばれたコマンドを記録し、決めた終了コードを返す（結果のファイルも置く）。"""
        def call(cmd, **kw):
            self.cmds.append(cmd)
            name, real = cmd[3], "--real-ai" in cmd
            rc = rcs.get((name, real), 0)
            d = Path(cmd[cmd.index("--out") + 1]) / f"{name}-x-{'real' if real else 'fake'}"
            d.mkdir(parents=True)
            (d / "result.json").write_text(json.dumps({"verdict": "合格" if rc == 0 else "不合格", "passed": 1, "steps_total": 1, "failed": rc, "steps": [],
                                                       "metrics": {"real": {"calls": 2 if real else 0, "seconds": 1, "cost_usd": None}, "fake": {"calls": 0}}}), encoding="utf-8")
            return rc
        return call

    def main(self, argv, rcs=None, tty=True):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = rr.main(argv + ["--out", str(self.root)], call=self.fake_call(rcs or {}), tty=tty)
        return rc, out.getvalue()

    def names(self):
        return [(c[3], "--real-ai" in c) for c in self.cmds]


class Order(Base):
    def test_rehearsal_runs_fake_only(self):
        rc, out = self.main([])
        self.assertEqual(rc, 0)
        self.assertEqual(self.names(), [(n, False) for n in rr.FAKE])
        self.assertIn("実 AI の呼び出し: 合計 0 回", out)

    def test_real_runs_after_fake_and_passes_the_cap(self):
        rc, out = self.main(["--real-ai", "--max-ai-calls", "4"])
        self.assertEqual(rc, 0)
        self.assertEqual(self.names(), [(n, False) for n in rr.FAKE] + [(n, True) for n in rr.REAL])
        for c in self.cmds[len(rr.FAKE):]:
            self.assertEqual(c[c.index("--max-ai-calls") + 1], "4")
        self.assertIn("合計 4 回", out)
        s = json.loads(next(self.root.glob("review-real-*/summary.json")).read_text(encoding="utf-8"))
        self.assertEqual(s["verdict"], "合格")
        self.assertTrue(all(v["before"] == v["after"] for v in s["protect"].values()))

    def test_real_scenarios_are_the_ones_that_use_ai(self):
        from systest import runner
        for n in rr.REAL:
            self.assertEqual(runner.load_scenario(n)[0]["ai"], "interpret")
        self.assertLessEqual(rr.DEFAULT_CAP, runner.DEFAULT_CAP)


class Stops(Base):
    def test_real_ai_is_refused_without_a_terminal(self):
        rc, out = self.main(["--real-ai"], tty=False)
        self.assertEqual(rc, 2)
        self.assertEqual(self.cmds, [])
        self.assertIn("何もしていません", out)

    def test_fake_failure_stops_before_real_ai(self):
        rc, out = self.main(["--real-ai"], rcs={("review_exceptions", False): 1})
        self.assertEqual(rc, 1)
        self.assertFalse(any(real for _, real in self.names()))
        self.assertIn("実 AI は呼んでいません", out)

    def test_real_failure_stops_the_rest(self):
        rc, out = self.main(["--real-ai"], rcs={("review_assist", True): 1})
        self.assertEqual(rc, 1)
        self.assertEqual([n for n, real in self.names() if real], ["review_assist"])

    def test_declined_approval_is_an_abort(self):
        rc, out = self.main(["--real-ai"], rcs={("review_assist", True): 2})
        self.assertEqual(rc, 2)
        self.assertIn("中断", out)
        self.assertEqual([n for n, real in self.names() if real], ["review_assist"])

    def test_the_script_never_answers_the_approval(self):
        src = Path(rr.__file__).read_text(encoding="utf-8")
        self.assertNotIn("input=", src)
        self.assertNotIn("stdin=", src)


class Rehearsal(Base):
    def test_rehearsal_with_the_real_runner_passes(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rr.main(["--out", str(self.root)])
        self.assertEqual(rc, 0, out.getvalue())
        s = json.loads(next(self.root.glob("review-rehearsal-*/summary.json")).read_text(encoding="utf-8"))
        self.assertEqual([r["verdict"] for r in s["runs"]], ["合格"] * 3)
        self.assertEqual(sum(r["real_calls"] for r in s["runs"]), 0)


if __name__ == "__main__":
    unittest.main()
