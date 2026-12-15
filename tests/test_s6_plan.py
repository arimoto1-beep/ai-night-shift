"""実利用での整理（ans plan）：AI の呼び出しを 1 回で止めたときの動作（Fake）。自動のやり直しをしない、既存の仕事を変えない、保存されるものとされないもの。"""
from ai_night_shift.organize import fragments
from tests.test_s2 import Base, J

TEXT = "方針ファイルの作成など、細かい操作が必要でした。内部設定を意識せず、安全に使い始められるようにしたいです。"


class OneCall(Base):
    def setUp(self):
        super().setUp()
        self.old = self.add("古い要望")
        o = self.org([J({"items": [self.simple(self.old)], "dispositions": []})])
        o.run()
        self.before = self.bl.get_item("T001")
        self.eid = self.add(TEXT)

    def one(self, responses, **kw):
        o = self.org(responses, max_calls_per_run=1, **kw)
        o.run_id = "r2"                                                # 新しい実行（実際の plan は毎回、新しい実行番号）
        o.protect = {"T001"}
        return o

    def test_valid_answer_is_saved_and_the_audit_is_deferred_not_dropped(self):
        fr = fragments(self.eid, TEXT)
        item = {"ref": "n1", "action": "create", "title": "使い始めの設定を意識させない", "purpose": "目的", "kind": "develop",
                "criteria": [{"text": fr[1]["text"], "fragments": [fr[1]["id"]]}], "depends_on": [], "relates_to": [], "questions": []}
        o = self.one([J({"items": [item], "dispositions": [{"fragment": fr[0]["id"], "as": "context", "reason": "経緯"}]})])
        made = o.run()
        self.assertEqual(len(self.adapter.calls), 1)                  # 1 回だけ。自動のやり直しも追加の確認もしない
        self.assertEqual(len(made), 1)
        new = self.bl.get_item(made[0])
        self.assertTrue(new.get("audit_failed"))                       # 取りこぼし確認が未完の印（基準を下げたのではなく、保留）
        self.assertEqual(self.bl.get_item("T001"), self.before)       # 既存の仕事は変わらない

    def test_invalid_answer_is_not_retried_and_nothing_is_saved(self):
        o = self.one(["これは JSON ではありません", J({"items": [self.simple(self.eid)], "dispositions": []})])
        made = o.run()
        self.assertEqual(len(self.adapter.calls), 1)                  # 2 回目は呼ばない（上限）
        self.assertEqual(made, [])
        self.assertEqual([i["id"] for i in self.bl.items()], ["T001"])
        self.assertEqual(self.bl.get_item("T001"), self.before)
        ids, _ = self.one([]).candidates()
        self.assertIn(self.eid, ids)                                   # 整理済みにならず、次に整理できる

    def test_merging_into_a_protected_item_is_rejected_and_nothing_changes(self):
        bad = {**self.simple(self.eid), "action": "merge_into", "target": "T001"}
        o = self.one([J({"items": [bad], "dispositions": []})])
        self.assertEqual(o.run(), [])
        self.assertEqual(len(self.adapter.calls), 1)
        self.assertEqual(self.bl.get_item("T001"), self.before)
