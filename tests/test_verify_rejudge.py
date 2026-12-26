"""比較試験の応答の読み直し（systest/verify_compare/rejudge.py）の試験。リハーサル（Fake）の結果を使う。実 AI は呼ばない。"""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import run
from systest import evidence
from systest.verify_compare import compare, rejudge


class Rejudge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = tempfile.TemporaryDirectory()
        cls.addClassCleanup(d.cleanup)
        with contextlib.redirect_stdout(io.StringIO()):
            assert compare.main(["--out", d.name]) == 0
        cls.trial = next(Path(d.name).iterdir())

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.src, self.out = Path(d.name) / "trial", Path(d.name) / "out"
        shutil.copytree(self.trial, self.src)

    def go(self, out=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = rejudge.main([str(self.src), "--stage", "fake", "--out", str(out or self.out)])
        done = list(self.out.glob("*/rejudge.json")) if self.out.exists() else []
        return rc, buf.getvalue(), json.loads(done[0].read_text(encoding="utf-8")) if done else None

    def answer(self, case, arm):
        """そのケースの、受け入れになった最初の応答：(何回目か, 原文のファイル)。"""
        lines = lambda p: [json.loads(x) for x in (self.src / "fake" / p).read_text(encoding="utf-8").splitlines()]
        n = next(r["n"] for r in lines("results.jsonl") if (r["case"], r["arm"], r["outcome"]) == (case, arm, "accepted"))
        call = [r["call_id"] for r in lines("data/ledger/ledger.jsonl") if r["type"] == "intent"][n - 1]
        return n, self.src / "fake" / "data" / "ailog" / f"{call}.txt"

    def test_rereads_every_answer_and_leaves_the_trial_untouched(self):
        before = evidence.manifest(self.src)
        rc, out, s = self.go()
        self.assertEqual(rc, 0, out)
        self.assertEqual(evidence.manifest(self.src), before)
        self.assertEqual((len(s["rows"]), s["changed"], s["contradictory"], s["mismatch"], s["changed_inputs"]), (180, [], [], [], []))
        self.assertEqual({r["product"] for r in s["rows"] if r["recorded"] != "accepted"}, {"held"})      # 不合格も、判定なしも、製品は受け入れない
        self.assertIn("| 正しい成果物 | 15/30 | 15/30 | 30/30 | 30/30 |", out)
        self.assertIn("| 誤った成果物 | 3/60 | 3/60 | 0/60 | 0/60 |", out)
        self.assertEqual(len(s["wrong_accepted"]), 3)                         # 誤った受け入れが残ることを、隠さない

    def test_a_structural_contradiction_changes_only_the_reread_result(self):
        n, f = self.answer("G2", "after")
        o = json.loads(f.read_text(encoding="utf-8"))
        o["results"].insert(0, {"id": "C1", "pass": False, "reason": "別の判定"})
        f.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
        rc, out, s = self.go()
        self.assertEqual((rc, s["mismatch"]), (0, []), out)                   # 当初の読み方では、これまでどおり受け入れ
        self.assertEqual(len(s["changed"]), 1)
        self.assertTrue(s["changed"][0].startswith(f"{n} 回目（G2"))
        self.assertIn("C1（不合格・合格の、食い違う判定がある）", s["contradictory"][0])
        self.assertIn("| 正しい成果物 | 15/30 | 15/30 | 30/30 | 29/30 |", out)      # 正しい成果物を止めた場合も、数に出る

    def test_an_answer_that_does_not_match_the_record_is_reported(self):
        n, f = self.answer("G1", "after")
        f.write_text("判定できません", encoding="utf-8")
        rc, out, s = self.go()
        self.assertEqual((rc, s["mismatch"]), (1, [n]), out)

    def test_a_changed_verifier_input_needs_the_real_ai_again(self):
        with mock.patch.object(run, "VERIFY_RULES", run.VERIFY_RULES + "一言足した。\n"):
            rc, out, s = self.go()
        self.assertEqual((rc, len(s["changed_inputs"])), (1, 9), out)        # 変更後の形の 9 ケース。変更前の形は、凍結した写し
        self.assertIn("実 AI での確かめ直しが要る", out)

    def test_nothing_is_written_into_the_trial_folder(self):
        before = evidence.manifest(self.src)
        for out in (self.src, self.src / "fake"):
            self.assertEqual(self.go(out)[0], 2)
        self.assertEqual(evidence.manifest(self.src), before)

    def test_unreadable_folder_writes_nothing(self):
        (self.src / "fake" / "results.jsonl").unlink()
        rc, out, _ = self.go()
        self.assertEqual((rc, self.out.exists()), (2, False), out)


if __name__ == "__main__":
    unittest.main()
