"""予備実験 QT-P01 の試験。モデルも Docker も使わない。"""

import json
import tempfile
import unittest
from pathlib import Path

import design
import methods
import run


class TaskTests(unittest.TestCase):
    def test_t1_answer_traps(self):
        a = design.answer("T1")
        # 存在しないコード、数量0、対象月外、負数、存在しない日付（11月31日）
        self.assertEqual(a["invalid_sales"], ["S05", "S10", "S15", "S24", "S30"])
        # 無効な販売、販売日より前、数量超過、累計超過、対象月外
        self.assertEqual(a["invalid_returns"], ["H02", "H04", "H05", "H09", "H10"])
        # P3 は月末在庫と発注点が等しく、対象外
        self.assertEqual(a["reorder"], ["P2", "P4", "P6"])
        self.assertEqual(a["items"]["P3"]["ending_stock"], 28)
        self.assertEqual(a["total_revenue"], sum(v["revenue"] for v in a["items"].values()))

    def test_t1_grader_detects_each_requirement(self):
        a = design.answer("T1")
        self.assertTrue(design.grade("T1", json.dumps(a))["all_correct"])
        wrong = json.loads(json.dumps(a))
        wrong["items"]["P1"]["revenue"] += 10
        wrong["invalid_returns"].remove("H09")
        g = design.grade("T1", json.dumps(wrong))
        self.assertFalse(g["requirements"]["R4"])
        self.assertFalse(g["requirements"]["R2"])
        self.assertTrue(g["requirements"]["R5"])
        self.assertEqual(g["fields"]["correct"], 20)
        self.assertEqual(design.grade("T1", "回答できません")["requirement_rate"], 0)
        self.assertTrue(design.grade("T1", "```json\n" + json.dumps(a) + "\n```")["all_correct"])

    def test_t2_reference_and_violations(self):
        ref = {"schedule": [{"session": k, "day": d, "slot": s, "room": r}
                            for k, (d, s, r) in design.T2_REFERENCE.items()]}
        self.assertTrue(design.grade("T2", json.dumps(ref))["all_correct"])
        cases = {
            "R1": lambda rows: rows.pop(),
            "R3": lambda rows: rows[3].update(room="PC教室"),             # K01 28人を定員16へ
            "R6": lambda rows: rows[0].update(day=1, slot="午後1"),       # 石川の不在枠
            "R7": lambda rows: rows[9].update(day=1, slot="午前1"),       # K07 を K03 より前へ
            "R8": lambda rows: rows[4].update(day=1, slot="午前1", room="大会議室"),
            "R9": lambda rows: rows[5].update(day=1, slot="午前1"),       # K10 を1日目へ
        }
        for req, mutate in cases.items():
            rows = json.loads(json.dumps(ref["schedule"]))
            mutate(rows)
            g = design.grade("T2", json.dumps({"schedule": rows}))
            self.assertFalse(g["requirements"][req], req)

    def test_public_parts_carry_no_answers(self):
        for tid in ("T1", "T2"):
            task = design.public(tid)
            self.assertEqual(set(task), {"id", "title", "purpose", "data", "requirements", "output_spec"})
            text = design.render_request(task)
            self.assertNotIn("reference", text)
        self.assertNotIn("14550", design.render_request(design.public("T1")))
        self.assertNotIn("午後2,大会議室", design.render_request(design.public("T2")))


class MethodTests(unittest.TestCase):
    def test_check_steps(self):
        ok = [{"id": "W1", "goal": "g", "output": "o", "requirement_ids": ["R1"], "data_ids": ["D1"], "depends_on": []},
              {"id": "W2", "goal": "g", "output": "o", "requirement_ids": ["R2"], "data_ids": [], "depends_on": ["W1"]}]
        self.assertEqual(methods.check_steps(ok, ["R1", "R2"], ["D1"], "W", (1, 10)), [])
        bad = json.loads(json.dumps(ok))
        bad[0]["depends_on"] = ["W2"]          # 後の作業への依存
        bad[1]["requirement_ids"] = ["R9"]     # 範囲外の要件、R2 の欠落
        errors = methods.check_steps(bad, ["R1", "R2"], ["D1"], "W", (1, 10))
        self.assertEqual(len(errors), 3)
        self.assertTrue(methods.check_steps(ok[:1], ["R1"], ["D1"], "C", (2, 5)))  # 子が1件

    def _mock_session(self, task_id, folder):
        session = run.Session(Path(folder), run.mock_backend_for(task_id))
        return session

    def test_methods_with_mock_and_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, expected in (("A", 1), ("B", 4), ("C", 20)):
                session = self._mock_session("T1", folder)
                session.begin(f"x-{name}")
                result = methods.run_method(name, design.public("T1"), session)
                self.assertIsNone(result["failure"])
                self.assertEqual(result["calls"], expected)
                self.assertTrue(design.grade("T1", result["final_text"])["all_correct"])
            stats = methods.tree_stats(result["trace"])
            self.assertEqual((stats["max_depth"], stats["forced_splits"], stats["retries"]), (2, 1, 1))
            limited = dict(methods.LIMITS, C=5)
            original, methods.LIMITS = methods.LIMITS, limited
            try:
                session = self._mock_session("T1", folder)
                session.begin("x-limit")
                result = methods.run_method("C", design.public("T1"), session)
            finally:
                methods.LIMITS = original
            self.assertEqual(result["calls"], 5)
            self.assertIsNone(result["final_text"])
            self.assertTrue(result["failure"].startswith("call_limit"))

    def test_prompts_fit_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            for tid in ("T1", "T2"):
                session = self._mock_session(tid, folder)
                session.begin(f"len-{tid}")
                methods.run_method("C", design.public(tid), session)
                self.assertLess(max(c["prompt_chars"] for c in session.run_calls), run.PROMPT_CHAR_LIMIT)
            session = self._mock_session("T1", folder)
            session.begin("too-long")
            with self.assertRaises(run.RunInvalid):
                session("direct", "x" * (run.PROMPT_CHAR_LIMIT + 1), "N")


class StreamTests(unittest.TestCase):
    def test_parse_stream(self):
        lines = [
            {"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "claude_code_version": "2.1.302",
             "permissionMode": "dontAsk", "tools": [], "mcp_servers": []},
            {"type": "assistant", "message": {"model": "claude-haiku-5-5", "content": [{"type": "text", "text": "{}"}]}},
            {"type": "result", "subtype": "success", "is_error": False, "result": "{}", "total_cost_usd": 0.001,
             "modelUsage": {"claude-haiku-5-5": {"inputTokens": 1000, "outputTokens": 2000,
                                                  "cacheReadInputTokens": 3000, "cacheCreationInputTokens": 4000}}},
        ]
        info = run.parse_stream("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
        self.assertEqual(info["models"], ["claude-haiku-5-5"])
        self.assertEqual(info["tool_uses"], 0)
        self.assertAlmostEqual(info["api_usd"], (1000 * 0.10 + 2000 * 0.50 + 3000 * 0.01 + 4000 * 0.20) / 1e6)
        lines[1]["message"]["content"].append({"type": "tool_use", "name": "Bash"})
        self.assertEqual(run.parse_stream("\n".join(json.dumps(x) for x in lines))["tool_uses"], 1)
        self.assertIsNone(run.parse_stream("")["api_usd"])
        event = {"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed", "isUsingOverage": True, "overageStatus": "allowed",
            "unifiedWindows": {"five_hour": {"utilization": 0.4}, "seven_day": {"utilization": 0.93}}}}
        info = run.parse_stream("\n".join(json.dumps(x) for x in [event, *lines]))
        self.assertTrue(info["overage_in_use"])
        self.assertEqual(info["max_window_utilization"], 0.93)

    def test_overage_is_recorded_not_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            backend = lambda p, d: ({"overage_in_use": True, "max_window_utilization": 1.0, "api_usd": 0.002}, "{}")
            session = run.Session(Path(folder), backend)
            session.begin("w")
            session("direct", "x", "N")
            session("direct", "x", "N")
            self.assertEqual((session.overage_calls, round(session.overage_cost, 6)), (2, 0.004))

if __name__ == "__main__":
    unittest.main()
