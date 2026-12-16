"""DL003-R01〜R03（実利用試験の改善）：聞き返しへの答えで操作を続ける／対話の待ち時間で AI 解釈が止まらない／仕事の内容の語に不要な注記を出さない。Fake のみ・実 AI なし。"""
from pathlib import Path

from ai_night_shift import cli, dialogue
from ai_night_shift.backlog import Backlog
from ai_night_shift.delegate import Delegations
from ai_night_shift.ledger import Ledger, load_policy
from tests.test_dl003_ai import AI, P


class R01_Context(AI):
    """R01：聞き返しに答えると、元の操作が続く。ただし検証・確認画面・人間の承認は従来どおり。"""

    def setUp(self):
        super().setUp()
        self.say("T001をclaude-codeに委託して")                     # DL001 requested
        self.rpt = self.report()
        self.ask_text = f"結果が返ってきたので 報告書 {self.rpt} を、コミットは abc1234、リポジトリは D:\\repo で取り込んでほしいです"

    def recv(self, dl="DL001"):
        return P({"op": "receive", "dl": dl, "files": [{"role": "report", "path": self.rpt}], "commit": "abc1234", "repo": "D:\\repo"})

    def test_answer_only_continues_the_original_operation_to_a_confirmation(self):
        eng = self.ai(P(clarify="どの委託の結果ですか？委託の番号を教えてください。"), self.recv())
        rep = eng.handle(self.ask_text)
        self.assertEqual(rep.kind, "ask")
        rep = eng.handle("DL001です")
        self.assertEqual(rep.kind, "confirm")                                    # 聞き返しの答えだけで、確認画面まで進む
        txt = "\n".join(rep.confirm.lines)
        for w in ("DL001", self.rpt, "abc1234"):
            self.assertIn(w, txt)
        self.assertEqual(Delegations(self.data).get("DL001")["status"], "requested")        # 人間の y の前は何も変わらない
        p2 = self.adapter.calls[1].prompt
        self.assertIn("直前の聞き返し", p2)
        self.assertIn("DL001です", p2)
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(Delegations(self.data).get("DL001")["status"], "received")

    def test_context_is_one_turn_and_never_revives_an_old_operation(self):
        eng = self.ai(P(clarify="どの委託ですか？"), P(mode="question", reply="はい"), self.recv())
        eng.handle(self.ask_text)
        eng.handle("今日はいい天気ですね")                                       # 別の話題（答えにならない）
        self.assertIsNone(eng.ask)
        before = Delegations(self.data).get("DL001")
        rep = eng.handle("DL001です")                                             # 前の質問の文脈は、もう無い
        self.assertIsNone(rep.confirm)
        self.assertNotIn("直前の聞き返し", self.adapter.calls[2].prompt)
        self.assertEqual(Delegations(self.data).get("DL001"), before)

    def test_new_instruction_does_not_inherit_the_old_words(self):
        eng = self.ai(P(clarify="どの委託ですか？"), self.recv())
        eng.handle(self.ask_text)
        rep = eng.handle("DL001の結果を取り込んでください")                      # 新しい指示：先の言葉（ファイル・コミット）は持ち越さない
        self.assertNotIn("直前の聞き返し", self.adapter.calls[1].prompt)
        self.assertIsNone(rep.confirm)                                           # 利用者の今の言葉にファイルの場所がない → 提案は拒否
        self.assertEqual(Delegations(self.data).get("DL001")["status"], "requested")

    def test_unresolved_answer_is_not_guessed(self):
        eng = self.ai(P(clarify="どの委託ですか？"), P(clarify="どの委託ですか？"))
        eng.handle(self.ask_text)
        rep = eng.handle("えっと、あれです")
        self.assertIsNone(rep.confirm)
        self.assertEqual(rep.kind, "ask")
        self.assertEqual(Delegations(self.data).get("DL001")["status"], "requested")

    def test_ai_question_is_not_a_basis_for_an_operation(self):
        """AI の質問にだけ現れるファイル・コミットは、利用者の言葉ではないので、提案を通さない。"""
        other = self.f("other.md", "x")
        eng = self.ai(P(clarify=f"{other} を取り込みますか？"),
                      P({"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": other}]}))
        eng.handle("結果が返ってきたので取り込んでほしいです")
        rep = eng.handle("DL001です")
        self.assertIsNone(rep.confirm)
        self.assertEqual(Delegations(self.data).get("DL001")["status"], "requested")

    def test_number_mismatch_is_still_refused_with_the_answer(self):
        self.ans("add", "別の仕事")
        self.ans("plan", "--fake")
        self.ans("delegate", "T002", "--to", "x", "--yes")                         # DL002
        eng = self.ai(P(clarify="どの委託ですか？"), self.recv("DL002"))
        eng.handle(self.ask_text)
        rep = eng.handle("DL001です")                                             # AI が DL002 を提案しても、利用者が書いた DL001 と違う
        self.assertIsNone(rep.confirm)
        self.assertIn("違う", rep.text)

    def test_negated_answer_does_not_continue(self):
        eng = self.ai(P(clarify="どの委託ですか？"), self.recv())
        eng.handle(self.ask_text)
        rep = eng.handle("DL001ではなく、やめます")
        self.assertIsNone(rep.confirm)

    def test_context_is_memory_only_and_size_limited(self):
        eng = self.ai(P(clarify="q" * 1000))
        eng.handle("取り込んでほしい" + "あ" * 200)
        self.assertLessEqual(len(eng.ask["text"]) + len(eng.ask["q"]), dialogue.ASK_TEXT_MAX + 200)
        self.assertFalse(any("取り込んでほしい" in p.read_text(encoding="utf-8", errors="ignore") for p in (self.data / "delegations").rglob("*") if p.is_file()))

    def test_prompt_lists_delegations_briefly(self):
        eng = self.ai(P(mode="question", reply="x"))
        eng.handle("今の委託は何件ありますか")
        self.assertIn("DL001 T001 requested", self.adapter.calls[0].prompt)


class R01_PythonAsk(AI):
    """R01（追加）：Python が対象・不足情報を聞き返したときも、AI の聞き返しと同じ文脈（1 ターン・メモリのみ）で、答えだけで元の操作に進める。
    安全機構（別の話題での破棄・番号照合・指紋照合・人間の承認）は変わらない。"""

    def setUp(self):
        super().setUp()
        self.say("T001をclaude-codeに委託して")                     # DL001（T001）
        self.ans("add", "別の仕事")
        self.ans("plan", "--fake")                                   # T002
        self.rpt = self.report()
        self.ask_text = f"結果が返ってきたので 報告書 {self.rpt} を、コミットは abc1234、リポジトリは D:\\repo で取り込んでほしいです"

    def d2(self):
        self.ans("delegate", "T002", "--to", "x", "--yes")           # DL002（T002）。委託が 2 件になり、番号なしでは決まらない

    def recv(self, dl, commit="abc1234", repo="D:\\repo"):
        return P({"op": "receive", "dl": dl, "files": [{"role": "report", "path": self.rpt}], "commit": commit, "repo": repo})

    def test_python_target_question_answer_only_continues(self):
        self.d2()
        eng = self.ai(self.recv(""), self.recv("DL001"))                        # AI は番号を空で提案 → Python が聞き返す
        rep = eng.handle(self.ask_text)
        self.assertEqual((rep.kind, rep.confirm), ("ask", None))
        self.assertIn("どの委託か決められません", rep.text)
        self.assertIsNotNone(eng.ask)
        before = self.snap()
        rep = eng.handle("DL001です")
        self.assertEqual(rep.kind, "confirm")                                    # 答えだけで、確認画面まで進む
        txt = "\n".join(rep.confirm.lines)
        for w in ("DL001", self.rpt, "abc1234", "D:\\repo"):                    # 元の発話の報告書・コミット・リポジトリが引き継がれる
            self.assertIn(w, txt)
        self.assertIn("直前の聞き返し", self.adapter.calls[1].prompt)
        self.assertIn("どの委託か決められません", self.adapter.calls[1].prompt)
        self.assertEqual(self.snap(), before)                                    # 人間の y の前は何も変わらない
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual((self.status("DL001"), self.status("DL002")), ("received", "requested"))

    def test_python_question_then_other_topic_discards_context(self):
        self.d2()
        eng = self.ai(self.recv(""), P(mode="question", reply="はい"), self.recv("DL001"))
        eng.handle(self.ask_text)
        eng.handle("今日はいい天気ですね")
        self.assertIsNone(eng.ask)
        before = self.snap()
        rep = eng.handle("DL001です")
        self.assertIsNone(rep.confirm)                                           # 前の操作は復活しない
        self.assertNotIn("直前の聞き返し", self.adapter.calls[2].prompt)
        self.assertEqual(self.snap(), before)

    def test_python_question_number_mismatch_is_still_refused(self):
        self.d2()
        eng = self.ai(self.recv(""), self.recv("DL002"))
        eng.handle(self.ask_text)
        rep = eng.handle("DL001です")                                             # 書いた DL001 と、AI の提案 DL002 が違う
        self.assertIsNone(rep.confirm)
        self.assertIn("違う", rep.text)
        self.assertIsNone(eng.ask)                                               # 拒否（聞き返しではない）は、文脈を残さない
        self.assertEqual((self.status("DL001"), self.status("DL002")), ("requested", "requested"))

    def test_python_question_fingerprint_is_still_checked(self):
        self.d2()
        eng = self.ai(self.recv(""), self.recv("DL001"))
        eng.handle(self.ask_text)
        rep = eng.handle("DL001です")
        Path(self.rpt).write_text("依頼ID: DL001\n書き換えました\n", encoding="utf-8")      # 確認画面のあとでファイルが変わった
        done = eng.answer_confirm(rep.confirm.token, True)
        self.assertIn("変わった", done.text)
        self.assertEqual(self.status("DL001"), "requested")

    def test_fixed_phrase_question_keeps_the_same_context(self):
        """定型の言い方（AI を使わない）への聞き返しも、同じ文脈を残す。"""
        self.d2()
        eng = self.ai(P({"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": self.rpt}]}))
        rep = eng.handle(f"{self.rpt} で取り込んで")
        self.assertEqual((rep.kind, len(self.adapter.calls)), ("ask", 0))      # 定型：AI を呼ばずに聞き返す
        rep = eng.handle("DL001です")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn(self.rpt, "\n".join(rep.confirm.lines))
        self.assertIn("直前の聞き返し", self.adapter.calls[0].prompt)
        self.assertEqual(self.status("DL001"), "requested")

    def test_delegate_target_name_question_keeps_context(self):
        eng = self.ai(P({"op": "delegate", "item": "T002", "to": ""}), P({"op": "delegate", "item": "T002", "to": "claude-code"}))
        rep = eng.handle("T002を外部のAIにお願いしたいです")
        self.assertEqual((rep.kind, rep.confirm), ("ask", None))
        self.assertIn("委託先の名前", rep.text)
        rep = eng.handle("claude-codeです")
        self.assertEqual(rep.kind, "confirm")
        txt = "\n".join(rep.confirm.lines)
        self.assertIn("T002", txt)
        self.assertIn("claude-code", txt)
        self.assertEqual([r["id"] for r in Delegations(self.data).all()], ["DL001"])     # y の前は委託されない
        eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(Delegations(self.data).get("DL002")["target"], "claude-code")

    def test_missing_repo_question_keeps_context(self):
        eng = self.ai(self.recv("DL001", repo=""), self.recv("DL001"))
        rep = eng.handle(f"結果が返ってきたので 報告書 {self.rpt} を、コミットは abc1234 で取り込んでほしいです")
        self.assertEqual(rep.kind, "ask")
        self.assertIn("両方", rep.text)
        rep = eng.handle("リポジトリは D:\\repo です")
        self.assertEqual(rep.kind, "confirm")
        txt = "\n".join(rep.confirm.lines)
        for w in (self.rpt, "abc1234", "D:\\repo"):
            self.assertIn(w, txt)
        self.assertEqual(self.status("DL001"), "requested")

    def test_missing_file_question_keeps_context(self):
        eng = self.ai(P({"op": "receive", "dl": "DL001", "files": []}),
                      P({"op": "receive", "dl": "DL001", "files": [{"role": "report", "path": self.rpt}]}))
        rep = eng.handle("DL001の結果が返ってきたので、取り込んでほしいです")
        self.assertEqual(rep.kind, "ask")
        self.assertIn("ファイルを選びません", rep.text)
        rep = eng.handle(f"報告書は {self.rpt} です")
        self.assertEqual(rep.kind, "confirm")
        self.assertIn(self.rpt, "\n".join(rep.confirm.lines))
        self.assertEqual(self.status("DL001"), "requested")


class R02_Time(AI):
    """R02：人間の待ち時間は実行時間に含めない。回数・台帳・AI 1 回のタイムアウト・夜間の時間上限は維持。"""

    def test_waiting_time_does_not_stop_interpretation(self):
        eng = self.ai(P(mode="question", reply="はい"))
        eng.interp.t0 -= 100000                                                  # 起動から非常に長い時間が経った
        rep = eng.handle("今の状況を、ざっくり教えてもらえますか")
        self.assertNotIn("時間の上限", rep.text)
        self.assertEqual(len(self.adapter.calls), 1)

    def test_session_count_cap_still_holds(self):
        eng = self.ai(*[P(mode="question", reply="a")] * 3)
        eng.interp.policy = dict(eng.interp.policy)
        eng.policy_fn = lambda: dict(load_policy(self.pkg, data=self.data), max_interpret_per_session=2)
        texts = ["天気はどうですか", "元気ですか", "調子はどうですか"]
        reps = [eng.handle(t) for t in texts]
        self.assertIn("上限", reps[2].text)
        self.assertEqual(len(self.adapter.calls), 2)

    def test_overall_run_time_cap_for_batch_organizer_is_kept(self):
        from ai_night_shift.ai import FakeAdapter
        from ai_night_shift.organize import BudgetStop, Organizer
        pol = dict(load_policy(self.pkg, data=self.data), max_run_seconds=0)
        o = Organizer(cli.Inbox(self.data), Backlog(self.data), Ledger(self.data), pol, FakeAdapter(["x"]), profile="haiku", run_id="rb")
        o.t0 -= 5
        with self.assertRaises(BudgetStop):
            o.call("organize", "p", {})


class R03_Notes(AI):
    """R03：仕事の内容を説明する語（整理する仕事）は注記にしない。独立した指示（あとで整理して）の取りこぼし注記は残す。"""

    def notes(self, text, names=("delegate",)):
        return dialogue.uncovered_notes(text, list(names), ["T001"])

    def test_word_inside_task_description_gets_no_note(self):
        self.assertEqual(self.notes("説明書を整理する仕事をclaude-codeにお願いしたいです"), [])
        self.assertEqual(self.notes("説明書を整理した仕事を委託して"), [])

    def test_separate_instruction_after_a_task_description_keeps_the_note(self):
        n = self.notes("説明書を整理する仕事を委託して、あとでバックログも整理して")
        self.assertEqual(len(n), 1)
        self.assertIn("「整理」の指示は、まだ行っていません", n[0])

    def test_existing_notes_are_kept(self):
        self.assertIn("「整理」", self.notes("T001を許可して、整理もして", ("allow",))[0])
        self.assertIn("「実行」", self.notes("T001を許可して、実行した後で確認して", ("allow",))[0])

    def test_end_to_end_no_note_for_the_users_phrase(self):
        eng = self.ai(P({"op": "delegate", "item": "T001", "to": "claude-code"}))
        rep = eng.handle("説明書を整理する仕事をclaude-codeにお願いしたいです")
        self.assertEqual(rep.kind, "confirm")
        self.assertNotIn("まだ行っていません", rep.text + "\n".join(rep.confirm.lines))
