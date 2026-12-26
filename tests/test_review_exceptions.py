"""例外中心の確認：人間の注意は例外にだけ使う。Fake のみ・実 AI なし。

人間の方針（2026-12-18）との対応：
- P1 一括合格は維持し、例外のある条件だけ個別判断を必要とする ……………… Bulk（対話）・Core（CLI・記録）
- P2 既存の必須検証や安全機構は省略しない ……………………………………… Core（確認画面・指紋・採用の条件は従来どおり。ここでは、記録と採用が変わらないことを確かめる）
- P3 作業領域の衝突を直す …………………………………………………………… WorkDir
- P3 報告書と試験記録の矛盾を警告する ………………………………………… Contradiction
- P4 例外の検出は、語の有無ではなく、構造化された証跡を Python で照合する …… Triage（試験名の完全一致・決まった評価の語・根拠の種類）
- P5 確認できないものを確認済みとして扱わない ………………………………… Unverified
- P6 技術的な仮定は記録して進める。権限・安全性・費用・要求の本質は人間に委ねる …… Assumptions
"""
import os
from pathlib import Path

from ai_night_shift import inbox
from ai_night_shift.delegate import Delegations, match_tests, parse_test_log
from tests.test_dl003_ai import AI

HEAD = "\n## 2. 完了の条件ごとの根拠\n\n| 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |\n|---|---|---|---|---|\n"
ROWS_OK = "| C1 | 満たした | 試験 | test_one | 整理した |\n| C2 | 満たした | 試験 | tests.test_x.T.test_two | 図を入れた |\n"
LOG_OK = """test_one (tests.test_x.T.test_one) ... ok
test_two (tests.test_x.T.test_two) ... ok
test_three (tests.test_x.T.test_three) ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.012s

OK
"""
LOG_FAIL = LOG_OK.replace("test_three (tests.test_x.T.test_three) ... ok", "test_three (tests.test_x.T.test_three) ... FAIL").replace("\nOK\n", "\nFAILED (failures=1)\n")


class Base(AI):
    ROWS, LOG, EXTRA = ROWS_OK, LOG_OK, ""

    def setUp(self):
        super().setUp()
        self.say("T001をclaude-codeに委託して")
        self.rpt = self.report(extra=HEAD + self.ROWS + self.EXTRA)
        text = f"DL001の結果を 報告書 {self.rpt}"
        if self.LOG is not None:
            self.log = self.f("test.log", self.LOG)
            text += f" 試験記録 {self.log}"
        self.recv_rep, self.recv_done = self.say(text + " で取り込んで")
        self.assertEqual(self.status(), "received", (self.recv_done or self.recv_rep).text)

    def dl(self):
        return Delegations(self.data)

    def tri(self):
        return self.dl().triage(self.dl().get("DL001"))

    def st(self):
        return {c: v["status"] for c, v in self.tri()["criteria"].items()}

    def state(self):
        return self.dl().check_state(self.dl().get("DL001"))

    def modes(self):
        return {c["criterion"]: (c["result"], c["mode"], c["evidence_check"]) for c in self.checks()}


class LogParser(AI):
    """P4：試験記録を Python が読む。読めない形は unknown（成功とは扱わない）。試験名は、区切りごとの完全一致。"""

    def test_unittest_and_pytest_logs(self):
        r = parse_test_log(LOG_OK)
        self.assertEqual((r["verdict"], len(r["tests"])), ("pass", 3))
        self.assertEqual(parse_test_log(LOG_FAIL)["verdict"], "fail")
        r = parse_test_log("tests/test_a.py::T::test_one PASSED [ 50%]\ntests/test_a.py::test_two FAILED [100%]\n=== 1 failed, 1 passed in 0.1s ===\n")
        self.assertEqual(r["verdict"], "fail")
        self.assertEqual(match_tests("test_one", r["tests"]), {"tests.test_a.T.test_one": "ok"})
        r = parse_test_log("tests/test_a.py::test_one PASSED\n=== 1 passed in 0.1s ===\n")
        self.assertEqual(r["verdict"], "pass")

    def test_unreadable_or_summary_only_logs_are_unknown(self):
        for t in ("ok 10 tests", "", "すべて合格しました。OK です", "12 件すべて成功"):
            self.assertEqual(parse_test_log(t)["verdict"], "unknown", t)

    def test_names_match_by_whole_components_only(self):
        tests = parse_test_log(LOG_OK)["tests"]
        self.assertEqual(list(match_tests("test_one", tests)), ["tests.test_x.T.test_one"])
        self.assertEqual(list(match_tests("T.test_two", tests)), ["tests.test_x.T.test_two"])
        self.assertEqual(list(match_tests("tests/test_x.py::T::test_two", tests)), ["tests.test_x.T.test_two"])
        for name in ("test_on", "est_one", "test_one_more", "test", "T.test_one.x", "", "."):
            self.assertEqual(match_tests(name, tests), {}, name)

    def test_skipped_and_expected_failures_are_not_ok(self):
        r = parse_test_log("test_a (m.T.test_a) ... skipped 'no device'\ntest_b (m.T.test_b) ... ok\n\nRan 2 tests in 0.1s\n\nOK (skipped=1)\n")
        self.assertEqual(r["verdict"], "pass")
        self.assertNotEqual(r["tests"]["m.T.test_a"], "ok")


class Triage(Base):
    """P4：決まった表と試験記録が、すべて突き合ったときだけ「照合済み」。"""

    def test_all_matched_is_checked_and_shown_as_such(self):
        self.assertEqual(self.st(), {"C1": "checked", "C2": "checked"})
        self.assertEqual(self.tri()["overall"], [])
        rep = self.eng.handle("DL001を確認したい")
        for w in ("要確認 0 件／未照合 0 件／照合済み 2 件", "試験が条件の内容を確かめている保証ではありません", "試験記録 test.log: 成功",
                  "照合が確かめるのは、報告書の記載と試験記録の一致だけです", "（妥当性）", "（真正性）は、確かめていません"):
            self.assertIn(w, rep.text)
        self.assertNotIn("■ 要確認", rep.text)

    def test_changed_log_is_no_longer_checked(self):
        Path(self.log).write_text(LOG_OK + "\n", encoding="utf-8")
        self.assertEqual(set(self.st().values()), {"exception"})                          # 取り込みの後で変わった証跡は、全体の例外
        self.assertIn("取り込みの後で変わっている", self.tri()["overall"][0])
        rc, out = self.ans("confirm", "DL001", "pass", "--criterion", "C1")              # 既存の整合の検査：個別でも、合格は記録できない
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.checks(), [])


class Variants(AI):
    """P4・P5：1 つでも突き合わないものは「照合済み」にしない（条件 C2 の行だけを変える）。"""
    CASES = (                                                                  # (C2 の行, 試験記録, 期待, 理由に含む語)
        ("| C2 | 満たした | 試験 | test_two | - |", LOG_OK, "checked", ""),
        ("| C2 | **満たした** | 試験 | `test_two`、test_three | - |", LOG_OK, "checked", ""),
        ("| C2 | 満たしました | テスト | test_two()、T.test_three（1 件） | - |", LOG_OK, "checked", ""),      # 害のない表記ゆれ（名前は完全一致で照らす）
        ("| C2 | 満たした | 試験 | test_zz（test_two と同じ） | - |", LOG_OK, "exception", "test_zz が、試験記録に見つかりません"),
        ("| C2 | 満たした | 試験 | -（test_two） | - |", LOG_OK, "exception", "試験名がありません"),
        ("| C2 | 満たした | 試験と目視 | test_two | - |", LOG_OK, "exception", "根拠が試験ではありません"),
        ("| C2 | 一部 | 試験 | test_two | - |", LOG_OK, "exception", "評価が「満たした」ではありません"),
        ("| C2 | 確認できていない | 試験 | test_two | - |", LOG_OK, "exception", "評価が"),
        ("| C2 | 満たした（実機は未確認） | 試験 | test_two | - |", LOG_OK, "exception", "評価が"),
        ("| C2 | 満たしていない | 試験 | test_two | - |", LOG_OK, "exception", "評価が"),
        ("| C2 | 満たした | 人の確認 | - | 画面を目で見る必要がある |", LOG_OK, "exception", "根拠が試験ではありません"),
        ("| C2 | 満たした | その他 | - | 文書を追加した |", LOG_OK, "exception", "根拠が試験ではありません"),
        ("| C2 | 満たした | 試験 | - | 試験した |", LOG_OK, "exception", "試験名がありません"),
        ("| C2 | 満たした | 試験 | test_tw | - |", LOG_OK, "exception", "試験記録に見つかりません"),
        ("| C2 | 満たした | 試験 | test_two、test_missing | - |", LOG_OK, "exception", "test_missing"),
        ("| C2 | 満たした | 試験 | test_three | - |", LOG_FAIL, "exception", "成功していません"),
        ("| C2 | 満たした | 試験 | test_two | - |", LOG_FAIL, "exception", "全体の例外"),
        ("| C2 | 満たした | 試験 | test_two | - |\n| C2 | 一部 | 試験 | test_two | 別の記載 |", LOG_OK, "exception", "食い違っています"),
        ("", LOG_OK, "exception", "記載がありません"),
        ("| C2 | 満たした | 試験 | test_two | - |", "ok 10 tests", "unverified", "試験ごとの結果がありません"),
        ("| C2 | 満たした | 試験 | test_two | - |", LOG_OK.replace("\nOK\n", "\n"), "unverified", "全体の結果（OK・passed など）を読み取れません"),
        ("| C2 | 満たした | 試験 | test_two | - |", LOG_OK.replace("test_three (tests.test_x.T.test_three) ... ok\n", ""), "unverified", "試験の件数（Ran 3）と、試験ごとの結果の件数（2）が合いません"),
        ("| C2 | 満たした | 試験 | test_two | - |", None, "unverified", "試験記録が取り込まれていません"),
    )

    def test_each_variant(self):
        self.say("T001をclaude-codeに委託して")
        for k, (row, log, want, word) in enumerate(self.CASES):
            rpt = self.f(f"r{k}.md", "依頼ID: DL001\n" + HEAD + "| C1 | 満たした | 試験 | test_one | - |\n" + row + "\n")
            text = f"DL001の結果を 報告書 {rpt}" + (f" 試験記録 {self.f(f't{k}.log', log)}" if log is not None else "")
            rep, done = self.say(text + " で取り込んで")
            d = Delegations(self.data)
            c = d.triage(d.get("DL001"))["criteria"]["C2"]
            self.assertEqual(c["status"], want, (row, c))
            self.assertIn(word, "／".join(c["reasons"]), row)

    def test_legacy_report_is_unverified_and_never_checked(self):
        self.say("T001をclaude-codeに委託して")
        rpt = self.f("old.md", "依頼ID: DL001\n| 条件 | 評価 | 根拠 |\n|---|---|---|\n| C1 | 満たした | 試験 test_one が合格 |\n| C2 | 一部 | 図が足りない |\n")
        self.say(f"DL001の結果を 報告書 {rpt} 試験記録 {self.f('t.log', LOG_OK)} で取り込んで")
        d = Delegations(self.data)
        st = {c: v["status"] for c, v in d.triage(d.get("DL001"))["criteria"].items()}
        self.assertEqual(st, {"C1": "unverified", "C2": "exception"})


class Unverified(Base):
    """P5：照合できないものは「機械では未照合」と示し、確認済みとは書かない。まとめての合格はできるが、人間の判断として記録する。"""
    LOG = "ok 10 tests"

    def test_unverified_is_labelled_and_recorded_as_such(self):
        self.assertEqual(self.st(), {"C1": "unverified", "C2": "unverified"})
        rep = self.eng.handle("DL001を確認したい")
        self.assertIn("機械では未照合 2 件（確認済みではありません", rep.text)
        self.assertNotIn("■ 機械で照合済み", rep.text)
        rep = self.eng.handle("すべて合格")
        text = "\n".join(rep.confirm.lines)
        for w in ("【機械では未照合・まとめて】", "機械では照合できていません（確認済みではありません）", "あなたの判断"):
            self.assertIn(w, text)
        self.assertNotIn("照合済み", text)
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.modes(), {"C1": ("pass", "bulk", "unverified"), "C2": ("pass", "bulk", "unverified")})


class Bulk(Base):
    """P1：まとめての合格は、要確認でない条件にだけ付く。要確認の条件は、名前を挙げた個別の答えでだけ合格にできる。"""
    ROWS = "| C1 | 満たした | 試験 | test_one | 整理した |\n| C2 | 満たした | 人の確認 | - | 実機の画面は未確認 |\n"

    def test_overview_shows_exceptions_first(self):
        rep = self.eng.handle("DL001を確認したい")
        for w in ("要確認 1 件／未照合 0 件／照合済み 1 件", "■ 要確認 1 件", "根拠が試験ではありません", "■ 機械で照合済み 1 件", "[1/2] C2", "【要確認】"):
            self.assertIn(w, rep.text)
        self.assertLess(rep.text.index("■ 要確認"), rep.text.index("■ 機械で照合済み"))
        self.assertEqual(self.checks(), [])

    def test_all_pass_in_walk_skips_the_exception_and_stays_on_it(self):
        self.eng.handle("DL001を確認したい")
        rep = self.eng.handle("すべて合格")
        self.assertIsNone(rep.confirm)
        for w in ("まとめての合格の対象にしていません", "C2", "[1/2] C2"):
            self.assertIn(w, rep.text)
        self.assertEqual(self.checks(), [])
        rep = self.eng.handle("合格")                                                    # 要確認の条件に、個別に答える
        text = "\n".join(rep.confirm.lines)
        for w in ("C1: 合格 として記録", "【機械で照合済み・まとめて】", "C2: 合格 として記録", "【要確認】", "要確認の理由"):
            self.assertIn(w, text)
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.modes(), {"C1": ("pass", "bulk", "checked"), "C2": ("pass", "individual", "exception")})
        self.assertEqual(self.status(), "received")                                      # 採用は別

    def test_all_pass_without_walk_records_only_the_others(self):
        rep = self.eng.handle("DL001はすべて合格")
        text = "\n".join(rep.confirm.lines)
        self.assertIn("C1: 合格 として記録", text)
        self.assertNotIn("C2: 合格 として記録", text)
        self.assertIn("まとめての合格の対象にしていません", rep.text + text)
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.state(), {"C1": "pass", "C2": "none"})
        rep = self.eng.handle("DL001を採用する")                                          # 残った条件があるので、採用はできない
        self.assertIsNone(rep.confirm)
        self.assertEqual(self.status(), "received")
        rep = self.eng.handle("DL001はすべて合格")                                        # 要確認だけが残る → 何も記録せず、1 つずつの確認へ
        self.assertIsNone(rep.confirm)
        self.assertIn("[1/1] C2", rep.text)
        self.assertEqual(self.state(), {"C1": "pass", "C2": "none"})

    def test_rest_and_range_answers_do_not_pass_the_exception(self):
        for t in ("C1は合格、ほかは合格", "C1からC2は合格", "C1〜C2は合格"):
            self.eng.walk = None
            self.eng.handle("DL001を確認したい")
            rep = self.eng.handle(t)
            self.assertIsNone(rep.confirm, t)
            self.assertNotIn("C2", self.eng.walk["marks"], t)
            self.assertEqual(self.checks(), [], t)

    def test_fail_and_hold_are_still_possible_in_bulk(self):
        self.eng.handle("DL001を確認したい")
        rep, done = self.say("すべて不合格")                                              # 不合格は、まとめて付けられる（安全側）
        self.assertEqual(self.state(), {"C1": "fail", "C2": "fail"})
        self.eng.walk = None
        self.eng.handle("DL001を確認したい")
        rep = self.eng.handle("C2は保留、ほかは合格")
        self.assertIn("C2: 保留（記録しません）", "\n".join(rep.confirm.lines))

    def test_named_individual_answer_passes_the_exception(self):
        rep, done = self.say("C2は合格")
        self.assertEqual(self.modes(), {"C2": ("pass", "individual", "exception")})


class Core(Base):
    """P1・P2：対話を通さない CLI でも同じ（まとめての合格は、要確認の条件があると記録しない）。記録に、答え方と、そのときの機械の照合の結果が残る。"""
    ROWS = Bulk.ROWS

    def test_cli_bulk_pass_is_refused_and_individual_is_recorded(self):
        for args in (("--all",), ("--bulk", "--criterion", "C2"), ("--bulk", "--criterion", "C1", "--criterion", "C2")):
            rc, out = self.ans("confirm", "DL001", "pass", *args)
            self.assertNotEqual(rc, 0, args)
            self.assertIn("まとめて合格にできません", out)
        self.assertEqual(self.checks(), [])
        rc, out = self.ans("confirm", "DL001", "pass", "--bulk", "--criterion", "C1")
        self.assertEqual(rc, 0, out)
        rc, out = self.ans("confirm", "DL001", "pass", "--criterion", "C2")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.modes(), {"C1": ("pass", "bulk", "checked"), "C2": ("pass", "individual", "exception")})
        rec = self.dl().get("DL001")
        self.assertEqual([h.get("mode") for h in rec["history"] if h["event"] == "checked"], ["bulk", "individual"])

    def test_show_lists_the_machine_check(self):
        rc, out = self.ans("delegation", "DL001")
        self.assertEqual(rc, 0, out)
        for w in ("【機械の照合（AI は使っていません）】", "要確認 C2", "照合済み: C1"):
            self.assertIn(w, out)


class Contradiction(Base):
    """P3：報告書は「満たした」、試験記録は失敗 ―― 取り込みのときに警告し、すべての条件を要確認にする（V5 の不具合の修正）。"""
    LOG = LOG_FAIL

    def test_receive_warns(self):
        self.assertIn("試験記録 test.log に失敗があります", (self.recv_done or self.recv_rep).text)

    def test_every_criterion_needs_an_individual_decision(self):
        self.assertEqual(self.st(), {"C1": "exception", "C2": "exception"})
        rep = self.eng.handle("DL001を確認したい")
        for w in ("【全体の例外】試験記録 test.log に失敗があります", "FAILED (failures=1)", "■ 要確認 2 件"):
            self.assertIn(w, rep.text)
        rep = self.eng.handle("すべて合格")
        self.assertIsNone(rep.confirm)
        rc, out = self.ans("confirm", "DL001", "pass", "--all")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.checks(), [])
        self.eng.handle("合格")
        rep = self.eng.handle("合格")                                                    # 人間が 1 つずつ判断すれば、合格にはできる（判断は人間のもの）
        self.assertIn("全体の例外", "\n".join(rep.confirm.lines))
        self.eng.answer_confirm(rep.confirm.token, True)
        self.assertEqual(self.modes(), {"C1": ("pass", "individual", "exception"), "C2": ("pass", "individual", "exception")})


class Assumptions(AI):
    """P6：技術の仮定は、記録して見せるだけ。権限・安全・費用・要求に関わる仮定は、全体の例外（人間が判断する）。"""

    def recv(self, table):
        self.say("T001をclaude-codeに委託して")
        rpt = self.report(extra=HEAD + ROWS_OK + "\n## 仮定\n\n| 仮定 | 種類 | 理由 |\n|---|---|---|\n" + table)
        self.say(f"DL001の結果を 報告書 {rpt} 試験記録 {self.f('t.log', LOG_OK)} で取り込んで")
        d = Delegations(self.data)
        return d.triage(d.get("DL001"))

    def test_technical_assumptions_are_shown_and_do_not_block(self):
        tri = self.recv("| 文字コードは UTF-8 とした | 技術 | 既存のファイルに合わせた |\n")
        self.assertEqual(tri["overall"], [])
        self.assertEqual({v["status"] for v in tri["criteria"].values()}, {"checked"})
        rep = self.eng.handle("DL001を確認したい")
        self.assertIn("仮定（技術）: 文字コードは UTF-8 とした", rep.text)
        self.assertEqual(self.eng.handle("すべて合格").kind, "confirm")

    def test_other_assumptions_go_to_the_human(self):
        for kind in ("要求", "費用", "安全", "権限", "", "技術的ではない", "技術・要求"):
            with self.subTest(kind=kind):
                self.setUp()
                tri = self.recv(f"| 図は 3 枚で足りるとした | {kind} | 指定がなかった |\n")
                self.assertTrue(tri["overall"], kind)
                self.assertEqual({v["status"] for v in tri["criteria"].values()}, {"exception"}, kind)
                rep = self.eng.handle("DL001を確認したい")
                self.assertIn("あなたの判断が要ります", rep.text)
                self.assertIsNone(self.eng.handle("すべて合格").confirm)
                self.tearDown()


class Request(AI):
    """P4：依頼書が、決まった表・試験ごとの結果が出る試験記録・仮定の表を求める。"""

    def test_request_asks_for_the_structured_evidence(self):
        self.say("T001をclaude-codeに委託して")
        d = Delegations(self.data)
        text = Path(d.request_ref(d.get("DL001"))["path"]).read_text(encoding="utf-8")
        for w in ("| 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |", "| 仮定 | 種類 | 理由 |", "満たした", "人の確認", "権限",
                  "留保・未確認・未実施が少しでもあれば「満たした」と書かず", "評価の欄には注記を付けない"):
            self.assertIn(w, text)


class WorkDir(AI):
    """P3：実行の作業領域は、データの場所ごとに分かれる（別々のデータで並列に動かしても、同じフォルダを取り合わない。V4 の不具合の修正）。"""

    def test_work_dir_follows_the_data_dir(self):
        old = os.environ.get("ANS_DATA")
        try:
            os.environ["ANS_DATA"] = str(self.data.parent / "one")
            a = inbox.work_dir()
            os.environ["ANS_DATA"] = str(self.data.parent / "other")
            b = inbox.work_dir()
            os.environ.pop("ANS_DATA")
            own = inbox.work_dir()
        finally:
            if old is None:
                os.environ.pop("ANS_DATA", None)
            else:
                os.environ["ANS_DATA"] = old
        self.assertEqual(a, (self.data.parent / "one_work").resolve())
        self.assertNotEqual(a, b)
        self.assertEqual(own, inbox.package_dir().parent / "ai_night_shift_work")         # 本体のデータの作業領域は、これまでと同じ場所
        for w in (a, b):
            self.assertTrue({(self.data.parent / "one").resolve(), (self.data.parent / "other").resolve()}.isdisjoint([w, *w.parents]))    # データの場所の中には作らない
