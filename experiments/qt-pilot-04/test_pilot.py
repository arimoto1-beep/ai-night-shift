"""予備実験 QT-P04 の試験。モデルも Docker も使わない。"""

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import design
import evaluate
import methods
import run

HERE = Path(__file__).resolve().parent
P03 = HERE.parent / "qt-pilot-03"


def inst():
    return design.instances()[run.INSTANCE]


def load_p03_methods():
    spec = importlib.util.spec_from_file_location("p03_methods", P03 / "methods.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mock_run(method, folder, backend=None):
    session = run.Session(Path(folder), backend or run.mock_backend_for(run.INSTANCE))
    session.begin(f"x-{method}")
    result = methods.run_method(method, inst()["public"], session)
    return result, session


def node(trace, nid):
    return [n for n in trace["nodes"] if n["id"] == nid][-1]


class TaskTests(unittest.TestCase):
    def test_same_task_as_qt_p03(self):
        old = json.loads((P03 / "tasks.json").read_text(encoding="utf-8"))["instances"][run.INSTANCE]
        self.assertEqual(inst(), old)
        self.assertEqual(design.make_instance(*design.COMPARE_TASK)["public"], old["public"])
        self.assertEqual(list(design.instances()), [run.INSTANCE])

    def test_public_carries_no_answer_and_grader_works(self):
        i = inst()
        self.assertEqual(set(i["public"]), {"id", "title", "purpose", "data", "requirements", "output_spec"})
        self.assertTrue(design.grade(i["id"], json.dumps(i["answer"]))["all_correct"])
        self.assertEqual(design.grade(i["id"], "回答できません")["requirement_rate"], 0)


class RuleTests(unittest.TestCase):
    def test_t_rule(self):
        q = methods.QUESTIONS
        yes = {k: True for k in q}
        self.assertEqual(methods.t_rule(yes), "execute")
        self.assertEqual(methods.t_rule(dict(yes, q_capacity=False)), "range_split")
        for k in q[:3]:
            self.assertEqual(methods.t_rule(dict(yes, **{k: False})), "split")
            self.assertEqual(methods.t_rule(dict(yes, **{k: False, "q_capacity": False})), "split")

    def test_answer_value(self):
        for v, want in (("yes", True), ("No", False), ({"answer": "はい"}, True), (False, False), ("maybe", None),
                        ({"reason": "x"}, None)):
            self.assertEqual(methods.answer_value(v), want, v)

    def test_t_checker(self):
        task = inst()["public"]
        root = methods._root(task)
        solver = methods.Solver(task, None, {"nodes": []}, True, True)
        check = solver._checker(root, None)
        ans = lambda cap: {q: {"answer": "no" if q == "q_capacity" and not cap else "yes"} for q in methods.QUESTIONS}
        self.assertEqual(check({"answers": ans(True), "children": []}), [])
        self.assertTrue(check({"answers": ans(False), "children": []}))      # 範囲分割なのに子がない
        self.assertTrue(check({"answers": {"q_input": "yes"}, "children": []}))  # 答えが足りない
        self.assertTrue(solver._checker(root, ["指摘"])({"answers": ans(True), "children": []}))  # 強制分割
        child = {"id": "C1", "goal": "g", "output": "o", "requirement_ids": root["req_ids"], "data_ids": ["D1"],
                 "depends_on": [], "input_ids": ["N.C9"]}
        two = [child, dict(child, id="C2", input_ids=[])]
        self.assertTrue(any("input_ids" in e for e in check({"answers": ans(False), "children": two})))
        two[0]["input_ids"] = []
        self.assertEqual(check({"answers": ans(False), "children": two}), [])


class MethodTests(unittest.TestCase):
    def test_all_conditions_reach_final_with_mock(self):
        with tempfile.TemporaryDirectory() as folder:
            for method in run.ORDER + ("A",):
                result, _ = mock_run(method, Path(folder) / method)
                self.assertIsNone(result["failure"], method)
                self.assertTrue(design.grade(run.INSTANCE, result["final_text"])["all_correct"], method)
            self.assertEqual(mock_run("A", Path(folder) / "single")[0]["calls"], 1)

    def test_t_rule_drives_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            trace = mock_run("CT", folder)[0]["trace"]
        self.assertEqual((node(trace, "N")["rule"], node(trace, "N")["split_kind"]), ("split", "normal"))
        self.assertEqual((node(trace, "N.C1")["rule"], node(trace, "N.C1")["split_kind"]), ("range_split", "range"))
        self.assertEqual(node(trace, "N.C1.C1")["decision"], "execute")
        self.assertEqual(node(trace, "N.C2")["split_kind"], "forced")  # 検証に2回不合格→強制分割
        stats = methods.question_stats(trace)
        self.assertEqual(stats["rules"]["range_split"], 1)
        self.assertEqual(stats["many_items_simple_range_split"], 1)
        tree = methods.tree_stats(trace)
        self.assertEqual((tree["range_splits"], tree["forced_splits"], tree["normal_splits"]), (1, 1, 1))

    def test_s_attaches_source_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            got = {m: mock_run(m, Path(folder) / m)[0]["trace"] for m in run.ORDER}
        last = inst()["public"]["data"][-1]["id"]
        # 模擬の判断担当は N.C2 に最後の表を指定しない。N.C2 は N.C1（全表から作成）の成果物を受け取る
        self.assertNotIn(last, node(got["CT"], "N.C2")["data_ids"])
        self.assertEqual(node(got["CT"], "N.C2")["data_added"], [])
        self.assertEqual(node(got["CTS"], "N.C2")["data_added"], [last])
        self.assertIn(last, node(got["CTS"], "N.C2")["data_ids"])
        self.assertGreater(node(got["CTS"], "N.C2")["data_added_chars"], 0)
        self.assertEqual(node(got["CTS"], "N.C1")["data_added"], [])  # 先行成果物を受け取らない子には加えない
        self.assertEqual(methods.handover_stats(got["CT"])["data_added_tables"], 0)
        self.assertGreater(methods.handover_stats(got["CTS"])["data_added_tables"], 0)
        for m in run.ORDER:  # 受け渡し自体は CT と同じ（すべて引き継ぐ）
            self.assertEqual(node(got[m], "N.C2")["inputs_received"], ["N.C1"], m)

    def test_ct_prompts_match_qt_p03(self):
        p03 = load_p03_methods()
        task = inst()["public"]
        root = methods._root(task)
        sub = {"id": "N.C2", "goal": "g", "output": "o", "final": False, "req_ids": ["R2"], "data_ids": ["D4"],
               "inputs": {"N.C1（前）": "{}"}, "input_data": {"N.C1（前）": ["D4"]}}
        fb = {"output": "{}", "problems": ["指摘"]}
        for n in (root, sub):
            self.assertEqual(methods.decide_prompt_t(task, n), p03.decide_prompt_t(task, n))
            self.assertEqual(methods.decide_prompt_t(task, n, ["x"]), p03.decide_prompt_t(task, n, ["x"]))
            self.assertEqual(methods.execute_prompt(task, n), p03.execute_prompt(task, n))
            self.assertEqual(methods.execute_prompt(task, n, fb), p03.execute_prompt(task, n, fb))
            self.assertEqual(methods.verify_prompt(task, n, "{}"), p03.verify_prompt(task, n, "{}"))
            self.assertEqual(methods.integrate_prompt(task, n, {"a": "b"}), p03.integrate_prompt(task, n, {"a": "b"}))

    def test_s_rules_only_for_non_final_outputs(self):
        task = inst()["public"]
        root = methods._root(task)
        sub = {"id": "N.C2", "goal": "g", "output": "o", "final": False, "req_ids": ["R2"], "data_ids": ["D4"],
               "inputs": {}, "input_data": {}}
        rules = methods.CONCISE_RULES
        # 最終成果物の形式は題材が決めるため、ルートの実行・統合の指示は CT と同じ
        self.assertEqual(methods.execute_prompt(task, root, concise=True), methods.execute_prompt(task, root))
        self.assertEqual(methods.integrate_prompt(task, root, {"a": "b"}, concise=True),
                         methods.integrate_prompt(task, root, {"a": "b"}))
        self.assertIn(rules, methods.execute_prompt(task, sub, concise=True))
        self.assertIn(rules, methods.integrate_prompt(task, sub, {"a": "b"}, concise=True))
        self.assertNotIn(rules, methods.execute_prompt(task, sub))
        for n in (root, sub):  # 判断担当は子作業の output を決めるので、ルートでも規則を示す
            d = methods.decide_prompt_t(task, n, concise=True)
            self.assertIn(rules, d)
            self.assertIn("自動で追加されます", d)
            self.assertNotIn(rules, methods.decide_prompt_t(task, n))
        for key in ("写さない", "で参照する", "例外側", "省略しない"):
            self.assertIn(key, rules)

    def test_invalid_run_keeps_partial_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            mock = run.mock_backend_for(run.INSTANCE)

            def backend(prompt, call_dir):
                if call_dir.name.startswith("004-"):
                    raise run.RunInvalid("cli_error")
                return mock(prompt, call_dir)
            session = run.Session(Path(folder), backend)
            session.begin("inv")
            result = {}
            with self.assertRaises(run.RunInvalid):
                methods.run_method("CTS", inst()["public"], session, result)
            self.assertEqual([n["id"] for n in result["trace"]["nodes"]], ["N", "N.C1", "N.C1.C1"])  # 4回目は範囲分割した N.C1 の子の実行

    def test_call_limit(self):
        original, methods.LIMITS = methods.LIMITS, dict(methods.LIMITS, CT=5)
        try:
            with tempfile.TemporaryDirectory() as folder:
                result, _ = mock_run("CT", folder)
        finally:
            methods.LIMITS = original
        self.assertEqual(result["calls"], 5)
        self.assertIsNone(result["final_text"])
        self.assertTrue(result["failure"].startswith("call_limit"))


class TransportTests(unittest.TestCase):
    def test_stdin_command(self):
        args = run.cli_args()
        self.assertEqual(args[:2], ["-p", "--model"])  # 指示は引数に含めない
        for flag in ("--restricted", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, args)
        for flag, value in (("--tools", ""), ("--permission-mode", "dontAsk"), ("--max-turns", "1"),
                            ("--model", run.MODEL), ("--mcp-config", '{"mcpServers":{}}'),
                            ("--max-budget-usd", run.CLI_BUDGET_USD)):
            self.assertEqual(args[args.index(flag) + 1], value)
        base = run.docker_base("n", stdin=True)
        self.assertEqual(base[:4], ["docker", "run", "--rm", "-i"])
        for flag in ("--read-only", "--cap-drop", "no-new-privileges"):
            self.assertIn(flag, base)
        self.assertNotIn("-i", run.docker_base("n"))

    def _fake(self, statuses="allowed", overage=False, tools=None, seen=None):
        events = [{"type": "rate_limit_event", "rate_limit_info": {
            "status": statuses, "isUsingOverage": overage, "overageStatus": "allowed",
            "unifiedWindows": {"five_hour": {"utilization": 0.5, "resetsAt": 100},
                               "seven_day": {"utilization": 0.3, "resetsAt": 200}}}},
            {"type": "system", "subtype": "init", "model": run.MODEL, "claude_code_version": run.EXPECTED_CLI_VERSION,
             "permissionMode": "dontAsk", "mcp_servers": [], "tools": tools or []},
            {"type": "result", "subtype": "success", "is_error": False, "result": "{}",
             "modelUsage": {run.MODEL: {"inputTokens": 10, "outputTokens": 10}}}]
        stdout = "\n".join(json.dumps(e) for e in events)

        def fake(cmd, **kwargs):
            if seen is not None:
                seen.update(cmd=cmd, input=kwargs.get("input"))
            return type("P", (), {"stdout": stdout, "stderr": "", "returncode": 0})()
        return fake

    def test_live_backend_uses_stdin_and_keeps_stops(self):
        original = run.subprocess.run
        try:
            with tempfile.TemporaryDirectory() as folder:
                seen = {}
                run.subprocess.run = self._fake(seen=seen)
                record, _ = run.live_backend("指示の本文", Path(folder))
                self.assertEqual(seen["input"], "指示の本文")
                self.assertNotIn("指示の本文", " ".join(seen["cmd"]))
                self.assertEqual(record["windows"]["five_hour"], {"utilization": 0.5, "resets_at": 100})
                run.subprocess.run = self._fake("rejected", True)
                self.assertTrue(run.live_backend("x", Path(folder))[0]["rejected_with_overage"])
                for fake in (self._fake("rejected", False), self._fake(tools=["Bash"])):
                    run.subprocess.run = fake
                    with self.assertRaises(run.GlobalStop):
                        run.live_backend("x", Path(folder))
        finally:
            run.subprocess.run = original

    def test_prompt_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            session = run.Session(Path(folder), lambda p, d: ({"api_usd": 0.001}, "{}"))
            session.begin("w")
            session("direct", "x" * (run.OLD_PROMPT_CHAR_LIMIT + 1), "N")
            self.assertTrue(session.run_calls[-1]["over_old_limit"])
            with self.assertRaises(run.RunInvalid):
                session("direct", "x" * (run.PROMPT_CHAR_LIMIT + 1), "N")
            self.assertEqual(run.prompt_stats(session.run_calls)["over_old_limit"], 1)


class WindowTests(unittest.TestCase):
    def test_pause_at_80_percent_and_wait_is_separate(self):
        clock = [1000.0]
        slept = []
        util = iter([0.5, 0.85, 0.1, 0.9])

        def backend(prompt, call_dir):
            return {"api_usd": 0.001, "windows": {"five_hour": {"utilization": next(util),
                                                               "resets_at": clock[0] + 600}}}, "{}"
        with tempfile.TemporaryDirectory() as folder:
            session = run.Session(Path(folder), backend, sleep=slept.append, clock=lambda: clock[0])
            session.begin("w")
            session("direct", "x", "N")
            self.assertEqual(slept, [])
            session("direct", "x", "N")      # 0.85 → 次の呼び出しの前に待つ
            session("direct", "x", "N")
            self.assertEqual(slept, [600 + run.WINDOW_MARGIN])
            self.assertEqual(len(session.waits), 1)
            self.assertEqual(session.waits[0]["utilization"], 0.85)
            session("direct", "x", "N")      # 0.9 → 待機の合計の上限を超えるなら止める
            original, run.MAX_TOTAL_WAIT = run.MAX_TOTAL_WAIT, 10
            try:
                with self.assertRaises(run.GlobalStop):
                    session("direct", "x", "N")
            finally:
                run.MAX_TOTAL_WAIT = original

    def test_unknown_reset_waits_fixed_time(self):
        slept = []
        with tempfile.TemporaryDirectory() as folder:
            backend = lambda p, d: ({"api_usd": 0.0, "windows": {"five_hour": {"utilization": 0.95,
                                                                               "resets_at": None}}}, "{}")
            session = run.Session(Path(folder), backend, sleep=slept.append)
            session.begin("w")
            session("direct", "x", "N")
            session("direct", "x", "N")
        self.assertEqual(slept, [run.WINDOW_UNKNOWN_WAIT])


class EvaluateTests(unittest.TestCase):
    def test_leading_id_and_scoped_sets(self):
        i = inst()
        a = i["answer"]
        sales = sorted(a["invalid_sales"])
        all_sales = sorted(r[0] for r in i["data"]["sales"])
        # 前半だけを担当した子: 範囲内の販売IDに言及し、その中の無効なものを「ID: 理由」の形で挙げる
        half = all_sales[:len(all_sales) // 2]
        in_scope = [s for s in sales if s in half]
        child = json.dumps({"result": {"checked": [f"{s}: 確認済み" for s in half],
                                       "invalid_sales": [f"{s}: 理由" for s in in_scope]}, "notes": ""},
                           ensure_ascii=False)
        e = evaluate.node_eval(i, {"output": child, "req_ids": ["R1"]}, design.load_data(i))
        self.assertEqual(e["counts"]["正"], 1)
        self.assertEqual(e["counts_full_comparison"]["誤"], 1)
        self.assertEqual(e["sets"]["invalid_sales"]["missed_in_scope"], 0)
        self.assertEqual(e["sets"]["invalid_sales"]["missed_full"], len(sales) - len(in_scope))
        # 範囲内の見落としは誤り
        child = json.dumps({"result": {"checked": half, "invalid_sales": in_scope[1:]}}, ensure_ascii=False)
        e = evaluate.node_eval(i, {"output": child, "req_ids": ["R1"]}, design.load_data(i))
        self.assertEqual(e["wrong"], ["invalid_sales"])

    def test_valid_list_complement_uses_full_scope(self):
        i = inst()
        a = i["answer"]
        valid = [r[0] for r in i["data"]["returns"] if r[0] not in a["invalid_returns"]][1:]
        e = evaluate.node_eval(i, {"output": json.dumps({"result": {"valid_returns": valid}}), "req_ids": ["R2"]},
                               design.load_data(i))
        self.assertEqual(e["wrong"], ["invalid_returns"])
        self.assertTrue(e["sets"]["invalid_returns"]["derived_from_valid"])

    def test_copied_rows_and_sales_amount(self):
        i = inst()
        s1, s2 = i["data"]["sales"][:2]
        r1 = i["data"]["returns"][0]
        out = {"valid_sales": [{"販売ID": s1[0], "販売日": s1[1], "コード": s1[2], "数量": int(s1[3])},
                               [s2[0], s2[1], s2[2]]],
               "returns": [{"返品ID": r1[0], "販売ID": r1[1], "数量": int(r1[3])}],
               "invalid_sales": [s1[0]], "price": {s2[0]: 100}}
        self.assertEqual(evaluate.copied_rows(out, i), {s1[0], s2[0], r1[0]})
        self.assertEqual(evaluate.copied_rows({"invalid_sales": [s1[0], s2[0]]}, i), set())
        code = list(i["answer"]["items"])[0]
        facts, _ = evaluate.extract_f1({code: {"sales_amount": 1}}, set(i["answer"]["items"]))
        self.assertNotIn(f"items.{code}.revenue", facts)
        e = evaluate.node_eval(i, {"output": '{"result": {"invalid_sales": []}}}', "req_ids": ["R1"]},
                               design.load_data(i))
        self.assertTrue(e["json_invalid"])

    def test_f1_integrator_classes(self):
        i = inst()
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


class DryRunTests(unittest.TestCase):
    def test_dry_run_and_summary(self):
        out = run.execute("dry")
        try:
            progress = json.loads((out / "progress.json").read_text(encoding="utf-8"))
            self.assertEqual([r["run_id"] for r in progress["runs"]],
                             ["r1-CT", "r1-CTS", "r2-CTS", "r2-CT", "r3-CT", "r3-CTS"])
            self.assertIsNone(progress["stop"])
            summary = run.summarize(out)
            self.assertEqual([g["method"] for g in summary["groups"]], list(run.ORDER))
            self.assertTrue(all(g["all_correct"] == 3 for g in summary["groups"]))
            row = next(r for r in summary["runs"] if r["method"] == "CTS")
            self.assertIn("questions", row)
            self.assertGreater(row["handover"]["data_added_tables"], 0)
            self.assertIn("integrator", row["intermediate"])
            self.assertIn("copied_rows", row["intermediate"])
            split = row["output_tokens"]
            self.assertEqual(split["output"], split["thinking"] + split["visible"])
            self.assertGreater(split["thinking"], 0)
            self.assertIn("output_tokens", row["prompts"]["by_role"]["verify"])
            group = next(g for g in summary["groups"] if g["method"] == "CTS")
            for key in ("thinking_tokens", "visible_output_tokens", "copied_rows", "data_added_chars"):
                self.assertIn(key, group)
        finally:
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
        self.assertEqual(run.prompt_tokens(info), 8000)
        lines[1]["message"]["content"].append({"type": "tool_use", "name": "Bash"})
        self.assertEqual(run.parse_stream("\n".join(json.dumps(x) for x in lines))["tool_uses"], 1)


if __name__ == "__main__":
    unittest.main()
