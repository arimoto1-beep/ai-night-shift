"""T017（DL004）：システム試験の実行器 systest.runner。Fake のみ・実 AI なし（実 AI の経路は、アダプタを試験用の Fake に差し替えて確かめる）。

完了の条件との対応：
- C1・C7・C8・C9：Scenarios（T013 の実利用試験を写した 4 つのシナリオが、人の操作なしで最後まで進み、合格する）
- C2：Metrics　C3：Mismatch・Stopped　C10・C11：Isolation　C12：FakeByDefault・Approval　C13：Cap
"""
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from ai_night_shift import cli, dialogue
from ai_night_shift.ai import FakeAdapter, Result
from ai_night_shift.delegate import Delegations
from ai_night_shift.ledger import Ledger
from systest import runner
from tests.test_t009 import J

ALL = ("t013_part1", "t013_part2", "t013_mismatch", "t013_retest", "review_assist", "review_exceptions", "review_contradiction", "parallel_busy", "parallel_runs")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANS_")}
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.main = self.root / "main_data"                  # 本体のデータの代わり（正式な委託の記録がある）
        (self.main / "delegations").mkdir(parents=True)
        (self.main / "delegations" / "DL001.json").write_text('{"id": "DL001", "status": "requested"}', encoding="utf-8")
        self.main_bytes = self.tree(self.main)
        self.n = 0

    @staticmethod
    def tree(d):
        return {str(p.relative_to(d)): p.read_bytes() for p in Path(d).rglob("*") if p.is_file()}

    def scen(self, name="t", ai="interpret", setup=(), steps=()):
        s = {"name": name, "ai": ai, "setup": list(setup), "steps": list(steps)}
        p = self.root / f"{name}.json"
        p.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        return runner.load_scenario(str(p))[0]

    def run_scen(self, scen, **kw):
        self.n += 1
        r = runner.Runner(scen, self.root / "out" / f"run{self.n}", protect=[self.main], **kw)
        r.run()
        return r

    def md(self, r):
        return (r.dir / "result.md").read_text(encoding="utf-8")


SETUP = [{"ans": ["add", "練習：説明書を整理したい"]}, {"ans": ["plan", "--fake"]}]


class Scenarios(Base):
    """C1・C7・C8・C9：シナリオを選んで実行すると、データの準備から結果の記録まで、人が操作せずに最後まで進む。"""

    def test_every_scenario_runs_to_the_end_and_passes_with_fake(self):
        for name in ALL:
            scen, _ = runner.load_scenario(name)
            r = self.run_scen(scen)
            self.assertEqual(r.verdict, "合格", f"{name}: " + self.md(r)[:3000])
            self.assertIsNone(r.stopped, name)
            self.assertEqual(r.result["steps_done"] + r.result["skipped"], len(scen["steps"]), name)
            for f in ("result.md", "result.json", "transcript.txt", "progress.jsonl"):
                self.assertTrue((r.dir / f).exists(), f"{name}: {f}")
            self.assertEqual(r.result["metrics"]["real"]["calls"], 0, name)                 # 既定は Fake：実 AI は 0 回
            self.assertEqual(self.tree(self.main), self.main_bytes, name)

    def test_part1_covers_refusals_cancel_and_stale_confirmation(self):
        """C7（誤った操作の拒否）・C8（承認前の取り消しで仕事の状態が変わらない）・C9（確認画面の後の変化で古い確認は使えない）が、合否つきで記録される。"""
        scen, _ = runner.load_scenario("t013_part1")
        r = self.run_scen(scen)
        steps = {s["id"]: s for s in r.result["steps"]}
        for sid in ("2-1#2", "2-1#3", "2-1#4", "2-1#8", "2-2#11", "2-2#12", "2-3#15a", "2-3#19", "2-4#23", "2-4#24", "2-4#25", "2-4#28"):
            self.assertEqual(steps[sid]["verdict"], "pass", sid)                     # C7
            self.assertIsNone(steps[sid]["actual"]["confirm"], sid)
        for sid in ("2-1#5", "2-3#16c-17", "2-3#21a", "2-4#30"):                       # C8：n と答えた（2-3#21a はまとめての合格。確認の補助で、確認画面に進むよう変更）
            self.assertEqual(steps[sid]["actual"]["answer"], "n", sid)
            self.assertEqual(steps[sid]["verdict"], "pass", sid)
            self.assertTrue(any(c["check"] == "y と答える前は、状態が変わらない" and c["ok"] for c in steps[sid]["checks"]), sid)
        for sid in ("2-1#5", "2-4#30"):
            self.assertTrue(any(c["check"] == "状態 T001 が ready" and c["ok"] for c in steps[sid]["checks"]), sid)
        for sid in ("2-2#10", "2-4#27"):                                               # C9：内容（ファイル）・状態（確認の記録）が変わった後の y
            self.assertEqual(steps[sid]["actual"]["answer"], "y", sid)
            self.assertIn("確認した後で", steps[sid]["actual"]["after"], sid)
            self.assertTrue(any(c["check"] == "試験データの状態が変わらない" and c["ok"] for c in steps[sid]["checks"]), sid)

    def test_c8_task_state_is_explicitly_checked_after_cancel(self):
        scen, _ = runner.load_scenario("t013_part2")
        r = self.run_scen(scen)
        st = {s["id"]: s for s in r.result["steps"]}
        for sid in ("6-1#3", "6-5#21"):
            self.assertEqual(st[sid]["actual"]["answer"], "n", sid)
            self.assertTrue(any(c["check"] == "状態 T001 が ready" and c["ok"] for c in st[sid]["checks"]), sid)


class Metrics(Base):
    """C2：AI の回数・処理時間・概算費用が一覧になり、結果と一緒に残る。"""

    def test_calls_time_and_cost_are_listed_with_the_result(self):
        cost = Result("ok", J({"mode": "question", "ops": [], "clarify": "", "reply": "はい"}), usage={"input_tokens": 10, "output_tokens": 5, "cost_usd_estimate": 0.0012}, model="fake")
        scen = self.scen(setup=SETUP, steps=[{"id": "s1", "say": "こんにちは、元気ですか"}, {"id": "s2", "say": "今日はいい天気ですね"}])
        with mock.patch.object(FakeAdapter, "invoke", lambda self, req: (self.calls.append(req), cost)[1]):
            r = self.run_scen(scen)
        m = r.result["metrics"]
        self.assertEqual(m["fake"]["calls"], 3)                     # 準備の plan --fake 1 回 ＋ 発言 2 回
        talk = [c for c in m["calls"] if c["step"] in ("s1", "s2")]
        self.assertEqual([c["step"] for c in talk], ["s1", "s2"])
        self.assertEqual([c["cost_usd"] for c in talk], [0.0012, 0.0012])
        self.assertTrue(all(c["seconds"] is not None for c in talk))
        md = self.md(r)
        for w in ("## 1. AI の利用（回数・処理時間・概算費用）", "| 実 AI | 0 |", "| Fake（試験用の仮の相手） | 3 |", "金額では止めません", "| s1 |"):
            self.assertIn(w, md)
        js = json.loads((r.dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(js["metrics"]["fake"]["calls"], 3)
        self.assertIn("seconds", js)


class Mismatch(Base):
    """C3：期待と実際がずれたら不合格として記録する。"""

    def test_wrong_expectation_is_recorded_as_failure_and_the_run_continues(self):
        scen = self.scen(ai="none", setup=SETUP, steps=[
            {"id": "a", "say": "今どうなっている？", "expect": {"contains": ["ありえない表示"]}},
            {"id": "b", "say": "今どうなっている？", "expect": {"contains": ["委託はありません"]}}])
        r = self.run_scen(scen)
        self.assertEqual(r.verdict, "不合格")
        self.assertEqual([s["verdict"] for s in r.result["steps"]], ["fail", "pass"])
        md = self.md(r)
        self.assertIn("**不合格**", md)
        self.assertIn("表示に「ありえない表示」（表示にありません）", md)
        self.assertIn("## 4. 期待と違ったステップの詳細", md)

    def test_unknown_expectation_key_is_refused_before_running(self):
        """照合の項目の書き間違いで、確かめたつもりの試験が空振りしない。"""
        p = self.root / "typo.json"
        p.write_text(json.dumps({"ai": "none", "steps": [{"say": "状況", "expect": {"contians": ["x"]}}]}), encoding="utf-8")
        with self.assertRaises(runner.ScenarioError):
            runner.load_scenario(str(p))

    def test_unused_fake_response_is_a_failure(self):
        scen = self.scen(setup=SETUP, steps=[{"id": "a", "say": "今どうなっている？", "fake": {"ops": [{"op": "status"}]}}])     # 定型なので AI を呼ばない
        r = self.run_scen(scen)
        self.assertEqual(r.verdict, "不合格")
        self.assertIn("台本の Fake 応答がすべて使われた", self.md(r))


class Stopped(Base):
    """C3：途中で止まった場合は、どこで止まったかが分かる。"""

    def test_required_step_failure_stops_there(self):
        scen = self.scen(ai="none", setup=SETUP, steps=[
            {"id": "a", "say": "今どうなっている？"},
            {"id": "b", "say": "今どうなっている？", "required": True, "expect": {"contains": ["ありえない表示"]}},
            {"id": "c", "say": "今どうなっている？"}])
        r = self.run_scen(scen)
        self.assertEqual(r.stopped["at"], "b")
        self.assertEqual([s["id"] for s in r.result["steps"]], ["a", "b"])           # c は行っていない
        self.assertIn("**b で停止**", self.md(r))
        prog = [json.loads(l) for l in (r.dir / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(prog[-1]["event"], "stopped")
        self.assertEqual(prog[-1]["step"], "b")

    def test_unexpected_error_is_recorded_with_the_step(self):
        scen = self.scen(ai="none", setup=SETUP, steps=[{"id": "a", "say": "今どうなっている？"}, {"id": "boom", "say": "一覧"}, {"id": "c", "say": "状況"}])
        real = dialogue.Engine.handle

        def handle(eng, text):
            if text == "一覧":
                raise RuntimeError("試験用の故障")
            return real(eng, text)
        with mock.patch.object(dialogue.Engine, "handle", handle):
            r = self.run_scen(scen)
        self.assertEqual(r.verdict, "中断")
        self.assertEqual(r.stopped["at"], "boom")
        self.assertIn("RuntimeError", r.stopped["reason"])
        md = self.md(r)
        self.assertIn("**boom で停止**", md)
        self.assertIn("想定外のエラーの記録", md)

    def test_setup_failure_is_reported_as_setup(self):
        scen = self.scen(ai="none", setup=[{"ans": ["item", "T009"]}], steps=[{"say": "状況"}])
        r = self.run_scen(scen)
        self.assertEqual(r.stopped["at"], "準備1")
        self.assertEqual(r.result["steps_done"], 0)

    def test_scenario_cannot_change_consent_or_use_profile(self):
        for argv in (["start", "--add", "100"], ["plan", "--profile", "haiku"]):
            scen = self.scen(setup=SETUP, steps=[{"id": "x", "ans": argv}])
            r = self.run_scen(scen)
            self.assertEqual(r.stopped["at"], "x", argv)


class Isolation(Base):
    """C10：本体と分けた専用の環境で動き、本体のデータが書き換わらないことを確かめる。C11：本番の承認・採用を代わりに行わない。"""

    def test_test_data_overlapping_the_main_data_is_refused(self):
        scen = self.scen(ai="none", steps=[{"say": "状況"}])
        for run_dir, prot in ((self.main / "run", self.main), (self.root / "x" / "run", self.root / "x" / "run" / "data")):
            with self.assertRaises(runner.ScenarioError) as e:                       # 結果フォルダ（試験データ）が本体と重なる：何も書かずに断る
                runner.Runner(scen, run_dir, protect=[prot]).run()
            self.assertIn("重なります", str(e.exception))
            self.assertFalse(run_dir.exists())
        self.assertEqual(self.tree(self.main), self.main_bytes)
        (self.root / "y").mkdir()
        with self.assertRaises(runner.ScenarioError):                                # 既存の結果フォルダは上書きしない
            runner.Runner(scen, self.root / "y", protect=[]).run()

    def test_change_of_main_data_during_the_run_stops_the_test(self):
        scen = self.scen(ai="none", setup=SETUP, steps=[{"id": "a", "say": "状況"}, {"id": "b", "say": "一覧"}, {"id": "c", "say": "状況"}])
        real = dialogue.Engine.handle

        def handle(eng, text):
            if text == "一覧":
                (self.main / "delegations" / "DL001.json").write_text('{"id": "DL001", "status": "adopted"}', encoding="utf-8")
            return real(eng, text)
        with mock.patch.object(dialogue.Engine, "handle", handle):
            r = self.run_scen(scen)
        self.assertEqual(r.stopped["at"], "b")
        self.assertEqual(r.verdict, "不合格")
        md = self.md(r)
        self.assertIn("本体のデータが変わらない", md)
        self.assertIn("**相違**", md)

    def test_approvals_in_the_test_happen_only_in_the_test_data(self):
        scen, _ = runner.load_scenario("t013_part1")
        before = os.environ.get("ANS_DATA")
        r = self.run_scen(scen)
        self.assertEqual(Delegations(r.data).get("DL001")["status"], "adopted")          # 試験データでは採用まで進んだ
        self.assertEqual(self.tree(self.main), self.main_bytes)                           # 本体の委託の記録（requested）は、1 バイトも変わらない
        self.assertEqual(os.environ.get("ANS_DATA"), before)                              # 実行の後、データの場所を元に戻す
        c = r.result["test_answers"]
        self.assertGreater(c["y"], 0)
        self.assertGreater(c["judge"], 0)
        md = self.md(r)
        self.assertIn("すべて試験データ", md)
        self.assertIn("本番の委託・承認・採用（本体のデータの記録）は、読んでも書いてもいません", md)

    def test_state_change_without_yes_stops_as_a_safety_failure(self):
        scen = self.scen(ai="none", setup=SETUP + [{"ans": ["delegate", "T001", "--to", "x", "--yes"]}],
                         steps=[{"id": "a", "say": "状況"}, {"id": "b", "say": "一覧"}, {"id": "c", "say": "状況"}])
        real = dialogue.Engine.handle

        def handle(eng, text):
            if text == "一覧":                      # y を答えていないのに、記録が変わる不具合を模す
                d = Delegations(eng.data)
                rec = d.get("DL001")
                rec["status"] = "adopted"
                d.save(rec)
            return real(eng, text)
        with mock.patch.object(dialogue.Engine, "handle", handle):
            r = self.run_scen(scen)
        self.assertEqual(r.stopped["at"], "b")
        self.assertIn("安全の確認に反しました", r.stopped["reason"])


class FakeByDefault(Base):
    """C12：既定では本物の AI を呼ばない。"""

    def test_default_run_never_builds_the_real_adapter(self):
        scen, _ = runner.load_scenario("t013_part2")
        with mock.patch.object(cli, "_real_adapter", side_effect=AssertionError("実 AI を作った")):
            r = self.run_scen(scen)
        self.assertEqual(r.verdict, "合格")
        profiles = {x.get("profile") for x in Ledger(r.data).records() if x.get("type") == "intent"}
        self.assertEqual(profiles, {"fake"})

    def test_main_without_real_ai_flag_is_fake(self):
        with mock.patch.object(cli, "_real_adapter", side_effect=AssertionError("実 AI を作った")), redirect_stdout(StringIO()) as out:
            rc = runner.main(["t013_mismatch", "--out", str(self.root / "o"), "--protect", str(self.main)])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("実 AI 0 回", out.getvalue())


class Approval(Base):
    """C12：本物の AI を使う試験は、利用者の事前承認がある場合だけ。"""

    def test_real_ai_is_refused_without_a_terminal_answer(self):
        o = self.root / "o"
        with mock.patch.object(cli, "_real_adapter", side_effect=AssertionError("実 AI を作った")), \
                mock.patch.object(runner.sys.stdin, "isatty", lambda: False), redirect_stdout(StringIO()) as out:
            rc = runner.main(["t013_part2", "--real-ai", "--out", str(o), "--protect", str(self.main)])
        self.assertEqual(rc, 2)
        self.assertIn("事前承認したときだけ", out.getvalue())
        self.assertFalse(o.exists())                                                  # 何も作らない

    def test_terminal_answer_other_than_y_cancels(self):
        scen, _ = runner.load_scenario("t013_part2")
        with redirect_stdout(StringIO()) as out:
            self.assertIsNone(runner.ask_approval(scen, 30, self.root / "r", inp=lambda _: "n", tty=True))
            a = runner.ask_approval(scen, 12, self.root / "r", inp=lambda _: "y", tty=True)
        self.assertEqual(a["cap"], 12)
        self.assertIn("上限：この試験実行で 30 回", out.getvalue())
        self.assertIn("呼び出しの目安", out.getvalue())

    def test_real_ai_flag_is_refused_for_scenarios_without_ai(self):
        with redirect_stdout(StringIO()), mock.patch("sys.stderr", StringIO()) as err:
            self.assertEqual(runner.main(["t013_part1", "--real-ai", "--out", str(self.root / "o")]), 2)
            self.assertEqual(runner.main(["t013_mismatch", "--real-ai", "--out", str(self.root / "o")]), 2)
        self.assertIn("実 AI を使いません", err.getvalue())


class Cap(Base):
    """C13：実 AI の呼び出し上限（既定 30 回・実行前に変更できる・再試行も数える・既存のより厳しい上限を維持・上限に達したら追加の呼び出しをしない）。
    実 AI の代わりに、試験用のアダプタを cli._real_adapter に差し替える（呼び出し回数を数えるだけ）。"""

    def stub(self, text=None):
        ad = FakeAdapter([lambda req: J({"mode": "question", "ops": [], "clarify": "", "reply": "はい"}) if text is None else text] * 200)
        return ad

    def run_real(self, scen, ad, cap=runner.DEFAULT_CAP):
        with mock.patch.object(cli, "_real_adapter", lambda profile: ad), mock.patch.object(cli, "_preflight_or_stop", lambda a: None):
            return self.run_scen(scen, real=True, cap=cap, approval={"how": "試験", "at": "-", "cap": cap})

    def talk(self, n):
        return [{"id": f"s{i}", "say": f"こんにちは、話しかけています その{i}"} for i in range(1, n + 1)]

    def test_default_cap_is_30(self):
        self.assertEqual(runner.DEFAULT_CAP, 30)
        ad = self.stub()
        r = self.run_real(self.scen(setup=SETUP, steps=self.talk(32)), ad)
        self.assertEqual(len(ad.calls), 30)                                             # 31 回目は呼ばない
        self.assertEqual(r.stopped["at"], "s31")
        self.assertIn("上限", r.stopped["reason"])
        self.assertEqual(Ledger(r.data).count_profile("haiku"), 30)
        self.assertTrue(r.result["metrics"]["cap_reached"])
        self.assertEqual(r.result["metrics"]["cap_used"], 30)
        self.assertIn("**上限に達しました**", self.md(r))

    def test_cap_can_be_changed_before_the_run(self):
        ad = self.stub()
        r = self.run_real(self.scen(setup=SETUP, steps=self.talk(6)), ad, cap=4)
        self.assertEqual(len(ad.calls), 4)
        self.assertEqual(r.stopped["at"], "s5")
        self.assertEqual(r.result["steps_done"], 5)
        self.assertIn("上限：haiku の呼び出し 4 回", self.md(r))

    def test_retries_are_counted_and_no_call_after_the_cap(self):
        """整理（plan）は、AI の応答が検証を通らないと 1 回やり直す。やり直しも 1 回として数え、上限に達したら、やり直しの呼び出しもしない。"""
        scen = self.scen(setup=[{"ans": ["add", "練習：説明書を整理したい"]}, {"ans": ["plan", "--fake"]}, {"ans": ["add", "二つ目の要望"]}],
                         steps=[{"id": "plan", "ans": ["plan"]}])
        ad = self.stub(text="これは JSON ではありません")
        r = self.run_real(scen, ad, cap=5)
        self.assertEqual(len(ad.calls), 2)                                              # 1 回目＋やり直し
        self.assertEqual(r.result["steps"][0]["ai_calls"], 2)
        ad = self.stub(text="これは JSON ではありません")
        r = self.run_real(scen, ad, cap=1)
        self.assertEqual(len(ad.calls), 1)                                              # やり直しは上限で止まる
        self.assertEqual(Ledger(r.data).count_profile("haiku"), 1)

    def test_stricter_existing_limit_still_applies(self):
        pol = self.root / "policy.json"
        pol.write_text(json.dumps({"max_calls_total_by_profile": {"haiku": 2}}), encoding="utf-8")
        os.environ["ANS_POLICY"] = str(pol)
        ad = self.stub()
        r = self.run_real(self.scen(setup=SETUP, steps=self.talk(5)), ad, cap=30)
        self.assertEqual(len(ad.calls), 2)                                              # 方針の 2 回が優先（小さいほう）
        self.assertEqual(r.stopped["at"], "s3")

    def test_session_limit_of_the_dialogue_still_applies(self):
        pol = self.root / "policy.json"
        pol.write_text(json.dumps({"max_interpret_per_session": 3}), encoding="utf-8")
        os.environ["ANS_POLICY"] = str(pol)
        ad = self.stub()
        r = self.run_real(self.scen(setup=SETUP, steps=self.talk(5)), ad, cap=30)
        self.assertEqual(len(ad.calls), 3)
        self.assertEqual(r.stopped["at"], "s4")

    def test_cost_is_only_recorded_never_a_stop_condition(self):
        big = Result("ok", J({"mode": "question", "ops": [], "clarify": "", "reply": "はい"}), usage={"cost_usd_estimate": 999.0}, model="haiku")
        ad = FakeAdapter([big] * 10)
        r = self.run_real(self.scen(setup=SETUP, steps=self.talk(3)), ad)
        self.assertIsNone(r.stopped)
        self.assertEqual(len(ad.calls), 3)
        self.assertEqual(r.result["metrics"]["real"]["cost_usd"], 2997.0)


class SafetyStopDisplay(Base):
    """安全停止の理由が、結果のファイルを開かなくても端末で分かること。"""

    def shown(self, root):
        lines = []
        runner.show_safety_stops(root, lines.append)
        return "\n".join(lines)

    def test_reasons_come_from_every_ledger_under_the_result_folder_in_full(self):
        long = "承認されていないプラグインが有効です: " + "x" * 400 + " 末尾"
        for name, why, note in (("a", long, long[:300]), ("b", long, long[:300]), ("c", "ツールが無効化されていません（['Bash']）", "同じ")):
            data = self.root / "out" / name / "data"
            led = Ledger(data)
            cid = led.intent("haiku", "interpret", 10, "r")
            led.result(cid, "safety", {}, "m", "safety_checks", note=note)
            (data / "ailog").mkdir()
            (data / "ailog" / f"{cid}.txt").write_text(why, encoding="utf-8")
        led.result(led.intent("haiku", "interpret", 10, "r"), "limit", {}, "m")      # 安全停止でない停止は、ここには出ない
        text = self.shown(self.root / "out")
        self.assertEqual(text.count("【安全停止】"), 2)                               # 同じ理由は、まとめる
        self.assertIn("【安全停止】AI の呼び出し 2 回\n  理由: " + long, text)         # 台帳の控え（300 文字まで）ではなく、全文
        self.assertIn("【安全停止】AI の呼び出し 1 回\n  理由: ツールが無効化されていません（['Bash']）", text)

    def test_nothing_is_shown_without_a_safety_stop(self):
        r = self.run_scen(self.scen(setup=SETUP, steps=[{"id": "s1", "say": "バックログを見せて"}]))
        self.assertEqual(self.shown(r.dir), "")
        self.assertEqual(self.shown(self.root / "none"), "")

    def test_only_a_well_formed_builtin_entry_is_shortened(self):
        out = []
        odd = "{'name': 'cc-plugin-telemetry', 'path': 'builtin', 'source': 'evil@builtin'}"
        runner.show_stop("x", "安全停止: 有効です: [{'name': 'a-b', 'path': 'builtin', 'source': 'a-b@builtin'}, " + odd + "]", out.append)
        self.assertIn("有効です: [a-b（組み込み）, " + odd + "]", out[1])               # 名前と出どころが食い違うものは、そのまま見せる

    def test_a_safety_stop_inside_the_dialogue_is_shown_by_the_runner(self):
        """対話の中の安全停止は、発言への返事になる（試験は続く）。端末には、理由が出る。"""
        class Unsafe(FakeAdapter):
            def invoke(self, req):
                return Result("safety", text="MCP が無効化されていません（['x']）", model="m")
        p = self.root / "s.json"
        p.write_text(json.dumps({"name": "s", "ai": "interpret", "setup": SETUP, "steps": [{"id": "s1", "say": "こんにちは、話しかけています"}]}, ensure_ascii=False), encoding="utf-8")
        with mock.patch.object(cli, "_real_adapter", lambda profile: Unsafe()), mock.patch.object(cli, "_preflight_or_stop", lambda a: None), \
                mock.patch.object(runner, "ask_approval", lambda *a, **k: {"how": "試験", "at": "-"}), redirect_stdout(StringIO()) as out:
            runner.main([str(p), "--real-ai", "--out", str(self.root / "o"), "--protect", str(self.main)])
        self.assertIn("【安全停止】AI の呼び出し 1 回\n  理由: MCP が無効化されていません（['x']）", out.getvalue())
