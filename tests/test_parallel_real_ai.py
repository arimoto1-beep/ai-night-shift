"""同時実行の最小限のシステム試験のスクリプト（systest.parallel_real_ai）。実 AI は呼ばない。"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from systest import parallel_real_ai as pr


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ans-pr-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def main(self, argv, tty=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = pr.main(argv + ["--out", str(self.root)], tty=tty)
        return rc, out.getvalue()


class Refusals(Base):
    def test_real_ai_is_refused_without_a_terminal(self):
        rc, out = self.main(["--real-ai"], tty=False)
        self.assertEqual(rc, 2)
        self.assertIn("何もしていません", out)
        self.assertEqual(list(self.root.iterdir()), [])              # 試験データも作らない

    def test_cap_must_cover_the_minimum(self):
        self.assertEqual(self.main(["--max-ai-calls", "3"])[0], 2)

    def test_approval_needs_y_on_a_terminal(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(pr.ask(8, self.root, inp=lambda _: "y", tty=False))
            self.assertFalse(pr.ask(8, self.root, inp=lambda _: "n", tty=True))
            self.assertFalse(pr.ask(8, self.root, inp=lambda _: "", tty=True))
            self.assertTrue(pr.ask(8, self.root, inp=lambda _: "y", tty=True))

    def test_the_script_never_answers_the_approval(self):
        src = Path(pr.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count("ask("), 2)                        # 定義と、main からの 1 回だけ（入力を差し替えずに呼ぶ）
        self.assertIn("if not ask(a.max_ai_calls, session, tty=tty):", src)


class Judge(Base):
    def test_overlap_detection(self):
        self.assertTrue(pr.overlapped([(0, 2, "f", "a"), (1, 3, "f", "b")]))
        self.assertFalse(pr.overlapped([(0, 1, "f", "a"), (1, 2, "f", "b"), (2, 3, "f", "c")]))      # 1 つずつ
        self.assertFalse(pr.overlapped([(0, None, "f", "a"), (0, 1, "f", "b")]))                      # 結果のない呼び出しは、重なりに数えない

    def test_call_spans_start_after_the_setup_calls(self):
        recs = [{"type": "intent", "call_id": "a", "ts": "2026-12-18T00:00:00.000Z", "profile": "fake", "purpose": "organize"},
                {"type": "result", "call_id": "a", "ts": "2026-12-18T00:00:01.000Z"},
                {"type": "intent", "call_id": "b", "ts": "2026-12-18T00:00:02.000Z", "profile": "haiku", "purpose": "code"}]
        s = pr.call_spans(recs, 1)
        self.assertEqual(len(s), 1)
        self.assertIsNone(s[0][1])
        self.assertEqual(s[0][2:], ("haiku", "code"))


class Rehearsal(Base):
    def test_rehearsal_passes_with_fake_and_declined_approval_stops_before_real_ai(self):
        old = sys.stdin
        sys.stdin = io.StringIO("")                                   # 承認の入力なし（中止）
        try:
            rc, out = self.main(["--real-ai"], tty=True)
        finally:
            sys.stdin = old
        self.assertEqual(rc, 2, out)
        self.assertIn("[Fake] P1○　P2○　P3○　P4○　P5○", out)
        self.assertIn("中止しました", out)
        s = json.loads(next(self.root.glob("parallel-real-*/summary.json")).read_text(encoding="utf-8"))
        self.assertEqual(s["real_calls"], 0)
        self.assertEqual(list(s["stages"]), ["Fake"])                 # 実 AI の段階には進んでいない
        self.assertFalse(list(self.root.glob("parallel-real-*/real")))
        self.assertTrue(all(v["before"] == v["after"] for v in s["protect"].values()))


if __name__ == "__main__":
    unittest.main()
