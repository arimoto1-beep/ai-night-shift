"""予備実験 QT-P07 の試験。モデルも Docker も使わない。"""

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
P04 = HERE.parent / "qt-pilot-04"
P05 = HERE.parent / "qt-pilot-05"
TASK_WORDS = ("販売", "返品", "価格", "単価", "在庫", "商品", "入荷", "発注", "売上")


def inst():
    return design.instances()[run.INSTANCE]


def load_p04_methods():
    spec = importlib.util.spec_from_file_location("p05_methods", P05 / "methods.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mock_run(method, folder, backend=None):
    session = run.Session(Path(folder), backend or run.mock_backend_for(run.INSTANCE))
    session.begin(f"x-{method}", method if method in run.EFFORTS else None)
    result = methods.run_method(method, inst()["public"], session)
    return result, session


def node(trace, nid):
    return [n for n in trace["nodes"] if n["id"] == nid][-1]


class TaskTests(unittest.TestCase):
    def test_same_task_as_qt_p03_and_p04(self):
        old = json.loads((P03 / "tasks.json").read_text(encoding="utf-8"))["instances"][run.INSTANCE]
        self.assertEqual(inst(), old)
        p04 = json.loads((P04 / "tasks.json").read_text(encoding="utf-8"))["instances"][run.INSTANCE]
        self.assertEqual(inst(), p04)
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

    def test_cr_tree_uses_responsibility_contracts(self):
        with tempfile.TemporaryDirectory() as folder:
            result, session = mock_run("CR", folder)
            trace = result["trace"]
            root = node(trace, "N")
            self.assertTrue(root["plan"]["integration"])          # 根の分割で統合の段階に振り分けた要件
            self.assertIsNone(root.get("done_when"))
            self.assertEqual(node(trace, "N.C1")["done_when"], ["前半の条件"])
            self.assertEqual({c["effort_requested"] for c in session.run_calls}, {"medium"})
            prompts = {d.name: (d / "prompt.txt").read_text(encoding="utf-8")
                       for d in Path(folder).rglob("*-verify-*") if d.is_dir()}
        self.assertTrue(prompts)
        for name, text in prompts.items():  # 根の検証は V0（現行）、子作業の検証は完了条件の指示
            if name.endswith("-verify-N"):
                self.assertIn("この仕事の要件と成果物の指定を満たしているか", text)
            else:
                self.assertIn("この仕事の完了条件・出力の指定・共通の制約を満たしているか", text)

    def test_ct_and_cr_same_mock_tree_different_decide_prompts(self):
        with tempfile.TemporaryDirectory() as folder:
            ct = mock_run("CT", Path(folder) / "ct")[1].run_calls
            cr = mock_run("CR", Path(folder) / "cr")[1].run_calls
        self.assertEqual([(c["role"], c["node"]) for c in ct], [(c["role"], c["node"]) for c in cr])
        self.assertNotEqual([c["prompt_sha256"] for c in ct if c["role"] == "decide"],
                            [c["prompt_sha256"] for c in cr if c["role"] == "decide"])

    def test_cr_added_text_has_no_task_words(self):
        task = inst()["public"]
        verify_head = methods.verify_prompt_r(task, {"id": "N.C1", "goal": "g", "output": "o", "done_when": ["k"],
                                                     "final": False, "req_ids": [], "data_ids": [], "inputs": {}},
                                              "{}").split("===== 検証する仕事 =====")[0]
        heads = "\n".join(l for l in methods._contract_r(task, {
            "id": "N.C1", "goal": "g", "output": "o", "done_when": ["k"], "final": False, "req_ids": ["R1"],
            "common_ids": ["R2"], "integration": {"R3": "x"}, "data_ids": [], "inputs": {}}).splitlines()
            if l.startswith("## ") and l != "## 全体の仕事の目的")
        for text in (methods.R_SPLIT_RULES, methods.R_CHILD_EXAMPLE, verify_head, heads):
            for w in TASK_WORDS:
                self.assertNotIn(w, text)

    def test_check_steps_r(self):
        good = {"children": [{"id": "C1", "goal": "g", "output": "o", "requirement_ids": ["R1"], "data_ids": ["D1"],
                              "depends_on": [], "done_when": ["k"]},
                             {"id": "C2", "goal": "g", "output": "o", "requirement_ids": [], "data_ids": ["D1"],
                              "depends_on": ["C1"], "done_when": ["k"]}],
                "integration": [{"requirement_id": "R2", "reason": "r"}], "common": ["R3"]}
        reqs = ["R1", "R2", "R3"]
        self.assertEqual(methods.check_steps_r(good, reqs, ["D1"], (2, 5)), [])
        self.assertTrue(any("R3" in e for e in methods.check_steps_r(dict(good, common=[]), reqs, ["D1"], (2, 5))))
        no_done = json.loads(json.dumps(good))
        no_done["children"][0]["done_when"] = []
        self.assertTrue(any("done_when" in e for e in methods.check_steps_r(no_done, reqs, ["D1"], (2, 5))))
        self.assertTrue(methods.check_steps_r(dict(good, integration=[{"requirement_id": "R9"}]), reqs, ["D1"], (2, 5)))
        inherited = dict(good, common=["R3", "R7"])  # 親から受け継いだ共通の制約 R7 は挙げてもよい
        texts = dict(good, common=["R3", "数値はすべて整数で扱う。"])  # 文の制約も受け付ける（2026-12-11 の修正）
        self.assertEqual(methods.check_steps_r(texts, reqs, ["D1"], (2, 5)), [])
        self.assertTrue(methods.check_steps_r(dict(good, common=["R3", "R9"]), reqs, ["D1"], (2, 5)))
        self.assertTrue(any("R3" in e for e in methods.check_steps_r(dict(good, common=["文だけ"]), reqs, ["D1"], (2, 5))))
        node_text = methods._contract_r(inst()["public"], {"id": "N.C1", "goal": "g", "output": "o", "done_when": ["k"],
                                                           "final": False, "req_ids": [], "common_ids": ["R3"],
                                                           "common_texts": ["数値はすべて整数で扱う。"],
                                                           "data_ids": [], "inputs": {}})
        self.assertIn("- 数値はすべて整数で扱う。", node_text)
        self.assertEqual(methods.check_steps_r(inherited, reqs, ["D1"], (2, 5), ["R7"]), [])

    def test_effort_for(self):
        for method in ("CT", "CR"):
            for role in ("decide", "decide_repair", "execute", "verify", "integrate"):
                self.assertEqual(run.effort_for(method, role), "medium")

    def test_ct_prompts_match_qt_p05(self):
        p03 = load_p04_methods()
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

    def test_invalid_run_keeps_partial_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            mock = run.mock_backend_for(run.INSTANCE)

            def backend(prompt, call_dir, effort):
                if call_dir.name.startswith("004-"):
                    raise run.RunInvalid("cli_error")
                return mock(prompt, call_dir, effort)
            session = run.Session(Path(folder), backend)
            session.begin("inv")
            result = {}
            with self.assertRaises(run.RunInvalid):
                methods.run_method("CT", inst()["public"], session, result)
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
        self.assertEqual(args[args.index("--effort") + 1], "medium")
        self.assertEqual(run.cli_args("low")[run.cli_args("low").index("--effort") + 1], "low")
        self.assertEqual(args[args.index("--debug-file") + 1], "/dev/stderr")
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

    DEBUG = ("2026-12-11T00:00:00.000Z [DEBUG] [API REQUEST] /v1/messages x-client-request-id=a source=sdk\n"
             "2026-12-11T00:00:00.001Z [DEBUG] OAuth refresh ok token: [REDACTED]\n")

    def _fake(self, statuses="allowed", overage=False, tools=None, seen=None, stderr=DEBUG):
        events = [{"type": "rate_limit_event", "rate_limit_info": {
            "status": statuses, "isUsingOverage": overage, "overageStatus": "allowed",
            "unifiedWindows": {"five_hour": {"utilization": 0.5, "resetsAt": 100},
                               "seven_day": {"utilization": 0.3, "resetsAt": 200}}}},
            {"type": "system", "subtype": "init", "model": run.MODEL, "claude_code_version": run.EXPECTED_CLI_VERSION,
             "permissionMode": "dontAsk", "mcp_servers": [], "tools": tools or [], "per_turn_effort_active": True},
            {"type": "result", "subtype": "success", "is_error": False, "result": "{}",
             "modelUsage": {run.MODEL: {"inputTokens": 10, "outputTokens": 10}}}]
        stdout = "\n".join(json.dumps(e) for e in events)

        def fake(cmd, **kwargs):
            if seen is not None:
                seen.update(cmd=cmd, input=kwargs.get("input"))
            return type("P", (), {"stdout": stdout, "stderr": stderr, "returncode": 0})()
        return fake

    def test_live_backend_uses_stdin_and_keeps_stops(self):
        original = run.subprocess.run
        try:
            with tempfile.TemporaryDirectory() as folder:
                seen = {}
                run.subprocess.run = self._fake(seen=seen)
                record, _ = run.live_backend("指示の本文", Path(folder), "low")
                self.assertEqual(seen["input"], "指示の本文")
                self.assertNotIn("指示の本文", " ".join(seen["cmd"]))
                self.assertEqual(seen["cmd"][seen["cmd"].index("--effort") + 1], "low")
                self.assertEqual((record["effort_argument"], record["api_requests"], record["effort_rejected"],
                                  record["per_turn_effort_active"]), ("low", 1, False, True))
                # debug ログは effort と API リクエストの行だけを保存し、ほかの行は保存しない
                kept = (Path(folder) / "debug_effort.txt").read_text(encoding="utf-8")
                self.assertIn("[API REQUEST]", kept)
                self.assertNotIn("OAuth", kept)
                self.assertNotIn("OAuth", (Path(folder) / "stderr.txt").read_text(encoding="utf-8"))
                rejected = self.DEBUG + ("2026-12-11T00:00:01.000Z [DEBUG] [effort] model claude-haiku-5-5 "
                                         "rejected output_config.effort; latching unsupported and retrying without it.\n")
                for fake in (self._fake(stderr=rejected), self._fake(stderr="")):
                    run.subprocess.run = fake
                    with self.assertRaises(run.GlobalStop):
                        run.live_backend("x", Path(folder), "low")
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
            session = run.Session(Path(folder), lambda p, d, e: ({"api_usd": 0.001}, "{}"))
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

        def backend(prompt, call_dir, effort):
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
            backend = lambda p, d, e: ({"api_usd": 0.0, "windows": {"five_hour": {"utilization": 0.95,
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
            self.assertIsNone(progress["stop"])
            self.assertNotIn("stage1", progress)
            self.assertEqual([r["run_id"] for r in progress["runs"]],
                             ["r1-CT", "r1-CR", "r2-CR", "r2-CT", "r3-CT", "r3-CR", "r4-CR", "r4-CT"])
            summary = run.summarize(out)
            self.assertEqual([g["method"] for g in summary["groups"]], list(run.ORDER))
            self.assertTrue(all(g["all_correct"] == 4 for g in summary["groups"]))
            q = summary["qt_p07"]
            self.assertEqual(set(q["groups"]), {"CT", "CR"})
            self.assertGreater(q["groups"]["CR"]["moved_to_integration"], 0)
            self.assertEqual(q["groups"]["CT"]["moved_to_integration"], 0)
            self.assertEqual(q["groups"]["CR"]["id_coverage_failures"], 0)
            self.assertIsNone(q["improvement"]["improvement"])  # 判定の記録がそろうまで改善は判定しない
            fails = [v for v in q["per_run"]["r1-CR"]["verification_detail"] if not v["pass"]]
            self.assertTrue(fails[-1]["rework"]["forced_split"] and fails[-1]["large"])
            self.assertFalse(fails[0]["large"])  # 実行の1回目の不合格は再実行だけ
        finally:
            shutil.rmtree(out.parent)


class Stage0Tests(unittest.TestCase):
    def test_stage0_labels_cover_all_failures(self):
        import stage0
        if not all(p.exists() for p in stage0.SOURCES.values()):
            self.skipTest("既存の生ログがない")
        keys = {f["key"] for f in stage0.failures()}
        labels = json.loads(stage0.LABELS.read_text(encoding="utf-8"))
        labels.pop("_note")
        self.assertEqual(len(keys), 49)
        self.assertEqual(set(labels), keys)
        self.assertTrue(all(v["class"] in stage0.CLASSES for v in labels.values()))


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
        self.assertIsNone(info["per_turn_effort_active"])
        self.assertFalse(info["per_turn_effort_changed"])
        lines.insert(1, {"type": "system", "subtype": "per_turn_effort_changed", "per_turn_effort_active": False})
        self.assertTrue(run.parse_stream("\n".join(json.dumps(x) for x in lines))["per_turn_effort_changed"])

    def test_split_stderr(self):
        err = ("plain error line\n"
               "2026-12-11T00:00:00.000Z [DEBUG] [API REQUEST] /v1/messages x-client-request-id=a source=sdk\n"
               "2026-12-11T00:00:00.000Z [DEBUG] [API REQUEST] /v1/messages x-client-request-id=b source=sdk\n"
               "2026-12-11T00:00:00.001Z [ERROR] Failed to fetch oauth profile from OAuth token: [REDACTED]\n"
               "2026-12-11T00:00:00.002Z [DEBUG] [effort] model m rejected output_config.effort; latching\n"
               "2026-12-11T00:00:00.003Z [DEBUG] effort note sk-ant-abc123\n")
        other, kept, ev = run.split_stderr(err)
        self.assertEqual(other, "plain error line")
        self.assertEqual((ev["debug_lines"], ev["api_requests"], ev["effort_rejected"]), (5, 2, True))
        self.assertEqual(len(kept), 4)
        self.assertFalse(any("oauth" in k.lower() for k in kept))
        self.assertFalse(any("sk-ant" in k for k in kept))


if __name__ == "__main__":
    unittest.main()
