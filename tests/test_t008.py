"""T008：設定を手で触らずに始められる（ans start / ans status）。同意記録は上限を緩めず、無人運用と独立。Fake のみ・実 AI なし。"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_night_shift import cli, inbox, settings
from ai_night_shift.fsutil import StoreError
from ai_night_shift.ledger import BudgetStop, Ledger, load_policy


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pkg = Path(self.tmp.name) / "pkg"            # 本体の代わり（本体のデータ・設定には触れない）
        (self.pkg / "config").mkdir(parents=True)
        self.data = self.pkg / "data"
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANS_")}   # 環境変数は一切設定しない
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(inbox, "package_dir", lambda: self.pkg)
        q.start()
        self.addCleanup(q.stop)

    def ans(self, *argv, tty=False, answer=None):
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err), \
                mock.patch.object(cli.sys.stdin, "isatty", lambda: tty), \
                mock.patch("builtins.input", lambda *_: answer if answer is not None else (_ for _ in ()).throw(EOFError())):
            rc = cli.main(list(argv))
        return rc, buf.getvalue() + err.getvalue()

    def policy_file(self, obj):
        (self.pkg / "config" / "policy.json").write_text(json.dumps(obj), encoding="utf-8")

    def calls(self, n, profile="haiku"):
        led = Ledger(self.data)
        for i in range(n):
            led.intent(profile, "t", 10, "r%d" % i)

    def consent(self):
        return json.loads((self.data / "consent.json").read_text(encoding="utf-8"))

    def ready_item(self):
        self.ans("add", "文書を整理したい")
        self.ans("plan", "--fake")


class C1C2(T):
    def test_first_start_needs_no_env_or_config_files(self):
        self.assertNotIn("ANS_DATA", os.environ)
        self.assertEqual(inbox.data_dir(), self.pkg / "data")                # 環境変数なしの既定の場所
        rc, _ = self.ans("add", "思いつき")
        self.assertEqual(rc, 0)
        self.assertEqual(len(list((self.data / "inbox").glob("*.txt"))), 1)
        self.assertFalse((self.pkg / "config" / "policy.json").exists())

    def test_start_records_consent_with_safe_initial_cap_and_calls_no_ai(self):
        self.calls(13)
        rc, out = self.ans("start", "--yes")
        self.assertEqual(rc, 0)
        c = self.consent()
        self.assertEqual((c["base_calls"], c["cap"], c["active"]), (13, 13 + settings.DEFAULT_ADD, True))      # 同意時点 + 初期値（暫定 100）
        self.assertEqual(Ledger(self.data).count_profile("haiku"), 13)                  # start は AI を呼ばない（台帳が増えない）
        pol = load_policy(self.pkg, data=self.data)
        self.assertIn("haiku", pol["profiles"])
        self.assertEqual(pol["max_calls_total_by_profile"]["haiku"], 13 + settings.DEFAULT_ADD)
        self.assertEqual((pol["max_calls_per_run"], pol["exec_mode"]), (6, "no_exec"))

    def test_repeated_start_does_not_raise_the_cap(self):
        self.calls(3)
        self.ans("start", "--yes")
        self.calls(2)
        rc, out = self.ans("start", "--yes")
        self.assertEqual(self.consent()["cap"], 3 + settings.DEFAULT_ADD)
        self.assertIn("上限は増えません", out)

    def test_cap_only_rises_by_explicit_add_with_usage_shown(self):
        self.ans("start", "--yes")
        self.assertEqual(self.ans("start", "--add", "5")[0], 2)                         # 非対話で --yes なし：変更しない
        self.assertEqual(self.consent()["cap"], settings.DEFAULT_ADD)
        rc, out = self.ans("start", "--add", "5", "--yes")
        self.assertIn("累計 0 回", out)
        self.assertEqual(self.consent()["cap"], settings.DEFAULT_ADD + 5)

    def test_consent_needs_confirmation(self):
        rc, _ = self.ans("start")                                                       # 非対話・--yes なし
        self.assertEqual(rc, 2)
        self.assertFalse((self.data / "consent.json").exists())
        rc, _ = self.ans("start", tty=True, answer="n")
        self.assertFalse((self.data / "consent.json").exists())
        rc, _ = self.ans("start", tty=True, answer="y")
        self.assertEqual(rc, 0)
        self.assertTrue(self.consent()["active"])

    def test_no_cap_is_applied_without_consent_to_manual_use(self):
        self.policy_file({"profiles": ["fake", "haiku"]})
        pol = load_policy(self.pkg, data=self.data)
        self.assertEqual(pol["max_calls_total_by_profile"], {})                          # 同意なし：新しい累計上限は付かない


class C3(T):
    def test_default_limits_stop_calls_with_no_policy_file(self):
        led = Ledger(self.data)
        pol = load_policy(self.pkg, data=self.data)
        self.assertEqual(pol["profiles"], ["fake"])                                      # 同意なし：実 AI は許可されていない
        self.ans("start", "--yes")
        pol = load_policy(self.pkg, data=self.data)
        self.assertIn("haiku", pol["profiles"])
        self.calls(settings.DEFAULT_ADD)
        with self.assertRaisesRegex(BudgetStop, "合計呼び出し回数の上限"):
            led.gate(pol, "rX", 10, profile="haiku")

    def test_status_shows_limits_and_usage_and_independence(self):
        self.ans("start", "--yes")
        self.calls(4)
        rc, out = self.ans("status")
        self.assertEqual(rc, 0)
        for s in ("同意: あり", "累計呼び出し: 4 回", f"上限 {settings.DEFAULT_ADD} 回（残り {settings.DEFAULT_ADD - 4} 回）", "no_exec", "独立", "保証するものではありません"):
            self.assertIn(s, out)

    def test_status_before_consent(self):
        rc, out = self.ans("status")
        self.assertIn("同意: なし", out)
        self.assertEqual(rc, 0)


class C4C5C6(T):
    def test_profile_omitted_without_consent_stops_before_any_call(self):
        self.ans("add", "x")
        rc, out = self.ans("plan")
        self.assertEqual(rc, 2)
        self.assertIn("ans start", out)
        self.assertEqual(Ledger(self.data).count_profile("haiku"), 0)

    def test_profile_omitted_uses_consented_profile(self):
        self.ans("start", "--yes")
        with mock.patch.object(cli, "_real_adapter", side_effect=RuntimeError("reached adapter haiku")) as m:
            with self.assertRaisesRegex(RuntimeError, "reached adapter"):
                self.ans("plan")
        m.assert_called_once_with("haiku")

    def test_revoked_consent_blocks_default_profile_and_resume_keeps_cap(self):
        self.calls(2)
        self.ans("start", "--yes")
        self.ans("start", "--off")
        rc, out = self.ans("plan")
        self.assertEqual(rc, 2)
        self.assertNotIn("haiku", load_policy(self.pkg, data=self.data)["profiles"])
        self.ans("start", "--yes")                                                        # 再開：上限は増えない
        self.assertEqual(self.consent()["cap"], 2 + settings.DEFAULT_ADD)

    def test_revoke_message_mentions_manual_settings_remain(self):
        self.policy_file({"profiles": ["fake", "haiku"]})
        self.ans("start", "--yes")
        self.ans("start", "--off")
        rc, out = self.ans("status")
        self.assertIn("撤回済み", out)
        self.assertIn("従来どおり使えます", out)
        self.assertEqual(load_policy(self.pkg, data=self.data)["max_calls_total_by_profile"], {})   # 撤回後は同意の上限を付けない

    def test_consent_cannot_bypass_explicit_policy_allow_list(self):
        self.policy_file({"profiles": ["fake"]})
        self.ans("start", "--yes")
        pol = load_policy(self.pkg, data=self.data)
        self.assertEqual(pol["profiles"], ["fake"])
        self.ans("add", "x")
        rc, out = self.ans("plan")
        self.assertEqual(rc, 2)                                                           # 既定のプロファイルは使えない
        self.assertIn("方針ファイルの許可リストに haiku が無い", self.ans("status")[1])

    def test_stricter_policy_cap_wins(self):
        self.policy_file({"max_calls_total_by_profile": {"haiku": 4}})
        self.ans("start", "--yes")
        self.assertEqual(load_policy(self.pkg, data=self.data)["max_calls_total_by_profile"]["haiku"], 4)

    def test_consent_does_not_enable_unattended(self):
        self.ans("start", "--yes")
        self.assertFalse(list(self.data.glob("**/enable*")))
        self.assertNotIn("haiku", load_policy(self.pkg)["profiles"])                      # 無人運用の経路は同意を読まない
        rc, out = self.ans("night", "--status")
        self.assertIn("無人運用の有効化：なし", out)

    def test_allow_requires_confirmation_and_shows_it_once(self):
        self.ready_item()
        rc, out = self.ans("allow", "T001")                                               # 非対話・--yes なし
        self.assertEqual(rc, 2)
        rc, out = self.ans("allow", "T001", tty=True, answer="n")
        self.assertEqual(rc, 1)
        self.assertIn("許可しようとしている仕事", out)
        self.assertIn("no_exec", out)
        self.assertIn("実行が許可されていません", self.ans("run", "--fake")[1])               # 許可なしでは実行されない
        rc, out = self.ans("allow", "T001", tty=True, answer="y")
        self.assertEqual(rc, 0)
        self.assertEqual(out.count("許可しようとしている仕事"), 1)                            # 確認の表示は1回

    def test_allow_with_yes_is_explicit_and_run_returns_result_to_item(self):
        self.ready_item()
        rc, out = self.ans("allow", "T001", "--yes")
        self.assertEqual(rc, 0)
        rc, out = self.ans("run", "--fake")
        self.assertIn("T001: 実行しました", out)
        self.assertIn("実行済み", self.ans("item", "T001")[1])                              # 結果は一覧の仕事に返る

    def test_corrupt_consent_stops_without_change(self):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / "consent.json").write_text("{broken", encoding="utf-8")
        rc, out = self.ans("status")
        self.assertEqual(rc, 2)
        self.assertIn("consent.json", out)

    def test_bom_consent_is_read(self):
        self.ans("start", "--yes")
        p = self.data / "consent.json"
        p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
        self.assertEqual(settings.read(self.data)["cap"], settings.DEFAULT_ADD)


class Quota(T):
    """利用枠の観測の表示（表示のみ。判定には使わない）。"""
    NOW = 1_800_000_000.0

    def observe(self, util7=0.86, util5=0.0, age=3000, overage=False, resets=None):
        from datetime import datetime, timezone
        led = Ledger(self.data)
        ts = datetime.fromtimestamp(self.NOW - age, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        r = resets if resets is not None else self.NOW + 86400
        led._append({"ts": ts, "type": "result", "call_id": "x", "status": "ok", "usage": {}, "model": "m", "stop_reason": "success", "note": "",
                     "quota": {"statuses": ["allowed_warning"], "overage_in_use": overage,
                               "windows": {"five_hour": {"resets_at": r, "utilization": util5}, "seven_day": {"resets_at": r, "utilization": util7}}}})
        return led

    def lines(self, led, **policy):
        pol = dict(load_policy(self.pkg, data=self.data), **policy)
        return "\n".join(settings.quota_lines(settings.quota_observation(led, pol, now=self.NOW)))

    def test_no_observation_is_stated(self):
        out = self.lines(Ledger(self.data))
        self.assertIn("観測がありません", out)

    def test_unit_unconfirmed_shows_raw_value_and_marks_conversion_provisional(self):
        out = self.lines(self.observe())
        for s in ("生の値 0.86", "暫定換算", "未確認", "リセット予定", "allowed_warning", "超過利用: なし", "古い観測です"):
            self.assertIn(s, out)
        self.assertNotIn("現在の正確な値です", out)

    def test_fresh_observation_is_still_not_presented_as_exact(self):
        out = self.lines(self.observe(age=30))
        self.assertIn("現在の正確な値ではありません", out)
        self.assertNotIn("古い観測", out)

    def test_overage_and_passed_reset_are_visible(self):
        out = self.lines(self.observe(overage=True, resets=self.NOW - 10))
        self.assertIn("超過利用: あり", out)
        self.assertIn("過ぎています", out)

    def test_out_of_range_raw_value_is_not_converted_when_unit_unknown(self):
        out = self.lines(self.observe(util7=86))
        self.assertIn("生の値 86", out)
        self.assertIn("換算しません", out)

    def test_display_does_not_change_the_gate_decision(self):
        led = Ledger(self.data, now=lambda: __import__("datetime").datetime.fromtimestamp(self.NOW, __import__("datetime").timezone.utc))
        pol = load_policy(self.pkg, data=self.data)
        before = led.gate(pol, "r1", 10, profile="fake")
        self.observe()
        self.ans("start", "--yes")
        self.ans("status")
        pol2 = load_policy(self.pkg, data=self.data)
        after = Ledger(self.data, now=led._now).gate(pol2, "r1", 10, profile="fake")
        self.assertEqual((before, after), ("unknown:信号の単位が未確認です", "unknown:信号の単位が未確認です"))   # 単位未確認の「不明」のまま。止めも通しもしない

    def test_status_separates_own_call_limits_from_account_quota(self):
        self.observe()
        self.ans("start", "--yes")
        out = self.ans("status")[1]
        self.assertLess(out.index("AI夜勤自身の呼び出し回数の上限"), out.index("契約全体の利用枠"))
        self.assertIn("判定には、ここの値を使っていません", out)


if __name__ == "__main__":
    unittest.main()
