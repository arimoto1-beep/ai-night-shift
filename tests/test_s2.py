import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import cli, fsutil
from ai_night_shift.ai import FakeAdapter, Result
from ai_night_shift.backlog import Backlog
from ai_night_shift.inbox import Inbox
from ai_night_shift.ledger import BudgetStop, DEFAULT_POLICY, Ledger
from ai_night_shift.organize import Organizer, fragments
from ai_night_shift.prompts import extract_json


def J(o):
    return json.dumps(o, ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.box = Inbox(self.data)
        self.bl = Backlog(self.data)
        self.policy = dict(DEFAULT_POLICY)
        fsutil.FAULT = None
        self.addCleanup(setattr, fsutil, "FAULT", None)

    def add(self, text):
        return self.box.add(text.encode())["id"]

    def org(self, responses, **pol):
        self.adapter = FakeAdapter(responses)
        self.policy.update(pol)
        return Organizer(self.box, self.bl, Ledger(self.data), self.policy, self.adapter, run_id="r1")

    def simple(self, eid, n=None, **extra):
        """原文 eid の全断片を要求にする1件の create。"""
        fr = fragments(eid, self.box.get(eid)[1].decode())
        it = {"ref": "n1", "action": "create", "title": "題名", "purpose": "目的", "kind": "develop",
              "criteria": [{"text": f["text"], "fragments": [f["id"]]} for f in fr], "depends_on": [], "relates_to": [], "questions": []}
        it.update(extra)
        return it


class Flow(Base):
    def test_fragments(self):
        fr = fragments("E", "家計簿を作りたい。毎日つけたい！\n\n  スマホで見たい")
        self.assertEqual([f["text"] for f in fr], ["家計簿を作りたい。", "毎日つけたい！", "スマホで見たい"])
        self.assertTrue(all(f["cue"] for f in fr))

    def test_organize_end_to_end(self):
        e1 = self.add("家計簿を作りたい。スマホで見たい")
        e2 = self.add("写真を整理したい")
        resp = J({"items": [self.simple(e1), {**self.simple(e2), "ref": "n2", "title": "写真", "depends_on": ["n1"]}], "dispositions": []})
        o = self.org([resp])
        made = o.run()
        self.assertEqual(len(made), 2)
        t1, t2 = self.bl.get_item("T001"), self.bl.get_item("T002")
        self.assertEqual(t2["depends_on"], ["T001"])
        self.assertEqual(t1["state"], "ready")
        self.assertEqual(t1["criteria"][0]["fragments"][0]["text"], "家計簿を作りたい。")   # 原文との対応は Python が断片から作る
        self.assertEqual(t1["sources"], [e1])
        self.assertEqual(len(self.adapter.calls), 1)                      # 全部要求なので確認の呼び出しはない
        self.assertEqual(Organizer(self.box, self.bl, Ledger(self.data), self.policy, FakeAdapter([]), run_id="r2").candidates(), ([], []))
        self.assertEqual(self.bl.order(), ["T001", "T002"])

    def test_missing_disposition_retries_with_feedback_then_saves(self):
        e = self.add("A。B")
        fr = fragments(e, "A。B")
        bad = J({"items": [{**self.simple(e), "criteria": [{"text": "A", "fragments": [fr[0]["id"]]}]}], "dispositions": []})
        good = J({"items": [self.simple(e)], "dispositions": []})
        o = self.org([bad, good])
        o.run()
        self.assertEqual(len(self.adapter.calls), 2)
        self.assertIn("処分がありません", self.adapter.calls[1].prompt)
        self.assertEqual(len(self.bl.items()), 1)

    def test_two_invalid_responses_save_nothing(self):
        e = self.add("要望です")
        o = self.org(["これは JSON ではない", J({"items": []})])
        o.run()
        self.assertEqual(self.bl.items(), [])
        self.assertEqual(self.bl.batches(), [])
        self.assertEqual(o.candidates()[0], [e])      # 原文は未整理のまま残る
        self.assertTrue(any("保存していません" in r for r in o.report))

    def test_short_ids_shown_to_ai_and_mapped_back(self):
        e = self.add("家計簿を作りたい。スマホで見たい")
        fr = fragments(e, "家計簿を作りたい。スマホで見たい")
        short = {"items": [{**self.simple(e), "criteria": [{"text": "a", "fragments": ["E1-1"]}, {"text": "b", "fragments": ["E1-2"]}]}], "dispositions": []}
        o = self.org([J(short)])
        o.run()
        self.assertIn("E1-1: 家計簿を作りたい。", self.adapter.calls[0].prompt)
        self.assertNotIn(fr[0]["id"], self.adapter.calls[0].prompt.split("## 原文の断片")[1])
        t = self.bl.get_item("T001")
        self.assertEqual(t["criteria"][0]["fragments"][0]["id"], fr[0]["id"])      # 保存は実際のID
        self.assertEqual([d["fragment"] for d in self.bl.batches()[0]["dispositions"]], [fr[0]["id"], fr[1]["id"]])

    def test_fenced_json_accepted(self):
        self.assertEqual(extract_json("説明\n```json\n{\"a\": 1}\n```"), {"a": 1})

    def _fails(self, mutate, expect):
        e = self.add("要望です")
        it = self.simple(e)
        obj = {"items": [it], "dispositions": []}
        mutate(obj, e)
        o = self.org([J(obj), J(obj)])
        o.run()
        self.assertEqual(self.bl.items(), [], expect)
        self.assertIn(expect, self.adapter.calls[1].prompt)

    def test_validation_rules(self):
        self._fails(lambda o, e: o["items"][0]["criteria"][0].update(fragments=["nope#1"]), "存在しない断片ID")

    def test_validation_exclude_needs_reason(self):
        self._fails(lambda o, e: (o["items"][0]["criteria"].clear(), o["dispositions"].append({"fragment": f"{e}#1", "as": "excluded"})), "除外には理由")

    def test_validation_requirement_uncited(self):
        def m(o, e):
            o["items"][0]["criteria"] = [{"text": "x", "fragments": [f"{e}#1"]}]
            o["items"][0]["title"] = "t"
        e = self.add("A。B")
        it = self.simple(e)
        it["criteria"] = it["criteria"][:1]
        o = self.org([J({"items": [it], "dispositions": [{"fragment": f"{e}#2", "as": "requirement"}]})] * 2)
        o.run()
        self.assertEqual(self.bl.items(), [])
        self.assertIn("参照されていません", self.adapter.calls[1].prompt)

    def test_validation_cycle_and_bad_refs(self):
        e = self.add("A。B")
        a = {**self.simple(e), "criteria": [{"text": "a", "fragments": [f"{e}#1"]}], "depends_on": ["n2"]}
        b = {**self.simple(e), "ref": "n2", "criteria": [{"text": "b", "fragments": [f"{e}#2"]}], "depends_on": ["n1"]}
        o = self.org([J({"items": [a, b], "dispositions": []})] * 2)
        o.run()
        self.assertEqual(self.bl.items(), [])
        self.assertIn("循環", self.adapter.calls[1].prompt)

    def test_too_many_items_per_entry(self):
        e = self.add("A。B。C")
        its = [{**self.simple(e), "ref": f"n{i}", "criteria": [{"text": "x", "fragments": [f"{e}#{i + 1}"]}]} for i in range(3)]
        o = self.org([J({"items": its, "dispositions": []})] * 2, max_new_items_per_entry=2)
        o.run()
        self.assertEqual(self.bl.items(), [])
        self.assertIn("多すぎ", self.adapter.calls[1].prompt)

    def test_merge_into_existing_and_unknown_target(self):
        e1 = self.add("家計簿を作りたい")
        self.org([J({"items": [self.simple(e1)], "dispositions": []})]).run()
        e2 = self.add("家計簿でグラフも見たい")
        m = {**self.simple(e2), "action": "merge_into", "target": "T001"}
        o = self.org([J({"items": [m], "dispositions": []})])
        o.run()
        t = self.bl.get_item("T001")
        self.assertEqual(len(t["criteria"]), 2)
        self.assertEqual(t["rev"], 2)
        self.assertEqual(sorted(t["sources"]), sorted([e1, e2]))
        self.assertEqual(len(self.bl.items()), 1)
        e3 = self.add("別件")
        bad = {**self.simple(e3), "action": "merge_into", "target": "T999"}
        o = self.org([J({"items": [bad], "dispositions": []})] * 2)
        o.run()
        self.assertIn("対象が既存にありません", self.adapter.calls[1].prompt)

    def test_investigation_and_verification_are_kinds(self):
        e = self.add("遅い原因を知りたい")
        it = self.simple(e, kind="investigate")
        self.org([J({"items": [it], "dispositions": []})]).run()
        self.assertEqual(self.bl.get_item("T001")["kind"], "investigate")


class Questions(Base):
    def test_research_vs_user_questions(self):
        e = self.add("家計簿アプリを作りたい")
        qs = [{"text": "どの言語で作るのがよいか", "resolution": "ask_user", "category": "technical"},   # 技術的な選択は聞かない
              {"text": "既存の家計簿アプリで足りないものは何か", "resolution": "research"},
              {"text": "誰が使うのか", "resolution": "ask_user", "category": "usage"}]
        self.org([J({"items": [self.simple(e, questions=qs)], "dispositions": []})]).run()
        ds = self.bl.decisions()
        self.assertEqual([d["text"] for d in ds], ["誰が使うのか"])
        self.assertEqual(ds[0]["type"], "user")
        t1 = self.bl.get_item("T001")
        self.assertEqual(t1["state"], "needs_human")
        research = [i for i in self.bl.items() if i["kind"] == "investigate"]
        self.assertEqual(len(research), 2)                      # 技術的な疑問も調査へ回る
        self.assertEqual(set(t1["depends_on"]), {r["id"] for r in research})
        self.bl.answer("D001", "家族で使う")
        t1 = self.bl.get_item("T001")
        self.assertEqual(t1["state"], "ready")
        self.assertEqual(t1["clarifications"][0]["answer"], "家族で使う")
        with self.assertRaises(fsutil.StoreError):
            self.bl.answer("D001", "again")

    def test_question_budget_per_run(self):
        e = self.add("要望")
        qs = [{"text": f"質問{i}", "resolution": "ask_user", "category": "purpose"} for i in range(4)]
        self.org([J({"items": [self.simple(e, questions=qs)], "dispositions": []})], max_user_questions_per_run=2).run()
        self.assertEqual(len(self.bl.decisions("open")), 2)

    def test_duplicate_research_not_repeated(self):
        e1, e2 = self.add("一つ目"), self.add("二つ目")
        q = [{"text": "同じ疑問", "resolution": "research"}]
        self.org([J({"items": [self.simple(e1, questions=q), {**self.simple(e2, questions=q), "ref": "n2"}], "dispositions": []})]).run()
        self.assertEqual(len([i for i in self.bl.items() if i["kind"] == "investigate"]), 1)


class Audit(Base):
    def test_missed_requirement_added(self):
        e = self.add("家計簿を作りたい。ただし広告は絶対に出さないでほしい")
        fr = fragments(e, self.box.get(e)[1].decode())
        it = {**self.simple(e), "criteria": [{"text": "家計簿", "fragments": [fr[0]["id"]]}]}
        resp = J({"items": [it], "dispositions": [{"fragment": fr[1]["id"], "as": "context"}]})
        audit = J({"missed": [{"fragment": fr[1]["id"], "criterion": "広告を表示しない"}]})
        o = self.org([resp, audit])
        o.run()
        t = self.bl.get_item("T001")
        self.assertEqual([c["text"] for c in t["criteria"]], ["家計簿", "広告を表示しない"])
        self.assertTrue(t["criteria"][1]["from_audit"])
        self.assertEqual(self.adapter.calls[1].purpose, "audit")
        self.assertTrue(self.adapter.calls[1].context["fragments"][0]["cue"])
        disp = {d["fragment"]: d["as"] for d in self.bl.batches()[0]["dispositions"]}
        self.assertEqual(disp[fr[1]["id"]], "requirement")

    def test_audit_failure_is_flagged_not_fatal(self):
        e = self.add("作りたい。参考: 他社のアプリ")
        fr = fragments(e, self.box.get(e)[1].decode())
        it = {**self.simple(e), "criteria": [{"text": "作る", "fragments": [fr[0]["id"]]}]}
        o = self.org([J({"items": [it], "dispositions": [{"fragment": fr[1]["id"], "as": "reference"}]}), "壊れた応答"])
        o.run()
        self.assertTrue(self.bl.get_item("T001")["audit_failed"])


class Wording(Base):
    def test_prompt_asks_for_user_language_and_has_no_example_decomposition(self):
        from ai_night_shift.prompts import RULES
        self.assertIn("ふだんの言葉", RULES)
        self.assertIn("制約", RULES)
        self.assertNotIn("寝る前", RULES)

    def test_audit_blocked_by_limit_keeps_result_with_flag_and_saves_response_log(self):
        e = self.add("作りたい。参考: 他社のアプリ")
        fr = fragments(e, self.box.get(e)[1].decode())
        it = {**self.simple(e), "criteria": [{"text": "作る", "fragments": [fr[0]["id"]]}]}
        o = self.org([J({"items": [it], "dispositions": [{"fragment": fr[1]["id"], "as": "reference"}]})], max_calls_per_run=1)
        self.assertEqual(len(o.run()), 1)
        self.assertTrue(self.bl.get_item("T001")["audit_failed"])
        self.assertEqual(len(list((self.data / "ailog").iterdir())), 1)


class Guard(Base):
    def test_secret_entry_held_until_released(self):
        e = self.add("password = abcdefgh12345678 で入る")
        o = self.org([J({"items": [self.simple(e)], "dispositions": []})])
        self.assertEqual(o.run(), [])
        self.assertEqual(self.adapter.calls, [])
        self.assertTrue(any("送信保留" in r for r in o.report))
        d = self.data / "holds" / "released"
        d.mkdir(parents=True)
        (d / e).write_text("x")
        o = self.org([J({"items": [self.simple(e)], "dispositions": []})])
        self.assertEqual(len(o.run()), 1)

    def test_prompt_level_secret_check(self):
        e = self.add("普通の要望")
        o = self.org([J({"items": [self.simple(e)], "dispositions": []})])
        with mock.patch("ai_night_shift.organize.scan", return_value=["x"]):
            with self.assertRaises(BudgetStop):
                o.call("organize", "p", {})
        self.assertEqual(self.adapter.calls, [])

    def test_profile_allow_list(self):
        o = self.org([])
        o.profile = "claude-opus"
        with self.assertRaises(BudgetStop):
            o.call("organize", "p", {})

    def test_per_run_limit_stops_cleanly_and_resumes(self):
        es = [self.add(f"要望その{i}。" + "あ" * 1000) for i in range(3)]
        resp = lambda e: J({"items": [self.simple(e)], "dispositions": []})
        o = self.org([resp(es[0]), resp(es[1]), resp(es[2])], max_calls_per_run=1, max_input_chars=3000)
        made = o.run()
        self.assertEqual(len(made), 1)
        self.assertTrue(any("品質の問題ではありません" in r for r in o.report))
        self.assertEqual(len(o.candidates()[0]), 2)
        o2 = Organizer(self.box, self.bl, Ledger(self.data), self.policy, FakeAdapter([resp(es[1]), resp(es[2])]), run_id="r9")
        self.policy["max_calls_per_run"] = 6
        self.assertEqual(len(o2.run()), 2)

    def test_input_size_limit(self):
        self.add("あ" * 50)
        o = self.org([], max_input_chars=10)
        o.run()
        self.assertEqual(self.adapter.calls, [])

    def test_ledger_records_intent_and_result_even_on_exception(self):
        e = self.add("要望")
        o = self.org([lambda req: (_ for _ in ()).throw(RuntimeError("boom"))])
        with self.assertRaises(RuntimeError):
            o.run()
        recs = Ledger(self.data).records()
        self.assertEqual([r["type"] for r in recs], ["intent", "result"])
        self.assertEqual(recs[1]["status"], "error")
        self.assertEqual(recs[1]["usage"], {})

    def test_ledger_no_body(self):
        e = self.add("ひみつの要望文")
        self.org([J({"items": [self.simple(e)], "dispositions": []})]).run()
        self.assertNotIn("ひみつの要望文", (self.data / "ledger" / "ledger.jsonl").read_text(encoding="utf-8"))


class Faults(Base):
    def crash(self, point, resp):
        o = self.org([resp])
        fsutil.FAULT = point
        with self.assertRaises(fsutil.SimulatedCrash):
            o.run()
        fsutil.FAULT = None

    def test_crash_before_commit_leaves_no_duplicate(self):
        e = self.add("要望です")
        resp = J({"items": [self.simple(e)], "dispositions": []})
        self.crash("organize:before_commit", resp)
        self.assertEqual(len(self.bl.items()), 1)             # 印のない Item がある
        o = self.org([resp])
        o.run()
        self.assertEqual(len(self.bl.items()), 1)             # 退避され、新しく作り直した
        self.assertEqual(len(list((self.data / "orphans").iterdir())), 1)
        self.assertEqual(self.box.get(e)[1], "要望です".encode())

    def test_crash_after_commit_does_not_reorganize(self):
        e = self.add("要望です")
        resp = J({"items": [self.simple(e)], "dispositions": []})
        self.crash("organize:after_commit", resp)
        o = self.org([])
        self.assertEqual(o.run(), [])
        self.assertEqual(len(self.bl.items()), 1)

    def test_pending_merge_completed_once(self):
        e1 = self.add("家計簿を作りたい")
        self.org([J({"items": [self.simple(e1)], "dispositions": []})]).run()
        e2 = self.add("グラフも見たい")
        m = {**self.simple(e2), "action": "merge_into", "target": "T001"}
        self.crash("organize:after_commit", J({"items": [m], "dispositions": []}))
        self.assertEqual(len(self.bl.get_item("T001")["criteria"]), 1)
        self.org([]).run()
        self.org([]).run()
        self.assertEqual(len(self.bl.get_item("T001")["criteria"]), 2)

    def test_orphan_decisions_are_set_aside(self):
        e = self.add("要望です")
        qs = [{"text": "誰が使う", "resolution": "ask_user", "category": "usage"}]
        resp = J({"items": [self.simple(e, questions=qs)], "dispositions": []})
        self.crash("organize:before_commit", resp)
        self.org([resp]).run()
        self.assertEqual(len(self.bl.decisions("open")), 1)

    def test_amended_entry_marks_item_stale(self):
        e = self.add("家計簿を作りたい")
        self.org([J({"items": [self.simple(e)], "dispositions": []})]).run()
        self.box.amend(e, "家計簿ではなく写真整理を作りたい".encode())
        o = self.org([])
        o.run()
        self.assertTrue(self.bl.get_item("T001")["stale_source"])
        self.assertEqual(len(self.bl.items()), 1)             # 勝手に作り直さない

    def test_s1_data_untouched_by_organizing(self):
        e = self.add("原文はそのまま")
        before = (self.data / "inbox" / f"{e}.txt").read_bytes(), (self.data / "inbox" / f"{e}.meta.json").read_bytes()
        self.org([J({"items": [self.simple(e)], "dispositions": []})]).run()
        self.assertEqual(((self.data / "inbox" / f"{e}.txt").read_bytes(), (self.data / "inbox" / f"{e}.meta.json").read_bytes()), before)


class Cli(Base):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_plan_refuses_without_fake(self):
        self.add("x")
        rc, out, err = self.run_cli("plan")
        self.assertEqual(rc, 2)
        self.assertIn("--profile", err)
        self.assertFalse((self.data / "ledger").exists())

    def test_plan_fake_backlog_item_move_cancel(self):
        self.add("家計簿を作りたい。スマホで見たい")
        self.add("写真を整理したい")
        rc, out, _ = self.run_cli("plan", "--fake")
        self.assertEqual(rc, 0)
        self.assertIn("新しい仕事 2 件", out)
        rc, out, _ = self.run_cli("backlog")
        self.assertIn("T001", out)
        rc, out, _ = self.run_cli("item", "1")
        self.assertIn("原文", out)
        self.assertIn("家計簿を作りたい。", out)
        self.run_cli("move", "T002", "--top")
        rc, out, _ = self.run_cli("backlog")
        self.assertLess(out.index("T002"), out.index("T001"))
        self.run_cli("cancel", "T001", "--reason", "不要")
        rc, out, _ = self.run_cli("backlog")
        self.assertNotIn("T001", out)
        rc, out, _ = self.run_cli("ledger")
        self.assertIn("1 回", out)
        rc, out, _ = self.run_cli("plan", "--fake")
        self.assertIn("新しい原文はありません", out)

    def test_show_prompt_does_not_call_or_write(self):
        self.add("家計簿を作りたい")
        self.add("password = abcdefgh12345678")
        rc, out, _ = self.run_cli("plan", "--show-prompt")
        self.assertEqual(rc, 0)
        self.assertIn("家計簿を作りたい", out)
        self.assertNotIn("abcdefgh12345678", out)
        self.assertIn("AI は呼んでいません", out)
        self.assertFalse((self.data / "ledger").exists())
        self.assertFalse((self.data / "organized").exists())

    def test_questions_answer_release_cli(self):
        e = self.add("token = abcdefgh12345678")
        rc, out, _ = self.run_cli("plan", "--fake")
        self.assertIn("送信保留", out)
        self.run_cli("release", e[:12])
        rc, out, _ = self.run_cli("plan", "--fake")
        self.assertIn("新しい仕事 1 件", out)
        rc, out, _ = self.run_cli("questions")
        self.assertIn("ありません", out)


if __name__ == "__main__":
    unittest.main()
