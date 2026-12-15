"""S6-4（朝の報告）：Fake と機械検査。AI は呼ばない。実測・推定・不明を区別して表示する。"""
import contextlib
import io
import unittest
from datetime import timedelta
from unittest import mock

from ai_night_shift import cli, night
from ai_night_shift.ai import Result
from ai_night_shift.ledger import Ledger
from tests.test_s6 import NOW, H, q
from tests.test_s6_night import N, ok


class Report(N):
    def rep(self, hours=24, real=False, **pol):
        # 実行の記録（RunStore）は実時刻で書かれるので、仕事を実行する試験は、実時刻で組み立てる
        return "\n".join(night.build_report(self.data, dict(self.policy, **pol), now=None if real else self.clock(), hours=hours))

    def snapshot(self):
        return sorted((str(p.relative_to(self.data)), p.stat().st_size) for p in self.data.rglob("*") if p.is_file())

    def test_empty_state_marks_unknown_and_needs_nothing(self):
        r = self.rep(quota_unit=None)
        self.assertIn("実行した仕事 0 件", r)
        self.assertIn("【不明】（信号がまだ得られていません）", r)
        self.assertIn("AI夜勤自身の消費：【不明】", r)
        self.assertIn("今はありません", r)
        self.assertIn("制限なし", r)

    def test_report_writes_nothing_and_calls_no_ai(self):
        self.allow("T002")
        self.tick([ok(quota=q(five=0.2, week=0.1))])
        before, calls = self.snapshot(), Ledger(self.data).count_calls()
        self.rep()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(Ledger(self.data).count_calls(), calls)

    def test_ran_work_calls_cost_and_observation(self):
        self.allow("T002")
        self.tick([ok(quota=q(five=0.2, week=0.1)), Result("ok", "{}")], clock=False)
        r = self.rep(real=True)
        self.assertIn("実行した仕事 1 件", r)
        self.assertIn("T002", r)
        self.assertIn("ans result T002", r)
        self.assertIn("AI の呼び出し【実測】", r)
        self.assertIn("【CLI報告・概算費用】", r)
        self.assertIn("実測値ではない", r)
        self.assertNotIn("費用の見積り【実測】", r)
        self.assertIn("アカウント全体の利用枠【実測】", r)
        self.assertIn("普段使いを含む", r)
        self.assertIn("確認と採用", r)                      # 判断が必要：成果物の確認
        self.assertIn("人が確かめたことではありません", r)

    def test_unit_unconfirmed_is_not_treated_as_a_value(self):
        self.allow("T002")
        self.tick([ok(quota=q(five=0.2, week=0.1))], quota_unit=None)
        r = self.rep(quota_unit=None)
        self.assertIn("単位が未確認のため、判定には使っていません【不明】", r)
        self.assertIn("【不明】（利用枠の単位が未確認", r)
        self.assertIn("利用枠の状態が不明なまま呼び出した回数【実測】", r)

    def test_estimate_is_labelled_and_caveated(self):
        led = Ledger(self.data, now=self.clock)
        for w in (0.10, 0.13):
            cid = led.intent("fake", "run", 1, "x")
            led.result(cid, "ok", {}, "fake", quota=q(five=0.1, week=w))
            self.clock.t += 60
        r = self.rep()
        self.assertIn("補正前の観測差分【実測の差】0.030 → 安全側の補正後【推定】0.040", r)
        self.assertIn("消費ゼロとは判断しません", r)
        self.assertIn("保証された上限ではありません", r)
        self.assertIn("過大評価と", r)
        self.assertIn("過小評価", r)
        self.assertIn("消費を求められない呼び出し 1 回【不明】", r)

    def test_stale_observation_is_marked_old(self):
        led = Ledger(self.data, now=self.clock)
        cid = led.intent("fake", "run", 1, "x")
        led.result(cid, "ok", {}, "fake", quota=q(five=0.2, week=0.1))
        self.clock.t += 2 * H
        self.assertIn("古い（120 分前）", self.rep())

    def test_stop_reason_and_next_time(self):
        self.allow("T002")
        self.tick([Result("limit")])
        r = self.rep()
        self.assertIn("停止の理由：AI サービスが利用上限を示す結果を返しました（根拠の種類は記録されていません）。原因は確認できていません", r)      # 根拠が不明なとき、利用上限に達したと断定しない
        self.assertIn("次に実行できる時刻：", r)
        self.assertIn("pause 1", r)

    def test_halt_is_reported_with_the_way_out(self):
        night.set_halt(self.data, "overage", "追加利用の兆候")
        r = self.rep()
        self.assertIn("HALT（overage）", r)
        self.assertIn("解除するまで、実行しません", r)
        self.assertIn("--clear-halt", r)

    def test_held_reason_and_discovered_work(self):
        it = self.item("T003")
        it["state"], it["hold"] = "held", {"kind": "direct_incomplete", "category": "budget", "confidence": "確定", "reason": "呼び出しの上限"}
        self.bl.save_item(it)
        new = self.item("T004")
        new.update(id="T009", title="AI が見つけた仕事", origin="ai_discovered", state="organized",
                   created_utc="2099-01-01T00:00:00.000Z", discovered_from={"item": "T002", "run": "R001", "reason": "x"})
        self.bl.save_item(new)
        r = self.rep()
        self.assertIn("保留した仕事 1 件", r)
        self.assertIn("T003", r)
        self.assertIn("直接実行では完了できませんでした", r)
        self.assertIn("AI が見つけた新しい仕事 1 件（実行は未許可）", r)
        self.assertIn("T009", r)
        self.assertIn("見つけた仕事 1 件を、実行するか判断する", r)
        self.assertIn("保留 1 件の扱い", r)

    def test_enablement_problem_needs_a_decision(self):
        en = night.create_enablement(self.data, dict(self.policy, hd3_decision={"text": "t"}), profile="fake", now=self.clock(), confirmed=True,
                                     overage_checked=True, ceilings=dict(max_calls_per_week=5, quota_own_week_share=.1, quota_own_session_share=.03,
                                                                         quota_week_ceiling=.7, quota_five_hour_stop_at=.6))
        self.assertNotIn("無人運用の有効化が使えません", self.rep())
        self.clock.t += 31 * 86400
        self.assertIn("無人運用の有効化が使えません：有効化の期限が切れています", self.rep())

    def test_window_limits_what_is_counted(self):
        self.allow("T002")
        self.tick([ok(), Result("ok", "{}")])
        self.clock.t += 3 * 86400
        r = self.rep(hours=24)                       # 模擬の時計が 3 日進んだ後：窓の外
        self.assertIn("実行した仕事 0 件", r)
        self.assertIn("AI の呼び出し【実測】0 回", r)

    def test_latest_file_is_written_at_session_end(self):
        self.allow("T002")
        self.tick([ok(), Result("ok", "{}")], clock=False)
        text = (self.data / "night" / "LATEST.md").read_text(encoding="utf-8")
        self.assertIn("夜の記録", text)
        self.assertIn("T002", text)

    def test_latest_file_is_written_even_when_skipped(self):
        night.set_halt(self.data, "auth", "x")
        self.tick([])
        self.assertIn("HALT（auth）", (self.data / "night" / "LATEST.md").read_text(encoding="utf-8"))

    def test_morning_command_prints_the_report_first(self):
        self.allow("T002")
        self.nrunner([ok(), Result("ok", "{}")]).run_all(["T002"])
        buf = io.StringIO()
        with mock.patch.object(cli, "Inbox", lambda: self.box), mock.patch.object(cli, "data_dir", lambda: self.data), contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main(["morning", "--hours", "48"]), 0)
        out = buf.getvalue()
        self.assertIn("■ 夜の記録（直近 48 時間", out)
        self.assertLess(out.index("夜の記録"), out.index("確認してほしい成果物"))


if __name__ == "__main__":
    unittest.main()
