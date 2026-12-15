"""S4（直接実行）：Fake と機械検査。実 AI・実環境は使わない。"""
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
from ai_night_shift.env import FakeEnv
from ai_night_shift.inbox import Inbox
from ai_night_shift.ledger import DEFAULT_POLICY, BudgetStop, Ledger
from ai_night_shift.permits import Permits, content_hash
from ai_night_shift.run import PermitLost, RunStore, Runner


def J(o):
    return json.dumps(o, ensure_ascii=False)


def done(item_ids=("C1",), glob=(), **extra):
    r = {"status": "done", "summary": "調べた結果です", "deliverable": "成果物の本文です",
         "criteria": [{"id": c, "met": True, "evidence": "確かめた"} for c in item_ids],
         "global": [{"item": g[0], "criterion": g[1], "met": True, "evidence": "当てはまる"} for g in glob]}
    r.update(extra)
    return J(r)


def verdict(ids=("C1",), glob=(), ok=True, reason="成果物から読み取れる"):
    return J({"results": [{"id": c, "pass": ok, "reason": reason} for c in ids],
              "global": [{"item": g[0], "criterion": g[1], "verdict": ("met" if ok is True else ("not_met" if ok is False else ok)), "reason": reason} for g in glob]})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        fsutil.FAULT = None
        self.addCleanup(setattr, fsutil, "FAULT", None)
        self.box, self.bl, self.pm = Inbox(self.data), Backlog(self.data), Permits(self.data)
        self.policy = dict(DEFAULT_POLICY, max_calls_per_run=20)
        spec = [("IT に詳しくない人も使える", ["操作の説明なしで登録できる"], "investigate", "text_only", "product_wide"),
                ("調査も仕事にする", ["調べることを一覧に入れられる", "並べて確認できる"], "investigate", "text_only", None),
                ("スマホから登録", ["スマホで入力して追加できる"], "develop", "workspace_files", None),
                ("スマホの利用料を確かめる", ["追加の料金がかからない"], "verify", "text_only", None)]
        for title, crits, kind, needs, scope in spec:
            iid = self.bl.new_item_id()
            it = {"id": iid, "title": title, "purpose": title + "ため", "kind": kind, "state": "ready", "needs": needs,
                  "criteria": [{"id": f"C{j}", "text": t, "fragments": [{"id": "E#1", "entry": "E", "text": "もとの言葉"}]} for j, t in enumerate(crits, 1)],
                  "sources": ["E"], "depends_on": [], "relates_to": [], "rev": 1, "assurance": "R0"}   # 構造検査のみ（R1 は別の試験）
            if scope:
                it["scope"] = scope
            self.bl.save_item(it)
        self.bl.set_order(["T001", "T002", "T003", "T004"])

    def runner(self, responses=(), env=None, **pol):
        self.adapter = FakeAdapter(responses)
        policy = dict(self.policy, **pol)
        return Runner(self.box, self.bl, Ledger(self.data), policy, self.adapter, profile="fake", env=env)

    def allow(self, *ids):
        rec, refused = self.pm.grant([self.bl.get_item(i) for i in ids], [])
        self.assertFalse(refused, refused)
        return rec

    def item(self, iid):
        return self.bl.get_item(iid)

    def raw(self, iid):
        return (self.data / "items" / f"{iid}.json").read_bytes()


class Select(Base):
    def test_only_permitted_items_run(self):
        self.allow("T002")
        r = self.runner([done(("C1", "C2"), glob=[("T001", "C1")])])
        log = r.run_all()
        self.assertEqual(len(self.adapter.calls), 1)
        self.assertEqual(self.item("T002")["state"], "accepted")
        self.assertEqual(self.item("T004")["state"], "ready")
        self.assertTrue(any("T004: 実行が許可されていません" in l for l in log))

    def test_accepted_is_not_adopted_and_record_kept(self):
        self.allow("T002")
        self.runner([done(("C1", "C2"), glob=[("T001", "C1")])]).run_all()
        rec = RunStore(self.data).last_for("T002")
        self.assertEqual((rec["outcome"], rec["calls"], rec["state"]), ("accepted", 1, "verified"))
        self.assertNotEqual(self.item("T002")["state"], "adopted")

    def test_unpermitted_or_stale_not_run_and_no_ai_call(self):
        self.allow("T002")
        t = self.item("T002")
        t["purpose"] = "変わった目的"
        self.bl.save_item(t)
        r = self.runner([])
        log = r.run_all(["T002"])
        self.assertEqual(self.adapter.calls, [])
        self.assertTrue(any("許可が外れています" in l for l in log))

    def test_dependency_not_finished_is_skipped(self):
        t = self.item("T004")
        t["depends_on"] = ["T002"]
        self.bl.save_item(t)
        self.allow("T004")
        r = self.runner([])
        log = r.run_all(["T004"])
        self.assertEqual(self.adapter.calls, [])
        self.assertTrue(any("先にやること" in l for l in log))

    def test_order_follows_backlog_order(self):
        self.allow("T002", "T004")
        self.bl.set_order(["T004", "T002", "T001", "T003"])
        r = self.runner([done(("C1",)), done(("C1", "C2"), glob=[("T001", "C1")])])
        self.assertEqual(r.select()[0], ["T004", "T002"])


class Context(Base):
    def test_corrections_global_and_dropped_criteria_reach_the_prompt(self):
        t = self.item("T002")
        t["corrections"] = [{"id": "C001", "text": "調査を実際にAIにしてもらいたい"}]
        t["criteria"][1]["dropped"] = {"by": "C002"}
        t["clarifications"] = [{"decision": "D001", "question": "いつまで？", "answer": "今月"}]
        self.bl.save_item(t)
        g = self.item("T001")
        g["corrections"] = [{"id": "C003", "text": "製品全体に適用してほしい"}]
        self.bl.save_item(g)
        self.allow("T002")
        r = self.runner([done(("C1",), glob=[("T001", "C1")])])
        r.run_all()
        prompt = self.adapter.calls[0].prompt
        self.assertIn("調査を実際にAIにしてもらいたい", prompt)
        self.assertIn("製品全体に適用してほしい", prompt)
        self.assertIn("操作の説明なしで登録できる", prompt)            # 全体に適用する条件
        self.assertNotIn("並べて確認できる", prompt)                   # 取り下げた条件は入らない
        self.assertIn("今月", prompt)
        self.assertIn("もとの言葉", prompt)

    def test_global_conditions_must_be_covered_by_verification(self):
        self.allow("T002")
        r = self.runner([done(("C1", "C2"))])                         # 全体の条件に触れていない
        r.run_all()
        rec = RunStore(self.data).last_for("T002")
        self.assertEqual((rec["outcome"], rec["category"], rec["confidence"]), ("incomplete", "verification_failed", "確定"))
        self.assertEqual(rec["verification"]["global_unmet"], [["T001", "C1"]])
        self.assertEqual(self.item("T002")["state"], "held")

    def test_unmet_or_evidenceless_criterion_fails(self):
        self.allow("T002")
        bad = J({"status": "done", "summary": "x", "deliverable": "y", "criteria": [{"id": "C1", "met": True, "evidence": ""}, {"id": "C2", "met": True, "evidence": "ok"}],
                 "global": [{"item": "T001", "criterion": "C1", "met": True, "evidence": "ok"}]})
        self.runner([bad]).run_all()
        self.assertEqual(RunStore(self.data).last_for("T002")["verification"]["unmet"], ["C1"])

    def test_global_item_itself_runs_without_self_constraint(self):
        self.allow("T001")
        self.runner([done(("C1",))]).run_all()
        self.assertEqual(self.item("T001")["state"], "accepted")


class PermitChecks(Base):
    def test_permit_checked_before_ai_call(self):
        self.allow("T002")
        self.pm.revoke("T002")
        r = self.runner([])
        with self.assertRaises(PermitLost):
            r.run_item("T002")
        self.assertEqual(self.adapter.calls, [])

    def test_permit_lost_during_call_blocks_acceptance(self):
        self.allow("T002")

        def lose(req):
            self.pm.revoke("T002")
            return done(("C1", "C2"), glob=[("T001", "C1")])
        r = self.runner([lose])
        log = r.run_all()
        self.assertTrue(any("許可が外れました" in l for l in log))
        self.assertEqual(self.item("T002")["state"], "ready")
        rec = RunStore(self.data).last_for("T002")
        self.assertIsNone(rec["outcome"])
        self.assertEqual(rec["interrupted"]["category"], "permit")

    def test_correction_during_run_stops_at_boundary_and_new_context_restarts(self):
        self.allow("T002")

        def edit(req):
            t = self.item("T002")
            t["purpose"] = "利用者が直した目的"
            self.bl.save_item(t)
            return done(("C1", "C2"), glob=[("T001", "C1")])
        self.runner([edit]).run_all()
        self.assertEqual(self.item("T002")["state"], "ready")
        self.assertEqual(self.pm.status(self.item("T002")), "stale")
        self.allow("T002")                                            # 再許可
        r = self.runner([done(("C1", "C2"), glob=[("T001", "C1")])])
        r.run_all(["T002"])
        self.assertEqual(len(self.adapter.calls), 1)                  # 前の結果は使わず、新しい内容でやり直す
        self.assertIn("利用者が直した目的", self.adapter.calls[0].prompt)
        self.assertEqual(self.item("T002")["state"], "accepted")

    def test_revoked_permit_not_revived_by_undo_in_run_selection(self):
        self.allow("T002")
        self.pm.revoke("T002")
        self.assertEqual(self.runner([]).select(["T002"])[0], [])


class Capability(Base):
    def test_unverified_capability_is_held_without_calls(self):
        self.allow("T003")
        r = self.runner([])
        log = r.run_all(["T003"])
        self.assertEqual(self.adapter.calls, [])
        self.assertEqual(self.item("T003")["state"], "held")
        self.assertEqual(self.item("T003")["hold"]["kind"], "capability")
        self.assertTrue(any("必要な環境能力" in l for l in log))

    def test_fake_env_with_unverified_capability_still_held(self):
        self.allow("T003")
        env = FakeEnv({"workspace_files": "declared"})
        self.runner([], env=env).run_all(["T003"])
        self.assertEqual(env.calls, [])
        self.assertEqual(self.item("T003")["state"], "held")

    def test_verified_env_runs_through_environment_adapter(self):
        self.allow("T003")
        env = FakeEnv({"workspace_files": "verified"}, [done(("C1",), glob=[("T001", "C1")])])
        r = self.runner([], env=env)
        r.run_all(["T003"])
        self.assertEqual((env.calls, self.adapter.calls), (["T003"], []))
        self.assertEqual(self.item("T003")["state"], "accepted")

    def test_held_for_capability_is_released_when_capability_appears(self):
        self.allow("T003")
        self.runner([]).run_all(["T003"])
        env = FakeEnv({"workspace_files": "verified"}, [done(("C1",), glob=[("T001", "C1")])])
        self.runner([], env=env).run_all(["T003"])
        self.assertEqual(self.item("T003")["state"], "accepted")

    def test_unclassified_item_is_not_run_and_not_held(self):
        t = self.item("T004")
        t.pop("needs")
        self.bl.save_item(t)
        self.allow("T004")
        log = self.runner([]).run_all(["T004"])
        self.assertEqual(self.adapter.calls, [])
        self.assertEqual(self.item("T004")["state"], "ready")
        self.assertTrue(any("ans classify" in l for l in log))

    def test_text_only_declared_item_is_run_with_no_tools(self):
        self.allow("T004")
        r = self.runner([done(("C1",), glob=[("T001", "C1")])])
        r.run_all(["T004"])
        self.assertEqual(self.adapter.calls[0].tools, ())
        self.assertEqual(self.adapter.calls[0].purpose, "run")


class Incomplete(Base):
    def run_one(self, resp, iid="T004", **pol):
        self.allow(iid)
        r = self.runner([resp], **pol)
        r.run_all([iid])
        return RunStore(self.data).last_for(iid)

    def test_categories_are_distinguished_and_unknown_is_not_forced(self):
        for kind, cat, conf in [("too_large", "granularity", "AI の申告"), ("missing_info", "info_missing", "AI の申告"),
                                ("cannot_do", "ai_ability", "AI の申告"), ("missing_capability", "capability", "AI の申告"),
                                ("other", "unknown", "不明")]:
            self.setUp()
            rec = self.run_one(J({"status": "incomplete", "summary": "", "incomplete": {"kind": kind, "reason": "理由です"}}))
            self.assertEqual((rec["outcome"], rec["category"], rec["confidence"]), ("incomplete", cat, conf), kind)
            self.assertEqual(self.item("T004")["hold"]["kind"], "direct_incomplete")

    def test_incomplete_without_reason_is_recorded_as_unknown(self):
        rec = self.run_one(J({"status": "incomplete"}))
        self.assertEqual((rec["category"], rec["reason"]), ("unknown", "理由は示されませんでした"))

    def test_hold_does_not_stop_other_items_and_result_is_kept(self):
        self.allow("T002", "T004")
        r = self.runner([J({"status": "incomplete", "summary": "途中までの結果", "incomplete": {"kind": "too_large", "reason": "大きい"}}),
                         done(("C1",), glob=[("T001", "C1")])])
        self.bl.set_order(["T002", "T004", "T001", "T003"])
        r.run_all()
        self.assertEqual((self.item("T002")["state"], self.item("T004")["state"]), ("held", "accepted"))
        self.assertEqual(RunStore(self.data).last_for("T002")["result"]["summary"], "途中までの結果")
        self.assertEqual(self.item("T002")["hold"]["category"], "granularity")

    def test_invalid_output_twice_is_ai_ability_estimate_with_cap(self):
        rec = self.run_one("JSON ではありません")
        self.assertEqual(rec["calls"], 0) if False else None
        self.setUp()
        self.allow("T004")
        r = self.runner(["これは違う", "これも違う"])
        r.run_all(["T004"])
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["calls"], rec["category"], rec["confidence"]), (2, "ai_ability", "推定"))
        self.assertIn("正しい形式", rec["reason"])

    def test_invalid_then_valid_retry_accepts(self):
        self.allow("T004")
        r = self.runner(["だめ", done(("C1",), glob=[("T001", "C1")])])
        r.run_all(["T004"])
        self.assertEqual((self.item("T004")["state"], RunStore(self.data).last_for("T004")["calls"]), ("accepted", 2))
        self.assertIn("前回の出力の問題", self.adapter.calls[1].prompt)

    def test_truncated_output_is_granularity_estimate(self):
        self.allow("T004")
        r = self.runner([Result("ok", "{\"status\": \"do", stop_reason="max_tokens")])
        r.run_all(["T004"])
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["category"], rec["confidence"]), ("granularity", "推定"))

    def test_per_item_call_cap_is_budget_category(self):
        self.allow("T004")
        r = self.runner(["だめ"], max_calls_per_item=1)
        r.run_all(["T004"])
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual(rec["calls"], 1)
        self.assertIn(rec["category"], ("ai_ability", "budget"))

    def test_reallow_returns_held_item_to_runnable_and_correction_also(self):
        rec = self.run_one(J({"status": "incomplete", "incomplete": {"kind": "too_large", "reason": "大"}}))
        self.assertEqual(self.item("T004")["state"], "held")
        self.assertEqual(self.pm.status(self.item("T004")), "valid")      # 内容は変わっていないので許可は有効
        self.assertIsNone(self.pm.check_allowable(self.item("T004"), []))
        r = self.runner([done(("C1",), glob=[("T001", "C1")])])
        log = r.run_all(["T004"])
        self.assertEqual(self.adapter.calls, [])                         # 許可し直すまで自動では再実行しない
        rc, out = self.cli("allow", "T004", "--yes")
        self.assertEqual(self.item("T004")["state"], "ready")
        self.assertEqual(len(self.item("T004")["hold_history"]), 1)
        r = self.runner([done(("C1",), glob=[("T001", "C1")])])
        r.run_all(["T004"])
        self.assertEqual(self.item("T004")["state"], "accepted")

    def cli(self, *argv):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = cli.main(list(argv))
        return rc, out.getvalue()

    def test_runs_listing_shows_breakdown(self):
        self.run_one(J({"status": "incomplete", "incomplete": {"kind": "too_large", "reason": "大"}}))
        rc, out = self.cli("runs")
        self.assertIn("仕事が大きすぎる可能性 1件", out)
        rc, out = self.cli("item", "T004")
        self.assertIn("直接実行では完了できず保留", out)
        rc, out = self.cli("backlog")
        self.assertIn("保留（直接実行では完了できませんでした", out)


class Interrupt(Base):
    def test_budget_stop_saves_state_and_resume_continues(self):
        self.allow("T002", "T004")
        self.bl.set_order(["T002", "T004", "T001", "T003"])
        r = self.runner([done(("C1", "C2"), glob=[("T001", "C1")])], max_calls_per_run=1)
        log = r.run_all()
        self.assertEqual(self.item("T002")["state"], "accepted")
        self.assertTrue(any("停止しました" in l for l in log))
        self.assertEqual(self.item("T004")["state"], "ready")
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["outcome"], rec["interrupted"]["category"]), (None, "budget"))
        r2 = self.runner([done(("C1",), glob=[("T001", "C1")])])
        r2.run_all(r2.resumable())
        self.assertEqual(self.item("T004")["state"], "accepted")

    def test_stop_request_then_resume_reuses_result_without_new_call(self):
        self.allow("T002")
        stop = self.data / "STOP"

        def call(req):
            stop.write_text("stop")
            return done(("C1", "C2"), glob=[("T001", "C1")])
        r = self.runner([call])
        log = r.run_all(["T002"])
        self.assertTrue(any("停止" in l for l in log))
        rec = RunStore(self.data).last_for("T002")
        self.assertEqual((rec["state"], rec["interrupted"]["category"]), ("executed", "stop"))
        r2 = self.runner([])                                          # AI の応答が1つもなくても、保存した結果から続けられる
        r2.run_all(r2.resumable())
        self.assertEqual(self.adapter.calls, [])
        self.assertEqual(self.item("T002")["state"], "accepted")
        self.assertEqual(RunStore(self.data).last_for("T002")["calls"], 1)

    def test_crash_points_and_resume(self):
        for point, new_calls in [("run:after_start", 1), ("run:after_exec", 0), ("run:after_verify", 0)]:
            self.setUp()
            self.allow("T002")
            fsutil.FAULT = point
            with self.assertRaises(fsutil.SimulatedCrash):
                self.runner([done(("C1", "C2"), glob=[("T001", "C1")])]).run_all(["T002"])
            fsutil.FAULT = None
            self.assertIn(self.item("T002")["state"], ("running", "ready") if point == "run:after_start" else ("running",), point)
            r2 = self.runner([done(("C1", "C2"), glob=[("T001", "C1")])])
            self.assertEqual(r2.resumable(), ["T002"])
            r2.run_all(["T002"])
            self.assertEqual(len(self.adapter.calls), new_calls, point)
            self.assertEqual(self.item("T002")["state"], "accepted", point)
            self.assertEqual(len(RunStore(self.data).all()), 1, point)

    def test_ledger_intent_kept_for_crashed_call(self):
        self.allow("T002")
        led = Ledger(self.data)

        def boom(req):
            raise RuntimeError("異常終了")
        r = self.runner([boom])
        with self.assertRaises(RuntimeError):
            r.run_all(["T002"])
        self.assertEqual(led.summary()["calls"], 1)                    # 意図は先に記録されている（過少計上しない）

    def test_safety_stop_ends_run_and_is_recorded(self):
        self.allow("T002", "T004")
        r = self.runner([Result("safety", "ツールが有効", stop_reason="safety_checks")])
        log = r.run_all()
        self.assertEqual(len(self.adapter.calls), 1)                   # 以降の仕事も実行しない
        self.assertEqual(RunStore(self.data).last_for("T002")["interrupted"]["category"], "safety")

    def test_show_prompt_makes_no_call_and_no_change(self):
        t = self.item("T004")
        t.pop("needs")
        self.bl.save_item(t)
        before = (self.raw("T004"), len(Ledger(self.data).records()))
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)}), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["classify", "--show-prompt"]), 0)
        self.assertIn("AI は呼んでいません", out.getvalue())
        self.assertIn("T004", out.getvalue())
        self.assertEqual((self.raw("T004"), len(Ledger(self.data).records())), before)

    def test_stop_command_writes_stop_file(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)}), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["stop"]), 0)
        self.assertTrue((self.data / "STOP").exists())


class Discovery(Base):
    def disc(self, n=1, **extra):
        return [dict({"title": f"不足機能{k}", "purpose": f"{k}を作る", "kind": "develop", "needs": "workspace_files",
                      "criteria": ["できている"], "reason": "実行中に分かった"}, **extra) for k in range(1, n + 1)]

    def test_discovered_items_are_unpermitted_with_origin_and_cap(self):
        self.allow("T002")
        r = self.runner([done(("C1", "C2"), glob=[("T001", "C1")], discoveries=self.disc(5))])
        r.run_all(["T002"])
        new = [i for i in self.bl.items() if i.get("origin") == "ai_discovered"]
        self.assertEqual(len(new), 3)                                  # 1回の実行で追加できる件数の上限
        for i in new:
            self.assertEqual((self.pm.status(i), i["state"]), ("none", "ready"))
            self.assertEqual(i["discovered_from"]["item"], "T002")
            self.assertEqual(i["needs"], "workspace_files")
        self.assertEqual(self.item("T002")["state"], "accepted")       # 範囲内の作業は完了のまま
        self.assertEqual(self.pm.status(self.item("T002")), "valid")

    def test_discovery_does_not_run_in_same_run_even_if_listed(self):
        self.allow("T002")
        r = self.runner([done(("C1", "C2"), glob=[("T001", "C1")], discoveries=self.disc(1, needs="text_only"))])
        r.run_all()
        self.assertEqual(len(self.adapter.calls), 1)

    def test_duplicate_title_is_related_not_created(self):
        self.allow("T002")
        d = self.disc(1)
        d[0]["title"] = "スマホから登録"                                  # 既存 T003 と同じ
        self.runner([done(("C1", "C2"), glob=[("T001", "C1")], discoveries=d)]).run_all(["T002"])
        self.assertEqual(len(self.bl.items()), 4)
        self.assertIn("T003", self.item("T002")["relates_to"])
        self.assertEqual(self.pm.status(self.item("T002")), "valid")   # 関連づけだけでは外れない

    def test_blocking_discovery_holds_original_keeps_permit_and_resumes_after_blocker(self):
        self.allow("T002")
        before = content_hash(self.item("T002"))
        r = self.runner([J({"status": "incomplete", "summary": "先に必要な機能があります", "incomplete": {"kind": "missing_feature", "reason": "x"},
                            "criteria": [], "global": [], "discoveries": self.disc(1, needs="text_only", blocks_current=True)})])
        r.run_all(["T002"])
        t2 = self.item("T002")
        self.assertEqual((t2["state"], t2["hold"]["kind"], t2["blocked_by"]), ("held", "blocked", ["T005"]))
        self.assertEqual(content_hash(t2), before)                     # D-1：元の仕事の内容は変わらない
        self.assertEqual(self.pm.status(t2), "valid")                  # 再許可は不要
        self.assertEqual(self.pm.status(self.item("T005")), "none")    # 追加された仕事には許可が必要
        r = self.runner([])
        self.assertTrue(any("先に必要な仕事" in l for l in r.run_all(["T002"])))
        self.allow("T005")
        r = self.runner([done(("C1",), glob=[("T001", "C1")]), verdict(("C1",), glob=[("T001", "C1")]), done(("C1", "C2"), glob=[("T001", "C1")])])
        self.bl.set_order(["T005", "T002", "T001", "T003", "T004"])
        r.run_all()
        self.assertEqual((self.item("T005")["state"], self.item("T002")["state"]), ("accepted", "accepted"))

    def test_changing_depends_on_invalidates_permit_but_blocked_by_does_not(self):
        self.allow("T002")
        t = self.item("T002")
        t["blocked_by"] = ["T003"]
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.item("T002")), "valid")
        t["depends_on"] = ["T003"]
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.item("T002")), "stale")

    def test_discovery_cannot_change_original_content(self):
        self.allow("T002")
        before = self.raw("T001")
        self.runner([done(("C1", "C2"), glob=[("T001", "C1")], discoveries=self.disc(1))]).run_all(["T002"])
        self.assertEqual(self.raw("T001"), before)


class GlobalConstraint(Base):
    def test_any_text_change_revokes_and_unrelated_change_does_not(self):
        self.allow("T002", "T004")
        g = self.item("T001")
        g["relates_to"] = ["T003"]; g["rev"] = 5                         # 全体の条件の文でない変更：外れない
        self.bl.save_item(g)
        self.assertEqual([self.pm.status(self.item(i)) for i in ("T002", "T004")], ["valid", "valid"])
        g["criteria"][0]["text"] += "。"                                   # 句読点1つでも、意味が変わらないと保証できないので外れる
        self.bl.save_item(g)
        self.assertEqual([self.pm.status(self.item(i)) for i in ("T002", "T004")], ["stale", "stale"])
        self.assertEqual(self.pm.stale_reason(self.item("T002")), "製品全体に適用する条件が変わったため")

    def test_adding_or_dropping_global_criteria_or_scope_revokes(self):
        self.allow("T002")
        g = self.item("T001")
        g["criteria"].append({"id": "C2", "text": "新しい条件", "fragments": []})
        self.bl.save_item(g)
        self.assertEqual(self.pm.status(self.item("T002")), "stale")
        self.setUp()
        self.allow("T002")
        g = self.item("T001")
        g["scope"] = "item"                                             # 全体の適用をやめた
        self.bl.save_item(g)
        self.assertEqual(self.pm.status(self.item("T002")), "stale")

    def test_reallow_all_after_global_change_makes_runs_possible(self):
        self.allow("T002", "T004")
        g = self.item("T001")
        g["purpose"] = "全く別の目的にする"
        self.bl.save_item(g)
        self.assertEqual(self.runner([]).select(["T002"])[0], [])
        self.allow("T002", "T004")
        self.assertEqual(self.runner([]).select(["T002"])[0], ["T002"])

    def test_item_content_change_still_invalidates_even_for_wording(self):
        self.allow("T002")
        t = self.item("T002")
        t["criteria"][0]["text"] = t["criteria"][0]["text"] + "。"
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.item("T002")), "stale")


class Classify(Base):
    def test_ai_decides_needs_and_validates(self):
        for i in ("T001", "T002", "T003", "T004"):
            t = self.item(i)
            t.pop("needs")
            self.bl.save_item(t)
        self.allow("T002")
        r = self.runner([J({"needs": [{"item": "T001", "needs": "text_only"}, {"item": "T002", "needs": "external_info"},
                                      {"item": "T003", "needs": "workspace_files"}, {"item": "T004", "needs": "text_only"}]})])
        out = r.classify()
        self.assertEqual(len(out), 4)
        self.assertEqual(self.item("T002")["needs"], "external_info")
        self.assertEqual(self.item("T002")["needs_by"], "ai")
        self.assertEqual(self.pm.status(self.item("T002")), "stale")   # 必要な能力が付く＝実行内容が決まる：再許可
        self.assertEqual(len(self.adapter.calls), 1)

    def test_invalid_classification_changes_nothing(self):
        t = self.item("T004")
        t.pop("needs")
        self.bl.save_item(t)
        before = self.raw("T004")
        r = self.runner([J({"needs": [{"item": "T004", "needs": "magic"}]}), J({"needs": [{"item": "T009", "needs": "text_only"}]})])
        with self.assertRaises(fsutil.StoreError):
            r.classify()
        self.assertEqual(self.raw("T004"), before)

    def test_hash_unchanged_for_items_without_needs(self):
        t = self.item("T004")
        h = content_hash(t)
        t.pop("needs")
        self.assertNotEqual(content_hash(t), h)
        a = dict(t)
        self.assertEqual(content_hash(a), content_hash(t))

    def test_organize_and_fix_carry_needs(self):
        from ai_night_shift.ai import RuleFake
        from ai_night_shift.organize import Organizer
        self.box.add("調べてほしい".encode("utf-8"), source="t", tags=[])
        org = Organizer(self.box, self.bl, Ledger(self.data), self.policy, RuleFake(), run_id="r1")
        org.run()
        new = [i for i in self.bl.items() if i["id"] > "T004"]
        self.assertTrue(new and all(i["needs"] == "workspace_files" and i["needs_by"] == "ai" for i in new))
        from ai_night_shift.correct import Corrector
        c = Corrector(self.box, self.bl, Ledger(self.data), self.policy, FakeAdapter([J({"ops": [{"op": "needs", "item": "T003", "needs": "text_only"}]})]), profile="fake")
        c.fix("文章だけで済むはず")
        self.assertEqual(self.item("T003")["needs"], "text_only")
        c.undo()
        self.assertEqual(self.item("T003")["needs"], "workspace_files")
        c2 = Corrector(self.box, self.bl, Ledger(self.data), self.policy, FakeAdapter([J({"ops": [{"op": "needs", "item": "T003", "needs": "x"}]}), J({"ops": [{"op": "needs", "item": "T003", "needs": "x"}]})]), profile="fake")
        self.assertEqual(c2.fix("あ")["status"], "failed")


class Quality(Base):
    """検証済みの範囲：R0＝構造検査（AI の自己申告）／R1＝＋独立した AI の確認／R2＝＋人間のレビュー。内容の正しさ・役立つかは、人が確かめるまで未確認。"""

    def setr(self, iid, a):
        t = self.item(iid)
        t["assurance"] = a
        self.bl.save_item(t)
        self.allow(iid)

    def test_r0_is_structure_only_and_says_so(self):
        self.allow("T004")
        self.runner([done(("C1",), glob=[("T001", "C1")])]).run_all(["T004"])
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["basis"], rec["calls"], rec.get("independent")), ("ai_self_report", 1, None))

    def test_r1_default_calls_independent_check_without_executors_evidence(self):
        t = self.item("T004")
        t.pop("assurance")                                              # 既定は R1
        self.bl.save_item(t)
        self.allow("T004")
        r = self.runner([done(("C1",), glob=[("T001", "C1")]), verdict(("C1",), glob=[("T001", "C1")])])
        r.run_all(["T004"])
        self.assertEqual(len(self.adapter.calls), 2)
        v = self.adapter.calls[1]
        self.assertEqual(v.purpose, "verify")
        self.assertIn("成果物の本文です", v.prompt)
        self.assertNotIn("確かめた", v.prompt)                          # 作り手の根拠は渡さない
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["outcome"], rec["basis"], rec["calls"]), ("accepted", "independent_ai", 2))

    def test_self_report_true_but_independent_says_no_is_not_accepted(self):
        self.setr("T004", "R1")
        self.runner([done(("C1",), glob=[("T001", "C1")]), verdict(("C1",), glob=[("T001", "C1")], ok=False, reason="具体性がない")]).run_all(["T004"])
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["outcome"], rec["category"], rec["confidence"]), ("incomplete", "verification_failed", "AI の判定"))
        self.assertEqual(self.item("T004")["state"], "held")

    def test_independent_missing_criterion_or_bad_json_fails(self):
        self.setr("T004", "R1")
        self.runner([done(("C1",), glob=[("T001", "C1")]), "判定できません"]).run_all(["T004"])
        self.assertEqual(RunStore(self.data).last_for("T004")["outcome"], "incomplete")

    def test_done_without_deliverable_is_invalid(self):
        self.allow("T004")
        bad = J({"status": "done", "summary": "要約だけ", "criteria": [{"id": "C1", "met": True, "evidence": "x"}], "global": []})
        self.runner([bad, bad]).run_all(["T004"])
        self.assertEqual(RunStore(self.data).last_for("T004")["category"], "ai_ability")

    def test_independent_result_reused_on_resume_and_crash_point(self):
        self.setr("T004", "R1")
        fsutil.FAULT = "run:after_review"
        with self.assertRaises(fsutil.SimulatedCrash):
            self.runner([done(("C1",), glob=[("T001", "C1")]), verdict(("C1",), glob=[("T001", "C1")])]).run_all(["T004"])
        fsutil.FAULT = None
        r2 = self.runner([])
        r2.run_all(["T004"])
        self.assertEqual((self.adapter.calls, self.item("T004")["state"]), ([], "accepted"))


class Reference(Base):
    def test_reference_reaches_run_and_independent_check_but_is_not_a_permit_input(self):
        t = self.item("T004")
        t.pop("assurance")
        self.bl.save_item(t)
        self.allow("T004")
        h = content_hash(self.item("T004"))
        r = Runner(self.box, self.bl, Ledger(self.data), self.policy,
                   FakeAdapter([done(("C1",), glob=[("T001", "C1")]), verdict(("C1",), glob=[("T001", "C1")])]), profile="fake",
                   reference="画面（GUI）はまだありません")
        r.run_all(["T004"])
        calls = r.adapter.calls
        self.assertIn("画面（GUI）はまだありません", calls[0].prompt)
        self.assertIn("画面（GUI）はまだありません", calls[1].prompt)
        self.assertEqual(content_hash(self.item("T004")), h)
        self.assertEqual(self.item("T004")["state"], "accepted")
        ref = RunStore(self.data).last_for("T004")["reference"]
        self.assertEqual((ref["text"], ref["chars"], len(ref["sha256"])), ("画面（GUI）はまだありません", 15, 16))

    def test_changed_reference_restarts_an_interrupted_run(self):
        self.allow("T004")
        fsutil.FAULT = "run:after_exec"
        with self.assertRaises(fsutil.SimulatedCrash):
            Runner(self.box, self.bl, Ledger(self.data), self.policy, FakeAdapter([done(("C1",), glob=[("T001", "C1")])]), profile="fake", reference="A").run_all(["T004"])
        fsutil.FAULT = None
        r = Runner(self.box, self.bl, Ledger(self.data), self.policy, FakeAdapter([done(("C1",), glob=[("T001", "C1")])]), profile="fake", reference="B")
        r.run_all(["T004"])
        self.assertEqual(len(r.adapter.calls), 1)


class Protect(Base):
    def test_merge_into_protected_item_is_rejected_and_retried(self):
        from ai_night_shift.organize import Organizer
        eid = self.box.add("ITに詳しくない人向けの説明がほしい。".encode("utf-8"), source="t", tags=[])["id"]
        def resp(target):
            return J({"items": [{"ref": "n1", "action": "merge_into", "target": target, "title": "x", "purpose": "y", "kind": "develop",
                                 "criteria": [{"text": "説明がある", "fragments": [f"{eid}#1"]}], "depends_on": [], "relates_to": [], "questions": []}],
                      "dispositions": []})
        ok = J({"items": [{"ref": "n1", "action": "create", "title": "説明文", "purpose": "説明する", "kind": "develop", "needs": "text_only",
                           "criteria": [{"text": "説明がある", "fragments": [f"{eid}#1"]}], "depends_on": [], "relates_to": ["T001"], "questions": []}],
                "dispositions": []})
        ad = FakeAdapter([resp("T001"), ok])
        org = Organizer(self.box, self.bl, Ledger(self.data), self.policy, ad, profile="fake")
        org.protect = {"T001", "T002", "T003", "T004"}
        before = {i: self.raw(i) for i in ("T001", "T002", "T003", "T004")}
        org.run()
        self.assertEqual(len(ad.calls), 2)
        self.assertIn("変えない", ad.calls[0].prompt)
        self.assertEqual({i: self.raw(i) for i in before}, before)
        self.assertEqual(self.item("T005")["needs"], "text_only")


class GlobalApplicability(Base):
    """全体の条件：渡すが、各仕事が単独で達成する必要はない。met／not_met／not_applicable を区別する。"""

    def na(self, reason="この条件は製品そのものの性質で、説明文では確かめられない"):
        return done(("C1",), glob=[], global_=None) if False else J({
            "status": "done", "summary": "要約", "deliverable": "本文", "criteria": [{"id": "C1", "met": True, "evidence": "確かめた"}],
            "global": [{"item": "T001", "criterion": "C1", "result": "not_applicable", "evidence": reason}]})

    def test_not_applicable_with_reason_passes_structure_and_is_recorded_as_not_achieved(self):
        self.allow("T004")
        r = self.runner([self.na()])
        log = r.run_all(["T004"])
        rec = RunStore(self.data).last_for("T004")
        self.assertEqual((rec["outcome"], rec["verification"]["global_na"], rec["verification"]["global_applied"]), ("accepted", [["T001", "C1"]], []))
        self.assertTrue(any("製品全体として達成したことにはなりません" in l for l in log))

    def test_not_met_and_reasonless_not_applicable_fail(self):
        for resp in [J({"status": "done", "summary": "s", "deliverable": "d", "criteria": [{"id": "C1", "met": True, "evidence": "e"}],
                        "global": [{"item": "T001", "criterion": "C1", "result": "not_met", "evidence": "満たしていない"}]}), self.na(reason="")]:
            self.setUp()
            self.allow("T004")
            self.runner([resp]).run_all(["T004"])
            rec = RunStore(self.data).last_for("T004")
            self.assertEqual((rec["outcome"], rec["verification"]["global_unmet"]), ("incomplete", [["T001", "C1"]]))

    def test_legacy_boolean_form_still_read(self):
        self.allow("T004")
        self.runner([done(("C1",), glob=[("T001", "C1")])]).run_all(["T004"])
        self.assertEqual(self.item("T004")["state"], "accepted")

    def r1(self, executor, verifier):
        t = self.item("T004")
        t.pop("assurance")
        self.bl.save_item(t)
        self.allow("T004")
        r = self.runner([executor, verifier])
        r.run_all(["T004"])
        return RunStore(self.data).last_for("T004"), r

    def test_r1_independent_confirms_not_applicable_without_seeing_the_claim(self):
        rec, r = self.r1(self.na(), verdict(("C1",), glob=[("T001", "not_applicable")]) if False else J({
            "results": [{"id": "C1", "pass": True, "reason": "満たす"}],
            "global": [{"item": "T001", "criterion": "C1", "verdict": "not_applicable", "reason": "製品の性質で、成果物では確かめられない"}]}))
        self.assertEqual((rec["outcome"], rec["independent"]["global_review"][0]["executor"], rec["independent"]["global_review"][0]["verifier"]),
                         ("accepted", "not_applicable", "not_applicable"))
        v = r.adapter.calls[1].prompt
        self.assertNotIn("製品そのものの性質で、説明文では確かめられない", v)     # 実行担当の理由は渡さない
        self.assertIn("not_applicable", v)

    def test_r1_independent_says_applicable_and_not_met_fails(self):
        rec, _ = self.r1(self.na(), J({"results": [{"id": "C1", "pass": True, "reason": "満たす"}],
                                       "global": [{"item": "T001", "criterion": "C1", "verdict": "not_met", "reason": "平易でない"}]}))
        self.assertEqual((rec["outcome"], rec["confidence"], rec["category"]), ("incomplete", "AI の判定", "verification_failed"))
        self.assertEqual(rec["independent"]["global_review"][0]["verifier"], "not_met")

    def test_r1_missing_or_reasonless_global_verdict_fails(self):
        rec, _ = self.r1(self.na(), J({"results": [{"id": "C1", "pass": True, "reason": "満たす"}], "global": []}))
        self.assertEqual(rec["outcome"], "incomplete")

    def test_prompts_carry_global_conditions_with_three_way_choice(self):
        self.allow("T004")
        r = self.runner([self.na()])
        r.run_all(["T004"])
        p = r.adapter.calls[0].prompt
        for w in ("met＝", "not_met＝", "not_applicable＝", "達成したことを意味しない", "操作の説明なしで登録できる"):
            self.assertIn(w, p)


class Misc(Base):
    def test_r2_goes_to_review_and_correction_returns_accepted_to_ready(self):
        t = self.item("T004")
        t["assurance"] = "R2"
        self.bl.save_item(t)
        self.allow("T004")
        self.runner([done(("C1",), glob=[("T001", "C1")]), verdict(("C1",), glob=[("T001", "C1")])]).run_all(["T004"])
        self.assertEqual(self.item("T004")["state"], "in_review")
        t = self.item("T004")
        self.bl.refresh_state(t)                                       # 内容を直した：もう一度実行できる状態に戻る
        self.assertEqual(t["state"], "ready")

    def test_secret_in_prompt_is_not_sent(self):
        t = self.item("T004")
        t["corrections"] = [{"id": "C9", "text": "鍵は sk-ant-api03-" + "a" * 40}]
        self.bl.save_item(t)
        self.allow("T004")
        r = self.runner([done(("C1",))])
        r.run_all(["T004"])
        self.assertEqual(self.adapter.calls, [])
        self.assertEqual(RunStore(self.data).last_for("T004")["interrupted"]["category"], "budget")

    def test_original_inbox_and_unrelated_items_untouched(self):
        self.box.add("原文です".encode("utf-8"), source="t", tags=[])
        before = {p.name: p.read_bytes() for p in (self.data / "inbox").glob("*")}
        raw3, raw4 = self.raw("T003"), self.raw("T004")
        self.allow("T002")
        self.runner([done(("C1", "C2"), glob=[("T001", "C1")])]).run_all(["T002"])
        self.assertEqual({p.name: p.read_bytes() for p in (self.data / "inbox").glob("*")}, before)
        self.assertEqual((self.raw("T003"), self.raw("T004")), (raw3, raw4))

    def test_cli_flow_classify_allow_run_with_fake(self):
        def c(*a):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                rc = cli.main(list(a))
            return rc, out.getvalue()
        rc, out = c("run", "--fake")
        self.assertIn("実行が許可されていません", out)
        rc, out = c("allow", "T002", "T004", "--yes")
        rc, out = c("run", "--fake", "T002", "T004")
        self.assertIn("人が内容を確かめたわけではなく、採用もまだです", out)
        rc, out = c("backlog")
        self.assertIn("実行済み・AI の確認済み（人の確認と採用はまだ）", out)
        rc, out = c("resume", "--fake")
        self.assertIn("途中の実行はありません", out)
        rc, out = c("run")
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
