"""予備実験 QT-P08 の試験（モデルは呼び出さない）。

  python -B -m unittest test_pilot -v
T3 の採点の試験は、隔離したコンテナ（sandbox.py）を使う。Docker がない環境では飛ばす。
"""

import copy
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import evaluate
import methods
import run
import sandbox
import tasks

HERE = Path(__file__).resolve().parent
P07 = HERE.parent / "qt-pilot-07"
EXAMPLE_NEW, EXAMPLE_OLD = "（例: 項目ID I001〜I075）", "（例: 販売ID S001〜S075）"
F1_WORDS = ("販売", "返品", "在庫", "価格表", "単価", "入荷", "発注", "売上")


def docker_available():
    try:
        return subprocess.run(["docker", "image", "inspect", sandbox.IMAGE], capture_output=True,
                              timeout=30, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def load_p07_methods():
    sys.path.insert(0, str(P07))
    saved = sys.modules.pop("design", None)
    try:
        spec = importlib.util.spec_from_file_location("p07_methods", P07 / "methods.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(P07))
        if saved is not None:
            sys.modules["design"] = saved


def record_prompts(module, method, task_id):
    """模擬モデルの応答で方式を通し、渡した指示を順に記録する。"""
    backend = run.mock_backend_for(task_id)
    prompts = []
    folder = Path(tempfile.mkdtemp())
    try:
        def call(role, prompt, node):
            d = folder / f"{len(prompts) + 1:03d}-{role}-{node.replace('.', '_')}"
            d.mkdir()
            prompts.append(prompt)
            return backend(prompt, d)[1]
        module.run_method(method, tasks.public(task_id), call)
    finally:
        shutil.rmtree(folder)
    return prompts


class TestMethods(unittest.TestCase):
    def test_prompts_equal_p07_except_example(self):
        old = load_p07_methods()
        for task in tasks.TASK_IDS:
            for method in ("A", "CT", "CR"):
                new = record_prompts(methods, method, task)
                before = record_prompts(old, method, task)
                self.assertEqual(len(new), len(before), (task, method))
                for a, b in zip(new, before):
                    self.assertEqual(a.replace(EXAMPLE_NEW, EXAMPLE_OLD), b)

    def test_example_replaced_and_no_f1_words(self):
        source = (HERE / "methods.py").read_text(encoding="utf-8")
        self.assertNotIn(EXAMPLE_OLD, source)
        self.assertEqual(source.count(EXAMPLE_NEW), 2)
        for method in ("CT", "CR"):
            for prompt in record_prompts(methods, method, "T3"):
                for w in F1_WORDS:
                    self.assertNotIn(w, prompt, (method, w))

    def test_efforts_all_medium(self):
        for method in run.ORDER:
            for role in ("direct", "decide", "decide_repair", "execute", "verify", "integrate"):
                self.assertEqual(run.effort_for(method, role), "medium")


class TestSchedule(unittest.TestCase):
    def test_schedule_and_caps(self):
        plan = run.schedule()
        self.assertEqual(len(plan), 27)
        self.assertEqual(len({run.run_id_of(*x) for x in plan}), 27)
        for task in tasks.TASK_IDS:
            for method in run.ORDER:
                self.assertEqual(sum(t == task and m == method for _, t, m in plan), 3)
                positions = sorted(i % 3 for i, (_, t, m) in enumerate(plan) if t == task and m == method)
                self.assertEqual(positions, [0, 1, 2])  # 各方式が先頭・中・末尾を1回ずつ
        self.assertEqual(run.CAPS, {"calls": 1000, "usd": 6.0, "seconds": 6 * 3600})
        self.assertEqual(methods.LIMITS, {"A": 1, "CT": 60, "CR": 60})
        self.assertEqual(set(run.PINNED), {"tasks.py", "methods.py", "run.py", "evaluate.py", "tasks.json", "sandbox.py"})


class TestGrading(unittest.TestCase):
    def ref(self, task):
        return copy.deepcopy(tasks.instances()[task]["reference"])

    def test_tasks_json_matches_generator(self):
        saved = (HERE / "tasks.json").read_text(encoding="utf-8")
        tasks.check_t1_memo()
        tasks.build()
        self.assertEqual((HERE / "tasks.json").read_text(encoding="utf-8"), saved)

    def test_t1(self):
        g = tasks.grade("T1", json.dumps(self.ref("T1"), ensure_ascii=False))
        self.assertTrue(g["all_correct"])
        out = self.ref("T1")
        out["requirements"] = out["requirements"][1:]  # 1件の事項を落とす
        out["requirements"][0]["sources"].append("M16")  # 背景の文を根拠にする
        out["open_questions"][0]["sources"] = []
        g = tasks.grade("T1", json.dumps(out, ensure_ascii=False))
        self.assertFalse(g["requirements"]["R1"])
        self.assertFalse(g["requirements"]["R6"])
        self.assertFalse(g["requirements"]["R5"])
        self.assertTrue(g["requirements"]["R4"])
        self.assertLess(g["score"], 1)
        out = self.ref("T1")
        out["requirements"][3]["acceptance"] = ["最長2週間"]  # 数値の書き換え（M07 は2件の要求の両方が引くので、両方を変える）
        out["requirements"][4]["acceptance"] = ["返却予定日を入力"]
        g = tasks.grade("T1", json.dumps(out, ensure_ascii=False))
        self.assertIn("M07:14日", g["detail"]["numbers_failed"])
        # 全角数字・"M7" の表記を読める
        out = self.ref("T1")
        out["requirements"][0]["sources"] = ["Ｍ4"]
        self.assertTrue(tasks.grade("T1", json.dumps(out, ensure_ascii=False))["requirements"]["R1"])

    def test_t2(self):
        self.assertTrue(tasks.grade("T2", json.dumps(self.ref("T2"), ensure_ascii=False))["all_correct"])
        out = self.ref("T2")
        out["cases"][0]["expected"] = 999
        g = tasks.grade("T2", json.dumps(out, ensure_ascii=False))
        self.assertFalse(g["requirements"]["R4"])
        out = {"cases": [c for c in self.ref("T2")["cases"] if c["input"]["weight_g"] not in (1000, 1001)]}
        g = tasks.grade("T2", json.dumps(out, ensure_ascii=False))
        self.assertIn("b1_band1000", g["detail"]["mutants_survived"])
        self.assertFalse(g["requirements"]["R1"])
        out = {"cases": self.ref("T2")["cases"] * 2}
        self.assertFalse(tasks.grade("T2", json.dumps(out, ensure_ascii=False))["requirements"]["R6"])

    def test_t2_examples_in_spec(self):
        self.assertEqual(tasks.t2_fee({"weight_g": 1200, "zone": "B", "member": "一般", "express": False,
                                       "order_amount": 0}), 1100)
        self.assertEqual(tasks.t2_fee({"weight_g": 800, "zone": "C", "member": "会員", "express": True,
                                       "order_amount": 500}), 1480)

    def test_t3_with_fake_runner(self):
        """隔離実行を使わない部分: コードがない成果物は0点。"""
        g = tasks.grade("T3", json.dumps({"code": ""}))
        self.assertEqual(g["score"], 0)
        self.assertFalse(g["requirements"]["R8"])

    @unittest.skipUnless(docker_available(), "Docker がない")
    def test_t3_sandbox(self):
        self.assertTrue(tasks.grade("T3", json.dumps(self.ref("T3")))["all_correct"])
        broken = self.ref("T3")["code"].replace('m[2] not in ("00", "15", "30", "45")', "False")
        g = tasks.grade("T3", json.dumps({"code": broken}))
        self.assertFalse(g["requirements"]["R1"])
        self.assertTrue(g["requirements"]["R2"])
        g = tasks.grade("T3", json.dumps({"code": "def parse_line(line):\n    return None\n"}))
        self.assertFalse(g["requirements"]["R8"])
        g = tasks.grade("T3", json.dumps({"code": "raise SystemExit(1)\n"}))
        self.assertEqual(g["score"], 0)

    def test_sandbox_check_passed(self):
        doc = json.loads((HERE / "sandbox_check.json").read_text(encoding="utf-8"))
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["image"], sandbox.IMAGE)
        for flag in ("--network", "none", "--read-only", "--cap-drop", "--pids-limit", "--memory"):
            self.assertIn(flag, sandbox.FLAGS)
        self.assertNotIn("--mount", sandbox.FLAGS)
        self.assertNotIn("-v", sandbox.FLAGS)


class TestEvaluate(unittest.TestCase):
    def test_rules_need_labels(self):
        rows, runs = [], {}
        for task in tasks.TASK_IDS:
            for m in ("A", "CT", "CR"):
                rid = f"{task}-r1-{m}"
                calls = [{"role": "execute", "node": "N", "text": "{}", "api_usd": 0.01},
                         {"role": "verify", "node": "N", "text": '{"pass": false, "problems": []}', "api_usd": 0.01}]
                runs[rid] = {"run_id": rid, "method": m, "call_records": calls if m != "A" else [],
                             "trace": {"nodes": [{"id": "N", "decision": "execute" if m != "A" else "direct"}]}}
                rows.append({"run_id": rid, "task": task, "method": m, "completed": True, "failure": None,
                             "status": "completed", "root_decision": runs[rid]["trace"]["nodes"][0]["decision"],
                             "api_usd": 0.02 if m != "A" else 0.01, "processing_seconds": 10, "calls": 2,
                             "tree": {"nodes": 1, "retries": 0, "forced_splits": 0},
                             "grade": {"score": 0.5, "all_correct": False, "requirements": {"R1": False}}})
        result = evaluate.qt_p08(runs, rows)
        self.assertIsNone(result["rule3"]["maintain_cr"])
        self.assertFalse(result["rule3"]["labels_complete"])
        self.assertTrue(result["rule1"]["T1"]["at_least_a"])
        self.assertEqual(result["rule2"]["T1"]["CR"]["usd_ratio_to_a"], 2.0)
        self.assertEqual(result["groups"]["T1/CT"]["root_not_split"], 1)


if __name__ == "__main__":
    unittest.main()
