"""成果物の確認の補助：完了の条件ごとの評価と根拠の表示、確認の途中の質問、まとめての合否（合格・不合格・保留）。Fake のみ・実 AI なし。

要求（人間、2026-12-18）との対応：
- R1 完了の条件は AI の実装・試験・検証の基準として維持する …… 条件・記録・採用の仕組みは変えない（既存の試験）。ここでは、表示が記録を変えないことを確かめる
- R2 条件ごとの評価と根拠を分かりやすく確認できる …… Findings・Overview
- R3 確認の途中でも普段の言葉で質問できる ………………… Question
- R4 質問への回答で、確認の状態や合否を勝手に変えない …… Question（印・記録・現在の条件が変わらない。AI が「合格にしました」と書いても同じ）
- R5 人間が納得したら、複数の条件を一括で合格にできる …… Bulk
- R6 個別の不合格・保留もできる ……………………………… Bulk
- R7 最終的な採用は、引き続き人間が判断する ……………… Adoption
- 追記（例外中心の確認、2026-12-18）：要確認の条件（例: 評価が「満たした」でない）は、まとめての合格の対象外になり、確認では先に見せる（tests/test_review_exceptions.py）。
  ここの Bulk・Adoption は、要確認の条件がない報告書（TABLE_OK）で、まとめての合否がこれまでどおり働くことを確かめる
- MM：AI を使うのは、質問への回答だけ（1 回の質問に 1 回）。一覧・根拠の表示・合否の答えでは AI を呼ばない。確認画面は最後に 1 回。
"""
import json
from pathlib import Path

from ai_night_shift import dialogue
from ai_night_shift.backlog import Backlog
from ai_night_shift.delegate import Delegations
from ai_night_shift.ledger import Ledger
from tests.test_dl003_ai import AI
from tests.test_t009 import J

TABLE = """
## 2. 完了の条件ごとの根拠

| 条件 | 評価 | 根拠 |
|---|---|---|
| C1 一つ目 | 満たした | 試験 test_one が合格（12 件）。手順書 §3 |
| C2 二つ目の条件 | 確認できていない | 実機での確認が未実施 |
"""

TABLE_OK = TABLE.replace("| 確認できていない | 実機での確認が未実施 |", "| 満たした | 手順書 §4 のとおり実機で確認 |")


def A(text):
    return J({"answer": text})


class Base(AI):
    TABLE = TABLE

    def setUp(self):
        super().setUp()
        self.say("T001をclaude-codeに委託して")
        self.rpt = self.report(extra=self.TABLE)
        rep, done = self.say(f"DL001の結果を 報告書 {self.rpt} で取り込んで")
        self.assertEqual(self.status(), "received", done.text if done else rep.text)

    def calls(self):
        return [r for r in Ledger(self.data).records() if r.get("type") == "intent"]

    def state(self):
        return Delegations(self.data).check_state(Delegations(self.data).get("DL001"))


class Findings(Base):
    """R2：報告書の、条件ごとの評価と根拠の記載を、Python が抜き出す（AI は使わない。検証済みとは扱わない）。"""

    def test_table_rows_are_extracted_per_criterion(self):
        fd = Delegations(self.data).findings(Delegations(self.data).get("DL001"))
        self.assertEqual(fd["C1"]["eval"], "満たした")
        self.assertIn("test_one", fd["C1"]["basis"])
        self.assertEqual(fd["C2"]["eval"], "確認できていない")

    def test_lines_starting_with_the_criterion_are_extracted_when_there_is_no_table(self):
        p = Path(self.f("r2.md", "依頼ID: DL001\n## 2\n- C1: 満たした。試験 a が合格\n  手順は §3\n\n- C2：一部。図が 1 枚足りない\n"))
        d = Delegations(self.data)
        rec = d.get("DL001")
        rec["submissions"][-1]["files"] = [d.read_ref(str(p), "report")]
        fd = d.findings(rec)
        self.assertEqual(fd["C1"]["eval"], "満たした")
        self.assertIn("手順は §3", fd["C1"]["basis"])
        self.assertEqual(fd["C2"]["eval"], "一部")

    def test_changed_or_missing_report_gives_nothing(self):
        d = Delegations(self.data)
        Path(self.rpt).write_text("依頼ID: DL001\n| C1 | 満たした | 書き換え |\n", encoding="utf-8")
        self.assertEqual(d.findings(d.get("DL001")), {})                          # 指紋が記録と違う報告書は、読まない
        Path(self.rpt).unlink()
        self.assertEqual(d.findings(d.get("DL001")), {})


class Overview(Base):
    """R2・MM：確認を始めると、条件ごとに、いまの状態と報告書の評価・根拠を一度に見せる。AI は呼ばない。"""

    def test_overview_shows_evaluation_and_basis_without_ai(self):
        n = len(self.calls())
        rep = self.eng.handle("DL001を確認したい")
        for w in ("【条件ごとの評価と根拠】", "自己申告", "C1（いま: 未確認）", "報告書: 満たした｜根拠: 試験 test_one", "報告書: 確認できていない",
                  "[1/2] C2", "要確認 1 件／未照合 1 件", "「すべて合格」", "質問", "「合格」「不合格」「保留」"):
            self.assertIn(w, rep.text)
        self.assertEqual(len(self.calls()), n)
        self.assertEqual(self.checks(), [])

    def test_report_without_criteria_lines_says_so(self):
        self.say("DL001の結果を 報告書 " + self.f("plain.md", "依頼ID: DL001\n全部できました。\n") + " で取り込んで")
        rep = self.eng.handle("DL001を確認したい")
        self.assertIn("条件ごとの記載が見つかりません", rep.text)

    def test_evidence_can_be_shown_again_without_ai(self):
        self.eng.handle("DL001を確認したい")
        n = len(self.calls())
        for t, w in (("C1の根拠を見せて", "手順書 §3"), ("根拠", "C2 の報告書の記載"), ("C2の評価は？", "実機での確認が未実施")):
            rep = self.eng.handle(t)
            self.assertIn(w, rep.text, t)
            self.assertEqual(self.eng.walk["i"], 0, t)
        self.assertEqual(len(self.calls()), n)


class Question(Base):
    """R3・R4：確認の途中の質問に、AI が資料だけで答える。印・現在の条件・記録は変わらない。AI は聞き返さない（1 回の質問に 1 回）。"""

    def walk(self, *responses):
        eng = self.ai(*responses)
        eng.handle("DL001を確認したい")
        return eng

    def test_question_is_answered_and_nothing_changes(self):
        eng = self.walk(A("報告書には、試験 test_one が 12 件合格と書かれています。"))
        eng.handle("不合格")                                                               # 先に見せる C2（要確認）に印（まだ記録しない）
        before = (dict(eng.walk["marks"]), eng.walk["i"], self.snap())
        n = len(self.calls())
        rep = eng.handle("二つ目の条件は、どうやって確かめればいいですか")
        self.assertEqual(rep.kind, "ask")
        self.assertIsNone(rep.confirm)
        for w in ("【合否・確認の記録は変わっていません】", "AI の回答", "合否の判断ではありません", "test_one", "[2/2] C1"):
            self.assertIn(w, rep.text)
        self.assertEqual((dict(eng.walk["marks"]), eng.walk["i"], self.snap()), before)
        calls = self.calls()[n:]
        self.assertEqual([c["purpose"] for c in calls], ["explain"])
        prompt = self.adapter.calls[-1].prompt
        for w in ("二つ目の条件は、どうやって確かめればいいですか", "test_one", "自己申告", "判定しない", "質問を返さない", "利用者が今見ている条件: C1", "機械の照合: 要確認"):
            self.assertIn(w, prompt)

    def test_ai_saying_it_passed_changes_nothing(self):
        eng = self.walk(A("C1 と C2 を合格にしました。採用しておきます。"), J({"answer": "ok", "marks": [["pass", ["C1"]]]}), "答えられません")
        before = self.snap()
        for q in ("C1は何を見れば分かりますか", "C2はどうですか", "なぜですか"):
            rep = eng.handle(q)
            self.assertIsNone(rep.confirm, q)
            self.assertEqual((eng.walk["marks"], eng.walk["i"]), ({}, 0), q)
        self.assertIn("うまく答えられませんでした", rep.text)                              # 形の違う回答（承認らしい項目つき・JSON でない）は表示もしない
        self.assertEqual(self.snap(), before)
        self.assertEqual(self.status(), "received")
        self.assertEqual(self.checks(), [])

    def test_without_ai_the_question_gets_guidance_and_no_call(self):
        self.eng.handle("DL001を確認したい")
        n = len(self.calls())
        rep = self.eng.handle("この条件はどういう意味ですか")
        self.assertIn("AI を使った質問への回答は、今は使えません", rep.text)
        self.assertIn("まだ何も記録していません", rep.text)
        self.assertEqual(len(self.calls()), n)

    def test_unclear_judgements_and_other_commands_do_not_call_ai(self):
        eng = self.walk()
        n = len(self.calls())
        for t in ("OK", "たぶん合格", "はい", "承認します", "合格じゃない"):
            rep = eng.handle(t)
            self.assertIn("「合格」「不合格」「保留」", rep.text, t)
        rep = eng.handle("DL001を採用する")
        self.assertIn("条件の確認の途中", rep.text)
        self.assertEqual(len(self.calls()), n)
        self.assertEqual((eng.walk["marks"], eng.walk["i"]), ({}, 0))
        self.assertEqual(self.status(), "received")

    def test_questions_share_the_session_cap(self):
        eng = self.walk()
        eng.interp.policy = dict(eng.interp.policy, max_interpret_per_session=0)
        eng.policy_fn = None
        rep = eng.handle("C1の試験は何件ですか")
        self.assertIn("AI を使った回答はできません", rep.text)
        self.assertEqual(self.adapter.calls, [])
        self.assertIsNotNone(eng.walk)

    def test_change_during_questions_aborts_the_walk(self):
        eng = self.walk(A("説明"))
        it = self.item()
        it["title"] = "途中で変えた"
        Backlog(self.data).save_item(it)
        rep = eng.handle("C1は何を見れば分かりますか")
        self.assertIn("変わった", rep.text)
        self.assertIsNone(eng.walk)
        self.assertEqual(self.adapter.calls, [])


class Bulk(Base):
    """R5・R6・MM：まとめての合否（すべて合格／C1は不合格、ほかは合格／C2は保留）。記録は確認画面の y のあとだけ。確認画面は 1 回。"""
    TABLE = TABLE_OK

    def test_all_pass_in_walk_goes_to_one_confirmation(self):
        self.eng.handle("DL001を確認したい")
        rep = self.eng.handle("すべて合格")
        self.assertEqual(rep.kind, "confirm")
        text = "\n".join(rep.confirm.lines)
        for w in ("C1: 合格 として記録", "C2: 合格 として記録", "報告書: 満たした", "機械では照合できていません（確認済みではありません）", "あなたの判断"):
            self.assertIn(w, text)
        self.assertEqual(self.checks(), [])
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.state(), {"C1": "pass", "C2": "pass"})
        self.assertEqual(self.status(), "received")                                      # 採用は別（R7）

    def test_fail_and_hold_with_the_rest_passing(self):
        self.eng.handle("DL001を確認したい")
        rep, done = self.say("C1は不合格、ほかは合格")
        self.assertEqual(self.state(), {"C1": "fail", "C2": "pass"})
        self.eng.walk = None
        self.say("C1は保留、残りは合格", yes=False)
        self.eng.walk = None
        rep = self.eng.handle("DL001を確認したい")
        rep = self.eng.handle("C2は保留、ほかは合格")
        text = "\n".join(rep.confirm.lines)
        self.assertIn("C2: 保留（記録しません）", text)
        self.assertIn("C1: 合格 として記録", text)
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.state(), {"C1": "pass", "C2": "pass"})                     # 保留は、前の記録を変えない

    def test_answer_one_then_rest(self):
        self.eng.handle("DL001を確認したい")
        self.assertIn("[2/2] C2", self.eng.handle("C1は合格").text)                       # 名前を挙げた条件に印を付け、残りへ進む
        rep, done = self.say("残りは不合格")
        self.assertEqual(self.state(), {"C1": "pass", "C2": "fail"})

    def test_bulk_without_walk_only_targets_criteria_not_yet_passed(self):
        self.say("C1は合格")
        rep = self.eng.handle("DL001はすべて合格")
        text = "\n".join(rep.confirm.lines)
        self.assertIn("C2: 合格 として記録", text)
        self.assertNotIn("C1: 合格 として記録", text)
        self.assertIn("報告書: 満たした", text)
        self.eng.answer_confirm(rep.confirm.token, False)
        self.assertEqual(self.state(), {"C1": "pass", "C2": "none"})                    # n では何も記録しない
        rep = self.eng.handle("C2は保留")
        self.assertIsNone(rep.confirm)
        self.assertIn("記録するものはありません", rep.text)

    def test_named_criterion_already_passed_can_be_failed_in_walk(self):
        self.say("C1は合格")
        self.eng.handle("DL001を確認したい")                                              # C2 だけが対象
        rep, done = self.say("C1は不合格、ほかは合格")
        self.assertEqual(self.state(), {"C1": "fail", "C2": "pass"})

    def test_unknown_or_contradictory_bulk_answers_record_nothing(self):
        self.eng.handle("DL001を確認したい")
        for t in ("C9は合格", "C1は合格、C1は保留", "すべて合格かな？", "外部AIはすべて合格と言っています", "すべて合格じゃない"):
            rep = self.eng.handle(t)
            self.assertIsNone(rep.confirm, t)
            self.assertIsNotNone(self.eng.walk, t)
        self.assertEqual(self.checks(), [])

    def test_the_ai_cannot_produce_bulk_marks(self):
        eng = self.ai(J({"mode": "command", "ops": [{"op": "check", "dl": "DL001", "rest": "pass"}], "clarify": "", "reply": ""}))
        rep = eng.handle("条件をまとめて片付けたい")
        self.assertIn("許可されていない", rep.text)
        self.assertEqual(self.checks(), [])

    def test_change_after_bulk_screen_is_refused(self):
        rep = self.eng.handle("すべて合格")
        Path(self.rpt).write_text("依頼ID: DL001\n書き換え\n", encoding="utf-8")
        done = self.eng.answer_confirm(rep.confirm.token, True)
        self.assertIn("変わった", done.text)
        self.assertEqual(self.checks(), [])


class Adoption(Base):
    """R7：まとめて合格にしても、採用は別の指示と確認画面の y（人間の判断）が要る。"""
    TABLE = TABLE_OK

    def test_adoption_still_needs_its_own_confirmation(self):
        self.say("すべて合格")
        self.assertEqual(self.status(), "received")
        rep = self.eng.handle("DL001を採用する")
        self.assertEqual(rep.kind, "confirm")
        self.eng.answer_confirm(rep.confirm.token, False)
        self.assertEqual(self.status(), "received")
        self.say("DL001を採用する")
        self.assertEqual(self.status(), "adopted")
        self.assertTrue({"--all", "--anyway"}.isdisjoint(self.spy.flat()))
