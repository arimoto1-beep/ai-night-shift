"""予備実験 QT-P02 の試験。モデルも Docker も使わない。"""

import json
import tempfile
import unittest
from pathlib import Path

import design
import evaluate
import methods
import run


def inst(family, level="L3", purpose="compare"):
    return design.instances()[design.instance_id(family, level, purpose)]


class TaskTests(unittest.TestCase):
    def test_tasks_json_is_reproducible(self):
        for family in ("F1", "F2"):
            for level in ("L2", "L4"):
                made = design.make_instance(family, level, "screen")
                saved = inst(family, level, "screen")
                self.assertEqual(made["public"], saved["public"])

    def test_screen_and_compare_differ(self):
        for family in ("F1", "F2"):
            for level in design.LEVELS:
                self.assertNotEqual(inst(family, level, "screen")["public"]["data"],
                                    inst(family, level, "compare")["public"]["data"])

    def test_f1_traps_and_answer(self):
        for level in design.LEVELS:
            for purpose in design.SEEDS:
                i = inst("F1", level, purpose)
                meta = i["meta"]
                self.assertEqual(set(meta["sale_reasons"]),
                                 {"bad_quantity", "nonexistent_date", "out_of_month", "unknown_code"})
                self.assertEqual(set(meta["return_reasons"]),
                                 {"bad_quantity", "before_sale", "invalid_sale", "out_of_month", "over_cumulative",
                                  "over_quantity", "unknown_sale"})
                self.assertGreaterEqual(meta["boundary_items"], 2)
                a = i["answer"]
                self.assertEqual(a["total_revenue"], sum(v["revenue"] for v in a["items"].values()))
                self.assertTrue(a["reorder"])
                self.assertTrue(all(v["ending_stock"] >= 0 for v in a["items"].values()))

    def test_f1_grader(self):
        i = inst("F1")
        a = i["answer"]
        self.assertTrue(design.grade(i["id"], json.dumps(a))["all_correct"])
        wrong = json.loads(json.dumps(a))
        code = next(iter(wrong["items"]))
        wrong["items"][code]["revenue"] += 10
        wrong["invalid_returns"] = wrong["invalid_returns"][1:]
        g = design.grade(i["id"], json.dumps(wrong))
        self.assertFalse(g["requirements"]["R4"])
        self.assertFalse(g["requirements"]["R2"])
        self.assertTrue(g["requirements"]["R5"])
        self.assertEqual(g["fields"]["correct"], g["fields"]["total"] - 2)
        self.assertEqual(design.grade(i["id"], "回答できません")["requirement_rate"], 0)

    def test_f2_reference_and_violations(self):
        for level in design.LEVELS:
            for purpose in design.SEEDS:
                i = inst("F2", level, purpose)
                self.assertTrue(design.grade(i["id"], json.dumps(i["reference"]))["all_correct"], i["id"])
        i = inst("F2")
        data = design.load_data(i)
        rows = i["reference"]["schedule"]
        fixed = next(r for r in rows if r["session"] in data["fixed"])
        moved = [dict(r, day=1 if r["day"] != 1 else 2) if r is fixed else r for r in rows]
        self.assertFalse(design.grade(i["id"], json.dumps({"schedule": moved}))["requirements"]["R9"])
        self.assertFalse(design.grade(i["id"], json.dumps({"schedule": rows[1:]}))["requirements"]["R1"])
        first, then = data["prereq"][0]
        cell = next((r["day"], r["slot"]) for r in rows if r["session"] == then)
        swapped = [dict(r, day=cell[0], slot=cell[1]) if r["session"] == first else r for r in rows]
        self.assertFalse(design.grade(i["id"], json.dumps({"schedule": swapped}))["requirements"]["R7"])

    def test_public_parts_carry_no_answers(self):
        for key, i in design.instances().items():
            self.assertEqual(set(i["public"]), {"id", "title", "purpose", "data", "requirements", "output_spec"})
            text = design.render_request(i["public"])
            self.assertNotIn("reference", text)
            if i["family"] == "F1":
                self.assertNotIn(f'"total_revenue":{i["answer"]["total_revenue"]}', text)

    def test_requests_leave_room_for_c_prompts(self):
        # 段階2の候補（L2〜L5）の元の要求は、呼び出しの上限の半分以下にする（計画書 §4）
        for i in design.instances().values():
            self.assertLessEqual(i["meta"]["request_chars"], run.PROMPT_CHAR_LIMIT // 2, i["id"])


class MethodTests(unittest.TestCase):
    def _session(self, inst_id, folder, name):
        session = run.Session(Path(folder), run.mock_backend_for(inst_id))
        session.begin(name)
        return session

    def test_c0_and_c1_differ_only_by_need_input(self):
        i = inst("F1")
        with tempfile.TemporaryDirectory() as folder:
            results = {}
            for name in ("A", "C0", "C1"):
                session = self._session(i["id"], folder, f"x-{name}")
                results[name] = (methods.run_method(name, i["public"], session), session.run_calls)
                self.assertIsNone(results[name][0]["failure"])
                self.assertTrue(design.grade(i["id"], results[name][0]["final_text"])["all_correct"])
            self.assertEqual(results["A"][0]["calls"], 1)
            c0, c1 = results["C0"][0], results["C1"][0]
            self.assertEqual(c1["calls"], c0["calls"] + 1)  # 補充後の判断のやり直し1回
            s0, s1 = methods.need_input_stats(c0["trace"]), methods.need_input_stats(c1["trace"])
            self.assertEqual(s0["need_input_requests"], 0)
            self.assertEqual((s1["need_input_requests"], s1["requested_items"], s1["resolved_items"]), (1, 2, 1))
            self.assertEqual(s1["unresolved_reasons"], {"unknown_source": 1})
            self.assertEqual(s0["forced_splits_after_input_shortage"], 1)
            node = next(n for n in c1["trace"]["nodes"] if n.get("need_input"))
            self.assertNotIn("D5", node["data_ids_given"])
            self.assertIn("D5", node["data_ids_final"])
            # C0 の判断の指示に need_input は現れない。C1 でもルートには要求できる出所がないため現れない
            prompts0 = [Path(folder, "x-C0", d.name, "prompt.txt") for d in Path(folder, "x-C0").iterdir()]
            self.assertFalse(any('"need_input"' in p.read_text(encoding="utf-8") for p in prompts0))
            root = next(Path(folder, "x-C1").glob("001-decide-N"))
            self.assertNotIn('"need_input"', (root / "prompt.txt").read_text(encoding="utf-8"))

    def test_common_fixes_in_prompts(self):
        i = inst("F2")
        node = {"id": "N.C1", "goal": "g", "output": "o", "final": False, "req_ids": ["R2"], "data_ids": ["D2"],
                "inputs": {}}
        self.assertIn("result の中に入れてください", methods.execute_prompt(i["public"], node))
        verify = methods.verify_prompt(i["public"], node, "{}")
        self.assertIn("包み方そのものは指摘しない", verify)
        self.assertIn("入力不足", verify)
        root = methods._root(i["public"])
        self.assertNotIn("包み方", methods.verify_prompt(i["public"], root, "{}"))

    def test_supplement_scope(self):
        task = inst("F1")["public"]
        solver = methods.Solver(task, None, {"nodes": []}, True)
        node = {"id": "N.C2.C1", "data_ids": ["D1"], "inputs": {}}
        ctx = {"scopes": [["D1", "D2", "D3", "D4", "D5"], ["D1", "D4"]],
               "done": {"N.C1": ("前の作業", "成果物")}, "labels": {"N.C1": "N.C1（前の作業）"},
               "pending": {"N.C2.C2"}}
        resolved, unresolved = solver.supplement(
            node, [{"source": s} for s in ("D4", "D5", "N.C1", "N.C2.C2", "D1", "X9")], ctx)
        self.assertEqual([(r["source"], r["found_at"]) for r in resolved],
                         [("D4", "parent"), ("D5", "root"), ("N.C1", "completed_work")])
        self.assertEqual([u["why"] for u in unresolved], ["later_sibling", "already_given", "unknown_source"])
        self.assertEqual(node["data_ids"], ["D1", "D4", "D5"])
        self.assertIn("N.C1（前の作業）", node["inputs"])

    def test_invalid_run_keeps_partial_trace(self):
        i = inst("F1")
        with tempfile.TemporaryDirectory() as folder:
            mock = run.mock_backend_for(i["id"])

            def backend(prompt, call_dir):
                if call_dir.name.startswith("004-"):
                    raise run.RunInvalid("prompt_too_long:command_line")
                return mock(prompt, call_dir)
            session = run.Session(Path(folder), backend)
            session.begin("inv")
            result = {}
            with self.assertRaises(run.RunInvalid):
                methods.run_method("C0", i["public"], session, result)
            self.assertEqual([n["id"] for n in result["trace"]["nodes"]], ["N", "N.C1"])

    def test_call_limit(self):
        i = inst("F1")
        original, methods.LIMITS = methods.LIMITS, dict(methods.LIMITS, C1=5)
        try:
            with tempfile.TemporaryDirectory() as folder:
                result = methods.run_method("C1", i["public"], self._session(i["id"], folder, "lim"))
        finally:
            methods.LIMITS = original
        self.assertEqual(result["calls"], 5)
        self.assertIsNone(result["final_text"])
        self.assertTrue(result["failure"].startswith("call_limit"))


class EvaluateTests(unittest.TestCase):
    def test_f1_extraction_shapes(self):
        i = inst("F1")
        a = i["answer"]
        codes = list(a["items"])
        c1, c2 = codes[:2]
        child = json.dumps({"result": {
            "invalid_sales": a["invalid_sales"],
            "items": [{"code": c1, "net_quantity": a["items"][c1]["net_quantity"], "revenue": "999999"}],
            "ending_stock": {c2: a["items"][c2]["ending_stock"]},
            "valid_returns": [{"返品ID": r[0]} for r in i["data"]["returns"]
                              if r[0] not in a["invalid_returns"]]}, "notes": ""}, ensure_ascii=False)
        e = evaluate.node_eval(i, {"output": child, "req_ids": ["R1"]}, design.load_data(i))
        self.assertEqual(e["extracted"], 5)
        self.assertEqual(e["counts"], {"正": 4, "誤": 1, "欠落": 0})
        self.assertFalse(e["unextractable"])
        self.assertTrue(evaluate.node_eval(i, {"output": '{"result": [1, 2], "notes": ""}', "req_ids": []},
                                           design.load_data(i))["unextractable"])

    def test_f1_integrator_classes(self):
        i = inst("F1")
        a = i["answer"]
        c1, c2, c3 = list(a["items"])[:3]
        right = a["items"]
        child = {"items": {c1: {"revenue": right[c1]["revenue"]}, c2: {"revenue": right[c2]["revenue"] + 1},
                           c3: {"revenue": right[c3]["revenue"]}}}
        final = json.loads(json.dumps(a))
        final["items"][c3]["revenue"] += 5
        classes = evaluate.integrator_f1(i, final, [child])
        self.assertEqual(classes[f"items.{c1}.revenue"], "引継ぎ(正)")
        self.assertEqual(classes[f"items.{c2}.revenue"], "修正")
        self.assertEqual(classes[f"items.{c3}.revenue"], "改悪")
        self.assertEqual(classes["total_revenue"], "新規算出(正)")

    def test_f2_extraction_and_integrator(self):
        i = inst("F2")
        data = design.load_data(i)
        rows = i["reference"]["schedule"]
        child = {"最終割当": [{"講座ID": r["session"], "日": f'{r["day"]}日目', "時間枠": r["slot"], "教室": r["room"]}
                          for r in rows[:5]] + [{"講座ID": rows[5]["session"], "日": 1, "時間枠": "午前1"}]}
        full, partial, _ = evaluate.extract_f2(child, data)
        self.assertEqual((len(full), len(partial)), (5, 1))
        final = {"schedule": rows}
        classes = evaluate.integrator_f2(i, data, final, [child])
        self.assertEqual(sum(c == "引継ぎ" for c in classes.values()), 5)
        self.assertEqual(sum(c == "新規算出" for c in classes.values()), len(rows) - 5)


class StageTests(unittest.TestCase):
    def test_selection_rule(self):
        g = lambda ok, rate: {"all_correct": ok, "requirement_rate": rate}
        rows = ([{"level": "L2", "grade": g(True, 1.0)}] * 3
                + [{"level": "L3", "grade": g(True, 1.0)}, {"level": "L3", "grade": g(False, 0.5)},
                   {"level": "L3", "grade": g(False, 0.4)}]
                + [{"level": "L4", "grade": g(False, 0.1)}] * 3)
        chosen, verdicts = run.select_level(rows, ("L2", "L3", "L4"))
        self.assertEqual(chosen, "L3")
        self.assertEqual(verdicts["L2"]["reason"], "ceiling")
        self.assertEqual(verdicts["L4"]["reason"], "floor")
        rows[3] = {"level": "L3", "grade": None}  # 採点できない実行がある水準は判定しない
        self.assertEqual(run.select_level(rows, ("L2", "L3", "L4"))[0], None)

    def test_schedules(self):
        self.assertEqual(len(run.screen_schedule([(f, l) for f in run.FAMILIES for l in run.SCREEN_LEVELS])), 18)
        sched = run.compare_schedule({"F1": "L3", "F2": "L4"})
        self.assertEqual(len(sched), 12)
        for fam in ("F1", "F2"):
            for m in ("A", "C0", "C1"):
                self.assertEqual(sum(1 for r, f, _, x in sched if f == fam and x == m), 2)
        self.assertEqual(sched[:3], [(1, "F1", "L3", "A"), (1, "F1", "L3", "C0"), (1, "F1", "L3", "C1")])
        self.assertEqual(sched[6:9], [(2, "F2", "L4", "A"), (2, "F2", "L4", "C0"), (2, "F2", "L4", "C1")])
        self.assertEqual(len(run.compare_schedule({"F1": None, "F2": "L2"})), 6)

    def test_stage_caps(self):
        with tempfile.TemporaryDirectory() as folder:
            backend = lambda p, d: ({"api_usd": 0.002}, "{}")
            session = run.Session(Path(folder), backend, run.STAGE_CAPS["screen"])
            session.begin("w")
            for _ in range(run.STAGE_CAPS["screen"]["calls"]):
                session("direct", "x", "N")
            with self.assertRaises(run.GlobalStop):
                session("direct", "x", "N")
            session = run.Session(Path(folder), backend, run.STAGE_CAPS["screen"])
            session.begin("v")
            with self.assertRaises(run.RunInvalid):
                session("direct", "x" * (run.PROMPT_CHAR_LIMIT + 1), "N")


class ResumeTests(unittest.TestCase):
    def _fake_run(self, statuses, overage):
        events = [{"type": "rate_limit_event", "rate_limit_info": {
            "status": statuses, "isUsingOverage": overage, "overageStatus": "allowed"}},
            {"type": "system", "subtype": "init", "model": run.MODEL, "claude_code_version": run.EXPECTED_CLI_VERSION,
             "permissionMode": "dontAsk", "mcp_servers": []},
            {"type": "result", "subtype": "success", "is_error": False, "result": "{}",
             "modelUsage": {run.MODEL: {"inputTokens": 10, "outputTokens": 10}}}]
        stdout = "\n".join(json.dumps(e) for e in events)
        return lambda *a, **k: type("P", (), {"stdout": stdout, "stderr": "", "returncode": 0})()

    def test_rejected_with_overage_continues(self):
        original = run.subprocess.run
        try:
            with tempfile.TemporaryDirectory() as folder:
                run.subprocess.run = self._fake_run("rejected", True)
                record, text = run.live_backend("x", Path(folder))
                self.assertTrue(record["rejected_with_overage"])
                run.subprocess.run = self._fake_run("rejected", False)
                with self.assertRaises(run.GlobalStop):
                    run.live_backend("x", Path(folder))
        finally:
            run.subprocess.run = original

    def test_resume_compare_from_stopped_stage1(self):
        out = run.execute("dry")
        try:
            progress = json.loads((out / "progress.json").read_text(encoding="utf-8"))
            for path in (out / "compare").glob("*/*/*"):
                path.unlink()
            import shutil
            shutil.rmtree(out / "compare")
            del progress["stages"]["compare"]
            progress.update(stop="screen:usage_limit:['rejected']", selection=None)
            run.dump(out / "progress.json", progress)
            run.resume_compare(out, mode="dry")
            progress = json.loads((out / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual(progress["selection"]["chosen"], {"F1": "L3", "F2": "L3"})
            self.assertEqual(len(progress["stages"]["compare"]["runs"]), 12)
            self.assertEqual(progress["resume"]["previous_stop"], "screen:usage_limit:['rejected']")
            with self.assertRaises(SystemExit):
                run.resume_compare(out, mode="dry")
        finally:
            import shutil
            shutil.rmtree(out.parent)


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
        self.assertAlmostEqual(info["api_usd"], (1000 * 0.10 + 2000 * 0.50 + 3000 * 0.01 + 4000 * 0.20) / 1e6)
        lines[1]["message"]["content"].append({"type": "tool_use", "name": "Bash"})
        self.assertEqual(run.parse_stream("\n".join(json.dumps(x) for x in lines))["tool_uses"], 1)


if __name__ == "__main__":
    unittest.main()
