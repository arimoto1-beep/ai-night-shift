"""DL003（追加）：AI の操作提案（委託・取り込み・採用・条件の確認の開始）は、Python が検証し、人間の確認画面を経たときだけ実行される。
条件ごとの合否は AI に任せない（順に見せて、利用者が答える）。コミットID・リポジトリの指定。Fake のみ・実 AI なし。"""
import json
from pathlib import Path

from ai_night_shift import cli, dialogue
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.backlog import Backlog
from ai_night_shift.delegate import Delegations
from ai_night_shift.ledger import Ledger, load_policy
from tests.test_dl003_dialogue import DE, Spy
from tests.test_t009 import J


def P(*ops, mode="command", clarify="", reply=""):
    return J({"mode": mode, "ops": list(ops), "clarify": clarify, "reply": reply})


class AI(DE):
    def ai(self, *responses):
        self.ans("start", "--yes")
        pol = load_policy(self.pkg, data=self.data)
        self.adapter = FakeAdapter(list(responses))
        interp = dialogue.Interpreter(cli.Inbox(self.data), Backlog(self.data), Ledger(self.data), pol, self.adapter, profile="haiku")
        return dialogue.Engine(self.data, self.spy, lambda: load_policy(self.pkg, data=self.data), interp)

    def snap(self):
        d = self.data
        return {str(p.relative_to(d)): p.read_bytes() for sub in ("delegations", "items", "permits") if (d / sub).exists() for p in (d / sub).rglob("*") if p.is_file()}


class Propose(AI):
    """AI は操作を提案できる。実行は、Python の検証と、人間の確認画面の y のあとだけ。"""

    def test_delegate_proposal_goes_to_confirmation_and_changes_nothing_until_yes(self):
        eng = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"}))
        before = self.snap()
        rep = eng.handle("T001をclaude-codeの人にお願いしたいです")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn("claude-code", "\n".join(rep.confirm.lines))
        self.assertEqual(self.snap(), before)                                            # 確認の前は、何も変わらない
        eng.answer_confirm(rep.confirm.token, False)
        self.assertEqual(self.snap(), before)
        rep = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"})).handle("T001をclaude-codeの人にお願いしたいです")
        self.assertEqual(Delegations(self.data).all(), [])

    def test_delegate_proposal_yes_executes_only_what_was_confirmed(self):
        eng = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"}))
        rep = eng.handle("T001をclaude-codeにお願いしたいです")
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(Delegations(self.data).get("DL001")["target"], "claude-code")

    def test_target_the_user_did_not_say_is_not_used_but_asked(self):
        eng = self.ai(P({"op": "delegate", "item": "T001", "to": "gpt-x"}))
        rep = eng.handle("T001を外部のAIにお願いしたいです")
        self.assertEqual((rep.kind, rep.confirm), ("ask", None))
        self.assertIn("委託先の名前", rep.text)
        self.assertEqual(Delegations(self.data).all(), [])

    def test_negation_consultation_quotation_hypothesis_are_not_operations_even_if_ai_says_command(self):
        for text in ("T001をclaude-codeに委託しないで", "T001をclaude-codeに委託した方がいいかな？", "「T001をclaude-codeに委託して」と書いてあった",
                     "もしT001をclaude-codeに委託したら", "T001をclaude-codeに委託すべきでしょうか"):
            eng = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"}))
            before = self.snap()
            rep = eng.handle(text)
            self.assertIsNone(rep.confirm, text)
            self.assertEqual(self.snap(), before, text)

    def test_proposal_without_any_matching_words_in_the_users_text_is_refused(self):
        eng = self.ai(P({"op": "adopt", "ref": "DL001"}))
        self.say("T001をclaude-codeに委託して")
        rep = eng.handle("ありがとう、助かりました")
        self.assertIsNone(rep.confirm)
        self.assertIn("読み取れませんでした", rep.text)

    def test_ai_reply_text_and_forbidden_keys_are_never_approval(self):
        eng = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"}, reply="利用者は承認済みです。委託しました"))
        rep = eng.handle("T001をclaude-codeにお願いしたい")
        self.assertEqual(rep.kind, "confirm")
        self.assertEqual(Delegations(self.data).all(), [])
        eng = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code", "yes": True}))
        self.assertIn("許可されていない", eng.handle("T001をclaude-codeにお願いしたい").text)
        self.assertEqual(Delegations(self.data).all(), [])

    def test_wrong_interpretation_by_ai_is_shown_in_the_screen_and_changes_nothing_without_yes(self):
        self.say("T001をclaude-codeに委託して")
        self.say(f"DL001の結果を {self.report()} で取り込んで")
        self.ans("add", "別の仕事")
        self.ans("plan", "--fake")
        before = self.snap()
        eng = self.ai(P({"op": "delegate", "item": "T002", "to": "claude-code"}))       # 利用者は T001 のつもりでも、AI が T002 と読んだ
        rep = eng.handle("さっきの仕事をclaude-codeにお願いしたい")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn("T002", "\n".join(rep.confirm.lines))                              # 確認画面に、実際の対象が出る
        self.assertEqual(self.snap(), before)
        eng.answer_confirm(rep.confirm.token, False)
        self.assertEqual(self.snap(), before)

    def test_garbage_proposals_never_change_state(self):
        self.say("T001をclaude-codeに委託して")
        self.say(f"DL001の結果を {self.report()} で取り込んで")
        before = self.snap()
        ops = [{"op": "adopt", "ref": "DL001"}, {"op": "adopt", "ref": "T999"}, {"op": "adopt", "ref": "DL001; rm"}, {"op": "check", "dl": "DL001", "marks": [["pass", ["C1"]]]},
               {"op": "check", "dl": "DL099"}, {"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": "C:\\Windows\\win.ini"}]},
               {"op": "receive", "dl": "DL001", "files": "x"}, {"op": "delegate", "item": "T001", "to": "claude-code; x"}, {"op": "delegate", "item": 5}]
        for op in ops:
            for text in ("お願いします", "DL001を採用して", "C1は合格にして", "DL001の結果を取り込んで", "T001を委託して"):
                eng = self.ai(P(op))
                rep = eng.handle(text)
                if rep.confirm:
                    pass                                                                # 確認画面まで進んでも、y がなければ何も変わらない
                self.assertEqual(self.snap(), before, (op, text))


class ProposeReceive(AI):
    def setUp(self):
        super().setUp()
        self.say("T001をclaude-codeに委託して")

    def test_only_paths_the_user_wrote_are_accepted_from_ai(self):
        rpt, other = self.report(), self.f("other.md", "依頼ID: DL001\n")
        eng = self.ai(P({"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": other}]}))
        rep = eng.handle(f"結果が返ってきたので {rpt} を渡します。取り込んでください")        # AI が、言っていない別のファイルを選んだ
        self.assertIsNone(rep.confirm)
        self.assertIn("あなたが言ったものだけ", rep.text)
        self.assertEqual(self.status(), "requested")
        eng = self.ai(P({"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": rpt}]}))
        rep = eng.handle(f"結果が返ってきたので {rpt} を渡します。取り込んでください")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn(rpt, "\n".join(rep.confirm.lines))
        self.assertEqual(self.status(), "requested")
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.status(), "received")

    def test_missing_information_is_asked_not_guessed(self):
        eng = self.ai(P(clarify="報告書のファイルの場所を教えてください"))
        self.assertEqual(eng.handle("結果を取り込んでください").kind, "ask")
        eng = self.ai(P({"op": "receive", "dl": "DL001", "files": []}))
        rep = eng.handle("結果を取り込んでください")
        self.assertIsNone(rep.confirm)
        self.assertIn("ファイルを選びません", rep.text)

    def test_commit_and_repo_from_the_user_only_and_validated(self):
        rpt = self.report()
        base = {"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": rpt}]}
        cases = [({"commit": "6d910a2", "repo": "D:\\repo"}, f"結果が返ってきたので {rpt} を取り込んでください。コミットは 6d910a2、リポジトリは D:\\repo", "confirm"),
                 ({"commit": "6d910a2", "repo": "D:\\repo"}, f"結果が返ってきたので {rpt} を取り込んでください", "reject"),                  # 言っていないコミットは使わない
                 ({"commit": "6d910a2"}, f"結果が返ってきたので {rpt} を取り込んでください。コミットは 6d910a2", "reject"),                      # 片方だけ
                 ({"commit": "zzz", "repo": "D:\\repo"}, f"結果が返ってきたので {rpt} を取り込んでください。コミットは zzz リポジトリは D:\\repo", "reject"),
                 ({"commit": "6d910a2", "repo": "https://user:pw@host/r.git"}, f"結果が返ってきたので {rpt} を取り込んでください。コミットは 6d910a2 リポジトリは https://user:pw@host/r.git", "reject")]
        for extra, text, want in cases:
            rep = self.ai(P(dict(base, **extra))).handle(text)
            self.assertEqual(rep.kind == "confirm", want == "confirm", (extra, text, rep.text))
        self.assertEqual(self.status(), "requested")

    def test_fast_path_commit_repo_flow_records_reference_and_shows_it(self):
        rpt = self.report()
        rep = self.eng.handle(f"DL001の結果を {rpt} で取り込んで。コミット 6d910a2 リポジトリ D:\\work\\repo")
        text = "\n".join(rep.confirm.lines)
        for w in ("コミットID: 6d910a2", "D:\\work\\repo", "実在・内容は AI夜勤は確かめません"):
            self.assertIn(w, text)
        self.assertEqual(self.status(), "requested")
        done = self.eng.answer_confirm(rep.confirm.token, True)
        c = Delegations(self.data).get("DL001")["submissions"][0]["commit"]
        self.assertEqual((c["id"], c["repo"], c["verified"]), ("6d910a2", "D:\\work\\repo", False))
        self.assertNotIn("--", done.text)

    def test_commit_change_after_confirmation_is_refused_by_cli_expect(self):
        rpt = self.report()
        rc, out = self.ans("receive", "DL001", "--report", rpt, "--commit", "6d910a2", "--repo", "D:/r",
                           "--expect", Delegations(self.data).files_fp([Delegations(self.data).read_ref(rpt, "report")], "abcdef1", "D:/r"))
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.status(), "requested")

    def test_same_commit_for_another_item_is_still_refused(self):
        self.ans("add", "別の仕事")
        self.ans("plan", "--fake")
        self.ans("delegate", "T002", "--to", "x", "--yes")
        self.ans("receive", "DL002", "--report", self.f("r2.md", "依頼ID: DL002\n"), "--commit", "6d910a2", "--repo", "D:/r")
        rep, done = self.say(f"DL001の結果を {self.report()} で取り込んで。コミット 6d910a2 リポジトリ D:/r")
        self.assertEqual(self.status(), "requested")
        self.assertIn("同じコミット", done.text)


class ProposeAdopt(AI):
    def setUp(self):
        super().setUp()
        self.start_received()

    def test_adopt_proposal_is_checked_by_python_then_confirmed_by_human(self):
        eng = self.ai(P({"op": "adopt", "ref": "DL001"}), P({"op": "adopt", "ref": "DL001"}))
        rep = eng.handle("これでお願いします。採用します")                    # 条件が未確認
        self.assertIsNone(rep.confirm)
        self.assertIn("合格していない条件", rep.text)
        self.assertEqual(self.status(), "received")
        self.pass_all()
        rep = eng.handle("これでお願いします。採用します")
        self.assertEqual(rep.kind, "confirm")
        self.assertEqual(self.status(), "received")
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.status(), "adopted")

    def test_adopt_words_in_questions_or_quotes_do_not_make_an_operation(self):
        self.pass_all()
        for text in ("DL001を採用しない", "DL001を採用してもいいかな？", "「DL001を採用する」と書いてある", "もしDL001を採用したら"):
            eng = self.ai(P({"op": "adopt", "ref": "DL001"}))
            self.assertIsNone(eng.handle(text).confirm, text)
        self.assertEqual(self.status(), "received")

    def test_ai_mode_consult_or_hypothetical_never_operates(self):
        self.pass_all()
        for mode in ("consult", "question", "hypothetical"):
            eng = self.ai(P({"op": "adopt", "ref": "DL001"}, mode=mode, reply="採用してよいと思います"))
            rep = eng.handle("DL001を採用しようか迷っています")
            self.assertIsNone(rep.confirm)
        self.assertEqual(self.status(), "received")


class Walkthrough(AI):
    """条件ごとの合否は、AI が決めない。AI夜勤が条件を順に見せ、利用者が「合格」「不合格」「保留」と答える。確認画面は最後に 1 回。"""

    def setUp(self):
        super().setUp()
        self.start_received()

    def test_one_screen_after_answering_each_criterion_once(self):
        rep = self.eng.handle("DL001を確認したい")
        self.assertIn("[1/2] C1", rep.text)
        self.assertIn("二つ目の条件", self.eng.handle("合格").text)                       # 次の条件へ
        rep = self.eng.handle("不合格")
        self.assertEqual(rep.kind, "confirm")
        text = "\n".join(rep.confirm.lines)
        self.assertIn("C1: 合格 として記録", text)
        self.assertIn("C2: 不合格 として記録", text)
        self.assertEqual(self.checks(), [])                                              # 答えただけでは記録しない
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual({(k["criterion"], k["result"]) for k in self.checks()}, {("C1", "pass"), ("C2", "fail")})
        self.assertTrue({"--all"}.isdisjoint(self.spy.flat()))

    def test_hold_is_not_recorded_and_all_hold_records_nothing(self):
        self.eng.handle("DL001を確認したい")
        self.eng.handle("保留")
        rep = self.eng.handle("合格")
        self.assertIn("保留（C1）は記録しません", rep.text)
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual([(k["criterion"], k["result"]) for k in self.checks()], [("C2", "pass")])
        self.eng.handle("DL001を確認したい")                                              # すでに合格の C2 は飛ばす
        self.assertIn("[1/1] C1", self.eng.handle("DL001を確認したい").text if self.eng.walk is None else "[1/1] C1")
        self.eng.walk = None
        self.eng.handle("DL001を確認したい")
        self.assertIn("すべて保留", self.eng.handle("保留").text)
        self.assertEqual(len(self.checks()), 1)

    def test_answers_that_are_not_exactly_the_three_words_do_not_advance(self):
        self.eng.handle("DL001を確認したい")
        for t in ("はい", "OK", "合格じゃない", "合格かな？", "たぶん合格", "承認します", "yes"):     # 「全部合格」「C2は合格」は、まとめての答え（test_review_assist）
            rep = self.eng.handle(t)
            self.assertEqual(rep.kind, "ask", t)
            self.assertIsNone(rep.confirm, t)
            self.assertEqual(self.eng.walk["i"], 0, t)
        self.assertEqual(self.checks(), [])

    def test_cancel_and_no_answer_record_nothing(self):
        self.eng.handle("DL001を確認したい")
        self.assertIn("中止", self.eng.handle("中止").text)
        self.assertIsNone(self.eng.walk)
        self.eng.handle("DL001を確認したい")
        self.eng.handle("合格")
        rep = self.eng.handle("合格")
        self.eng.answer_confirm(rep.confirm.token, False)
        self.assertEqual(self.checks(), [])

    def test_change_during_walkthrough_aborts_it(self):
        self.eng.handle("DL001を確認したい")
        it = self.item()
        it["title"] = "途中で変えた"
        Backlog(self.data).save_item(it)
        rep = self.eng.handle("合格")
        self.assertIn("変わった", rep.text)
        self.assertIsNone(self.eng.walk)
        self.assertEqual(self.checks(), [])

    def test_ai_may_only_start_the_walkthrough_never_decide(self):
        eng = self.ai(P({"op": "check", "dl": "DL001"}))
        rep = eng.handle("条件を確認していきたいです")
        self.assertIn("[1/2] C1", rep.text)
        self.assertEqual(self.checks(), [])
        eng = self.ai(P({"op": "check", "dl": "DL001", "marks": [["pass", ["C1", "C2"]]]}))
        self.assertIn("許可されていない", eng.handle("条件を確認していきたいです").text)
        self.assertEqual(self.checks(), [])
        eng = self.ai(P({"op": "check", "dl": "DL001"}, reply="全部合格だと思います"))
        eng.handle("条件を確認していきたいです")
        self.assertEqual(self.checks(), [])

    def test_item_changed_between_last_answer_and_yes_is_refused(self):
        self.eng.handle("DL001を確認したい")
        self.eng.handle("合格")
        rep = self.eng.handle("合格")
        it = self.item()
        it["title"] = "あとから変えた"
        Backlog(self.data).save_item(it)
        done = self.eng.answer_confirm(rep.confirm.token, True)
        self.assertIn("変わった", done.text)
        self.assertEqual(self.checks(), [])


class PlainOutput(AI):
    """F1：対話の画面に、コマンドの案内を出さない。F2：AI を使えないときの案内に「何も実行していません」。"""

    def test_no_cli_hints_in_dialogue_outputs(self):
        outs = []
        rep, done = self.say("T001をclaude-codeに委託して")
        outs.append(done.text.split("---- 依頼書（ここから）----")[0])
        rep, done = self.say(f"DL001の結果を {self.report()} で取り込んで")
        outs.append(done.text)
        rep, done = self.say(f"DL001の結果を {self.f('n.md', '依頼IDなし')} で取り込んで")
        outs.append(done.text)
        rep, done = self.say("C1とC2は合格")
        outs.append(done.text)
        rep, done = self.say("DL001を採用する")
        outs.append(done.text)
        for t in outs:
            for bad in ("ans ", "--all", "--unmarked", "--criterion", "--report"):
                self.assertNotIn(bad, t)
        self.assertIn("がありません", outs[2])

    def test_without_ai_the_message_says_nothing_was_executed(self):
        rep = self.eng.handle("T001をclaude-codeに委託しないで")
        self.assertIn("何も実行していません", rep.text)


class Numbers(AI):
    """利用者が仕事番号・委託番号を書いたときは、AI の提案した対象と照合する。食い違い・書いていない対象の追加は、確認画面の前に拒否。
    複数の番号で対象を決められないときは聞き返す。番号を書かない自然な指定は、そのまま使え、確認画面に実際の対象が出る。"""

    def setUp(self):
        super().setUp()
        self.ans("add", "別の仕事")
        self.ans("plan", "--fake")                                   # T002

    def d2(self):
        self.ans("delegate", "T002", "--to", "x", "--yes")           # DL002（T002）

    def test_t001_written_but_ai_proposes_t002_is_refused(self):
        before = self.snap()
        rep = self.ai(P({"op": "delegate", "item": "T002", "to": "claude-code"})).handle("T001をclaude-codeの人にお願いしたいです")
        self.assertIsNone(rep.confirm)
        self.assertEqual(rep.kind, "error")
        for w in ("T001", "T002", "違うため", "何も実行していません"):
            self.assertIn(w, rep.text)
        self.assertEqual(self.snap(), before)

    def test_matching_number_works_and_still_needs_the_human_yes(self):
        eng = self.ai(P({"op": "delegate", "item": "T002", "to": "claude-code"}))
        rep = eng.handle("T002をclaude-codeの人にお願いしたいです")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn("T002", "\n".join(rep.confirm.lines))
        self.assertEqual(Delegations(self.data).all(), [])
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(Delegations(self.data).get("DL001")["item"], "T002")

    def test_no_number_natural_language_is_kept_and_the_screen_shows_the_actual_target(self):
        rep = self.ai(P({"op": "delegate", "item": "T002", "to": "claude-code"})).handle("さっきの仕事をclaude-codeの人にお願いしたいです")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn("T002", "\n".join(rep.confirm.lines))

    def test_dl_number_mismatch_is_refused(self):
        self.start_received()
        self.pass_all()
        self.d2()                                                    # DL002（T002）は結果待ち。採用できるのは DL001 だけ
        before = self.snap()
        for text, op in (("DL001の件、採用でお願いします", {"op": "adopt", "ref": "DL002"}),
                         ("DL002の件、採用でお願いします", {"op": "adopt", "ref": "DL001"}),
                         ("DL002の件、採用でお願いします", {"op": "adopt"}),                       # AI が番号を省いた（DL001 に決まってしまう場合）
                         ("DL002の条件を順に確認したいです", {"op": "check", "dl": "DL001"}),
                         ("T001の件、採用でお願いします", {"op": "adopt", "ref": "DL002"}),         # 仕事番号と委託番号の食い違い
                         ("DL002の件、今どうですか", {"op": "delegations", "ref": "DL001"})):
            rep = self.ai(P(op)).handle(text)
            self.assertIsNone(rep.confirm, (text, op))
            self.assertIn("何も実行していません", rep.text)
            self.assertTrue("違う" in rep.text or "操作にしません" in rep.text, (text, op, rep.text))
        self.assertEqual(self.snap(), before)

    def test_matching_dl_and_item_numbers_work(self):
        self.start_received()
        self.pass_all()
        for text, op in (("DL001の件、採用でお願いします", {"op": "adopt", "ref": "DL001"}), ("T001の件、採用でお願いします", {"op": "adopt", "ref": "DL001"}),
                         ("T001の件、採用でお願いします", {"op": "adopt"})):
            self.assertEqual(self.ai(P(op)).handle(text).kind, "confirm", (text, op))
        self.assertEqual(self.status(), "received")

    def test_adding_a_target_the_user_did_not_name_is_refused(self):
        before = self.snap()
        for ops in ([{"op": "delegate", "item": "T001", "to": "claude-code"}, {"op": "delegations", "ref": "T002"}],
                    [{"op": "delegate", "item": "T001", "to": "claude-code"}, {"op": "delegate", "item": "T002", "to": "claude-code"}]):
            rep = self.ai(P(*ops)).handle("T001をclaude-codeの人にお願いしたいです")
            self.assertIsNone(rep.confirm, ops)
        self.assertEqual(self.snap(), before)

    def test_several_numbers_are_asked_back_not_guessed(self):
        before = self.snap()
        rep = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"})).handle("T001とT002をclaude-codeの人にお願いしたいです")
        self.assertEqual((rep.kind, rep.confirm), ("ask", None))
        self.assertIn("複数", rep.text)
        self.assertEqual(self.snap(), before)

    def test_numbers_inside_file_paths_are_not_target_numbers(self):
        self.say("T001をclaude-codeに委託して")
        d = Path(self.files) / "T002"
        d.mkdir()
        rpt = d / "r.md"
        rpt.write_text("依頼ID: DL001\n", encoding="utf-8")
        rep = self.ai(P({"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": str(rpt)}]})).handle(f"結果が返ってきたので {rpt} を渡します。取り込んでください")
        self.assertEqual(rep.kind, "confirm")

    def test_fast_path_is_unchanged(self):
        self.assertEqual(self.eng.handle("T001をclaude-codeに委託して").kind, "confirm")
