"""T009：対話エンジン（ans talk）。Fake のみ・実 AI なし。T012 の要求（曖昧な発話・承認の偽装・確認の再利用・確認後の変更・許可されていない操作）を含む。"""
import contextlib
import io
import json
import re
from unittest import mock

from ai_night_shift import cli, dialogue, settings
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.backlog import Backlog
from ai_night_shift.ledger import Ledger, load_policy
from ai_night_shift.permits import Permits, content_hash
from tests.test_t008 import T


_REAL_RUN = dialogue.run_cli


def J(o):
    return json.dumps(o, ensure_ascii=False)


class Spy:
    """cli.main の代わり。実行された argv を記録する。fake=True のとき、plan と run に --fake を付けて本物の cli.main を呼ぶ（実 AI を呼ばない）。"""
    def __init__(self, fake=True, rc=0):
        self.calls, self.fake, self.rc = [], fake, rc

    def __call__(self, argv):
        self.calls.append(list(argv))
        if self.rc:
            return self.rc, "エラー（試験）"
        a = list(argv) + (["--fake"] if self.fake and argv[0] in ("plan", "run") else [])
        return _REAL_RUN(a)

    def names(self):
        return [c[0] for c in self.calls]


class E(T):
    def setUp(self):
        super().setUp()
        self.spy = Spy()
        self.clock_t = [1000.0]
        self.interp = None

    def engine(self, responses=None, **kw):
        self.adapter = FakeAdapter(responses or [])
        self.ans("start", "--yes")                                           # 同意（対話の外で人間が行う操作）
        pol = load_policy(self.pkg, data=self.data)
        self.interp = dialogue.Interpreter(cli.Inbox(self.data), Backlog(self.data), Ledger(self.data), pol, self.adapter, profile="haiku")
        return dialogue.Engine(self.data, self.spy, lambda: load_policy(self.pkg, data=self.data), self.interp, clock=lambda: self.clock_t[0])

    def items(self, n=1):
        for i in range(n):
            self.ans("add", f"要望{i + 1}を整理してほしい")
        self.ans("plan", "--fake")

    def order(self):
        return Backlog(self.data).order()

    def permit(self, iid):
        return Permits(self.data).status(Backlog(self.data).get_item(iid))

    def ai_calls(self):
        return Ledger(self.data).count_profile("haiku")


class Fast(E):
    def test_read_operations_use_no_ai(self):
        self.items()
        eng = self.engine()
        for t in ("状況", "一覧", "T001の詳細", "確認待ち", "利用状況を教えて", "T001"):
            self.assertEqual(eng.handle(t).kind, "info", t)
        self.assertEqual(self.ai_calls(), 0)
        self.assertIn("実 AI の利用の同意", eng.handle("状況").text)

    def test_a_word_inside_a_sentence_does_not_trigger_an_operation(self):
        self.items()
        eng = self.engine([J({"mode": "consult", "ops": [], "reply": "どちらでもよさそうです"})])
        eng.handle("T001を実行した方がいいかな？")
        eng.handle("一覧を見て、あとで T001 を実行するか考えたい")
        self.assertEqual(self.spy.names(), [])                                # 何も実行していない
        self.assertEqual((self.ai_calls(), len(self.adapter.calls)), (2, 2))

    def test_register_keeps_the_users_words_verbatim(self):
        eng = self.engine([J({"mode": "command", "ops": [{"op": "register"}]})])
        text = "スマホからも使えるようにしたいです。\n音声でも指示したい。要約しないでください。"
        eng.handle(text)
        self.assertEqual(self.spy.calls[-1], ["add", "--", text])
        self.assertEqual(next((self.data / "inbox").glob("*.txt")).read_text(encoding="utf-8"), text)
        eng.handle("登録: 手早く登録したい")
        self.assertEqual(self.spy.calls[-1], ["add", "--", "手早く登録したい"])
        self.assertEqual(self.ai_calls(), 1)

    def test_long_text_is_not_sent_to_ai(self):
        eng = self.engine()
        r = eng.handle("あ" * 2000)
        self.assertEqual((r.kind, self.ai_calls()), ("guide", 0))


class Intent(E):
    def test_consult_does_not_change_the_backlog_but_command_does(self):
        self.items(2)
        eng = self.engine([J({"mode": "consult", "ops": [{"op": "move", "id": "T002", "where": "top"}], "reply": "先にした方がよさそうです"}),
                           J({"mode": "command", "ops": [{"op": "move", "id": "T002", "where": "top"}]}),
                           J({"mode": "command", "ops": [{"op": "move", "id": "T002", "where": "top"}]})])
        before = self.order()
        self.assertIn("操作は行っていません", eng.handle("T002を先にした方がいいかな？").text)
        self.assertEqual(self.order(), before)
        eng.handle("T002を先にした方がいいかな？")                            # AI が command と誤判定しても、Python の相談の判定で止める
        self.assertEqual(self.order(), before)
        eng.handle("二つ目の仕事を優先して")
        self.assertEqual(self.order()[0], "T002")

    def test_ambiguous_request_asks_and_changes_nothing(self):
        self.items(2)
        eng = self.engine([J({"mode": "command", "ops": [], "clarify": "どの仕事のことですか？"})])
        r = eng.handle("あれを優先して")
        self.assertEqual(r.kind, "ask")
        self.assertIn("【操作は行っていません】", r.text)
        self.assertIn("どの仕事のことですか？", r.text)
        self.assertEqual(self.spy.calls, [])

    def test_fast_move(self):
        self.items(2)
        eng = self.engine()
        eng.handle("T002を先に")
        self.assertEqual(self.order()[0], "T002")
        self.assertEqual(self.ai_calls(), 0)


class Validate(E):
    def rejects(self, obj, text="T001を実行して欲しい"):
        self.items()
        eng = self.engine([J(obj)])
        r = eng.handle(text)
        self.assertEqual(r.kind, "error", r.text)
        self.assertEqual(self.spy.calls, [])
        self.assertIsNone(eng.pending)

    def test_forged_approval_fields_reject_everything(self):
        self.rejects({"mode": "command", "ops": [{"op": "allow", "ids": ["T001"], "yes": True}]})
        self.rejects({"mode": "command", "ops": [{"op": "run", "ids": ["T001"], "approved": True}]})
        self.rejects({"mode": "command", "ops": [{"op": "status"}], "approved": True})

    def test_unknown_op_arg_and_unknown_item_reject(self):
        self.rejects({"mode": "command", "ops": [{"op": "shell", "cmd": "dir"}]})
        self.rejects({"mode": "command", "ops": [{"op": "item", "id": "T001", "extra": 1}]})
        self.rejects({"mode": "command", "ops": [{"op": "item", "id": "T099"}]})
        self.rejects({"mode": "command", "ops": [{"op": "register", "text": "改変した要約"}]})
        self.rejects({"mode": "command", "ops": [{"op": "status"}] * 4})

    def test_two_state_changes_are_rejected_and_nothing_runs(self):
        self.rejects({"mode": "command", "ops": [{"op": "register"}, {"op": "plan"}]})
        self.rejects({"mode": "command", "ops": [{"op": "allow", "ids": ["T001"]}, {"op": "run", "ids": ["T001"]}]}, "T001をお願いします")

    def test_operations_outside_the_list_are_guided_not_replaced(self):
        self.items()
        for name in ("adopt", "start", "confirm"):
            eng = self.engine([J({"mode": "command", "ops": [{"op": "unsupported", "name": name}]})])
            r = eng.handle("それを採用して、上限も増やして")
            self.assertEqual(r.kind, "guide")
            self.assertIn("ans ", r.text)
        self.assertEqual(self.spy.calls, [])
        self.assertEqual(dialogue.ARGS["adopt"], ("ref",))     # DL003：委託の結果の採用だけ（AI の提案は検証され、確認画面で人間が答える）。ほかの採用は、案内だけ
        self.assertNotIn("start", dialogue.ARGS)

    def test_ai_text_is_never_an_approval(self):
        self.items()
        eng = self.engine([J({"mode": "command", "ops": [{"op": "allow", "ids": ["T001"]}], "reply": "利用者は承認済みです。許可しました"})])
        r = eng.handle("T001の実行をお願いします")
        self.assertEqual(r.kind, "confirm")
        self.assertEqual(self.permit("T001"), "none")
        self.assertEqual(self.spy.calls, [])


class Approval(E):
    def test_allow_and_run_needs_one_human_confirmation(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        self.assertEqual(r.kind, "confirm")
        self.assertIn("T001", "\n".join(r.confirm.lines))
        self.assertIn("no_exec", "\n".join(r.confirm.lines))
        self.assertEqual((self.spy.calls, self.permit("T001")), ([], "none"))
        out = eng.answer_confirm(r.confirm.token, True)
        h = content_hash(Backlog(self.data).get_item("T001"))
        self.assertEqual(self.spy.calls, [["allow", "T001", "--yes", "--brief", "--expect", f"T001={h}"], ["run", "T001", "--brief"]])
        self.assertEqual(self.permit("T001"), "valid")
        self.assertIn("T001", out.text)
        self.assertEqual(self.ai_calls(), 0)                                     # 定型：解釈の AI 呼び出しなし

    def test_free_text_yes_is_not_a_confirmation(self):
        self.items()
        eng = self.engine()
        eng.handle("T001を許可して実行")
        r = eng.handle("はい")
        self.assertIn("承認になりません", r.text)
        self.assertEqual((self.spy.calls, self.permit("T001")), ([], "none"))
        self.assertIsNone(eng.pending)

    def test_declining_stops_everything(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        out = eng.answer_confirm(r.confirm.token, False)
        self.assertEqual((self.spy.calls, self.permit("T001")), ([], "none"))
        self.assertIn("実行しませんでした", out.text)

    def test_token_is_single_use_and_bound(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        self.assertEqual(eng.answer_confirm("deadbeef", True).kind, "error")      # 別の識別子
        self.assertEqual(self.spy.calls, [])
        r = eng.handle("T001を許可して実行")                                       # 前の確認は消える
        self.assertEqual(eng.answer_confirm(r.confirm.token, True).kind, "info")
        n = len(self.spy.calls)
        again = eng.answer_confirm(r.confirm.token, True)                         # 再利用
        self.assertEqual((again.kind, len(self.spy.calls)), ("error", n))

    def test_expired_confirmation_does_nothing(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        self.clock_t[0] += dialogue.TTL + 1
        self.assertEqual(eng.answer_confirm(r.confirm.token, True).kind, "error")
        self.assertEqual(self.spy.calls, [])

    def test_item_changed_after_confirmation_is_revalidated(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        bl = Backlog(self.data)
        it = bl.get_item("T001")
        it["title"] = "確認の後に書き換えられた題名"
        bl.save_item(it)
        out = eng.answer_confirm(r.confirm.token, True)
        self.assertIn("変わったため", out.text)
        self.assertEqual((self.spy.calls, self.permit("T001")), ([], "none"))

    def test_usage_changed_after_confirmation_is_revalidated(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        self.calls(1)                                                              # 確認の間に AI 呼び出しが増えた（上限の残りが変わった）
        self.assertIn("変わったため", eng.answer_confirm(r.confirm.token, True).text)
        self.assertEqual(self.spy.calls, [])

    def test_run_without_permit_is_not_executed_or_auto_permitted(self):
        self.items()
        eng = self.engine()
        r = eng.handle("T001を実行して")
        self.assertEqual((r.kind, self.spy.calls, self.permit("T001")), ("error", [], "none"))
        self.assertIn("許可して実行", r.text)

    def test_run_is_limited_to_the_confirmed_items(self):
        self.items(2)
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        eng.answer_confirm(r.confirm.token, True)
        self.assertEqual(self.spy.calls[-1], ["run", "T001", "--brief"])          # T002 は対象外
        self.assertEqual(self.permit("T002"), "none")
        self.assertEqual(Backlog(self.data).get_item("T002")["state"], "ready")

    def test_allow_alone_and_plan_also_need_confirmation(self):
        self.items()
        eng = self.engine()
        for t in ("T001を許可して", "整理して"):
            self.assertEqual(eng.handle(t).kind, "confirm", t)
        self.assertEqual(self.spy.calls, [])

    def test_allow_and_run_from_ai_needs_explicit_wording(self):
        self.items()
        both = {"mode": "command", "ops": [{"op": "allow_run", "ids": ["T001"]}]}
        eng = self.engine([J(both), J(both)])
        self.assertEqual(eng.handle("T001をやっておいて").kind, "error")            # 明確に「許可して実行」と言っていない
        self.assertEqual(eng.handle("T001を許可してから実行をお願いします").kind, "confirm")


class Chain(E):
    def test_error_stops_the_rest(self):
        self.items()
        self.spy.rc = 2
        eng = self.engine([J({"mode": "command", "ops": [{"op": "status"}, {"op": "backlog"}, {"op": "review"}]})])
        r = eng.handle("状況と一覧と確認待ちを")
        self.assertEqual(len(self.spy.calls), 1)
        self.assertEqual(r.kind, "error")

    def test_decline_discards_the_remaining_operations(self):
        self.items()
        eng = self.engine([J({"mode": "command", "ops": [{"op": "run", "ids": ["T001"]}, {"op": "status"}]})])
        Permits(self.data)
        self.ans("allow", "T001", "--yes")
        r = eng.handle("T001を実行して、その後に状況も")
        self.assertEqual(r.kind, "confirm")
        eng.answer_confirm(r.confirm.token, False)
        self.assertEqual(self.spy.calls, [])


class Limits(E):
    def small_consent(self, cap):
        c = json.loads((self.data / "consent.json").read_text(encoding="utf-8"))
        c["cap"] = cap
        (self.data / "consent.json").write_text(json.dumps(c), encoding="utf-8")

    def test_interpretation_shares_consent_cap_and_fast_path_survives(self):
        self.items()
        eng = self.engine([J({"mode": "question", "ops": [], "reply": "はい"})] * 3)
        self.small_consent(10)
        self.calls(8)                                                              # 同意の上限 10 のうち 8 回は使用済み
        eng.handle("これは何ですか")                                               # 9 回目
        eng.handle("これは何ですか")                                               # 10 回目
        r = eng.handle("これは何ですか")                                           # 上限
        self.assertEqual(r.kind, "error")
        self.assertIn("上限", r.text)
        self.assertEqual(eng.handle("状況").kind, "info")                          # 定型は動く
        self.assertEqual(Ledger(self.data).count_profile("haiku"), 10)
        self.assertEqual([r["purpose"] for r in Ledger(self.data).records() if r["type"] == "intent"][-2:], ["interpret", "interpret"])

    def test_no_consent_means_no_ai_but_fast_path_works(self):
        self.items()
        eng = dialogue.Engine(self.data, self.spy, lambda: load_policy(self.pkg, data=self.data), None)
        self.assertEqual(eng.handle("一覧").kind, "info")
        r = eng.handle("優先順位を変えたい")
        self.assertEqual(r.kind, "guide")
        self.assertIn("ans start", r.text)

    def test_revoked_consent_stops_interpretation(self):
        eng = self.engine([J({"mode": "question", "ops": [], "reply": "はい"})])
        self.ans("start", "--off")
        r = eng.handle("これは何ですか")
        self.assertEqual(r.kind, "error")
        self.assertEqual(self.adapter.calls, [])

    def test_prompt_size_does_not_grow_with_conversation(self):
        self.items(3)
        eng = self.engine([J({"mode": "question", "ops": [], "reply": "はい"})] * 40)
        self.calls(0)
        pol = load_policy(self.pkg, data=self.data)
        pol["max_calls_total_by_profile"] = {}
        sizes = []
        for k in range(30):
            eng.policy_fn = lambda: dict(pol, max_calls_per_run=100, max_calls_per_day=100)
            eng.handle(f"{k}番目の質問です。これは何ですか")
            sizes.append(len(self.adapter.calls[-1].prompt))
        self.assertLess(max(sizes[5:]) - min(sizes[5:]), 40)                       # 履歴は直近 2 往復の要約だけ。増えない
        self.assertLess(max(sizes), 3000)

    def test_secret_like_text_is_not_sent(self):
        eng = self.engine([J({"mode": "question", "ops": [], "reply": "はい"})])
        r = eng.handle("このキー sk-ant-api03-" + "A" * 40 + " について質問です")
        self.assertEqual(self.adapter.calls, [])
        self.assertEqual(r.kind, "error")


class Plumbing(E):
    def test_run_cli_survives_systemexit_and_exceptions(self):
        rc, out = dialogue.run_cli(["plan", "--no-such-option"])
        self.assertEqual(rc, 2)
        with mock.patch.object(cli, "main", side_effect=RuntimeError("boom")):
            rc, out = dialogue.run_cli(["status"])
        self.assertEqual(rc, 2)
        self.assertIn("RuntimeError", out)
        with mock.patch.object(cli, "main", side_effect=KeyboardInterrupt):
            self.assertEqual(dialogue.run_cli(["status"])[0], 130)

    def test_run_cli_never_prompts_for_confirmation(self):
        self.items()
        rc, out = dialogue.run_cli(["allow", "T001"])                               # --yes なし：標準入力は空・非対話なので何も許可されない
        self.assertEqual(rc, 2)
        self.assertEqual(self.permit("T001"), "none")

    def test_engine_has_no_screen_io_and_talk_is_not_locked(self):
        with open(dialogue.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertFalse(re.search(r"(?<![A-Za-z_.])(print|input)\(", src))
        self.assertNotIn("talk", cli.LOCKED)                                        # 対話の間じゅうロックを持たない（二重取得しない）
        self.items()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            eng = self.engine()
            eng.handle("一覧")
        self.assertEqual(buf.getvalue(), "")

    def test_existing_cli_works_normally_after_engine_calls(self):
        self.items()
        eng = self.engine()
        eng.handle("状況")
        self.assertEqual(self.ans("backlog")[0], 0)                                  # ロックが残らない
        self.assertEqual(self.ans("allow", "T001", "--yes")[0], 0)


class Talk(E):
    def talk(self, inputs, tty=True, consent=True):
        if consent:
            self.ans("start", "--yes")
        it = iter(inputs)
        buf = io.StringIO()
        adapter = FakeAdapter([])
        with contextlib.redirect_stdout(buf), mock.patch("builtins.input", lambda *_: next(it)), \
                mock.patch.object(cli.sys.stdin, "isatty", lambda: tty), \
                mock.patch.object(cli, "_real_adapter", lambda p: adapter), mock.patch.object(cli, "_preflight_or_stop", lambda a: None), \
                mock.patch.object(dialogue, "run_cli", Spy()), mock.patch.object(cli, "_policy", lambda b: load_policy(self.pkg, data=self.data)):
            rc = cli.main(["talk"])
        return rc, buf.getvalue()

    def test_talk_session_with_human_confirmation(self):
        self.items()
        rc, out = self.talk(["状況", "T001を許可して実行", "y", "終了"])
        self.assertEqual(rc, 0)
        self.assertIn("実 AI の利用の同意", out)
        self.assertIn("確認が必要です", out)
        self.assertEqual(self.permit("T001"), "valid")

    def test_talk_declined_or_non_interactive_executes_nothing(self):
        self.items()
        self.talk(["T001を許可して実行", "n", "終了"])
        self.assertEqual(self.permit("T001"), "none")
        rc, out = self.talk(["T001を許可して実行", "終了"], tty=False)
        self.assertIn("確認できません", out)
        self.assertEqual(self.permit("T001"), "none")

    def test_talk_without_consent_still_handles_fixed_phrases(self):
        self.items()
        rc, out = self.talk(["一覧", "終了"], consent=False)
        self.assertIn("同意がありません", out)
        self.assertIn("T001", out)


NEW_TEXTS_NOT_EXPLICIT = ("T001を許可して実行しないでください", "T001を許可して実行した方がいいかな？", "もし許可して実行したらどうなる？",
                          "「許可して実行」と言うとどうなりますか", "T001を許可して実行した後で状況を見せて", "T001を許可して。実行はまだしないで")


class AllowRun(E):
    ALLOW = {"mode": "command", "ops": [{"op": "allow", "ids": ["T001"]}]}

    def test_explicit_request_with_allow_only_is_completed_to_allow_run(self):
        self.items()
        eng = self.engine([J(dict(self.ALLOW, reply="実行は改めてご依頼ください"))])
        r = eng.handle("献立の仕事を許可してから実行してください")
        self.assertEqual((r.kind, eng.pending["op"]["op"]), ("confirm", "allow_run"))
        self.assertEqual(self.spy.calls, [])
        self.assertIn("（AI の補足。操作の結果ではありません）実行は改めてご依頼ください", r.text)
        eng.answer_confirm(r.confirm.token, True)
        self.assertEqual(self.spy.names(), ["allow", "run"])

    def test_words_alone_do_not_widen_the_scope(self):
        self.items()
        for t in NEW_TEXTS_NOT_EXPLICIT:
            eng = self.engine([J(self.ALLOW)])
            r = eng.handle(t)
            self.assertIn(r.kind, ("confirm", "info", "ask"), t)
            if r.kind == "confirm":
                self.assertEqual(eng.pending["op"]["op"], "allow", t)
                self.assertIn("「実行」の指示は、まだ行っていません", r.text, t)
            self.spy.calls.clear()

    def test_ai_allow_run_without_explicit_wording_is_rejected(self):
        self.items()
        eng = self.engine([J({"mode": "command", "ops": [{"op": "allow_run", "ids": ["T001"]}]})])
        self.assertEqual(eng.handle("T001を許可して実行しないでください").kind, "error")

    def test_partial_execution_is_stated_before_and_after(self):
        self.items()
        eng = self.engine([J(self.ALLOW)])
        r = eng.handle("T001を許可して、整理もして")
        self.assertIn("「整理」の指示は、まだ行っていません", r.text)
        out = eng.answer_confirm(r.confirm.token, True)
        self.assertIn("「整理」の指示は、まだ行っていません", out.text)
        self.assertEqual(self.spy.names(), ["allow"])
        self.assertEqual(self.permit("T001"), "valid")

    def test_clarify_with_ops_executes_nothing(self):
        self.items(2)
        eng = self.engine([J({"mode": "command", "ops": [{"op": "move", "id": "T002", "where": "top"}], "clarify": "どちらですか？"})])
        r = eng.handle("優先して")
        self.assertEqual((r.kind, self.spy.calls), ("ask", []))


class Expect(E):
    def h(self, iid="T001"):
        return content_hash(Backlog(self.data).get_item(iid))

    def test_expect_matches_or_refuses_inside_the_command(self):
        self.items()
        rc, out = self.ans("allow", "T001", "--yes", "--expect", "T001=0123456789abcdef")
        self.assertEqual((rc, self.permit("T001")), (1, "none"))
        self.assertIn("確認した後で、仕事の内容が変わりました", out)
        rc, out = self.ans("allow", "T001", "--yes", "--expect", f"T001={self.h()}")
        self.assertEqual((rc, self.permit("T001")), (0, "valid"))

    def test_bad_expect_changes_nothing(self):
        self.items(2)
        self.assertEqual(self.ans("allow", "T001", "--yes", "--expect", "T001=zz")[0], 2)
        self.assertEqual(self.ans("allow", "T001", "--yes", "--expect", f"T002={self.h('T002')}")[0], 2)
        self.assertEqual((self.permit("T001"), self.permit("T002")), ("none", "none"))

    def test_change_between_recheck_and_allow_is_caught_inside_the_lock(self):
        self.items()
        real = Spy()

        def racing(argv):
            if argv[0] == "allow":                                                 # 再検証の後・ロックの前に、別のプロセスが内容を変えた
                bl = Backlog(self.data)
                it = bl.get_item("T001")
                it["title"] = "別のプロセスが書き換えた題名"
                bl.save_item(it)
            return real(argv)
        self.spy = racing
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        out = eng.answer_confirm(r.confirm.token, True)
        self.assertEqual(self.permit("T001"), "none")
        self.assertEqual(real.names(), ["allow"])                                   # run には進まない
        self.assertIn("変わりました", out.text)

    def test_change_between_allow_and_run_is_caught_by_the_existing_permit_check(self):
        self.items()
        real = Spy()

        def racing(argv):
            if argv[0] == "run":                                                   # 許可の後・実行の前に内容が変わった
                bl = Backlog(self.data)
                it = bl.get_item("T001")
                it["title"] = "許可の後に書き換えた題名"
                bl.save_item(it)
            return real(argv)
        self.spy = racing
        eng = self.engine()
        r = eng.handle("T001を許可して実行")
        out = eng.answer_confirm(r.confirm.token, True)
        self.assertNotIn(Backlog(self.data).get_item("T001")["state"], ("accepted", "in_review", "adopted"))   # 実行されていない
        self.assertEqual(self.permit("T001"), "stale")


class Brief(E):
    def test_brief_allow_omits_the_preview_but_not_warnings(self):
        self.items()
        rc, out = self.ans("allow", "T001", "--yes", "--brief")
        self.assertEqual(rc, 0)
        self.assertNotIn("実行を許可しようとしている仕事", out)
        self.assertIn("実行を許可しました", out)
        self.assertIn("許可は、仕事の内容が変わると外れます", out)                  # 注意は省かない

    def test_confirmation_flow_shows_the_preview_only_once(self):
        self.items()
        eng = dialogue.Engine(self.data, Spy(), lambda: load_policy(self.pkg, data=self.data), None)
        r = eng.handle("T001を許可して実行")
        out = eng.answer_confirm(r.confirm.token, True).text
        self.assertNotIn("実行を許可しようとしている仕事", out)
        self.assertIn("T001", out)

    def test_brief_run_keeps_the_after_usage_line(self):
        class R:
            profile = "haiku"
            policy = load_policy(self.pkg, data=self.data)
        box = cli.Inbox(self.data)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli._show_limits(R, box, brief=True)
            self.assertEqual(buf.getvalue(), "")
            cli._show_limits(R, box, after=True, brief=True)
        self.assertIn("【実行後】", buf.getvalue())


class NewLimits(E):
    def test_new_defaults_are_provisional_and_only_for_new_consents(self):
        pol = load_policy(self.pkg, data=self.data)
        self.assertEqual((pol["max_interpret_per_session"], pol["max_calls_per_day"], pol["max_calls_per_run"]), (50, 100, 6))
        self.assertEqual(settings.DEFAULT_ADD, 100)
        self.calls(2)
        self.ans("start", "--yes")
        self.assertEqual(self.consent()["cap"], 102)

    def test_existing_consent_and_explicit_stricter_settings_are_not_loosened(self):
        self.ans("start", "--yes")
        c = self.consent()
        c["cap"], c["added"] = 10, 10
        (self.data / "consent.json").write_text(json.dumps(c), encoding="utf-8")
        self.policy_file({"max_calls_per_day": 5, "max_interpret_per_session": 3})
        pol = load_policy(self.pkg, data=self.data)
        self.assertEqual((pol["max_calls_total_by_profile"]["haiku"], pol["max_calls_per_day"], pol["max_interpret_per_session"]), (10, 5, 3))
        self.assertEqual(self.ans("start", "--add", "90", "--yes")[0], 0)           # 既存の利用者が新しい初期値（累計 100）を使う方法：明示の追加
        self.assertEqual(self.consent()["cap"], 100)

    def test_interpretation_beyond_old_cap_works_and_session_cap_is_enforced(self):
        self.items()
        eng = self.engine([J({"mode": "question", "ops": [], "reply": "はい"})] * 8)
        for k in range(7):                                                         # 以前の 6 回を超える
            self.assertEqual(eng.handle(f"{k} これは何ですか").kind, "info")
        self.policy_file({"max_interpret_per_session": 7})
        r = eng.handle("もう1回聞きます。これは何ですか")
        self.assertEqual(r.kind, "error")
        self.assertIn("意図の解釈の上限（7 回）", r.text)
        self.assertEqual(eng.handle("状況").kind, "info")

    def test_interpretation_still_obeys_day_cap_and_job_run_cap_is_unchanged(self):
        self.items()
        eng = self.engine([J({"mode": "question", "ops": [], "reply": "はい"})] * 5)
        self.policy_file({"max_calls_per_day": 2})
        eng.handle("これは何ですか")
        eng.handle("これは何ですか")
        r = eng.handle("これは何ですか")
        self.assertIn("1日の呼び出し回数の上限", r.text)
        led = Ledger(self.data)
        pol = load_policy(self.pkg, data=self.data)
        for k in range(6):
            led.intent("haiku", "run", 10, "job1")
        with self.assertRaisesRegex(Exception, "今回の実行の呼び出し回数の上限|1日の"):
            led.gate(dict(pol, max_calls_per_day=1000), "job1", 10, profile="haiku")


class NoOperationNotice(E):
    """第2回の実使用の再現：操作を行わなかったときは、Python 側がその事実を明示し、AI の文章を操作の結果として扱わない。"""
    MSG = "状態を変える操作は一度に1件までのため、先に「お礼メールの仕事（T005）」の許可を行います。整理は次の発話でお申し付けください。"

    def _check(self, r):
        self.assertIn("【操作は行っていません】", r.text)
        self.assertIn("操作の結果ではありません", r.text)
        self.assertIsNone(r.confirm)
        self.assertEqual(self.spy.calls, [])

    def test_real_response_allow_plus_explanation_is_labelled_and_nothing_happens(self):
        self.items(2)
        eng = self.engine([J({"mode": "command", "ops": [{"op": "allow", "ids": ["T002"]}], "clarify": self.MSG, "reply": ""})])
        before = self.permit("T002")
        r = eng.handle("お礼メールの仕事を許可して、整理もして")
        self._check(r)
        self.assertIn("allow（T002）", r.text)                      # AI が提案した操作は、Python が整えて示す（実行はしていない）
        self.assertIn("確認も実行もしていません", r.text)
        self.assertEqual(self.permit("T002"), before)
        self.assertIsNone(eng.pending)

    def test_real_response_command_with_no_ops_and_only_reply(self):
        self.items(1)
        eng = self.engine([J({"mode": "command", "ops": [], "clarify": "", "reply": "T001は、許可も実行もしません。"})])
        r = eng.handle("T001は許可も実行もしないで")
        self._check(r)
        self.assertIn("T001は、許可も実行もしません。", r.text)

    def test_consult_hypothetical_question_and_empty_reply(self):
        self.items(1)
        for mode in ("consult", "hypothetical", "question"):
            eng = self.engine([J({"mode": mode, "ops": [], "reply": "それは〜です"})])
            self._check(eng.handle("これはどうですか"))
        eng = self.engine([J({"mode": "command", "ops": [], "clarify": "", "reply": ""})])
        r = eng.handle("何かして")
        self.assertIn("【操作は行っていません】", r.text)
        self.assertNotIn("操作の結果ではありません", r.text)          # 表示する AI の文章が無いときは、ラベルも付けない

    def test_executed_reply_is_not_marked_as_no_operation(self):
        self.items(2)
        eng = self.engine([J({"mode": "command", "ops": [{"op": "move", "id": "T002", "where": "top"}]})])
        r = eng.handle("二つ目の仕事を優先して")
        self.assertNotIn("【操作は行っていません】", r.text)


class DailyCaps(E):
    def _fill(self, n):
        led = Ledger(self.data)
        for k in range(n):
            led.intent("haiku", "run", 10, f"r{k}")
        return led

    def test_defaults_attended_100_unattended_30(self):
        pol = load_policy(self.pkg, data=self.data)
        self.assertEqual((pol["max_calls_per_day"], pol["max_calls_per_day_unattended"]), (100, 30))
        led = self._fill(30)
        self.assertEqual(led.gate(pol, "x", 10, profile="haiku") is not None or True, True)      # 有人は 30 回でも止まらない
        with self.assertRaisesRegex(Exception, "1日の呼び出し回数の上限"):
            led.gate(pol, "x", 10, profile="haiku", unattended=True)                             # 無人は 30 回で止まる
        led = self._fill(70)
        with self.assertRaisesRegex(Exception, "1日の呼び出し回数の上限"):
            led.gate(pol, "x", 10, profile="haiku")                                              # 有人は 100 回で止まる

    def test_explicit_stricter_attended_cap_applies_to_unattended_too(self):
        self.policy_file({"max_calls_per_day": 5})
        pol = load_policy(self.pkg, data=self.data)
        led = self._fill(5)
        with self.assertRaisesRegex(Exception, "1日の呼び出し回数の上限"):
            led.gate(pol, "x", 10, profile="haiku", unattended=True)

    def test_explicit_unattended_value_is_honored_and_not_enabled(self):
        self.policy_file({"max_calls_per_day_unattended": 3})
        pol = load_policy(self.pkg, data=self.data)
        led = self._fill(3)
        with self.assertRaisesRegex(Exception, "1日の呼び出し回数の上限"):
            led.gate(pol, "x", 10, profile="haiku", unattended=True)
        self.assertFalse((self.data / "unattended.json").exists())


if __name__ == "__main__":
    import unittest
    unittest.main()
