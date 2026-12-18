"""段階 1（機械による事実確認）：Python が実際のファイルを読み取った結果を「機械が確認した事実」として示し、作り手の AI の自己申告・独立した AI の確認の判断と分ける。
Fake と機械検査だけ。実 AI は使わない。確認の省略・R0／R1／R2 は変えていない。"""
import ast
import json
import unittest
from pathlib import Path

from ai_night_shift import code as C
from ai_night_shift import run as R
from tests.test_e1 import APP, TEST, code
from tests.test_n1 import N1Base
from tests.test_s4 import verdict

PKG = Path(C.__file__).parent
D = lambda *added: {"added": list(added), "modified": [], "deleted": []}


class FileFacts(unittest.TestCase):
    def test_counts_bytes_lines_newline_and_blank_lines(self):
        self.assertEqual(C.file_facts("numbers.txt", "1\n2\n3\n"), "存在する。6 バイト、3 行、末尾の改行あり、空の行 0 行")
        self.assertEqual(C.file_facts("a.txt", "あ\n\nい"), "存在する。8 バイト、3 行、末尾の改行なし、空の行 1 行")
        self.assertEqual(C.file_facts("a.txt", ""), "存在する。空のファイル（0 バイト）")
        self.assertIn("改行に CR を含む", C.file_facts("a.txt", "1\r\n2\r\n"))

    def test_format_is_reported_for_json_and_python_only_as_readable_or_not(self):
        self.assertIn("形式：JSON として読める", C.file_facts("c.json", '{"a": 1}\n'))
        self.assertIn("形式：JSON として読めない", C.file_facts("c.json", '{\n "a": 1,\n}\n'))
        self.assertIn("形式：Python の構文として読める（構文だけ。実行はしていません）", C.file_facts("m.py", "def f():\n    return 1\n"))
        self.assertIn("形式：Python の構文として読めない", C.file_facts("m.py", "def f(:\n"))
        self.assertNotIn("形式", C.file_facts("a.txt", '{"a": 1}'))

    def test_facts_never_say_pass_or_verified(self):
        for text in (C.file_facts("c.json", "{}"), C.file_facts("m.py", "x = 1\n"), "\n".join(C.fact_lines({"a.txt": "1\n"}, D("a.txt")))):
            for word in ("合格", "確認済み", "正しい", "満たし"):
                self.assertNotIn(word, text.replace("内容が仕事の目的に合っているか、動かした時に正しく動くかは、機械は確かめていません", ""))

    def test_reading_python_does_not_execute_it(self):
        marker = Path(self.id() + ".marker")
        src = f"open({str(marker)!r}, 'w').close()\n"
        self.assertIn("Python の構文として読める", C.file_facts("m.py", src))
        self.assertFalse(marker.exists())

    def test_code_module_still_has_no_way_to_execute(self):
        tree = ast.parse((PKG / "code.py").read_text(encoding="utf-8"))
        self.assertFalse([n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("exec", "eval", "compile", "__import__")])
        mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertFalse(mods & {"subprocess", "os", "importlib", "runpy"})
        calls = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "ast"]
        self.assertEqual(calls, ["parse"])                                        # ast は、構文として読むことにだけ使う


class Report(unittest.TestCase):
    def rep(self, files=None, d=None, executes=False, **kw):
        files = {"numbers.txt": "1\n2\n3\n"} if files is None else files
        return C.report("作成しました。", files, d or D(*files), [], ["cat numbers.txt"], executes, {"C1": "implemented_unverified"}, **kw)

    def test_three_sources_are_separated(self):
        t = self.rep()
        self.assertTrue(t.startswith("# 結果の要約（作り手の AI の自己申告）\n\n作成しました。\n"))
        self.assertIn(C.SOURCES_NOTE, t)
        self.assertIn("独立した AI の確認の判断は、この本文には含まれません", t)
        self.assertIn("## 完了条件ごとの状態（作り手の AI の自己申告と、確認の有無）", t)
        order = [t.index("# 結果の要約"), t.index(C.FACT_HEAD), t.index("## 完了条件ごとの状態"), t.index("## 確認コマンド")]
        self.assertEqual(order, sorted(order))
        fact = t[t.index(C.FACT_HEAD):t.index("## 完了条件ごとの状態")]
        self.assertNotIn("作成しました。", fact)                                   # 事実の節に、作り手の文を入れない
        self.assertNotIn("実装済み", fact)

    def test_fact_section_says_who_checked_what_and_what_was_not_checked(self):
        t = self.rep()
        self.assertIn("この節は、AI の申告ではありません。AI夜勤のプログラム（Python）が", t)
        self.assertIn("この読み取りでは、何も実行していません", t)
        self.assertIn("成果物全体の品質を保証するものではありません", t)
        self.assertIn("内容が仕事の目的に合っているか、動かした時に正しく動くかは、機械は確かめていません", t)
        self.assertIn("- 追加: numbers.txt\n作業領域では、この一覧のほかに、追加・変更・削除されたファイルはありません。", t)
        self.assertIn("### numbers.txt\n\n- 存在する。6 バイト、3 行、末尾の改行あり、空の行 0 行\n", t)

    def test_content_is_shown_without_a_misleading_extra_blank_line(self):
        t = self.rep()
        self.assertIn("```\n1\n2\n3\n```", t)
        self.assertIn("```\n1\n\n```", self.rep({"a.txt": "1\n\n"}))               # 本当の空の行は、残る
        self.assertIn("末尾の改行なし", self.rep({"a.txt": "1"}))

    def test_deleted_modified_and_unreadable_files(self):
        t = C.report("直した", {"b.txt": "x\n"}, {"added": [], "modified": ["b.txt", "img.bin"], "deleted": ["old.txt"]}, [], None, False)
        self.assertIn("- 変更: b.txt", t)
        self.assertIn("- 削除: old.txt", t)
        self.assertIn("### old.txt\n\n- 作業領域に存在しない（削除された）", t)
        self.assertIn("### img.bin\n\n- 存在する。テキストとして読めないため、内容は表示しません", t)

    def test_no_change_and_no_exec_sections_are_kept(self):
        t = C.report("何もしていません", {}, D(), [], None, False)
        self.assertIn("（変更はありません）", t)
        self.assertIn("## 確認コマンド（AI夜勤は実行していません：テスト未実施）", t)
        self.assertIn(C.NOT_RUN_NOTE, t)

    def test_executing_environment_keeps_its_result_section(self):
        t = C.report("作った", {"a.py": "x = 1\n"}, D("a.py"), [{"command": "python a.py", "ok": True, "exit": 0, "timed_out": False, "output": ""}], None, True, {"C1": "verified_pass"})
        self.assertIn(C.FACT_HEAD, t)
        self.assertIn("## 確認コマンドの結果（隔離された環境で実行）", t)


class VerifierRules(unittest.TestCase):
    def test_rules_explain_machine_facts_and_the_unexecuted_scope(self):
        r = R.VERIFY_RULES
        self.assertIn("「機械が確認した事実」の節がある場合", r)
        self.assertIn("作り手の AI の申告ではなく、AI夜勤のプログラムが実際のファイルを読み取って確認した事実", r)
        self.assertIn("内容が条件の意味を満たしているかは、機械は確かめていないので、あなたが内容を読んで判定してください", r)
        self.assertIn("実行しないと分からない動作は、実行未確認です", r)

    def test_machine_facts_are_usable_as_grounds_within_what_the_machine_checked(self):
        """機械の事実を判定の根拠に使うことと、機械が確認した範囲を超えて保証しないことを、分けて書く（人間の確認、2026-12-19）。"""
        r = R.VERIFY_RULES
        self.assertIn("確かめられた事実として、判定の根拠に使ってください", r)
        self.assertIn("条件が、機械の確認した事実だけで決まる場合（例：ファイルがあること、決まった行数であること、JSON として読めること）は、その事実で判定してください", r)
        self.assertIn("事実が条件に合っていれば満たしており、合っていなければ満たしていません", r)
        self.assertIn("ただし、機械が確認したのは、その範囲だけです", r)
        self.assertIn("機械が確認していないこと（内容の意味の正しさ、動作、成果物全体の品質）の根拠にしないでください", r)
        self.assertNotIn("機械の事実があることを、条件を満たした根拠にしないでください", r)      # 事実を根拠から一律に外す読み方ができる文は、使わない
        self.assertIn("「自己申告」と書かれた部分は、確かめられていないので、根拠にしないでください", r)
        self.assertIn("実行しないと分からない動作は、実行未確認です（機械の事実は、動作の確認の代わりになりません）", r)

    def test_strictness_rules_are_unchanged(self):
        r = R.VERIFY_RULES
        self.assertIn("厳しく見てください：条件を満たしていると成果物から読み取れない場合、具体性がなく役に立たない場合、確かめられない場合は pass を false にし、理由を書く。", r)
        self.assertIn("作り手の説明や根拠は渡されていません", r)
        self.assertIn('出力は JSON だけ：{"results":[{"id":"C1","pass":true,"reason":"理由"}]', r)

    def test_heading_in_the_rules_matches_the_deliverable(self):
        self.assertIn("機械が確認した事実", C.FACT_HEAD)
        p = R.verify_prompt({"item": {"title": "t", "purpose": "p", "criteria": [{"id": "C1", "text": "c"}]}, "global": []}, C.report("s", {"a.txt": "1\n"}, D("a.txt"), [], None, False))
        self.assertLess(p.index("「機械が確認した事実」の節がある場合"), p.index(C.FACT_HEAD))


class EndToEnd(N1Base):
    """製品の経路：no_exec のコードの仕事で、確認 AI に渡る本文と、記録。確認は省かず、保証の扱いも変わらない。"""
    def test_verifier_receives_machine_facts_read_from_the_work_area(self):
        self.allow("T003")
        r = self.runner([code([APP, TEST]), verdict(("C1",), glob=[("T001", "C1")])], env=self.env())
        r.run_all(["T003"])
        self.assertEqual(len(self.adapter.calls), 2)                              # 実行 1 回＋独立した確認 1 回（省いていない・増えていない）
        prompt = self.adapter.calls[1].prompt
        self.assertEqual(self.adapter.calls[1].purpose, "verify")
        self.assertIn(C.FACT_HEAD, prompt)
        rec = self.rec()
        self.assertEqual(rec["result"]["deliverable"], prompt.split("## 成果物の本文\n", 1)[1])
        ws = Path(self.wsdir.name) / "T003"
        for change in (APP, TEST):
            on_disk = (ws / change["path"]).read_text(encoding="utf-8", newline="")
            self.assertIn(f"### {change['path']}\n\n- " + C.file_facts(change["path"], on_disk), prompt)      # 事実は、実際のファイルから
        self.assertEqual((rec["outcome"], rec["independent"]["unmet"]), ("accepted", []))
        self.assertEqual(rec["basis"], "independent_ai")                           # 受け入れの根拠は、これまでどおり独立した AI の確認

    def test_verifier_failure_still_holds_the_item(self):
        self.allow("T003")
        r = self.runner([code([APP, TEST]), verdict(("C1",), glob=[("T001", "C1")], ok=False, reason="内容が条件と違う")], env=self.env())
        r.run_all(["T003"])
        self.assertEqual(self.rec()["outcome"], "incomplete")                      # 機械の事実があっても、確認 AI の不合格は不合格
        self.assertIn("確認 AI の理由：内容が条件と違う", self.rec()["reason"])

    def test_generators_evidence_is_never_passed_to_the_verifier(self):
        """安全の要件そのもの：作り手の AI が書いた根拠（完了条件・製品全体の条件）は、確認 AI への入力に入らない。決まりの文の言葉には頼らず、目印の文字列で確かめる。"""
        mark, gmark = "根拠の目印-7731-QZ", "全体の根拠の目印-4402-XK"
        self.allow("T003")
        gen = json.loads(code([APP, TEST], criteria=[{"id": "C1", "met": True, "evidence": mark}]))
        gen["global"] = [{"item": "T001", "criterion": "C1", "result": "met", "evidence": gmark}]
        r = self.runner([json.dumps(gen, ensure_ascii=False), verdict(("C1",), glob=[("T001", "C1")])], env=self.env())
        r.run_all(["T003"])
        self.assertEqual([c.purpose for c in self.adapter.calls], ["code", "verify"])
        rec = self.rec()
        self.assertEqual(rec["result"]["criteria"][0]["evidence"], mark)           # 作り手は、確かに根拠を書いた
        for m in (mark, gmark):
            self.assertNotIn(m, self.adapter.calls[1].prompt)                      # 確認 AI には、渡っていない
            self.assertNotIn(m, rec["result"]["deliverable"])
        self.assertIn("作り手の説明や根拠は渡されていません", self.adapter.calls[1].prompt)

    def test_verify_prompt_is_built_only_from_criteria_and_the_deliverable(self):
        import inspect
        self.assertEqual(list(inspect.signature(R.verify_prompt).parameters), ["ctx", "deliverable"])      # 作り手の申告を受け取る口がない
        self.assertEqual(list(inspect.signature(C.report).parameters), ["summary", "files", "d", "tests", "proposed", "executes", "cstates"])

    def test_generator_does_not_see_the_verifier_rules_or_fact_wording(self):
        self.allow("T003")
        r = self.runner([code([APP, TEST]), verdict(("C1",), glob=[("T001", "C1")])], env=self.env())
        r.run_all(["T003"])
        self.assertNotIn("機械が確認した事実", self.adapter.calls[0].prompt)


if __name__ == "__main__":
    unittest.main()
