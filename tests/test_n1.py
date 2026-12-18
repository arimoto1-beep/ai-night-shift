"""N-1（no_exec：標準の最小構成）と N-2（環境の調査）：Fake と機械検査。実環境・実 AI は使わない。"""
import contextlib
import io
import json
import os
import unittest

from ai_night_shift import cli
from ai_night_shift.ai import FakeAdapter
from ai_night_shift.code import check_state
from ai_night_shift.env import NoExecEnv
from ai_night_shift.ledger import Ledger
from ai_night_shift.review import Reviser, Versions
from ai_night_shift.run import RunStore
from ai_night_shift import survey as S
from tests.test_e1 import APP, TEST, E1Base, code, rev
from tests.test_s4 import verdict


class N1Base(E1Base):
    def env(self, runs=(), caps=None):
        self.fenv = NoExecEnv(self.wsdir.name)
        return self.fenv

    def produce(self):
        self.go([code([APP, TEST])])
        self.assertEqual(self.item("T003")["state"], "accepted")

    def reviser(self, responses=()):
        self.adapter = FakeAdapter(responses)
        return Reviser(self.box, self.bl, Ledger(self.data), self.policy, self.adapter, profile="fake", env=self.env())


class NoExec(N1Base):
    def test_runs_without_executing_and_records_not_run(self):
        self.produce()
        c = self.rec()["result"]["code"]
        self.assertEqual((c["check_state"], c["tests_ok"], c["executes"]), ("not_run", None, False))
        self.assertEqual(c["proposed_checks"], ["python -m unittest"])
        self.assertEqual(self.fenv.runs, [])                                   # 何も実行していない
        d = self.rec()["result"]["deliverable"]
        self.assertIn("テスト未実施", d)
        self.assertIn("python -m unittest", d)

    def test_independent_ai_check_still_required(self):
        self.produce()
        self.assertEqual((self.rec()["calls"], self.rec()["basis"]), (2, "independent_ai"))

    def test_run_method_refuses(self):
        with self.assertRaises(RuntimeError):
            NoExecEnv(self.wsdir.name).run(None, "x", {})

    def test_adopt_blocked_without_human_check(self):
        self.produce()
        r = self.reviser()
        with self.assertRaises(Exception) as cm:
            r.adopt("T003")
        self.assertIn("confirm", str(cm.exception))
        with self.assertRaises(Exception):
            r.adopt("T003", anyway=True)                                       # --anyway でも迂回できない
        self.assertNotEqual(self.item("T003")["state"], "adopted")

    def test_adopt_after_human_pass_and_not_machine_verified(self):
        self.produce()
        r = self.reviser()
        h = r.confirm("T003", "pass", "手元の環境で確認")
        self.assertEqual((h["machine_verified"], h["by"], h["basis"]), (False, "human", "human_report"))
        out = r.adopt("T003")
        self.assertTrue(out["adopted"])
        v = Versions(self.data).get("T003", 1)
        self.assertIsNone(v["tests_ok"])                                       # 機械的な結果は付かない
        ad = Versions(self.data).state("T003")["adoptions"][-1]
        self.assertEqual(ad["check_state"], "not_run")
        self.assertEqual(ad["human_check"], "pass")

    def test_adopt_blocked_after_human_fail(self):
        self.produce()
        r = self.reviser()
        r.confirm("T003", "fail", "動かなかった")
        with self.assertRaises(Exception):
            r.adopt("T003", anyway=True)

    def test_latest_human_check_wins(self):
        self.produce()
        r = self.reviser()
        r.confirm("T003", "fail")
        r.confirm("T003", "pass")
        self.assertTrue(r.adopt("T003")["adopted"])

    def test_confirm_validates(self):
        self.produce()
        r = self.reviser()
        with self.assertRaises(Exception):
            r.confirm("T003", "maybe")

    def test_revision_produces_not_run_version_needing_new_confirm(self):
        self.produce()
        r = self.reviser([rev(("deliverable", ""), changes=[{"path": "calc.py", "content": "def add(a, b):\n    return b + a\n"}],
                              run=["python -m unittest"])])
        r.confirm("T003", "pass")
        rec = r.revise("T003", ["直して"])
        self.assertEqual(rec["status"], "applied")
        self.assertEqual(r.env.runs, [])
        st = Versions(self.data).state("T003")
        self.assertEqual(st["current"], 2)
        v2 = Versions(self.data).get("T003", 2)
        self.assertEqual((v2["check_state"], v2["proposed_checks"]), ("not_run", ["python -m unittest"]))
        self.assertIsNone(Reviser.human_check(st, 2))                          # v1 の確認は v2 に引き継がれない
        self.assertEqual(Reviser.human_check(st, 1)["result"], "pass")
        with self.assertRaises(Exception):
            r.adopt("T003")


class CriteriaMeaning(N1Base):
    """回帰：実 AI 確認（2026-12-14）で、no_exec では AI が「実行していないため未確認」として全条件を met false にし、独立した確認に進めず保留になった。"""
    UNVERIFIED = [{"id": "C1", "met": False, "evidence": "コードを書いたが、実行していないため未確認"}]

    def test_prompt_defines_met_as_implemented_not_verified(self):
        self.produce()
        sent = self.adapter.calls[0].prompt
        self.assertIn("met は「実装した」の意味", sent)
        self.assertIn("実行しないことを理由に false にしない", sent)
        self.assertNotIn("確認コマンドの結果などの根拠で確かめて書く", sent)         # 実行しない環境で、実行結果を求める古い指示が残っていない
        self.assertNotIn("コアが、隔離された環境で実行して", sent)

    def test_executing_env_keeps_the_original_rule(self):
        from ai_night_shift.env import FakeWorkspaceEnv
        t = self.item("T003")
        self.allow("T003")
        r = self.runner([code([APP, TEST]), verdict(("C1",), glob=[("T001", "C1")])], env=FakeWorkspaceEnv(self.wsdir.name, run_results=[{"exit": 0, "stdout": "OK", "seconds": 0.1, "timed_out": False}]))
        r.run_all(["T003"])
        self.assertIn("確認コマンドの結果などの根拠で確かめて書く", self.adapter.calls[0].prompt)

    def test_implemented_claim_proceeds_to_independent_check_with_states(self):
        self.produce()                                                         # met true（実装した）→ 独立した確認まで進む（呼び出し 2 回）
        self.assertEqual(self.rec()["calls"], 2)
        c = self.rec()["result"]["code"]
        self.assertEqual(c["criteria_state"], {"C1": "implemented_unverified"})
        d = self.rec()["result"]["deliverable"]
        self.assertIn("実装済み・実行未確認", d)
        self.assertIn("要求を満たしたことの証明ではありません", d)
        self.assertIn("要求を満たしたことの証明ではありません", self.adapter.calls[1].prompt)      # 独立した確認の AI にも、成果物の一部として伝わる

    def test_ai_saying_not_implemented_still_holds_without_independent_check_and_explains(self):
        self.go([code([APP, TEST], criteria=self.UNVERIFIED)])
        it = self.item("T003")
        self.assertEqual((it["state"], it["hold"]["category"]), ("held", "verification_failed"))
        self.assertEqual(len(self.adapter.calls), 1)                          # AI 自身が未達と答えたものは、書き換えず、独立した確認に進まない
        why = self.rec()["reason"]
        self.assertIn("独立した AI の確認には進んでいません", why)
        self.assertIn("コードを書いたが、実行していないため未確認", why)       # AI の説明が、利用者に見える
        self.assertEqual(self.rec()["result"]["code"]["criteria_state"], {"C1": "not_implemented"})
        self.assertIn("作り手の AI の自己申告で", why)                          # だれの判断で止まったか
        self.assertIn("作り手の AI の説明：", why)
        self.assertNotIn("確認 AI", why)                                       # 行っていない独立した確認の話を、混ぜない


class IndependentFailReason(N1Base):
    """回帰：実 AI の試験（2026-12-18、T002）で、独立した AI の確認が不合格にしたのに、保留の理由が「独立した AI の確認には進んでいません」となり、
    理由の欄に作り手の AI の申告が載っていた。独立した確認を行った事実と、確認 AI の理由を示し、作り手の自己申告と分ける。"""
    WHY = "ファイルが実際に作成されたことは AI の申告にとどまり、確かめられない"
    CLAIM = "numbers.txt を新規作成し、1、2、3 を 1 行ずつ書きました"

    def fail(self, verifier, criteria=None):
        self.allow("T003")
        r = self.runner([code([APP, TEST], criteria=criteria or [{"id": "C1", "met": True, "evidence": self.CLAIM}]), verifier], env=self.env())
        self.out = r.run_all(["T003"])
        return self.rec(), self.item("T003")

    def test_reason_states_that_the_independent_check_ran_and_gives_the_verifiers_reason(self):
        rec, it = self.fail(verdict(("C1",), glob=[("T001", "C1")], ok=False, reason=self.WHY))
        self.assertEqual((rec["outcome"], rec["category"], rec["confidence"]), ("incomplete", "verification_failed", "AI の判定"))
        self.assertEqual(len(self.adapter.calls), 2)                           # 独立した確認は、行われた
        why = rec["reason"]
        self.assertEqual(it["hold"]["reason"], why)                            # 仕事の保留の理由も同じ
        self.assertIn("独立した AI の確認を行い", why)
        self.assertNotIn("進んでいません", why)                                # 事実と逆の文を出さない
        self.assertIn(f"C1（確認 AI の理由：{self.WHY}）", why)                # 不合格にした理由は、確認 AI のもの
        self.assertIn(f"T001/C1（確認 AI の理由：{self.WHY}）", why)           # 製品全体の条件も、確認 AI の理由つき
        self.assertNotIn(self.CLAIM, why)                                      # 作り手の説明を、不合格の理由として載せない
        self.assertIn("作り手の AI は、満たした（実装した）と自己申告していました", why)
        self.assertEqual(rec["independent"]["reasons"]["C1"], self.WHY)        # 記録の中身は、これまでどおり
        self.assertEqual(rec["result"]["criteria"][0]["evidence"], self.CLAIM)

    def test_only_the_criteria_the_verifier_failed_are_listed(self):
        rec, _ = self.fail(json.dumps({"results": [{"id": "C1", "pass": True, "reason": "読み取れる"}],
                                       "global": [{"item": "T001", "criterion": "C1", "verdict": "not_met", "reason": "平易でない"}]}, ensure_ascii=False))
        why = rec["reason"]
        self.assertNotIn("満たしていると確かめられないと判定した完了条件", why)   # C1 は合格
        self.assertIn("確認 AI が、満たしていると判定しなかった製品全体の条件: T001/C1（確認 AI の理由：平易でない）", why)
        self.assertNotIn("進んでいません", why)

    def test_verifier_without_usable_answer_is_reported_as_such(self):
        rec, _ = self.fail("判定できません")                                   # JSON でない応答：判定も理由もない
        why = rec["reason"]
        self.assertIn("独立した AI の確認を行い", why)
        self.assertIn("C1（確認 AI は、合格の判定と理由を示しませんでした）", why)
        self.assertIn("T001/C1（確認 AI は、判定と理由を示しませんでした）", why)
        self.assertNotIn("進んでいません", why)
        self.assertNotIn(self.CLAIM, why)

    def test_pass_without_reason_counts_as_failed_and_says_no_reason(self):
        rec, _ = self.fail(json.dumps({"results": [{"id": "C1", "pass": True, "reason": ""}],
                                       "global": [{"item": "T001", "criterion": "C1", "verdict": "met", "reason": "適用され、満たす"}]}, ensure_ascii=False))
        self.assertEqual(rec["outcome"], "incomplete")                         # 理由のない合格は、合格にしない（これまでどおり）
        self.assertIn("C1（確認 AI は、合格の判定と理由を示しませんでした）", rec["reason"])

    def test_reason_is_shown_by_the_cli(self):
        self.fail(verdict(("C1",), glob=[("T001", "C1")], ok=False, reason=self.WHY))
        buf = io.StringIO()
        old = os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        try:
            with contextlib.redirect_stdout(buf):
                cli.main(["runs"])
        finally:
            os.environ.pop("ANS_DATA", None) if old is None else os.environ.__setitem__("ANS_DATA", old)
        self.assertIn("確認 AI の理由：" + self.WHY, buf.getvalue())
        self.assertNotIn("進んでいません", buf.getvalue())

    def test_states_helper(self):
        from ai_night_shift.code import criteria_states
        obj = {"criteria": [{"id": "C1", "met": True}, {"id": "C2", "met": False}]}
        self.assertEqual(criteria_states(obj, [], False), {"C1": "implemented_unverified", "C2": "not_implemented"})
        self.assertEqual(criteria_states(obj, [{"ok": True}], True), {"C1": "verified_pass", "C2": "not_implemented"})
        self.assertEqual(criteria_states(obj, [{"ok": False}], True), {"C1": "verified_fail", "C2": "not_implemented"})

    def test_adoption_conditions_unchanged(self):
        self.produce()
        with self.assertRaises(Exception):
            self.reviser().adopt("T003")                                       # 人間による確認が要る（実装済みの申告では採用できない）


class AllowMessage(N1Base):
    def test_allow_says_code_is_not_executed(self):
        t = self.item("T003")
        buf = io.StringIO()
        old = os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        try:
            with contextlib.redirect_stdout(buf):
                cli.main(["allow", "T003", "--yes"])
        finally:
            os.environ.pop("ANS_DATA") if old is None else os.environ.__setitem__("ANS_DATA", old)
        self.assertIn("AI が作ったコードを実行しません", buf.getvalue())
        self.assertIn("ans confirm", buf.getvalue())


class CheckState(unittest.TestCase):
    def test_states(self):
        self.assertEqual(check_state([], executes=False), "not_run")
        self.assertEqual(check_state([{"ok": True}], True), "ai_pass")
        self.assertEqual(check_state([{"ok": False}], True), "ai_fail")


class Cli(N1Base):
    def run_cli(self, *argv):
        buf = io.StringIO()
        old = os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        try:
            with contextlib.redirect_stdout(buf):
                rc = cli.main(list(argv))
        finally:
            if old is None:
                os.environ.pop("ANS_DATA")
            else:
                os.environ["ANS_DATA"] = old
        return rc, buf.getvalue()

    def test_env_wiring_default_is_no_exec(self):
        e = cli._env({})
        self.assertEqual((e.name, e.executes), ("no-exec-env", False))
        e = cli._env({"exec_mode": "no_exec"})
        self.assertFalse(e.executes)

    def test_unknown_exec_mode_stops(self):
        with self.assertRaises(cli.StoreError):
            cli._env({"exec_mode": "native"})

    def test_result_shows_four_states_and_confirm(self):
        self.produce()
        rc, out = self.run_cli("result", "T003")
        self.assertEqual(rc, 0)
        self.assertIn("テスト未実施", out)
        self.assertIn("人間による確認: まだ", out)
        self.assertIn("python -m unittest", out)
        rc, out = self.run_cli("confirm", "T003", "pass", "手元で確認した")
        self.assertEqual(rc, 0)
        self.assertIn("機械的に検証した結果としては扱いません", out)
        rc, out = self.run_cli("result", "T003")
        self.assertIn("人間による確認: 合格", out)
        self.assertIn("機械的に検証した結果ではありません", out)


class Survey(unittest.TestCase):
    class Host:
        def __init__(self, system="Windows", **kw):
            self.sys, self.kw = system, kw

        def system(self): return self.sys
        def release(self): return "1"
        def python(self): return "3.11"
        def read_text(self, p): return self.kw.get("files", {}).get(p)
        def which(self, n): return "/x/" + n if n in self.kw.get("tools", ("git", "python")) else None
        def is_elevated(self): return self.kw.get("elevated", False)
        def in_admin_group(self): return self.kw.get("admin", None)
        def win_api(self, d, s): return self.kw.get("api", True)
        def win_appcontainer_sid_derivable(self): return True
        def win_registry_key_exists(self, p): return self.kw.get("applocker", False)
        def landlock_abi(self): return self.kw.get("abi")

    def modes(self, r):
        return {c["mode"]: c for c in r["candidates"]}

    def test_no_exec_always_usable_and_unknowns_stay_unknown(self):
        r = S.survey(self.Host())
        self.assertEqual(r["candidates"][0]["mode"], "no_exec")
        self.assertEqual(r["candidates"][0]["outlook"], "使える")
        ids = {i["id"]: i for i in r["items"]}
        self.assertIsNone(ids["win_appcontainer_create"]["value"])              # 作成は試さない＝未確認
        self.assertIsNone(ids["admin_group"]["value"])
        self.assertEqual(ids["tools"]["value"], ["git", "python"])
        self.assertIn("仮定していない", r["assumed"])

    def test_windows_native_outlook_and_applocker_note(self):
        r = S.survey(self.Host(applocker=True))
        m = [c for c in r["candidates"] if c["mode"].startswith("ネイティブ")][0]
        self.assertIn("見込みあり", m["outlook"])
        self.assertIn("AppLocker", m["reason"])
        r = S.survey(self.Host(api=False))
        m = [c for c in r["candidates"] if c["mode"].startswith("ネイティブ")][0]
        self.assertEqual(m["outlook"], "使えない見込み")

    def test_virtualization_not_assumed_and_dedicated_account_needs_admin(self):
        r = S.survey(self.Host())
        m = self.modes(r)
        self.assertTrue(any(k.startswith("仮想環境") and v["outlook"] == "前提にしない" for k, v in m.items()))
        self.assertTrue(any(k.startswith("専用アカウント") and "仮定しない" in v["outlook"] for k, v in m.items()))

    def test_linux(self):
        r = S.survey(self.Host("Linux", abi=3, files={"/proc/self/status": "Seccomp:\t0\n", "/sys/kernel/security/lsm": "landlock"}))
        m = [c for c in r["candidates"] if c["mode"].startswith("ネイティブ")][0]
        self.assertIn("見込みあり", m["outlook"])
        r = S.survey(self.Host("Linux"))
        m = [c for c in r["candidates"] if c["mode"].startswith("ネイティブ")][0]
        self.assertEqual(m["outlook"], "一部のみ")

    def test_real_host_survey_is_json_serializable_and_runs(self):
        r = S.survey()
        json.dumps(r, ensure_ascii=False)
        self.assertTrue(r["items"])

    def test_cli_saves_result_without_other_changes(self):
        t = Cli("test_env_wiring_default_is_no_exec")
        t.setUp()
        try:
            rc, out = t.run_cli("env-survey")
            self.assertEqual(rc, 0)
            self.assertIn("何も変更していません", out)
            self.assertTrue((t.data / "env_survey.json").exists())
        finally:
            t.doCleanups()


if __name__ == "__main__":
    unittest.main()
