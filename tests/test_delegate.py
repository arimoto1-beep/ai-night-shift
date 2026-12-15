"""外部AIへの委託と成果物の取り込み（段階1〜3）。Fake のみ・実 AI なし・外部コマンドなし。"""
import json
from pathlib import Path

from ai_night_shift import cli, delegate, fsutil
from ai_night_shift.backlog import Backlog
from ai_night_shift.delegate import Delegations
from ai_night_shift.ledger import Ledger
from ai_night_shift.permits import Permits, content_hash
from tests.test_t008 import T


class D(T):
    def setUp(self):
        super().setUp()
        self.files = Path(self.tmp.name) / "ext"
        self.files.mkdir()
        self.ready_item()                                   # T001（C1）
        bl = Backlog(self.data)
        it = bl.get_item("T001")
        it["criteria"].append({"id": "C2", "text": "二つ目の条件", "fragments": []})
        bl.save_item(it)
        self.bl = bl
        self.ledger0 = len(Ledger(self.data).records())

    # ---- 補助
    def f(self, name, text):
        p = self.files / name
        p.write_text(text, encoding="utf-8")
        return str(p)

    def delegate(self, *extra, item="T001"):
        return self.ans("delegate", item, "--to", "claude-code", "--yes", *extra)

    def rid(self, n=1):
        return f"DL{n:03d}"

    def report(self, did="DL001", extra=""):
        return self.f("report.md", f"依頼ID: {did}\n実装しました。C1 満たした。C2 満たした。\n{extra}")

    def received(self, did="DL001"):
        self.delegate()
        rc, out = self.ans("receive", did, "--report", self.report(did), "--test-log", self.f("t.log", "ok 10 tests"),
                           "--commit", "abc1234", "--repo", "D:/repo")
        self.assertEqual(rc, 0, out)

    def dl(self):
        return Delegations(self.data)

    def item(self):
        return Backlog(self.data).get_item("T001")

    def snapshot(self):
        return {p.name: p.read_bytes() for p in (self.data / "items").glob("*.json")}


class Delegating(D):
    def test_delegate_records_human_approval_and_outputs_vendor_neutral_request(self):
        before = self.item()
        rc, out = self.delegate("--note", "最小の変更で")
        self.assertEqual(rc, 0, out)
        r = self.dl().get("DL001")
        self.assertEqual((r["origin"], r["status"], r["target"]), ("new", "requested", "claude-code"))
        self.assertEqual(r["approval"]["by"], "human")
        self.assertEqual(r["item_hash"], content_hash(before))
        self.assertIn("依頼ID: DL001", out)
        self.assertIn("C2. 二つ目の条件", out)
        self.assertIn("最小の変更で", out)
        text = Path(r["request"]["path"]).read_text(encoding="utf-8")
        self.assertEqual(delegate.sha(text.encode("utf-8")), r["request"]["sha256"])
        for vendor in ("Claude", "Codex", "GPT", "Gemini"):
            self.assertNotIn(vendor, text)                                # 特定の製品に依存しない（委託先の名前は利用者が選ぶ）
        self.assertEqual(self.item()["state"], "ready")                   # 委託しただけでは、仕事の状態は変わらない
        self.assertEqual(len(Ledger(self.data).records()), self.ledger0)       # 委託は AI を呼ばない（台帳が増えない）

    def test_delegation_is_not_an_execution_permit_and_blocks_duplicate_execution(self):
        self.delegate()
        self.assertEqual(Permits(self.data).status(self.item()), "none")  # 実行の許可は作られない
        rc, out = self.ans("allow", "T001", "--yes")
        self.assertIn("委託中", out)
        self.assertEqual(Permits(self.data).status(self.item()), "none")
        rc, out = self.ans("backlog")
        self.assertIn("外部AIに委託中（DL001", out)

    def test_existing_permit_cannot_run_while_delegated(self):
        self.ans("allow", "T001", "--yes")                                # 先に AI夜勤の許可がある仕事
        self.delegate()
        why = Permits(self.data).check_before_run(self.item())
        self.assertIn("委託中", why)
        rc, out = self.ans("run", "--fake")                                # 実際の実行の選択でも、実行されない
        self.assertEqual(self.item()["state"], "ready")
        self.assertEqual(len(Ledger(self.data).records()), self.ledger0)
        from ai_night_shift.run import RunStore
        self.assertEqual(RunStore(self.data).all(), [])

    def test_cannot_delegate_twice_or_unfinished_or_cancelled(self):
        self.delegate()
        rc, out = self.delegate()
        self.assertEqual(rc, 2)
        self.assertIn("すでに委託中", out)
        self.ans("reject", "DL001", "--reason", "やめる")
        self.assertEqual(self.delegate()[0], 0)                           # 却下すれば、委託し直せる
        self.ans("reject", "DL002")
        self.ans("cancel", "T001")
        self.assertEqual(self.delegate()[0], 2)

    def test_needs_human_confirmation_without_yes(self):
        rc, out = self.ans("delegate", "T001", "--to", "x")
        self.assertEqual(rc, 2)
        self.assertEqual(self.dl().all(), [])                             # 確認なしでは何も記録しない
        rc, out = self.ans("delegate", "T001", "--to", "x", tty=True, answer="n")
        self.assertEqual(self.dl().all(), [])

    def test_request_with_secret_is_refused_and_output_does_not_overwrite(self):
        it = self.item()
        it["purpose"] = "password = abcdefghijkl1234 を使う"
        self.bl.save_item(it)
        rc, out = self.delegate()
        self.assertEqual(rc, 2)
        self.assertEqual(self.dl().all(), [])
        it["purpose"] = "目的"
        self.bl.save_item(it)
        o = self.f("req.md", "既存")
        rc, out = self.delegate("--out", o)
        self.assertEqual(rc, 2)
        self.assertEqual(Path(o).read_text(encoding="utf-8"), "既存")


class Receiving(D):
    def test_receive_keeps_three_facts_separate_and_changes_no_state(self):
        before = self.snapshot()
        self.received()
        self.assertEqual(self.snapshot(), before)                         # 仕事のファイルは変わらない
        r = self.dl().get("DL001")
        s = r["submissions"][0]
        self.assertEqual(r["status"], "received")
        self.assertFalse(s["external_claim"]["verified"])                 # 外部AIの報告：自己申告
        self.assertIn("コミットの実在と内容（人間が確認する）", s["machine"]["not_verified"])   # 機械：確かめていないことを明示
        self.assertFalse(s["commit"]["verified"])
        self.assertEqual(r["checks"], [])                                 # 人間の確認：まだ無い
        self.assertEqual(self.item()["state"], "ready")                   # 実行済み・検証済み・採用済みにならない
        self.assertNotIn(self.item()["state"], ("accepted", "in_review", "adopted"))

    def test_secret_anywhere_in_file_is_refused_not_only_in_excerpt(self):
        self.delegate()
        late = "x" * 5000 + "\napi_key = sk-abcdefghijklmnopqrstuvwxyz0123456789\n"      # 保存する冒頭（1500 字）より後ろ
        rc, out = self.ans("receive", "DL001", "--report", self.report(extra=late))
        self.assertEqual(rc, 2)
        self.assertEqual(self.dl().get("DL001")["submissions"], [])
        self.assertEqual(self.dl().get("DL001")["status"], "requested")
        rc, out = self.ans("receive", "DL001", "--report", self.report(), "--test-log", self.f("l.log", late))     # 2 つ目のファイル
        self.assertEqual(rc, 2)
        self.assertEqual(self.dl().get("DL001")["submissions"], [])       # 1 つでも不可なら何も記録しない

    def test_same_result_twice_is_idempotent_and_changed_result_supersedes(self):
        self.received()
        n = len(Path(self.data / "events" / "events.jsonl").read_text(encoding="utf-8").splitlines())
        rc, out = self.ans("receive", "DL001", "--report", self.report(), "--test-log", str(self.files / "t.log"), "--commit", "abc1234", "--repo", "D:/repo")
        self.assertEqual(rc, 0)
        self.assertIn("すでに取り込まれています", out)
        r = self.dl().get("DL001")
        self.assertEqual(len(r["submissions"]), 1)
        self.assertEqual(len(Path(self.data / "events" / "events.jsonl").read_text(encoding="utf-8").splitlines()), n)
        self.ans("confirm", "DL001", "pass", "--all")
        self.f("t.log", "ok 12 tests")                                      # 内容が変わった結果は、新しい取り込み
        rc, out = self.ans("receive", "DL001", "--report", self.report(), "--test-log", str(self.files / "t.log"), "--commit", "abc1234", "--repo", "D:/repo")
        self.assertEqual(rc, 0)
        r = self.dl().get("DL001")
        self.assertEqual(len(r["submissions"]), 2)
        self.assertEqual(set(self.dl().check_state(r).values()), {"none"})     # 前の取り込みへの確認は、引き継がない
        self.assertEqual(self.ans("adopt", "DL001")[0], 2)

    def test_result_of_another_delegation_or_item_is_refused(self):
        self.delegate()
        rc, out = self.ans("receive", "DL001", "--report", self.report("DL099"))
        self.assertEqual(rc, 2)
        self.assertIn("別の依頼", out)
        rc, out = self.ans("receive", "DL001", "--report", self.f("nomark.md", "依頼IDなしの報告"))
        self.assertEqual(rc, 2)
        self.assertIn("依頼ID", out)
        self.assertEqual(self.ans("receive", "DL001", "--report", str(self.files / "nomark.md"), "--unmarked")[0], 0)   # 人間が確かめたとき
        self.assertTrue(self.dl().get("DL001")["submissions"][0]["unmarked_by_human"])

    def test_same_report_or_commit_in_another_items_delegation_is_refused(self):
        self.ans("add", "別の要望")
        self.ans("plan", "--fake")
        ids = [i["id"] for i in self.bl.items()]
        other = [i for i in ids if i != "T001"][0]
        self.received()
        self.assertEqual(self.ans("delegate", other, "--to", "x", "--yes")[0], 0, ids)
        rc, out = self.ans("receive", "DL002", "--report", self.f("r2.md", "依頼ID: DL002\n別の報告"), "--commit", "abc1234", "--repo", "D:/repo")
        self.assertEqual(rc, 2)
        self.assertIn("同じコミット", out)
        rc, out = self.ans("receive", "DL002", "--report", str(Path(self.dl().get("DL001")["submissions"][0]["files"][0]["path"])))
        self.assertEqual(rc, 2)

    def test_commit_is_reference_only_and_validated_by_form(self):
        self.delegate()
        for bad in (["--commit", "zzz"], ["--commit", "abc1234"], ["--commit", "abc1234", "--repo", "https://u:p@example.com/r.git"]):
            rc, out = self.ans("receive", "DL001", "--report", self.report(), *bad)
            self.assertEqual(rc, 2, bad)

    def test_receive_into_finished_delegation_is_refused(self):
        self.delegate()
        self.ans("reject", "DL001")
        self.assertEqual(self.ans("receive", "DL001", "--report", self.report())[0], 2)


class Adopting(D):
    def confirm_all(self):
        return self.ans("confirm", "DL001", "pass", "--all", "確認した")

    def test_adopt_needs_every_criterion_passed(self):
        self.received()
        self.assertEqual(self.ans("adopt", "DL001")[0], 2)                # 未確認
        self.ans("confirm", "DL001", "pass", "--criterion", "C1")
        rc, out = self.ans("adopt", "DL001")
        self.assertEqual(rc, 2)
        self.assertIn("C2=未確認", out)
        self.ans("confirm", "DL001", "fail", "--criterion", "C2", "足りない")
        rc, out = self.ans("adopt", "DL001")
        self.assertIn("C2=不合格", out)
        self.assertEqual(self.item()["state"], "ready")
        self.ans("confirm", "DL001", "pass", "--criterion", "C2")        # 直った後の最新の確認が有効（履歴は残る）
        self.assertEqual(len([c for c in self.dl().get("DL001")["checks"] if c["criterion"] == "C2"]), 2)
        self.assertEqual(self.ans("adopt", "DL001")[0], 0)

    def test_adopt_updates_item_and_is_treated_as_adopted_everywhere(self):
        self.received()
        self.confirm_all()
        rc, out = self.ans("adopt", "DL001")
        self.assertEqual(rc, 0, out)
        it = self.item()
        self.assertEqual((it["state"], it["delegation"]), ("adopted", "DL001"))
        r = self.dl().get("DL001")
        self.assertEqual((r["status"], r["decision"]["item_marked"], r["decision"]["ai_check"]), ("adopted", True, "none"))
        self.assertIn("採用済み", self.ans("backlog")[1])
        self.assertIsNone(self.dl().active("T001"))
        from ai_night_shift.run import Runner
        self.ans("allow", "T001", "--yes")
        self.assertEqual(Permits(self.data).status(self.item()), "none")     # 許可できず、重複して実行されない
        self.assertEqual(self.ans("review")[0], 0)
        self.assertIn("確認する成果物はありません", self.ans("review")[1])
        self.assertEqual(self.ans("adopt", "DL001")[0], 2)                   # 二重の採用はできない
        rc, out = self.ans("result", "T001")
        self.assertIn("委託", out)

    def test_adopted_item_is_not_selected_for_run_and_unblocks_dependents(self):
        from ai_night_shift.backlog import Backlog
        self.received()
        self.confirm_all()
        self.ans("adopt", "DL001")
        from ai_night_shift.run import Runner
        from ai_night_shift.inbox import Inbox
        from ai_night_shift.ledger import Ledger, load_policy
        from ai_night_shift.ai import FakeAdapter
        r = Runner(Inbox(self.data), Backlog(self.data), Ledger(self.data), load_policy(self.pkg, data=self.data), FakeAdapter([]), "fake")
        ids, skipped = r.select()
        self.assertEqual(ids, [])
        ok, why, hold = r.eligible(self.item())
        self.assertFalse(ok)
        self.assertEqual(why, "実行済みです")

    def test_item_changed_after_request_blocks_adoption(self):
        self.received()
        self.confirm_all()
        it = self.item()
        it["criteria"].append({"id": "C3", "text": "後から足した条件", "fragments": []})
        self.bl.save_item(it)
        rc, out = self.ans("adopt", "DL001")
        self.assertEqual(rc, 2)
        self.assertIn("仕事の内容", out)
        self.assertNotEqual(self.item()["state"], "adopted")
        self.assertIn("依頼のあとで仕事の内容が変わっている", self.ans("delegation", "DL001")[1])

    def test_evidence_changed_after_confirmation_blocks_adoption(self):
        self.received()
        self.confirm_all()
        Path(self.files / "t.log").write_text("改ざん", encoding="utf-8")
        rc, out = self.ans("adopt", "DL001")
        self.assertEqual(rc, 2)
        self.assertIn("内容が変わっています", out)
        self.assertEqual(self.item()["state"], "ready")
        self.assertIn("問題あり", self.ans("delegation", "DL001")[1])

    def test_evidence_lost_blocks_confirm_pass_and_adoption(self):
        self.received()
        self.confirm_all()
        (self.files / "report.md").unlink()
        self.assertEqual(self.ans("adopt", "DL001")[0], 2)
        self.assertIn("失われています", self.ans("adopt", "DL001")[1])
        rc, out = self.ans("confirm", "DL001", "pass", "--all")
        self.assertEqual(rc, 2)                                           # 失われた証跡の上で、合格は記録できない
        self.assertEqual(self.ans("confirm", "DL001", "fail", "--criterion", "C1", "証跡なし")[0], 0)    # 不合格は記録できる

    def test_generated_request_tampered_blocks_adoption(self):
        self.received()
        self.confirm_all()
        p = Path(self.dl().get("DL001")["request"]["path"])
        p.write_text(p.read_text(encoding="utf-8") + "\n追記", encoding="utf-8")
        self.assertEqual(self.ans("adopt", "DL001")[0], 2)

    def test_crash_during_adoption_never_leaves_inconsistency_or_duplicate_run(self):
        for point in ("dl_adopt:before_save", "dl_adopt:after_delegation", "dl_adopt:after_item"):
            with self.subTest(point=point):
                self.setUp()
                self.received()
                self.confirm_all()
                fsutil.FAULT = point
                try:
                    with self.assertRaises(fsutil.SimulatedCrash):
                        self.ans("adopt", "DL001")
                finally:
                    fsutil.FAULT = None
                r = self.dl().get("DL001")
                if point == "dl_adopt:before_save":
                    self.assertEqual((r["status"], self.item()["state"]), ("received", "ready"))       # 何も起きていない
                else:
                    self.assertEqual(r["status"], "adopted")
                    if self.item()["state"] != "adopted":                     # 途中でも、実行の対象にならない
                        self.assertIsNotNone(self.dl().active("T001"))
                        self.assertIn("委託中", Permits(self.data).check_before_run(self.item()))
                rc, out = self.ans("delegations")                         # 次の操作で整合される
                r = self.dl().get("DL001")
                if point == "dl_adopt:before_save":
                    self.assertEqual(r["status"], "received")
                    self.assertEqual(self.ans("adopt", "DL001")[0], 0)
                r = self.dl().get("DL001")
                self.assertEqual((r["status"], self.item()["state"], r["decision"]["item_marked"]), ("adopted", "adopted", True))
                self.assertEqual(self.dl().consistency(r), [])

    def test_mismatch_is_reported_and_not_auto_repaired_when_item_changed(self):
        self.received()
        self.confirm_all()
        fsutil.FAULT = "dl_adopt:after_delegation"
        try:
            with self.assertRaises(fsutil.SimulatedCrash):
                self.ans("adopt", "DL001")
        finally:
            fsutil.FAULT = None
        it = self.item()
        it["purpose"] = "途中で人間が直した"
        self.bl.save_item(it)
        rc, out = self.ans("delegations")
        self.assertIn("不整合", out)
        self.assertNotEqual(self.item()["state"], "adopted")

    def test_reject_keeps_item_and_history(self):
        self.received()
        rc, out = self.ans("reject", "DL001", "--reason", "品質が足りない")
        self.assertEqual(rc, 0)
        r = self.dl().get("DL001")
        self.assertEqual((r["status"], r["decision"]["kind"], r["decision"]["reason"]), ("rejected", "rejected", "品質が足りない"))
        self.assertEqual(self.item()["state"], "ready")
        self.assertEqual(len(r["submissions"]), 1)                        # 履歴は残る
        self.assertEqual(self.ans("adopt", "DL001")[0], 2)
        self.assertEqual(self.ans("allow", "T001", "--yes")[0], 0)        # 却下後は、AI夜勤での実行も許可できる

    def test_confirm_requires_selection_and_existing_criterion(self):
        self.received()
        self.assertEqual(self.ans("confirm", "DL001", "pass")[0], 2)
        self.assertEqual(self.ans("confirm", "DL001", "pass", "--criterion", "C9")[0], 2)
        self.assertEqual(self.ans("confirm", "DL001", "pass", "--all", "--criterion", "C1")[0], 2)

    def test_after_adoption_content_fix_keeps_history_and_allows_new_delegation(self):
        """採用後に ans fix で内容を直した場合（correct.py と同じ: rev を上げ、refresh_state で整理済みへ戻す）。"""
        self.received()
        self.ans("confirm", "DL001", "pass", "--all", "確認した")
        self.assertEqual(self.ans("adopt", "DL001")[0], 0)
        old = json.dumps(self.dl().get("DL001"), sort_keys=True)
        it = self.item()
        it["criteria"][0]["text"] = "直した一つ目の条件"
        it["rev"] = it.get("rev", 1) + 1
        self.bl.refresh_state(it)
        self.bl.save_item(it)
        self.assertEqual(self.item()["state"], "ready")                  # 整理済みへ戻る
        rc, out = self.ans("delegations")                                # 整合の処理は、採用済みの委託を作り直さない
        self.assertEqual(json.dumps(self.dl().get("DL001"), sort_keys=True), old)
        self.assertIn("不整合", out)                                      # 食い違いは表示される（直さない）
        self.assertEqual(self.dl().get("DL001")["status"], "adopted")
        rc, out = self.delegate()                                        # 新しい委託が可能
        self.assertEqual(rc, 0, out)
        r2 = self.dl().get("DL002")
        self.assertEqual(r2["item_hash"], content_hash(self.item()))
        self.assertNotEqual(r2["item_hash"], self.dl().get("DL001")["item_hash"])
        self.assertIn("直した一つ目の条件", Path(r2["request"]["path"]).read_text(encoding="utf-8"))
        self.assertIn("委託中", Permits(self.data).check_before_run(self.item()))     # 新しい委託の間は、重複して実行されない
        self.assertEqual(json.dumps(self.dl().get("DL001"), sort_keys=True), old)      # 過去の履歴は保持
        self.assertEqual([r["id"] for r in self.dl().all()], ["DL001", "DL002"])
        self.ans("receive", "DL002", "--report", self.report("DL002"))
        self.ans("confirm", "DL002", "pass", "--all", "確認した")
        self.assertEqual(self.ans("adopt", "DL002")[0], 0)
        self.assertEqual((self.item()["state"], self.item()["delegation"]), ("adopted", "DL002"))
        self.assertEqual(json.dumps(self.dl().get("DL001"), sort_keys=True), old)


class PastDelegation(D):
    def past(self):
        req = self.f("request.md", "当時の依頼書\nT001 を実装してください\n")
        return self.ans("delegate", "T001", "--to", "claude-code", "--past", "--request", req, "--when", "2026-12-15頃", "--yes")

    def test_past_delegation_is_distinguished_and_has_no_fabricated_approval(self):
        rc, out = self.past()
        self.assertEqual(rc, 0, out)
        r = self.dl().get("DL001")
        self.assertEqual(r["origin"], "retrospective")
        self.assertIsNone(r["approval"])                                  # 承認を作らない
        self.assertEqual(r["retro"]["stated_when"], "2026-12-15頃")      # 人間の申告として別に持つ
        self.assertNotIn("approval", [h["event"] for h in r["history"]])
        self.assertEqual(r["request"]["source"], "attached")
        self.assertEqual(self.item()["state"], "ready")
        txt = self.ans("delegation", "DL001")[1]
        self.assertIn("承認: 記録なし", txt)
        self.assertIn("事後の取り込み", txt)

    def test_past_delegation_full_cycle_without_marker(self):
        self.past()
        rc, out = self.ans("receive", "DL001", "--report", self.f("old_report.md", "T001 の報告。依頼IDの行はない"), "--commit", "deadbee", "--repo", "D:/repo")
        self.assertEqual(rc, 0, out)                                      # 事後の取り込みは、依頼IDなしを許す（対応づけは人間）
        self.assertIn("対応づけは人間の確認", self.ans("delegation", "DL001")[1])
        self.ans("confirm", "DL001", "pass", "--all")
        self.assertEqual(self.ans("adopt", "DL001")[0], 0)
        self.assertEqual(self.item()["state"], "adopted")

    def test_past_requires_request_file_and_rejects_new_only_options_misuse(self):
        self.assertEqual(self.ans("delegate", "T001", "--to", "x", "--past", "--yes")[0], 2)
        self.assertEqual(self.ans("delegate", "T001", "--to", "x", "--when", "昨日", "--yes")[0], 2)
        self.assertEqual(self.dl().all(), [])

    def test_past_report_naming_another_delegation_is_still_refused(self):
        self.past()
        rc, out = self.ans("receive", "DL001", "--report", self.f("x.md", "依頼ID: DL007\n"))
        self.assertEqual(rc, 2)


class NoAiAndIsolation(D):
    def test_no_ai_call_and_no_policy_or_consent_needed(self):
        self.received()
        self.ans("confirm", "DL001", "pass", "--all")
        self.ans("adopt", "DL001")
        self.assertEqual(len(Ledger(self.data).records()), self.ledger0)  # 台帳（AI 呼び出し）は増えない
        self.assertFalse((self.data / "consent.json").exists())

    def test_files_inside_data_dir_are_not_importable(self):
        self.delegate()
        p = self.data / "inside.txt"
        p.write_text("x", encoding="utf-8")
        self.assertEqual(self.ans("receive", "DL001", "--report", str(p))[0], 2)

    def test_list_and_detail_show_history(self):
        self.received()
        self.ans("confirm", "DL001", "pass", "--criterion", "C1")
        out = self.ans("delegations")[1]
        self.assertIn("DL001", out)
        self.assertIn("1/2", out)
        d = self.ans("delegation", "DL001")[1]
        for w in ("外部AIの報告（自己申告", "機械の検証", "人間の確認", "コミット（参照情報", "履歴:"):
            self.assertIn(w, d)
