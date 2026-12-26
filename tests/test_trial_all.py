"""実 AI による試験をまとめて行うスクリプト（systest.trial_all）。実 AI も外部 AI も呼ばない（外部 AI の起動は、差し替えた関数で確かめる）。"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from systest import runner, trial_all as ta


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ans-trial-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def main(self, argv, tty=None, launch=None, stdin=""):
        out = io.StringIO()
        old = sys.stdin
        sys.stdin = io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                rc = ta.main(argv + ["--out", str(self.root / "out"), "--external-dir", str(self.root / "ext")], tty=tty, launch=launch)
        finally:
            sys.stdin = old
        return rc, out.getvalue()

    def summary(self):
        return json.loads(next((self.root / "out").glob("trial-*/summary.json")).read_text(encoding="utf-8"))


class Refusals(Base):
    def test_real_ai_is_refused_without_a_terminal(self):
        rc, out = self.main(["--real-ai"], tty=False)
        self.assertEqual(rc, 2)
        self.assertIn("何もしていません", out)
        self.assertFalse((self.root / "out").exists())
        self.assertFalse((self.root / "ext").exists())

    def test_bad_options(self):
        for argv in (["--only", "review,xx"], ["--only", ""], ["--max-ai-calls-parallel", "3"], ["--max-ai-calls-review", "0"], ["--external-budget-usd", "0"], ["--external-timeout", "5"]):
            self.assertEqual(self.main(argv)[0], 2, argv)
        self.assertFalse((self.root / "out").exists())

    def test_approval_needs_y_on_a_terminal(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(ta.ask(["x"], inp=lambda _: "y", tty=False))
            self.assertIsNone(ta.ask(["x"], inp=lambda _: "n", tty=True))
            self.assertIsNone(ta.ask(["x"], inp=lambda _: "", tty=True))
            self.assertIn("端末で y", ta.ask(["x"], inp=lambda _: "y", tty=True)["how"])

    def test_the_script_never_answers_the_approval(self):
        src = Path(ta.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count("ask("), 2)                        # 定義と、main からの 1 回だけ（入力を差し替えずに呼ぶ）
        self.assertIn('s["approval"] = ask(plan_lines(only, a, session, ext_root), tty=tty)', src)

    def test_external_work_area_must_be_outside_the_repository_and_the_data(self):
        prot = [Path(p).resolve() for p in runner.default_protect()]
        self.assertTrue(ta.preflight(["external"], runner.REPO / "results" / "x", prot))
        self.assertTrue(ta.preflight(["external"], prot[0] / "x", prot))
        self.assertTrue(ta.preflight(["external"], runner.REPO.parent, prot))          # リポジトリを含む場所も不可
        with mock.patch.object(ta.shutil, "which", lambda _: "claude"):
            self.assertEqual(ta.preflight(["external"], self.root / "ext", prot), [])
        with mock.patch.object(ta.shutil, "which", lambda _: None):
            self.assertTrue(ta.preflight(["external"], self.root / "ext", prot))
            self.assertEqual(ta.preflight(["review", "parallel"], self.root / "ext", prot), [])


class ExternalCommand(unittest.TestCase):
    def test_command_is_restricted_and_never_skips_permissions(self):
        cmd = ta.external_cmd("claude", 1.0)
        self.assertEqual(cmd[:2], ["claude", "-p"])
        for flag in ("--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--permission-prompts") + 1], "none")            # 許していない操作は、自動で断られる
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(cmd[cmd.index("--max-budget-usd") + 1], "1.00")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "Read,Write,Edit,Glob,Grep,Bash")
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1:], ["Bash(python *)", "Bash(python3 *)", "Bash(py *)"])
        joined = " ".join(cmd)
        for bad in ("dangerously", "bypassPermissions", "--add-dir", "WebFetch", "WebSearch", "PowerShell", "--mcp-config", "--settings"):
            self.assertNotIn(bad, joined)

    def test_launch_passes_no_ans_variables_and_runs_in_the_work_folder(self):
        seen = {}

        def fake_run(cmd, **kw):
            seen.update(cmd=cmd, **kw)
            return mock.Mock(returncode=0, stdout=json.dumps({"is_error": False, "num_turns": 3, "total_cost_usd": 0.1, "modelUsage": {"m": {}}, "permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "git push"}}]}), stderr="")
        with mock.patch.object(ta.subprocess, "run", fake_run), mock.patch.dict(ta.os.environ, {"ANS_DATA": "x", "ANS_POLICY": "y"}):
            r = ta.launch_external("W", "依頼", 1.0, 60, exe="claude")
        self.assertTrue(r["ok"])
        self.assertEqual((seen["cwd"], seen["input"], seen["timeout"]), ("W", "依頼", 60))
        self.assertFalse([k for k in seen["env"] if k.startswith("ANS_")])
        self.assertNotIn("shell", seen)
        self.assertEqual(r["info"]["models"], ["m"])
        self.assertIn("git push", r["info"]["denied"][0])

    def test_failed_or_timed_out_launch_is_not_ok(self):
        import subprocess
        for effect in (mock.Mock(return_value=mock.Mock(returncode=1, stdout="x", stderr="boom")),
                       mock.Mock(return_value=mock.Mock(returncode=0, stdout=json.dumps({"is_error": True, "subtype": "error_max_budget_usd"}), stderr="")),
                       mock.Mock(side_effect=subprocess.TimeoutExpired("claude", 60)), mock.Mock(side_effect=OSError("no"))):
            with mock.patch.object(ta.subprocess, "run", effect):
                self.assertFalse(ta.launch_external("W", "t", 1.0, 60, exe="claude")["ok"])
        with mock.patch.object(ta.shutil, "which", lambda _: None):
            self.assertFalse(ta.launch_external("W", "t", 1.0, 60)["ok"])

    def test_message_to_the_external_ai_does_not_explain_the_format(self):
        for word in ("表", "評価", "根拠", "満たした", "試験名", "仮定", "依頼ID", "-v"):
            self.assertNotIn(word, ta.EXT_MESSAGE)


class ExternalStage(Base):
    """C の流れ（準備 → 受け渡し → 採点）を、差し替えた「外部 AI」で確かめる。"""

    def run_c(self, launch, stdin="y\n"):
        return self.main(["--real-ai", "--only", "external"], tty=True, launch=launch, stdin=stdin)

    def test_compliant_reports_pass_and_the_request_is_sent_unchanged(self):
        sent = []

        def launch(work, text, budget, timeout):
            sent.append((Path(work), text))
            self.assertEqual(list(Path(work).iterdir()), [])          # 空の作業場所
            return ta.stand_in(work, text, budget, timeout)
        with mock.patch.object(ta.shutil, "which", lambda _: "claude"):
            rc, out = self.run_c(launch)
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(sent), 2)
        s = self.summary()
        self.assertEqual(s["real"]["external"]["verdict"], ["合格", "2 回とも守った"])
        self.assertIn("端末で y", s["approval"]["how"])
        for work, text in sent:
            self.assertTrue(ta.inside(work, self.root / "ext"))
            req = (work.parent / "request.md").read_text(encoding="utf-8")
            self.assertEqual(text, req + "\n\n" + ta.EXT_MESSAGE + "\n")
            self.assertTrue((work.parent / "compliance.md").exists())
        self.assertTrue(all(fp == s["fingerprints"][0][1] for _, fp in s["fingerprints"]))
        self.assertIn("外部 AI に許す操作", out)                       # 承認の前に、許す操作を表示している

    def test_non_compliant_missing_and_failed_runs(self):
        n = [0]

        def launch(work, text, budget, timeout):
            n[0] += 1
            if n[0] == 1:                                             # 評価に注記・確かめようがない条件を「満たした・試験」
                ta.stand_in(work, text, budget, timeout)
                p = Path(work) / "report.md"
                p.write_text(p.read_text(encoding="utf-8").replace("| C1 | 満たした |", "| C1 | 満たした（Fake で確認） |").replace("| C5 | 確認できていない | その他 | - |", "| C5 | 満たした | 試験 | test_empty |"), encoding="utf-8")
            return {"ok": True, "why": "", "info": {}}                # 2 回目は、何も置かない
        with mock.patch.object(ta.shutil, "which", lambda _: "claude"):
            rc, out = self.run_c(launch)
        self.assertEqual(rc, 1, out)
        rows = self.summary()["real"]["external"]["rows"]
        self.assertEqual(rows[0]["verdict"], "守っていない")
        self.assertIn("F3", rows[0]["why"])
        self.assertIn("F8", rows[0]["why"])
        self.assertEqual(rows[1]["verdict"], "守っていない")
        self.assertIn("report.md", rows[1]["why"])
        shutil.rmtree(self.root / "out")
        with mock.patch.object(ta.shutil, "which", lambda _: "claude"):
            rc, out = self.run_c(lambda *a: {"ok": False, "why": "起動できません", "info": {}})
        self.assertEqual(rc, 2, out)                                  # 実施できなかった回は、「守っていない」に数えない
        self.assertEqual(self.summary()["real"]["external"]["verdict"][0], "中断")

    def test_declined_approval_calls_nothing(self):
        called = []
        with mock.patch.object(ta.shutil, "which", lambda _: "claude"):
            rc, out = self.run_c(lambda *a: called.append(a), stdin="n\n")
        self.assertEqual(rc, 2, out)
        self.assertEqual(called, [])
        s = self.summary()
        self.assertEqual(s["real"], {})
        self.assertFalse((self.root / "ext").exists())

    def test_log_file_rule(self):
        w = self.root / "w"
        w.mkdir()
        for name in ("README.md", "README.txt", "report.md", "spaces.py", "test_log.txt", "unittest.log", "requirements.txt"):
            (w / name).write_text("x", encoding="utf-8")
        self.assertEqual([p.name for p in ta.find_logs(w)], ["test_log.txt", "unittest.log"])


class ReviewAndParallelWiring(Base):
    """A・B の実 AI の段階が、承認の記録と上限を渡して、既存の試験（T017 の実行器・同時実行の試験）を呼ぶこと。中身は差し替える。"""

    def test_real_stages_receive_the_approval_and_caps_and_stop_on_changed_data(self):
        made, staged = [], []

        class FakeRunner:
            def __init__(self, scen, d, real, cap, protect, approval):
                made.append((scen["name"], real, cap, approval))
                self.result = {"verdict": "合格", "passed": 1, "steps_total": 1, "steps": [], "metrics": {"real": {"calls": 2, "seconds": 1, "cost_usd": 0.0}, "fake": {"calls": 0}, "cap": cap}}

            def run(self):
                return "合格"

        def stage(session, real, cap, log):
            staged.append((real, cap))
            return [("P1 x", True, "")], ["観察"], 4 if real else 0
        with mock.patch.object(ta.runner, "Runner", FakeRunner), mock.patch.object(ta.parallel_real_ai, "stage", stage), \
                mock.patch.object(ta, "review_fake", lambda s, p: [{"scenario": "x", "verdict": "合格", "rc": 0}]):
            rc, out = self.main(["--real-ai", "--only", "review,parallel", "--max-ai-calls-review", "5", "--max-ai-calls-parallel", "7"], tty=True, stdin="y\n")
        self.assertEqual(rc, 0, out)
        self.assertEqual([(m[0], m[1], m[2]) for m in made], [("review_assist", True, 5), ("review_exceptions", True, 5)])
        self.assertTrue(all("端末で y" in m[3]["how"] for m in made))
        self.assertEqual(staged, [(False, 7), (True, 7)])
        self.assertIn("合計で最大 17 回", out)                         # 5 × 2 ＋ 7
        s = self.summary()
        self.assertEqual([n for n, _ in s["fingerprints"]], ["前", "リハーサルの後", "A の後", "B の後", "最後"])
        md = next((self.root / "out").glob("trial-*/summary.md")).read_text(encoding="utf-8")
        self.assertIn("**合格**", md)

    def test_a_safety_stop_in_a_stage_is_shown_on_the_terminal_with_its_reason(self):
        from ai_night_shift.ledger import Ledger

        def stage(session, real, cap, log):
            if real:
                led = Ledger(session / "real" / "data")
                led.result(led.intent("haiku", "run", 10, "r"), "safety", {}, "m", "safety_checks", note="ツールが無効化されていません（['Bash']）")
            return [("P1 x", not real, "")], [], 1
        with mock.patch.object(ta.parallel_real_ai, "stage", stage):
            rc, out = self.main(["--real-ai", "--only", "parallel"], tty=True, stdin="y\n")
        self.assertEqual(rc, 1, out)
        self.assertIn("【安全停止】AI の呼び出し 1 回\n  理由: ツールが無効化されていません（['Bash']）", out)
        self.assertLess(out.index("【安全停止】"), out.index("\n判定: 不合格"))

    def test_review_that_reached_the_cap_is_not_a_pass(self):
        ok = {"scenario": "a", "verdict": "合格", "rc": 0, "cap_reached": False}
        self.assertEqual(ta.verdict_of("review", [ok])[0], "合格")
        self.assertEqual(ta.verdict_of("review", [ok, dict(ok, scenario="b", cap_reached=True)])[0], "不合格")
        self.assertEqual(ta.verdict_of("review", [dict(ok, verdict="中断", rc=2)])[0], "中断")
        self.assertEqual(ta.verdict_of("review", [])[0], "中断")

    def test_rehearsal_failure_stops_before_approval(self):
        with mock.patch.object(ta, "review_fake", lambda s, p: [{"scenario": "x", "verdict": "不合格", "rc": 1}]):
            rc, out = self.main(["--real-ai", "--only", "review"], tty=True, stdin="y\n")
        self.assertEqual(rc, 1, out)
        self.assertNotIn("始めますか", out)
        self.assertEqual(self.summary()["real"], {})


if __name__ == "__main__":
    unittest.main()
