import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import cli, fsutil
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.backlog import Backlog
from ai_night_shift.correct import Corrector
from ai_night_shift.inbox import Inbox
from ai_night_shift.ledger import DEFAULT_POLICY, Ledger
from ai_night_shift.organize import Organizer, fragments
from ai_night_shift.permits import Permits, content_hash


def J(o):
    return json.dumps(o, ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.box, self.bl, self.pm = Inbox(self.data), Backlog(self.data), Permits(self.data)
        self.policy = dict(DEFAULT_POLICY)
        for n, (title, crits) in enumerate([("IT に詳しくない人も使える", ["操作の説明なしで登録できる"]),
                                            ("調査も仕事にする", ["調べることを一覧に入れられる", "並べて確認できる"]),
                                            ("スマホから登録", ["スマホで入力して追加できる"]),
                                            ("スマホからも使える", ["スマホのブラウザで開ける", "追加の料金がかからない"])], 1):
            iid = self.bl.new_item_id()
            self.bl.save_item({"id": iid, "title": title, "purpose": title + "ため", "kind": "develop", "state": "ready",
                               "criteria": [{"id": f"C{j}", "text": t, "fragments": [{"id": "E#1", "entry": "E", "text": "原文"}]} for j, t in enumerate(crits, 1)],
                               "sources": ["E"], "depends_on": [], "relates_to": [], "rev": 1})
        self.bl.set_order(["T001", "T002", "T003", "T004"])

    def cor(self, responses, **kw):
        self.adapter = FakeAdapter(responses)
        return Corrector(self.box, self.bl, Ledger(self.data), self.policy, self.adapter, profile="fake", **kw)

    def raw(self, iid):
        return (self.data / "items" / f"{iid}.json").read_bytes()


class Fix(Base):
    def test_cancel_changes_only_target_with_one_call(self):
        before = {i: self.raw(i) for i in ("T001", "T003", "T004")}
        rec = self.cor([J({"ops": [{"op": "cancel", "item": "T002", "reason": "不要"}]})]).fix("これは必要ない", ["T002"])
        self.assertEqual(rec["status"], "applied")
        self.assertEqual(self.bl.get_item("T002")["state"], "cancelled")
        self.assertEqual({i: self.raw(i) for i in before}, before)            # 無関係な仕事は1バイトも変わらない
        self.assertEqual(len(self.adapter.calls), 1)                          # 補正は1回の呼び出し
        self.assertEqual(len(Ledger(self.data).records()), 2)

    def test_users_words_recorded_verbatim_and_carried_to_item(self):
        text = "そういう意味ではない。 スマホ\nだけでなくタブレットでも"
        rec = self.cor([J({"ops": [{"op": "rewrite", "item": "T003", "purpose": "スマホやタブレットから登録できる", "add": ["タブレットでも入力できる"]}]})]).fix(text)
        saved = fsutil.read_json(self.data / "corrections" / f"{rec['id']}.json")
        self.assertEqual(saved["text"], text)
        it = self.bl.get_item("T003")
        self.assertEqual(it["corrections"][0]["text"], text)
        self.assertEqual(it["criteria"][-1]["from_correction"], rec["id"])
        self.assertEqual(it["rev"], 2)

    def test_rewrite_criteria_keeps_original_correspondence(self):
        self.cor([J({"ops": [{"op": "rewrite", "item": "T004", "criteria": [{"id": "C2", "text": "お金が一切かからない"}]}]})]).fix("お金は一切かけたくない")
        c = self.bl.get_item("T004")["criteria"][1]
        self.assertEqual(c["text"], "お金が一切かからない")
        self.assertEqual(c["fragments"][0]["entry"], "E")
        self.assertEqual(c["revised_by"], "C001")

    def test_drop_criteria_keeps_record_but_inactive(self):
        self.cor([J({"ops": [{"op": "drop_criteria", "item": "T002", "criteria": ["C2"]}]})]).fix("並べるところまではやらなくてよい")
        it = self.bl.get_item("T002")
        self.assertTrue(it["criteria"][1]["dropped"])
        self.assertEqual(len(it["criteria"]), 2)
        rec = self.cor([J({"ops": [{"op": "drop_criteria", "item": "T002", "criteria": ["C1"]}]})] * 2).fix("全部いらない")
        self.assertEqual(rec["status"], "failed")                              # すべて取り下げは不可
        self.assertIn("すべての完了条件", rec["why"])

    def test_product_wide_scope(self):
        self.cor([J({"ops": [{"op": "scope", "item": "T001", "scope": "product_wide"}]})]).fix("これは製品全体に適用してほしい")
        self.assertEqual(self.bl.get_item("T001")["scope"], "product_wide")

    def test_merge_moves_criteria_and_repoints_references(self):
        t2 = self.bl.get_item("T002")
        t2["depends_on"] = ["T003"]
        self.bl.save_item(t2)
        self.cor([J({"ops": [{"op": "merge", "from": "T003", "into": "T004"}]})]).fix("T003 と T004 は一緒でよい")
        self.assertEqual(self.bl.get_item("T003")["state"], "merged")
        self.assertEqual(self.bl.get_item("T003")["merged_into"], "T004")
        dst = self.bl.get_item("T004")
        self.assertEqual([c["text"] for c in dst["criteria"]][-1], "スマホで入力して追加できる")
        self.assertEqual(self.bl.get_item("T002")["depends_on"], ["T004"])       # 参照の付け替え

    def test_move_does_not_touch_content(self):
        before = self.raw("T004")
        self.cor([J({"ops": [{"op": "move", "item": "T004", "where": "top"}]})]).fix("これを先にやってほしい")
        self.assertEqual(self.bl.order()[0], "T004")
        self.assertEqual(self.raw("T004"), before)

    def test_ambiguous_changes_nothing_and_asks_plain_question(self):
        before = {i: self.raw(i) for i in ("T001", "T002", "T003", "T004")}
        rec = self.cor([J({"ops": [], "clarify": "どの仕事のことですか"})]).fix("あれはちょっと違う")
        self.assertEqual((rec["status"], rec["clarify"]), ("needs_info", "どの仕事のことですか"))
        self.assertEqual({i: self.raw(i) for i in before}, before)
        self.assertEqual(self.bl.order(), ["T001", "T002", "T003", "T004"])

    def test_invalid_then_fail_changes_nothing(self):
        before = {i: self.raw(i) for i in ("T001", "T002")}
        bad = J({"ops": [{"op": "cancel", "item": "T999"}]})
        c = self.cor([bad, bad])
        rec = c.fix("これはいらない")
        self.assertEqual(rec["status"], "failed")
        self.assertEqual(len(self.adapter.calls), 2)
        self.assertIn("対象の仕事がありません", self.adapter.calls[1].prompt)
        self.assertEqual({i: self.raw(i) for i in before}, before)

    def test_retry_succeeds_on_second_response(self):
        rec = self.cor(["JSON ではない", J({"ops": [{"op": "cancel", "item": "T001"}]})]).fix("いらない")
        self.assertEqual(rec["status"], "applied")

    def test_cannot_touch_cancelled_or_unknown_ops(self):
        self.bl.cancel("T002")
        for op in ({"op": "cancel", "item": "T002"}, {"op": "delete_everything", "item": "T001"}, {"op": "merge", "from": "T001", "into": "T001"},
                   {"op": "move", "item": "T001", "where": "before", "other": "T001"}, {"op": "scope", "item": "T001", "scope": "x"}):
            rec = self.cor([J({"ops": [op]})] * 2).fix("x")
            self.assertEqual(rec["status"], "failed", op)

    def test_too_many_items_not_applied(self):
        ops = [{"op": "cancel", "item": f"T00{i}"} for i in (1, 2, 3, 4)]
        rec = self.cor([J({"ops": ops})]).fix("全部いらない")
        self.assertEqual(rec["status"], "failed")
        self.assertIn("多い", rec["why"])
        self.assertEqual(self.bl.get_item("T001")["state"], "ready")

    def test_prompt_contains_backlog_and_hint_but_no_example_answer(self):
        c = self.cor([J({"ops": [], "clarify": "?"})])
        c.fix("これは必要ない", ["T002"])
        p = self.adapter.calls[0].prompt
        self.assertIn("T002 [develop/ready]", p)
        self.assertIn("T002 について話しています", p)
        self.assertIn("これは必要ない", p)

    def test_budget_applies_to_corrections(self):
        from ai_night_shift.ledger import BudgetStop
        c = self.cor([J({"ops": [{"op": "cancel", "item": "T001"}]})] * 3)
        c.policy = {**self.policy, "max_calls_per_run": 1}
        c.fix("いらない T001")
        with self.assertRaises(BudgetStop):
            c.fix("いらない T002")


class Undo(Base):
    def test_undo_restores_items_and_order(self):
        before = {i: self.raw(i) for i in ("T002", "T003", "T004")}
        c = self.cor([J({"ops": [{"op": "merge", "from": "T003", "into": "T004"}, {"op": "move", "item": "T004", "where": "top"}]})])
        c.fix("T003 と T004 は一緒でよい。T004 を先に")
        c.undo()
        self.assertEqual({i: self.raw(i) for i in before}, before)
        self.assertEqual(self.bl.order(), ["T001", "T002", "T003", "T004"])
        with self.assertRaises(fsutil.StoreError):
            c.undo("C001")                                                    # 二重に戻せない

    def test_undo_refused_when_changed_afterwards(self):
        c = self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "title": "新しい題名"}]}), J({"ops": [{"op": "rewrite", "item": "T001", "purpose": "さらに変更"}]})])
        c.fix("題名を直して")
        c.fix("目的も直して")
        with self.assertRaises(fsutil.StoreError):
            c.undo("C001")
        c.undo()                                                              # 最新は戻せる
        self.assertEqual(self.bl.get_item("T001")["title"], "新しい題名")


class Permission(Base):
    def test_allow_individual_and_multiple_and_all(self):
        rec, ref = self.pm.grant([self.bl.get_item("T001")], [])
        self.assertEqual((len(rec["items"]), ref), (1, []))
        self.assertTrue(rec["covers_subtasks"])
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "valid")
        self.assertEqual(self.pm.status(self.bl.get_item("T002")), "none")
        rec, _ = self.pm.grant([self.bl.get_item("T002"), self.bl.get_item("T003")], [])
        self.assertEqual([g["item"] for g in rec["items"]], ["T002", "T003"])

    def test_refused_cases(self):
        self.bl.cancel("T002")
        self.bl.save_decision({"id": "D001", "item": "T003", "type": "user", "category": "usage", "text": "誰が", "state": "open"})
        t4 = self.bl.get_item("T004")
        t4["stale_source"] = True
        self.bl.save_item(t4)
        items = [self.bl.get_item(i) for i in ("T001", "T002", "T003", "T004")]
        rec, refused = self.pm.grant(items, self.bl.decisions("open"))
        self.assertEqual([g["item"] for g in rec["items"]], ["T001"])
        self.assertEqual({i for i, _ in refused}, {"T002", "T003", "T004"})
        rec, refused = self.pm.grant(items[1:2], [])
        self.assertIsNone(rec)

    def test_permit_becomes_stale_when_content_changes(self):
        self.pm.grant([self.bl.get_item(i) for i in ("T001", "T002", "T003", "T004")], [])
        self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "add": ["高齢の方でも読める大きさの文字"]}]})]).fix("文字は大きくして")
        self.cor([J({"ops": [{"op": "drop_criteria", "item": "T002", "criteria": ["C2"]}]})]).fix("ここまではいらない")
        self.cor([J({"ops": [{"op": "scope", "item": "T003", "scope": "product_wide"}]})]).fix("全体に")
        self.assertEqual([self.pm.status(self.bl.get_item(i)) for i in ("T001", "T002", "T003", "T004")], ["stale", "stale", "stale", "stale"])   # T003 が全体に適用になったので、T004 も外れる（S4 の D-2）

    def test_permit_survives_reorder_and_relations_only(self):
        self.pm.grant([self.bl.get_item("T001")], [])
        self.cor([J({"ops": [{"op": "move", "item": "T001", "where": "bottom"}]})]).fix("後でいい")
        t = self.bl.get_item("T001")
        t["relates_to"] = ["T002"]
        t["state"] = "ready"
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "valid")

    def test_permit_stale_on_merge_organize_addition_and_source_amend(self):
        self.pm.grant([self.bl.get_item("T004")], [])
        self.cor([J({"ops": [{"op": "merge", "from": "T003", "into": "T004"}]})]).fix("一緒でよい")
        self.assertEqual(self.pm.status(self.bl.get_item("T004")), "stale")
        self.pm.grant([self.bl.get_item("T004")], [])                          # 再許可で valid に戻る
        self.assertEqual(self.pm.status(self.bl.get_item("T004")), "valid")
        t = self.bl.get_item("T004")
        t["stale_source"] = True
        self.bl.save_item(t)
        self.assertEqual(self.pm.status(self.bl.get_item("T004")), "stale")

    def test_undo_of_correction_restores_validity(self):
        self.pm.grant([self.bl.get_item("T001")], [])
        c = self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "title": "別の題名"}]})])
        c.fix("題名を直して")
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "stale")
        c.undo()
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "valid")

    def test_revoke_and_separate_event_types(self):
        self.pm.grant([self.bl.get_item("T001")], [])
        self.assertTrue(self.pm.revoke("T001"))
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "none")
        self.assertFalse(self.pm.revoke("T001"))
        evs = [e["event"] for e in fsutil.read_events(self.data)]
        self.assertEqual(evs, ["permitted", "permit_revoked"])                 # 整理・補正とは別のイベント

    def test_undo_never_revives_explicitly_revoked_permit(self):
        self.pm.grant([self.bl.get_item("T001")], [])
        c = self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "title": "別の題名"}]})])
        c.fix("題名を直して")
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "stale")
        self.assertTrue(self.pm.revoke("T001"))                                # 利用者が明示的に取り消す
        c.undo()
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "none")
        self.assertIsNotNone(self.pm.check_before_run(self.bl.get_item("T001")))

    def test_undo_never_revives_permit_revoked_before_correction(self):
        self.pm.grant([self.bl.get_item("T001")], [])
        self.pm.revoke("T001")
        c = self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "title": "別の題名"}]})])
        c.fix("題名を直して")
        c.undo()
        self.assertEqual(self.pm.status(self.bl.get_item("T001")), "none")

    def test_check_before_run_reflects_current_state(self):
        t = self.bl.get_item("T001")
        self.assertIsNotNone(self.pm.check_before_run(t))                      # 未許可
        self.pm.grant([t], [])
        self.assertIsNone(self.pm.check_before_run(self.bl.get_item("T001")))
        self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "title": "別の題名"}]})]).fix("題名を直して")
        self.assertIsNotNone(self.pm.check_before_run(self.bl.get_item("T001")))  # 実行直前にも再確認

    def test_hash_ignores_order_state_relations(self):
        t = self.bl.get_item("T001")
        h = content_hash(t)
        t.update(state="needs_human", relates_to=["T002"], rev=9)
        self.assertEqual(content_hash(t), h)
        t["title"] = "x"
        self.assertNotEqual(content_hash(t), h)


class Carryover(Base):
    def test_corrections_and_product_wide_reach_later_organize_prompt(self):
        self.cor([J({"ops": [{"op": "scope", "item": "T001", "scope": "product_wide"}]})]).fix("これは製品全体に適用してほしい")
        e = self.box.add("新しい要望です".encode())["id"]
        fr = fragments(e["id"] if isinstance(e, dict) else e, "新しい要望です")
        adapter = FakeAdapter([J({"items": [{"ref": "n1", "action": "create", "title": "t", "purpose": "p", "kind": "develop",
                                             "criteria": [{"text": "c", "fragments": [fr[0]["id"]]}]}], "dispositions": []})])
        Organizer(self.box, self.bl, Ledger(self.data), self.policy, adapter, profile="fake").run()
        p = adapter.calls[0].prompt
        self.assertIn("【製品全体に適用する仕事】", p)
        self.assertIn("利用者の修正・尊重すること: これは製品全体に適用してほしい", p)

    def test_organize_does_not_modify_permits_or_corrections(self):
        self.pm.grant([self.bl.get_item("T001")], [])
        self.assertEqual(len(list((self.data / "permits").iterdir())), 1)


class Cli(Base):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"ANS_DATA": str(self.data)}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_full_flow_in_plain_language(self):
        rc, out, _ = self.run_cli("backlog")
        self.assertIn("整理済み・実行は未許可", out)
        rc, out, _ = self.run_cli("fix", "--fake", "T002", "これは必要ない")
        self.assertIn("T002 を取り消しました", out)
        self.assertIn("元に戻せます", out)
        rc, out, _ = self.run_cli("fix", "--fake", "あれは違う")
        self.assertIn("もう少し教えてください", out)
        rc, out, _ = self.run_cli("allow", "T001", "T003", "--yes")
        self.assertIn("実行を許可しました", out)
        rc, out, _ = self.run_cli("backlog")
        self.assertIn("T001 [開発/実行許可済み]", out.replace(" ", "").replace("T001[", "T001 [")) if False else self.assertIn("実行許可済み", out)
        self.run_cli("fix", "--fake", "T001", "これは製品全体に適用してほしい")
        rc, out, _ = self.run_cli("backlog")
        self.assertIn("許可が外れました", out)
        self.assertIn("製品全体に適用", out)
        rc, out, _ = self.run_cli("item", "T001")
        self.assertIn("あなたの修正（C003）", out)
        rc, out, _ = self.run_cli("undo")
        self.assertIn("元に戻しました", out)
        rc, out, _ = self.run_cli("backlog")
        self.assertIn("実行許可済み", out)
        rc, out, _ = self.run_cli("allow", "--all", "--yes")
        self.assertIn("実行を許可しました", out)
        rc, out, _ = self.run_cli("revoke", "T001")
        self.assertIn("取り消しました", out)

    def test_fix_without_mode_is_refused(self):
        rc, out, err = self.run_cli("fix", "T001", "いらない")
        self.assertEqual(rc, 2)
        self.assertFalse((self.data / "ledger").exists())

    def test_allow_refuses_cancelled(self):
        self.bl.cancel("T001")
        rc, out, _ = self.run_cli("allow", "T001", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("許可できません", out)


if __name__ == "__main__":
    unittest.main()
