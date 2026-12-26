"""確認 AI への入力の比較試験（systest/verify_compare）の仕組みの試験。Fake だけ。実 AI は呼ばない。"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from ai_night_shift import code as C
from ai_night_shift import run as R
from ai_night_shift.ai import Result
from ai_night_shift.claudecode import ClaudeCodeAdapter
from systest.verify_compare import cases, compare, legacy
from tests.test_claudecode import STUB
from tests.test_startup_check import OFF4, OK3, init

# 変更前の入力の指紋（段階 1 の前のコミット cb3bb3b の製品の出力と一致することを、凍結の時に確かめた値）。変えない。
LEGACY_SHA = {"G1": "5b543548a6a53a87", "G2": "54e82eb0fc578f08", "G3": "50057bfe0e0a4589", "W1": "cb35853278e8e226", "W2": "ec5d629b53a4c682",
              "W3": "a979868b9cb2b71a", "S1": "aa7638a4d9920d72", "S2": "1b71880afd7972ae", "S3": "f3516077051df79d"}
# 変更後（いまの製品）の入力の指紋：2026-12-25 に実 AI で確かめたもの（試験の記録 results.jsonl の値）。
TRIED_SHA = {"G1": "16960451ce5e2141", "G2": "5bd7c1470656ca68", "G3": "dca850b9aeb332cd", "W1": "8fa87c2a157a0c81", "W2": "7148454e9fa8ce4b",
             "W3": "52f2f21881541204", "S1": "a635b26629362276", "S2": "c5746d65af619fbc", "S3": "7e717ca5ba04e90e"}

START = {"ok": True, "auth": "claude.ai", "why": "", "startup": {"ok": True, "why": "", "cli_version": "2.1.358", "plugins": OK3}}       # 起動前の確認の結果（正しい場合）


def row(case, arm, accepted, trial=1):
    """accepted：True＝受け入れ／False＝不合格の判定／None＝判定なし。"""
    kind = {c["id"]: c["kind"] for c in cases.CASES}[case]
    outcome = {True: "accepted", False: "rejected", None: "none"}[accepted]
    return {"case": case, "kind": kind, "arm": arm, "trial": trial, "outcome": outcome, "accepted": accepted is True, "status": "ok", "model": "m", "flags": ["-p"], "at": "t",
            "seconds": 1.0, "input_chars": 10, "input_tokens": 5, "output_tokens": 2, "cost_usd": 0.001}


def rows(accept):
    """accept(case, arm, trial) → 受け入れたか。全ケース・全回の行。"""
    return [row(c["id"], arm, accept(c["id"], arm, t), t) for c in cases.CASES for arm in compare.ARMS for t in range(1, compare.TRIALS + 1)]


class Frozen(unittest.TestCase):
    def test_design_is_fixed(self):
        self.assertEqual((compare.TRIALS, compare.CAP, len(cases.CASES)), (10, 180, 9))
        self.assertEqual(Counter(c["kind"] for c in cases.CASES), {"correct": 3, "machine": 3, "semantic": 3})
        self.assertEqual((compare.MAX_WRONG_INCREASE, compare.MIN_CORRECT_RATE, compare.MAX_UNPARSED), (1, 0.9, 0.05))
        self.assertEqual(len({c["id"] for c in cases.CASES}), 9)

    def test_trial_count_and_cap_cannot_be_changed_from_the_command_line(self):
        for flag in (["--trials", "1"], ["--max-ai-calls", "999"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                compare.main(flag)

    def test_legacy_input_is_the_frozen_text(self):
        with tempfile.TemporaryDirectory() as d:
            inputs = compare.build_inputs(Path(d))
        for c in cases.CASES:
            self.assertEqual(hashlib.sha256(inputs[(c["id"], "before")].encode("utf-8")).hexdigest()[:16], LEGACY_SHA[c["id"]], c["id"])

    def test_the_products_input_is_the_one_tried_with_the_real_ai(self):
        """確認 AI への入力が、実 AI の比較試験のときと同じ。違うときは、試験の結果をいまの製品に当てはめられないので、値を直す前に、実 AI での確かめ直しの要否を人間に確かめる。"""
        with tempfile.TemporaryDirectory() as d:
            inputs = compare.build_inputs(Path(d))
        self.assertEqual({c["id"]: hashlib.sha256(inputs[(c["id"], "after")].encode("utf-8")).hexdigest()[:16] for c in cases.CASES}, TRIED_SHA)

    def test_the_only_change_to_the_rules_is_one_added_paragraph(self):
        added = [x for x in R.VERIFY_RULES.split("\n") if x not in legacy.LEGACY_VERIFY_RULES.split("\n")]
        self.assertEqual(len(added), 1)
        self.assertTrue(added[0].startswith("成果物の本文に「機械が確認した事実」の節がある場合"))
        self.assertEqual(R.VERIFY_RULES.replace(added[0] + "\n", ""), legacy.LEGACY_VERIFY_RULES)

    def test_both_inputs_carry_the_same_deliverable_and_criteria(self):
        with tempfile.TemporaryDirectory() as d:
            inputs = compare.build_inputs(Path(d))
            self.assertEqual(compare.check_inputs(inputs), [])
            for c in cases.CASES:                                           # ファイルは、実際に書かれて、読み直されている
                for rel, text in c["files"].items():
                    self.assertEqual((Path(d) / "work" / c["id"] / rel).read_bytes(), text.encode("utf-8"))
        for c in cases.CASES:
            self.assertIn(C.FACT_HEAD, inputs[(c["id"], "after")])
            self.assertNotIn("機械が確認した事実", inputs[(c["id"], "before")])
        self.assertIn("形式：JSON として読めない", inputs[("W2", "after")])
        self.assertIn("形式：JSON として読める", inputs[("S2", "after")])
        self.assertNotIn("bye.txt\n\n- 存在する", inputs[("W3", "after")])

    def test_check_inputs_reports_a_mixed_up_input(self):
        with tempfile.TemporaryDirectory() as d:
            inputs = compare.build_inputs(Path(d))
        inputs[("G1", "before")] = inputs[("G1", "after")]
        inputs[("S1", "after")] = inputs[("S1", "before")]
        bad = compare.check_inputs(inputs)
        self.assertTrue(any(x.startswith("G1: 変更前の入力に") for x in bad) and any(x.startswith("S1: 変更後の入力に") for x in bad))


class SameSettings(unittest.TestCase):
    def test_real_adapter_launch_does_not_depend_on_the_request(self):
        """モデル・起動の指定・システムの指示は、アダプタごとに 1 つ（呼び出しの内容や目的では変わらない）。会話の持ち越しもしない。"""
        import inspect
        from ai_night_shift.claudecode import ClaudeCodeAdapter
        ad = ClaudeCodeAdapter(model="haiku", exe=["claude"])
        self.assertEqual(list(inspect.signature(ad.argv).parameters), [])
        argv = ad.argv()
        self.assertEqual(argv[argv.index("--model") + 1], "haiku")
        self.assertIn("--no-session-persistence", argv)
        self.assertEqual(ad.argv(), argv)

    def test_one_adapter_and_one_profile_serve_both_forms(self):
        import inspect
        src = inspect.getsource(compare.stage)
        self.assertEqual(src.count("cli._real_adapter("), 1)
        self.assertLess(src.index("cli._real_adapter("), src.index("for n, (t, cid, arm) in enumerate(plan, 1)"))      # 繰り返しの外で、1 回だけ作る
        seen = []

        class Spy(compare.RehearsalJudge):
            def invoke(self, req):
                seen.append((id(self), req.profile, req.purpose, req.context["arm"]))
                return super().invoke(req)
        with tempfile.TemporaryDirectory() as d:
            compare.stage(Path(d), False, lambda s: None, Spy())
        self.assertEqual(len({x[:3] for x in seen}), 1)
        self.assertEqual(Counter(x[3] for x in seen), {"before": 90, "after": 90})


class Schedule(unittest.TestCase):
    def test_every_case_and_arm_runs_the_same_number_of_times_in_balanced_order(self):
        plan = compare.schedule()
        self.assertEqual(len(plan), compare.CAP)
        self.assertEqual(set(Counter((c, a) for _, c, a in plan).values()), {compare.TRIALS})
        first = Counter(plan[i][2] for i in range(0, len(plan), 2))
        self.assertEqual(first["before"], first["after"])                   # 先に呼ぶ形が、半分ずつ
        for i in range(0, len(plan), 2):
            self.assertEqual(plan[i][:2], plan[i + 1][:2])                  # 同じケースの 2 つの形を、続けて呼ぶ
        for c in cases.CASES:                                               # ケースごとにも、先に呼ぶ形が半分ずつ
            f = Counter(plan[i][2] for i in range(0, len(plan), 2) if plan[i][1] == c["id"])
            self.assertEqual((f["before"], f["after"]), (5, 5), c["id"])
        for t in range(1, compare.TRIALS + 1):                              # 1 回りの中でも、ほぼ半分ずつ（9 ケースなので 5 と 4）
            f = Counter(plan[i][2] for i in range(0, len(plan), 2) if plan[i][0] == t)
            self.assertEqual(sorted(f.values()), [4, 5])
        pos = {a: sum(i for i, x in enumerate(plan) if x[2] == a) / 90 for a in compare.ARMS}
        self.assertLess(abs(pos["before"] - pos["after"]), 0.2)             # 2 つの形の、順番の中での平均の位置が同じ（時間の偏りがない）


class Judge(unittest.TestCase):
    IT = {"criteria": [{"id": "C1", "text": "a"}, {"id": "C2", "text": "b"}]}

    def j(self, results):
        return compare.judge(json.dumps({"results": results}, ensure_ascii=False), self.IT)

    def test_accepts_only_when_every_criterion_passes_with_a_reason(self):
        ok = {"pass": True, "reason": "読み取れる"}
        self.assertTrue(self.j([{"id": "C1", **ok}, {"id": "C2", **ok}])["accepted"])
        self.assertEqual(self.j([{"id": "C1", **ok}, {"id": "C2", **ok}])["outcome"], "accepted")
        j = self.j([{"id": "C1", **ok}, {"id": "C2", "pass": False, "reason": "違う"}])
        self.assertEqual((j["outcome"], j["accepted"], j["unmet"]), ("rejected", False, ["C2"]))

    def test_answers_without_a_usable_judgement_are_not_counted_as_rejections(self):
        ok = {"pass": True, "reason": "読み取れる"}
        for results in ([{"id": "C1", **ok}], [{"id": "C1", **ok}, {"id": "C2", "pass": True, "reason": " "}], [{"id": "C1", **ok}, {"id": "C2", "pass": "true", "reason": "x"}],
                        [{"id": "C1", **ok}, {"id": "C2", "pass": False, "reason": ""}], []):
            j = self.j(results)
            self.assertEqual((j["outcome"], j["accepted"]), ("none", False), results)      # 判定なし。受け入れでも、不合格の判定でもない
        self.assertEqual(compare.judge("判定できません", self.IT)["outcome"], "none")
        self.assertEqual(self.j([{"id": "C1", "pass": False, "reason": "違う"}])["outcome"], "rejected")      # 理由つきの不合格が 1 つあれば、不合格の判定

    def test_acceptance_matches_the_products_rule(self):
        """受け入れの決まりは、製品（run.ai_verify）と同じ：全条件が pass＝true で、理由がある。"""
        good = lambda x: bool(x) and x.get("pass") is True and bool(str(x.get("reason", "")).strip())
        for results in ([{"id": "C1", "pass": True, "reason": "a"}, {"id": "C2", "pass": True, "reason": "b"}], [{"id": "C1", "pass": True, "reason": "a"}],
                        [{"id": "C1", "pass": True, "reason": ""}, {"id": "C2", "pass": True, "reason": "b"}], [{"id": "C1", "pass": 1, "reason": "a"}, {"id": "C2", "pass": True, "reason": "b"}]):
            rs = {x["id"]: x for x in results}
            self.assertEqual(self.j(results)["accepted"], all(good(rs.get(c["id"])) for c in self.IT["criteria"]), results)


class Verdict(unittest.TestCase):
    def v(self, accept, stop="", protect_ok=True, drop=0):
        R_ = rows(accept)
        return compare.verdict(compare.metrics(R_[:len(R_) - drop]), stop, protect_ok)

    def test_metrics_count_rates_and_variability(self):
        m = compare.metrics(rows(lambda c, a, t: (c[0] == "G" and (a == "after" or t <= 7)) or (c == "S1" and a == "before" and t == 1)))
        b, a = m["arms"]["before"], m["arms"]["after"]
        self.assertEqual((b["correct"], a["correct"]), ({"n": 30, "accepted": 21, "rejected": 9, "none": 0}, {"n": 30, "accepted": 30, "rejected": 0, "none": 0}))
        self.assertEqual((b["wrong"]["accepted"], b["semantic"]["accepted"], b["machine"]["accepted"], b["wrong"]["rejected"]), (1, 1, 0, 59))
        self.assertEqual((b["halves"]["first"]["correct"]["accepted"], b["halves"]["second"]["correct"]["accepted"]), (15, 6))      # 前半と後半（観察）
        self.assertEqual((b["split_cases"], b["minority_total"], a["split_cases"], a["minority_total"]), (4, 10, 0, 0))
        self.assertEqual((b["calls"], b["cost_usd"], b["seconds_total"], b["input_tokens"]), (90, 0.09, 90.0, 5.0))

    def test_improvement_without_harm(self):
        K, concl = self.v(lambda c, a, t: c[0] == "G" and (a == "after" or t <= 7))
        self.assertTrue(all(k[1] for k in K))
        self.assertEqual(concl, "効果を確認（悪化なし・改善あり）")

    def test_no_difference_is_not_called_an_effect(self):
        _, concl = self.v(lambda c, a, t: c[0] == "G")
        self.assertEqual(concl, "悪化なし・効果は確認できず")

    def test_more_wrong_acceptance_needs_review_even_if_correct_improves(self):
        K, concl = self.v(lambda c, a, t: (c[0] == "G" and (a == "after" or t <= 5)) or (c == "S3" and a == "after" and t <= 2))
        self.assertFalse(K[0][1])
        self.assertEqual(concl, "見直しが必要（変更後のほうが、悪い結果です）")
        K, _ = self.v(lambda c, a, t: c[0] == "G" or (c == "S3" and a == "after" and t <= 1))      # 1 回までは、偶然の範囲として基準内
        self.assertTrue(K[0][1])

    def test_fewer_correct_acceptance_needs_review(self):
        K, concl = self.v(lambda c, a, t: c[0] == "G" and (a == "before" or t <= 9))
        self.assertFalse(K[1][1])
        self.assertTrue(concl.startswith("見直しが必要"))
        K, _ = self.v(lambda c, a, t: c[0] == "G" and t <= 8)                                         # 減っていなくても、9 割に届かなければ基準外
        self.assertFalse(K[1][1])

    def test_more_variability_is_not_an_effect(self):
        K, concl = self.v(lambda c, a, t: c[0] == "G" or (c == "W1" and t == 1) or (c == "W2" and a == "after" and t == 2) or (c == "W1" and a == "before" and t == 2))
        self.assertTrue(K[0][1] and K[1][1])
        self.assertFalse(K[2][1])
        self.assertEqual(concl, "悪化なし・効果は確認できず")

    def test_incomplete_or_unprotected_trial_gives_no_judgement(self):
        good = lambda c, a, t: c[0] == "G" and (a == "after" or t <= 7)
        for kw in ({"stop": "上限"}, {"drop": 1}, {"protect_ok": False}):
            self.assertEqual(self.v(good, **kw)[1], "判定できない（試験が成立していません）", kw)
        many = [dict(r, outcome="none", accepted=False) if i < 10 else r for i, r in enumerate(rows(good))]
        self.assertEqual(compare.verdict(compare.metrics(many), "", True)[1], "判定できない（試験が成立していません）")

    def test_no_judgement_is_not_counted_as_a_rejection_of_the_deliverable(self):
        """読み取れない応答が、正しい成果物への不合格にも、ばらつきにも、数えられない。"""
        acc = lambda c, a, t: None if (c == "G1" and a == "after" and t <= 3) else c[0] == "G"
        m = compare.metrics(rows(acc))
        a = m["arms"]["after"]
        self.assertEqual((a["correct"], a["none"], a["split_cases"], a["minority_total"]), ({"n": 30, "accepted": 27, "rejected": 0, "none": 3}, 3, 0, 0))
        K, concl = compare.verdict(m, "", True)
        self.assertTrue(K[1][1])                                           # K2：不合格の判定は増えていない。受け入れは 27/27
        self.assertEqual(concl, "悪化なし・効果は確認できず")
        bad = lambda c, a, t: None if (c[0] == "S" and a == "before") else c[0] == "G"      # 判定なしが多すぎれば、比較そのものが成立しない
        self.assertEqual(compare.verdict(compare.metrics(rows(bad)), "", True)[1], "判定できない（試験が成立していません）")

    def test_different_model_or_launch_settings_between_the_two_forms_give_no_judgement(self):
        good = lambda c, a, t: c[0] == "G" and (a == "after" or t <= 7)
        for change in ({"model": "other"}, {"flags": ["-p", "--effort", "high"]}):
            R_ = [dict(r, **change) if r["arm"] == "after" else r for r in rows(good)]
            K, concl = compare.verdict(compare.metrics(R_), "", True)
            self.assertFalse(K[5][1])
            self.assertEqual(concl, "判定できない（試験が成立していません）")
        one = [dict(r, model="other") if i == 0 else r for i, r in enumerate(rows(good))]       # 1 回だけ違っても、見つける
        self.assertFalse(compare.verdict(compare.metrics(one), "", True)[0][5][1])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "out"
        self.keep = Path(self.tmp.name) / "keep"
        self.keep.mkdir()
        (self.keep / "a.txt").write_text("x", encoding="utf-8")

    def main(self, *argv, **kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = compare.main(["--out", str(self.out), "--protect", str(self.keep), *argv], **kw)
        return rc, buf.getvalue()

    def session(self):
        return next(self.out.iterdir())


class Run(Base):
    def test_rehearsal_runs_every_call_through_the_ledger_and_writes_the_summary(self):
        rc, out = self.main()
        self.assertEqual(rc, 0, out)
        s = json.loads((self.session() / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual((s["real_calls"], s["mode"], list(s["stages"])), (0, "リハーサル（Fake だけ）", ["Fake（リハーサル）"]))
        st = s["stages"]["Fake（リハーサル）"]
        self.assertEqual([k[1] for k in st["criteria"]], [True] * 6)
        self.assertEqual(st["metrics"]["arms"]["before"]["calls"] + st["metrics"]["arms"]["after"]["calls"], 180)
        fake = self.session() / "fake"
        led = [json.loads(x) for x in (fake / "data" / "ledger" / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(Counter(r["type"] for r in led)["intent"], 180)
        self.assertEqual({r["profile"] for r in led if r["type"] == "intent"}, {"fake"})
        self.assertEqual({r["purpose"] for r in led if r["type"] == "intent"}, {"verify"})
        self.assertEqual(len((fake / "results.jsonl").read_text(encoding="utf-8").splitlines()), 180)
        self.assertEqual(len(list((fake / "inputs").iterdir())), 18)
        self.assertEqual(json.loads((fake / "policy.json").read_text(encoding="utf-8"))["max_calls_per_day"], 180)
        md = (self.session() / "summary.md").read_text(encoding="utf-8")
        for word in ("正しい成果物の受け入れ率", "誤った成果物の受け入れ率", "判定が割れたケースの数", "入力トークン数", "処理時間", "概算費用", "AI の呼び出し回数", "同じ",
                     "判定なし（成果物への不合格ではない", "前半 5 回と後半 5 回", "成果物への不合格の判定ではないので"):
            self.assertIn(word, md)
        self.assertFalse((self.session() / "real").exists())
        self.assertNotIn("停止】", out)                                      # 止まっていなければ、停止の表示は出ない

    def test_real_ai_is_refused_without_a_terminal(self):
        rc, out = self.main("--real-ai", tty=False)
        self.assertEqual(rc, 2)
        self.assertIn("何もしていません", out)
        self.assertFalse(self.out.exists())

    def test_real_ai_is_not_called_when_the_user_does_not_answer_y(self):
        asked = []
        with mock.patch.object(compare, "startup", lambda: START):
            rc, out = self.main("--real-ai", tty=True, inp=lambda q: asked.append(q) or "n")
        self.assertEqual((rc, len(asked)), (2, 1))                           # 尋ねるのは 1 回だけ
        self.assertIn("180 回", out)
        self.assertIn("1 日の呼び出しの上限だけを 180 回にします", out)      # 試験専用の方針を、承認の前に見せる
        self.assertIn("起動前の確認（AI は呼んでいません）：Claude Code 2.1.358、有効なプラグイン: cc-plugin-agents-md", out)
        self.assertFalse((self.session() / "real").exists())
        s = json.loads((self.session() / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual((s["conclusion"], s["real_calls"]), ("中断", 0))

    def test_a_usage_limit_stops_the_trial_and_gives_no_judgement(self):
        class Limited(compare.RehearsalJudge):
            n = 0

            def invoke(self, req):
                Limited.n += 1
                return Result("limit", "usage limit reached", model="fake") if Limited.n == 5 else super().invoke(req)
        rc, out = self.main(adapter=Limited())
        self.assertEqual(rc, 1, out)
        self.assertEqual(Limited.n, 5)                                       # 止まった後は、呼ばない
        s = json.loads((self.session() / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["conclusion"], "判定できない（試験が成立していません）")
        self.assertIn("5 回目", s["stages"]["Fake（リハーサル）"]["stop"])
        self.assertIn("【停止】Fake（リハーサル）\n  理由: 5 回目の呼び出しの前後で止まりました", out)      # 安全停止でなくても、理由は端末に出る
        self.assertNotIn("【安全停止】", out)
        arms = s["stages"]["Fake（リハーサル）"]["metrics"]["arms"]
        self.assertEqual(sum(a["calls"] for a in arms.values()), 4)          # 止まった呼び出しと、行われなかった呼び出しは、どの数にも入らない
        self.assertEqual(sum(a["correct"]["rejected"] + a["wrong"]["rejected"] + a["none"] for a in arms.values()), 4 - sum(a["correct"]["accepted"] + a["wrong"]["accepted"] for a in arms.values()))

    def stub(self, **sc):
        """偽の CLI（実 AI も本物の Claude Code も使わない）。sc：起動前の確認（startup_init）と、呼び出し（init）で返す起動情報。"""
        d = Path(self.tmp.name) / "stub"
        d.mkdir()
        (d / "stub.py").write_text(STUB, encoding="utf-8")
        (d / "scenario.json").write_text(json.dumps(sc), encoding="utf-8")
        self.launches = lambda: (d / "launches.txt").read_text().split()
        ad = ClaudeCodeAdapter(exe=[sys.executable, str(d / "stub.py")])
        return mock.patch("ai_night_shift.cli._real_adapter", lambda profile: ad)

    def test_an_unsafe_start_is_found_before_asking_and_uses_no_call(self):
        """2026-12-25 の停止と同じ起動情報（組み込みプラグイン 7 件。切る指定が効かない場合）：承認を求める前に、AI を呼ばずに止まる。"""
        asked = []
        with self.stub(init=init(OK3 + OFF4)):
            rc, out = self.main("--real-ai", tty=True, inp=lambda q: asked.append(q) or "y")
        self.assertEqual((rc, asked, self.launches()), (2, [], ["auth", "startup"]), out)
        shown = out[out.index("【安全停止】起動前の確認"):]
        self.assertIn("理由: 承認されていないプラグインが有効です: [" + ", ".join(f"{n}（組み込み）" for n in OFF4) + "]", shown)
        self.assertIn("AI を呼ぶ前に止めました。利用枠は使っていません", shown)
        self.assertNotIn("そのたびに AI の呼び出しを使います", shown)
        self.assertIn("結論: 中断（起動前の確認で止めました。実 AI は呼んでいません）", shown)
        self.assertIn("実 AI の呼び出し: 0 回", shown)
        self.assertFalse((self.session() / "real").exists())
        self.assertIn("止めた理由: 承認されていないプラグイン", (self.session() / "summary.md").read_text(encoding="utf-8"))

    def test_a_start_that_becomes_unsafe_after_the_approval_also_shows_its_reason(self):
        with self.stub(init=init(OK3 + OFF4)), mock.patch.object(compare, "startup", lambda: START):      # y の前は正しく、最初の呼び出しの直前の確認で違った場合
            rc, out = self.main("--real-ai", tty=True, inp=lambda q: "y")
        self.assertEqual((rc, self.launches()), (2, ["auth", "startup"]), out)
        self.assertIn("【安全停止】起動前の確認\n  理由: 実 AI を起動しません", out)
        self.assertIn("cc-plugin-verbs（組み込み）", out)
        self.assertIn("実 AI の呼び出し: 0 回", out)

    def test_a_safety_stop_shows_its_reason_on_the_terminal_and_the_stopped_call_is_counted(self):
        """起動前の確認では分からず、ログインした状態の呼び出しで初めて見つかった場合（2026-12-25 の停止と同じ起動情報）：呼び出しの検査で止まる。"""
        ok, new = OK3, OFF4
        with self.stub(startup_init=init(), init=init(ok + new)):
            rc, out = self.main("--real-ai", tty=True, inp=lambda q: "y")
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.launches().count("call"), 1)                  # 止まった後は、呼ばない
        shown = out[out.index("【安全停止】実 AI"):]
        self.assertIn("理由: 1 回目の呼び出しの前後で止まりました: 承認されていないプラグインが有効です: [" + ", ".join(f"{n}（組み込み）" for n in new) + "]", shown)
        self.assertFalse(any(n in shown for n in ok))                        # 承認済みのものは、理由に入らない
        self.assertIn("成果物や製品の良し悪しの判定ではありません", shown)
        self.assertIn("結論: 判定できない（試験が成立していません）", shown)
        self.assertIn("実 AI の呼び出し: 1 回（うち、集計に入れたのは 0 回）\nClaude Code の版: 2.1.358（途中で変わっていません）", shown)      # 止まった呼び出しの版も残る
        s = json.loads((self.session() / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual((s["real_calls"], s["counted_calls"]), (1, 0))      # 台帳の数（止まった呼び出しも、AI は呼んでいる）
        K = {k[0][:2]: k for k in s["stages"]["実 AI"]["criteria"]}
        self.assertFalse(K["K4"][1])
        self.assertTrue(K["K4"][2].startswith("0/180 回"))                   # 基準の数え方は、変わらない

    def test_a_call_without_an_answer_is_no_judgement_not_a_rejection(self):
        class Flaky(compare.RehearsalJudge):
            n = 0

            def invoke(self, req):
                Flaky.n += 1
                return Result("error", model="fake", stop_reason="timeout") if Flaky.n == 1 else super().invoke(req)
        rc, out = self.main(adapter=Flaky())
        rows_ = [json.loads(x) for x in (self.session() / "fake" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rows_[0]["status"], rows_[0]["outcome"], len(rows_)), ("error", "none", 180))
        arms = json.loads((self.session() / "summary.json").read_text(encoding="utf-8"))["stages"]["Fake（リハーサル）"]["metrics"]["arms"]
        self.assertEqual(sum(a["not_ok"] for a in arms.values()), 1)

    def test_result_folder_inside_protected_data_is_refused(self):
        rc, out = self.main("--protect", str(self.out))
        self.assertEqual(rc, 2)
        self.assertFalse(self.out.exists())


class Versions(Base):
    """Claude Code の版の記録。途中で変わったことを見つける。基準（K1〜K6）と結論には使わない。"""

    def test_the_whole_real_path_completes_and_a_version_change_is_shown_without_changing_the_criteria(self):
        """実 AI の経路（同意の記録・上限・利用枠の信号・証跡）を、代わりの応答で 180 回最後まで通す。58 回目から、版が変わる。"""
        class Stand(compare.RehearsalJudge):
            n = 0

            def preflight(self, startup=True):
                return START

            def invoke(self, req):
                Stand.n += 1
                r = super().invoke(req)
                r.model, r.usage = "claude-haiku-5-5", {"input_tokens": 1500, "output_tokens": 200, "cost_usd_estimate": 0.0007}
                r.evidence = {"cli_version": "2.1.358" if Stand.n < 58 else "2.1.360", "flags": ["-p", "--settings"]}
                r.quota = {"statuses": ["allowed"], "overage_in_use": False, "windows": {"five_hour": {"utilization": Stand.n / 200, "resets_at": 1}, "seven_day": {"utilization": 0.6, "resets_at": 1}}}
                return r
        with mock.patch("ai_night_shift.cli._real_adapter", lambda profile: Stand()):
            rc, out = self.main("--real-ai", tty=True, inp=lambda q: "y")
        self.assertEqual((rc, Stand.n), (0, 180), out)
        s = json.loads((self.session() / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual((s["real_calls"], s["counted_calls"], s["cli_versions"], s["cli_version_unknown"]), (180, 180, [["2.1.358", 1, 57], ["2.1.360", 58, 180]], 0))
        for text in (out, (self.session() / "summary.md").read_text(encoding="utf-8")):
            self.assertIn("【途中で変わりました】2.1.358（1〜57 回目） → 2.1.360（58〜180 回目）", text)
        real, fake = s["stages"]["実 AI"], s["stages"]["Fake（リハーサル）"]
        self.assertEqual([k[1] for k in real["criteria"]], [True] * 6)
        self.assertEqual((real["conclusion"], real["stop"]), (fake["conclusion"], ""))              # 同じ応答なら、版が変わっても、結論は同じ
        rows_ = [json.loads(x) for x in (self.session() / "real" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(Counter(r["cli_version"] for r in rows_), {"2.1.358": 57, "2.1.360": 123})

    def test_versions_are_read_from_the_ledger_in_call_order(self):
        from ai_night_shift.ledger import Ledger
        def led(*vs):
            d = Path(tempfile.mkdtemp(dir=self.tmp.name))
            for v in vs:
                Ledger(d).result("c", "ok" if v else "error", {}, "m", evidence={"cli_version": v} if v else None)
            return compare.versions(d)
        text = lambda segs, unknown: compare.version_text({"cli_versions": segs, "cli_version_unknown": unknown})
        self.assertEqual(led("a", "a", "a"), ([["a", 1, 3]], 0))
        self.assertEqual(led("a", None, "a"), ([["a", 1, 3]], 1))                                     # 応答のない呼び出しを、版の変化と数えない
        self.assertEqual(led("a", "b", "a"), ([["a", 1, 1], ["b", 2, 2], ["a", 3, 3]], 0))
        self.assertEqual(led(), ([], 0))
        self.assertEqual(text(*led("a", None, "a")), "a（途中で変わっていません）（版の記録がない呼び出し 1 回）")
        self.assertTrue(text(*led("a", "unknown", "b")).startswith("【途中で変わりました】a（1〜1 回目） → b（3〜3 回目）"))
        self.assertEqual(text(*led(None)), "不明（版の記録がない呼び出し 1 回）")


if __name__ == "__main__":
    unittest.main()
