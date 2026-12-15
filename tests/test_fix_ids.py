"""ans fix：統合で増える完了条件の id を同じ修正の中で使った応答（実際の失敗 C004 と同じ形）の回帰試験。"""
import json
import unittest

from ai_night_shift.correct import Corrector, fix_prompt
from tests.test_s3 import Base, J


def merged_then_rewrite():
    # T001（C1）に T002（C1,C2）・T003（C1）を統合し、統合後の C2〜C4 を同じ出力で書き換える
    return J({"ops": [
        {"op": "merge", "from": "T002", "into": "T001"},
        {"op": "merge", "from": "T003", "into": "T001"},
        {"op": "rewrite", "item": "T001", "criteria": [{"id": "C1", "text": "あ"}, {"id": "C2", "text": "い"}, {"id": "C4", "text": "う"}]}], "clarify": ""})


class FixIds(Base):
    def test_real_shape_fails_with_clear_single_message_and_changes_nothing(self):
        before = {i: self.raw(i) for i in ("T001", "T002", "T003", "T004")}
        c = self.cor([merged_then_rewrite(), merged_then_rewrite()])
        rec = c.fix("T002とT003をT001に統合して、直して", ["T001", "T002", "T003"])
        self.assertEqual(rec["status"], "failed")
        self.assertEqual({i: self.raw(i) for i in before}, before)             # 何も変更しない
        self.assertEqual(len(self.adapter.calls), 2)                           # 自動再試行は増やさない（2回まで）
        self.assertEqual(rec["why"].count("ops[2]"), 1)                        # 重複しない
        self.assertIn("T001", rec["why"])
        self.assertIn("C2, C4 がありません", rec["why"])                        # 不正な id が出る
        self.assertIn("今使える id: C1）", rec["why"])                           # 今使える id が出る

    def test_feedback_to_retry_names_ids_and_is_not_repeated(self):
        c = self.cor([merged_then_rewrite(), merged_then_rewrite()])
        c.fix("統合して直す", ["T001"])
        second = self.adapter.calls[1]["prompt"] if isinstance(self.adapter.calls[1], dict) else str(self.adapter.calls[1])
        fb = second.split("前回の出力の問題")[1]
        self.assertEqual(fb.count("ops[2]"), 1)
        self.assertIn("今使える id: C1", fb)

    def test_prompt_states_merged_ids_not_usable_in_same_output(self):
        p = fix_prompt("x", [], [])
        self.assertIn("同じ出力の中では使えません", p)

    def test_valid_ids_still_pass_and_bad_text_still_rejected(self):
        c = self.cor([J({"ops": [{"op": "rewrite", "item": "T002", "criteria": [{"id": "C2", "text": "新"}]}]})])
        self.assertEqual(c.fix("直す", ["T002"])["status"], "applied")
        c2 = self.cor([J({"ops": [{"op": "rewrite", "item": "T002", "criteria": [{"id": "C1", "text": " "}]}]})] * 2)
        self.assertEqual(c2.fix("直す", ["T002"])["status"], "failed")

    def test_merge_only_then_rewrite_separately_works_and_keeps_provenance(self):
        self.cor([J({"ops": [{"op": "merge", "from": "T002", "into": "T001"}]})]).fix("統合", ["T001"])
        it = self.bl.get_item("T001")
        self.assertEqual([x["id"] for x in it["criteria"]], ["C1", "C2", "C3"])
        self.assertEqual(it["criteria"][1]["merged_from"], "T002")
        self.cor([J({"ops": [{"op": "rewrite", "item": "T001", "criteria": [{"id": "C3", "text": "新"}]}]})]).fix("直す", ["T001"])
        it = self.bl.get_item("T001")
        self.assertEqual(it["criteria"][2]["merged_from"], "T002")
        self.assertEqual(it["criteria"][2]["fragments"][0]["id"], "E#1")


if __name__ == "__main__":
    unittest.main()
