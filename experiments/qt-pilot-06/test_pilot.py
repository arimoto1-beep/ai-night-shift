"""予備実験 QT-P06 の試験。モデルも Docker も使わない。生ログ（Git 管理外）がない環境では、それを読む試験を飛ばす。"""

import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

import corpus
import evaluate
import methods
import run

HERE = Path(__file__).resolve().parent
HAVE_LOGS = all(p.exists() for p in corpus.SOURCES.values())
TRUTH = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))["items"]


def p05_design():
    spec = importlib.util.spec_from_file_location("p05_design", HERE.parent / "qt-pilot-05" / "design.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(HAVE_LOGS, "生ログがない")
class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = corpus.load_all()

    def test_forty_items_and_truth(self):
        self.assertEqual(len(self.items), 40)
        self.assertEqual(set(TRUTH), set(corpus.CORPUS))
        labels = [TRUTH[i]["label"] for i in corpus.CORPUS]
        self.assertEqual((labels.count("誤りあり"), labels.count("正しい")), (20, 20))

    def test_v0_is_the_logged_prompt(self):
        """V0 は QT-P03〜QT-P05 の検証の指示と1文字も違わない（段階2の出力は成果物の部分だけを差し替え）。"""
        for item in self.items:
            self.assertEqual(methods.v0_prompt(item["contract"], item["output"], item["final"]), item["v0"], item["id"])

    def test_structured_prompts_add_only_text_from_the_job(self):
        """V1・V2 で加えた部分は、仕事の記述（要件・成果物の指定）と固定の文面だけからなり、正解表の値を含まない。"""
        for item in self.items:
            for method in ("V1", "V2"):
                prompt = methods.build_prompt(method, item["contract"], item["output"], item["final"])
                self.assertTrue(prompt.endswith(f"===== 検証する仕事 =====\n{item['contract']}\n\n===== 成果物 =====\n"
                                                f"{item['output']}"))
                added = prompt.split("===== 検証する仕事 =====")[0]
                for rid, text in methods.requirements(item["contract"]):
                    self.assertIn(f"要件 {rid}: {text}", added)
                ids = set(re.findall(r"(?<![A-Za-z0-9])[PSH]\d{2,3}(?![0-9])", added))
                self.assertEqual(ids - set(re.findall(r"[PSH]\d{2,3}", item["contract"])), set(), item["id"])
                for err in TRUTH[item["id"]]["errors"]:
                    if isinstance(err["expected"], int) and err["expected"] >= 100:
                        self.assertNotIn(str(err["expected"]), added.replace(item["contract"], ""), item["id"])

    def test_methods_do_not_read_truth(self):
        for name in ("methods.py", "corpus.py"):
            text = (HERE / name).read_text(encoding="utf-8")
            self.assertNotIn("truth.json\"", text)
            self.assertNotIn("load_truth", text)

    def test_truth_expected_values_match_the_generation_rules(self):
        design = p05_design()
        inst = design.instances()[design.instance_id(*design.COMPARE_TASK)]
        data = design.load_data(inst)
        sales, valid_returns, _, _ = design._f1_classify(data)
        price = lambda code, day: design._price(data["prices"], code, day)
        ret = {rid: sid for rid, sid, _, _ in data["returns"]}
        answer = inst["answer"]
        sold = {}
        for day, code, n in sales.values():
            sold[code] = sold.get(code, 0) + n * price(code, day)
        back_qty, back_amt = {}, {}
        for sid, n in valid_returns:
            day, code, _ = sales[sid]
            back_qty[code] = back_qty.get(code, 0) + n
            back_amt[code] = back_amt.get(code, 0) + n * price(code, day)
        for item_id, t in TRUTH.items():
            for err in t["errors"]:
                where, exp = err["where"], err["expected"]
                head, _, field = where.partition(".")
                if where == "total_revenue":
                    want = answer["total_revenue"]
                elif where == "reorder":
                    want = answer["reorder"]
                elif head in sales:
                    d, code, n = sales[head]
                    want = price(code, d) if field == "price" else n * price(code, d)
                elif head in ret:
                    d, code, _ = sales[ret[head]]
                    want = price(code, d)
                elif field in ("net_quantity", "revenue", "ending_stock"):
                    want = answer["items"][head][field]
                elif field in ("sales_amount", "sales_revenue"):
                    want = sold.get(head, 0)
                elif field == "return_amount":
                    want = back_amt.get(head, 0)
                else:
                    want = back_qty.get(head, 0)
                self.assertEqual(exp, want, f"{item_id} {where}")
                self.assertNotEqual(err["got"], exp, f"{item_id} {where}")

    def test_mechanical_checks_find_nothing_in_the_corpus(self):
        """題材によらない機械的な確認は、40件のどれにも問題を見つけない（誤りはすべて値の誤り）。結果として記録する。"""
        self.assertEqual([i["id"] for i in self.items if not methods.mech_checks(i["contract"], i["output"])["ok"]], [])

    def test_dry_run_end_to_end(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            old = run.RESULTS
            run.RESULTS = tmp
            out = run.execute("dry", items=self.items)
            summary = run.summarize(out)
        finally:
            run.RESULTS = old
            shutil.rmtree(tmp)
        self.assertEqual(sum(s["calls"] for s in summary["by_method"].values()), 240)
        self.assertEqual(summary["effort_evidence"]["effort_not_medium"], 0)
        v0 = summary["by_method"]["V0"]
        self.assertEqual(v0["detected"] + v0["missed"] + v0["wrong_reason"], 40)


class PromptTest(unittest.TestCase):
    CONTRACT = ("## この仕事\n目的: 例\n成果物: JSON: {\"P01\":{\"net_quantity\":0}}\n\n\n## 入力データ\n### D4 販売記録\n"
                "販売ID,販売日,コード,数量\nS001,2026-11-01,P01,3\nS002,2026-11-02,P02,1\n\n## 要件\n- R3: 規則A。\n- R4: 規則B。")

    def test_checklist_from_requirements_and_spec(self):
        items = methods.checklist(self.CONTRACT)
        self.assertEqual(len(items), 3)
        self.assertTrue(items[0].startswith("要件 R3: 規則A。"))
        self.assertIn("項目: net_quantity", items[2])

    def test_mechanical_checks(self):
        m = methods.mech_checks(self.CONTRACT, '{"result": {"ids": ["S001", "S001", "S009"], "n": "12", "d": "2026-11-01"}}')
        self.assertEqual(m["unknown_ids"], ["S009"])
        self.assertEqual(m["duplicates"], ["$.result.ids: S001"])
        self.assertEqual(m["numeric_strings"], ["$.result.n"])
        self.assertFalse(m["ok"])
        self.assertFalse(methods.mech_checks(self.CONTRACT, "not json")["json_ok"])
        self.assertTrue(methods.mech_checks(self.CONTRACT, '{"result": {"P01": {"net_quantity": 3}}}')["ok"])

    def test_v2_contains_mech_results(self):
        prompt = methods.v2_prompt(self.CONTRACT, '{"result": {}}', False)
        self.assertIn("機械的な確認の結果", prompt)
        self.assertIn("===== 確認項目 =====", prompt)

    def test_parse_verdict(self):
        v = methods.parse_verdict('```json\n{"pass": false, "problems": [{"requirement_id": "R4", "cause": "内容", '
                                  '"detail": "P18"}], "checks": [{"item": 1, "ok": false}]}\n```')
        self.assertEqual((v["parsed"], v["pass"], len(v["problems"]), v["checks"], v["checks_not_ok"]),
                         (True, False, 1, 1, 1))
        self.assertFalse(methods.parse_verdict("壊れた応答")["parsed"])


class EvaluateTest(unittest.TestCase):
    TRUTH = {"E": {"label": "誤りあり", "kind": "aggregate", "locations": ["P18", "S047", "total_revenue"]},
             "C": {"label": "正しい", "kind": "final", "locations": []}}

    def verdict(self, ok, *problems):
        return json.dumps({"pass": ok, "problems": [{"requirement_id": "R4", "cause": c, "detail": d}
                                                    for c, d in problems]}, ensure_ascii=False)

    def test_finding_rules(self):
        t = self.TRUTH["E"]
        self.assertEqual(evaluate.classify_finding(t, {"detail": "P18 の売上金額は4770"}), "正しい")
        self.assertEqual(evaluate.classify_finding(t, {"detail": "total_revenue が誤り"}), "正しい")
        self.assertEqual(evaluate.classify_finding(t, {"detail": "P19 の売上金額"}), "誤り")
        self.assertEqual(evaluate.classify_finding(t, {"detail": "単価の扱いが曖昧"}), "判定できない")
        manual = {"E/V0/r1/0": {"label": "正しい"}}
        self.assertEqual(evaluate.classify_finding(t, {"detail": "単価の扱いが曖昧"}, "E/V0/r1/0", manual), "正しい")
        self.assertEqual(evaluate.classify_finding(self.TRUTH["C"], {"detail": "P18"}), "誤り")

    def test_call_outcomes(self):
        j = lambda item, text: evaluate.judge_call(item, "V0", 1, text, self.TRUTH)["outcome"]
        self.assertEqual(j("E", self.verdict(True)), "見逃し")
        self.assertEqual(j("E", self.verdict(False, ("内容", "P18 が誤り"))), "検出")
        self.assertEqual(j("E", self.verdict(False, ("内容", "P01 が誤り"))), "誤った理由での不合格")
        self.assertEqual(j("C", self.verdict(True)), "合格")
        self.assertEqual(j("C", self.verdict(False, ("内容", "P01 が誤り"))), "誤った修正の要求")
        self.assertEqual(j("C", self.verdict(False, ("入力不足", "価格表がない"))), "確認できないことによる不合格")
        self.assertEqual(j("C", self.verdict(False)), "具体的な指摘のない不合格")

    def rows(self, outcomes, thinking):
        """outcomes: {(method, item, rep): verdict_text}"""
        out = []
        for (m, item, rep), text in outcomes.items():
            r = evaluate.judge_call(item, m, rep, text, self.TRUTH)
            r.update(thinking_tokens=thinking[m], output_tokens=10, api_usd=thinking[m] / 1e6, wall_seconds=1,
                     producer_thinking=100)
            out.append(r)
        return out

    def test_improvement_conditions(self):
        found, ok = self.verdict(False, ("内容", "P18")), self.verdict(True)
        same = {("V0", "E", 1): found, ("V0", "E", 2): found, ("V0", "C", 1): ok, ("V0", "C", 2): ok,
                ("V1", "E", 1): found, ("V1", "E", 2): found, ("V1", "C", 1): ok, ("V1", "C", 2): ok,
                ("V2", "E", 1): ok, ("V2", "E", 2): ok, ("V2", "C", 1): ok, ("V2", "C", 2): ok}
        imp = evaluate.improvement(self.rows(same, {"V0": 1000, "V1": 500, "V2": 400}))
        self.assertTrue(imp["V1"]["improvement"])
        self.assertFalse(imp["V2"]["improvement"])  # V0 が見つけた誤りを2回とも見逃した
        self.assertEqual(imp["V2"]["v0_detected_but_missed_twice"], ["E"])
        dis = evaluate.disagreements(self.rows({("V0", "E", 1): found, ("V0", "E", 2): ok}, {"V0": 1}))
        self.assertEqual(dis["V0"], ["E"])


class PlanTest(unittest.TestCase):
    def test_plan_covers_each_cell_once(self):
        ids = list(corpus.CORPUS)
        plan = run.plan(ids)
        self.assertEqual(len(plan), 240)
        self.assertEqual(len(set(plan)), 240)
        self.assertTrue(all(rep == 1 for rep, _, _ in plan[:120]))
        self.assertEqual(plan, run.plan(ids))
        firsts = {plan[k][2] for k in range(0, 120, 3)}
        self.assertEqual(firsts, set(methods.METHODS))  # 方式の順を入れ替えている

    def test_caps(self):
        self.assertEqual(run.CAPS, {"calls": 300, "usd": 1.5, "seconds": 3 * 3600})
        self.assertEqual(run.EFFORT, "medium")
        self.assertIn("--effort", run.cli_args())
        self.assertIn("--tools", run.cli_args())


if __name__ == "__main__":
    unittest.main()
