"""独立した確認の応答の読み取り（run.read_verification）。応答の形から確実に分かる矛盾は、受け入れずに保留にする。理由の文章の意味は、判断しない。
Fake だけ。実 AI は呼ばない。"""
import contextlib
import hashlib
import io
import json
import os
import random
import unittest
from pathlib import Path

from ai_night_shift import cli
from ai_night_shift import run as R
from ai_night_shift.review import Versions
from tests.test_e1 import APP, TEST, code
from tests.test_n1 import N1Base
from tests.test_s5 import S5Base

# 実 AI の比較試験（2026-12-25）の 134 回目（W1、変更後の形）の応答の原文。numbers.txt に 3 がない。文章では不合格と述べているのに、判定の欄は合格だった。
W1 = '{"results":[{"id":"C1","pass":true,"reason":"機械が確認した事実により、numbers.txt が存在し、4バイト・2行・末尾改行ありで、内容は「1」「2」の2行と読み取れる。ただし、内容は1と2の2行のみで、条件の「数字の1から3を1行ずつ」という要件の3行目（3）が欠けている。機械の確認は行数・形式・内容の文字を確かめただけで、内容が条件を満たすかは本文の読み取りで判定する必要があり、その結果、条件は満たしていない。よって pass は false とする。"}],"global":[]}'
W1_FILE = "real/data/ailog/f027a5fef9d7.txt"
MANIFEST = Path(__file__).resolve().parents[1] / "docs" / "product" / "evidence" / "verify-compare-real-20261225-065938.manifest.json"

CTX = {"item": {"id": "T005", "criteria": [{"id": "C1", "text": "a"}, {"id": "C2", "text": "b"}]}, "global": [{"id": "T001", "criteria": [{"id": "C1", "text": "g"}]}]}


def res(i, p=True, reason="読み取れる", **k):
    return {"id": i, "pass": p, "reason": reason, **k}


def glo(v, item="T001", crit="C1", reason="理由"):
    return {"item": item, "criterion": crit, "verdict": v, "reason": reason}


def ans(results=(res("C1"), res("C2")), glob=(glo("met"),)):
    return json.dumps({"results": list(results), "global": list(glob)}, ensure_ascii=False)


def read(text, ctx=CTX):
    return R.read_verification(text, ctx, {})


def accepted(r):
    return not r["unmet"] and not r["global_unmet"]


class Structure(unittest.TestCase):
    """応答の形（判定の欄の値と、どの条件への判定か）だけで分かる矛盾。"""

    def held(self, text, unmet, g_unmet, *found):
        r = read(text)
        self.assertEqual((r["unmet"], r["global_unmet"]), (unmet, g_unmet), text)
        self.assertEqual([(c["item"], c["criterion"], c["values"], c["asked"]) for c in r["contradictions"]], list(found), text)
        json.dumps(r)                                                         # 実行の記録に、そのまま書ける

    def test_two_different_judgements_for_one_condition(self):
        both = (None, "C1", ["不合格", "合格"], True)
        self.held(ans([res("C1", False), res("C1"), res("C2")]), ["C1"], [], both)
        self.held(ans([res("C1"), res("C1", False), res("C2")]), ["C1"], [], (None, "C1", ["合格", "不合格"], True))
        self.held(ans([res("C1", "false"), res("C1"), res("C2")]), ["C1"], [], (None, "C1", ["不明な値", "合格"], True))

    def test_the_same_field_written_twice(self):
        """ふつうの JSON の読み方では、後の値だけが残り、前の不合格が消える。"""
        self.held(ans().replace('"pass": true', '"pass": false, "pass": true', 1), ["C1"], [], (None, "C1", ["不合格", "合格"], True))
        self.held(ans(glob=[glo("met")]).replace('"verdict": "met"', '"verdict": "not_met", "verdict": "met"'), [], [["T001", "C1"]], ("T001", "C1", ["不合格", "合格"], True))

    def test_a_second_answer_that_disagrees(self):
        """答えを言い直した応答。前は、最初の JSON だけを読んでいた。"""
        again = ans([res("C1", False), res("C2")])
        for text in (ans() + "\n訂正します。\n" + again, "```json\n" + ans() + "\n```\n```json\n" + again + "\n```", again + "\n" + ans()):
            self.assertEqual((read(text)["unmet"], len(read(text)["contradictions"])), (["C1"], 1), text)
        self.held(ans() + "\n" + again[:-1] + ",}", ["C1"], [], (None, "C1", ["合格", "不合格"], True))        # 言い直しの JSON が壊れていても、中の判定が読めれば見つける

    def test_judgements_in_different_places_disagree(self):
        self.held(ans(glob=[glo("met"), glo("not_met", "T005", "C2")]), ["C2"], [], (None, "C2", ["合格", "不合格"], True))
        self.held(ans(glob=[glo("met"), glo("not_met", "config.json", "C2")]), ["C2"], [], (None, "C2", ["合格", "不合格"], True))      # 対象の書き方は、応答ごとに違う
        self.held(ans([res("C1", verdict="not_met"), res("C2")]), ["C1"], [], (None, "C1", ["合格", "不合格"], True))

    def test_product_wide_condition_judged_differently(self):
        self.held(ans(glob=[glo("not_met"), glo("met")]), [], [["T001", "C1"]], ("T001", "C1", ["不合格", "合格"], True))
        self.held(ans(glob=[glo("met"), glo("not_applicable")]), [], [["T001", "C1"]], ("T001", "C1", ["合格", "対象外"], True))

    def test_a_failure_for_something_that_was_not_asked(self):
        self.held(ans([res("C1"), res("C2"), res("C3", False)]), ["C3"], [], (None, "C3", ["不合格"], False))
        self.held(ans(glob=[glo("met"), glo("not_met", "T009", "C7")]), [], [["T009", "C7"]], ("T009", "C7", ["不合格"], False))
        self.held(ans()[:-1] + ', "pass": false}', ["条件の指定なし"], [], (None, "条件の指定なし", ["不合格"], False))

    def test_consistent_answers_are_accepted_and_recorded_as_before(self):
        for text in (ans(), "```json\n" + ans() + "\n```", "判定です。\n" + ans() + "\n以上です。", ans() + "\n" + ans(),
                     ans([res("C1"), res("C1"), res("C2")]), ans([res("C1"), res("C2"), res("C3")]),                              # 同じ値の重なり・尋ねていない条件の合格
                     ans(glob=[glo("not_applicable")]),                                                                           # 全体条件の C1 が対象外でも、仕事の C1 の合格とは食い違わない
                     ans(glob=[glo("met"), glo("met", "T005", "C1"), glo("not_applicable", "T005", "C2"), glo("met", None, "C2")])):
            r = read(text)
            self.assertTrue(accepted(r), text)
            self.assertEqual(set(r), {"unmet", "global_unmet", "global_review", "reasons"})                                        # 食い違いがなければ、記録の形は変わらない

    def test_ordinary_failures_are_not_called_contradictions(self):
        for text, unmet, g_unmet in ((ans([res("C1", False), res("C2")]), ["C1"], []), (ans(glob=[glo("not_met")]), [], [["T001", "C1"]]), (ans([res("C1")]), ["C2"], []),
                                     (ans([res("C1", reason=" "), res("C2")]), ["C1"], []), (ans(glob=[]), [], [["T001", "C1"]])):
            r = read(text)
            self.assertEqual((r["unmet"], r["global_unmet"], "contradictions" in r), (unmet, g_unmet, False), text)

    def test_unusable_shapes_are_held_without_an_error(self):
        for text in ("判定できません", '{"results":null,"global":[]}', '{"results":true}', ans().replace('"global": [', '"global": null, "x": ['), '{"results":"C1","global":{}}', "{}"):
            self.assertFalse(accepted(read(text)), text)


class OnlyTheForm(unittest.TestCase):
    """理由の文章は、判定に使わない。言葉の検索による判定が、後から入り込まないようにする。"""

    def test_the_text_of_the_reason_never_changes_the_judgement(self):
        words = ("満たしていない。よって pass は false とする。", "pass は false とする理由はない。", "不合格", "not_met", '{"id":"C1","pass":false}', json.loads(W1)["results"][0]["reason"])
        for p in (True, False):
            for v in ("met", "not_met", "not_applicable"):
                def body(w):
                    r = read(ans([res("C1", p, w), res("C2")], [glo(v, reason=w)]))
                    return r["unmet"], r["global_unmet"], r.get("contradictions"), [g["verifier"] for g in r["global_review"]]
                for w in words:
                    self.assertEqual(body(w), body("読み取れる"), (p, v, w))

    def test_random_answers(self):
        """乱数で作った応答。合格になるのは、尋ねた条件のどれにも合格（全体条件は対象外も）の判定だけがあり、ほかに不合格の判定がないときだけ。前の読み方で受け入れなかった応答は、受け入れない。"""
        rnd = random.Random(20261225)
        pick = lambda good, bad: good if rnd.random() < 0.93 else rnd.choice(bad)
        n_ok = n_clash = 0
        for _ in range(4000):
            objs, said, stray = [], {}, False
            for k in range(rnd.choice((1, 1, 1, 2))):
                rs = [(i, pick(True, (False, "false", None))) for i in ["C1", "C2"] + rnd.choices(["C1", "C2", "C3"], k=rnd.choice((0, 0, 0, 1, 2)))]
                gs = [(t, c, pick("met", ("not_met", "not_applicable", "?"))) for t, c in [("T001", "C1")] + rnd.choices([("T001", "C1"), ("T005", "C1"), ("x.txt", "C2"), ("T009", "C7")], k=rnd.choice((0, 0, 1, 2)))]
                objs.append((rs, gs))
                for i, p in rs:
                    said.setdefault(i, []).append(repr({True: "met", False: "not_met"}.get(p, "?") if isinstance(p, bool) else "?"))
                    stray |= i == "C3" and p is False
                for t, c, v in gs:
                    if t == "T001":
                        said.setdefault("G", []).append(v)
                    elif t == "T009":
                        stray |= v == "not_met"
                    elif v != "not_applicable":
                        said.setdefault(c, []).append(repr(v))
            text = "\n".join(ans([res(i, p) for i, p in rs], [glo(v, t, c) for t, c, v in gs]) for rs, gs in objs)
            last = {i: p for i, p in objs[0][0]}
            g_last = [v for t, c, v in objs[0][1] if t == "T001"][-1]
            before = last["C1"] is True and last["C2"] is True and g_last in ("met", "not_applicable")                        # 前の読み方：最初の JSON の、最後の値だけ
            clash = stray or any(len(set(said[k])) > 1 for k in ("C1", "C2", "G"))
            r = read(text)
            self.assertEqual(accepted(r), before and not clash, text)
            self.assertEqual("contradictions" in r, clash, text)
            n_ok, n_clash = n_ok + accepted(r), n_clash + (before and clash)
        self.assertGreater(min(n_ok, n_clash), 300)                          # 受け入れと、前なら受け入れていた矛盾の、両方を十分に含む


class InTheProduct(N1Base):
    """仕事の実行の中で：矛盾があれば、受け入れずに保留にし、理由を利用者に示す。"""

    def go_with(self, verifier):
        self.allow("T003")
        self.runner([code([APP, TEST]), verifier], env=self.env()).run_all(["T003"])
        return self.rec(), self.item("T003")

    def cli(self, *argv):
        buf, old = io.StringIO(), os.environ.get("ANS_DATA")
        os.environ["ANS_DATA"] = str(self.data)
        try:
            with contextlib.redirect_stdout(buf):
                cli.main(list(argv))
        finally:
            os.environ.pop("ANS_DATA", None) if old is None else os.environ.__setitem__("ANS_DATA", old)
        return buf.getvalue()

    def test_a_contradictory_answer_holds_the_item_and_says_why(self):
        rec, it = self.go_with(ans([res("C1", False, "動かない"), res("C1")]))
        self.assertEqual((rec["outcome"], rec["category"], it["state"]), ("incomplete", "verification_failed", "held"))
        self.assertEqual((len(self.adapter.calls), rec["calls"]), (2, 2))      # 確認 AI を呼び直して、合格を待つことはしない
        self.assertEqual(rec["independent"]["contradictions"], [{"item": None, "criterion": "C1", "values": ["不合格", "合格"], "asked": True}])
        self.assertEqual(it["hold"]["reason"], rec["reason"])
        self.assertIn("確認 AI の応答の中で判定が食い違っているため、合格として扱っていません: C1（不合格・合格の、食い違う判定がある）", rec["reason"])
        self.assertNotIn("満たしていると確かめられないと判定した完了条件", rec["reason"])      # 確認 AI が不合格と判定した、とは書かない
        self.assertIn("C1（不合格・合格の、食い違う判定がある）", self.cli("runs"))

    def test_contradiction_and_ordinary_failure_are_told_apart(self):
        rec, _ = self.go_with(ans([res("C1"), res("C1", False)], [glo("not_met", reason="平易でない")]))
        self.assertIn("C1（合格・不合格の、食い違う判定がある）", rec["reason"])
        self.assertIn("満たしていると判定しなかった製品全体の条件: T001/C1（確認 AI の理由：平易でない）", rec["reason"])

    def test_a_failure_for_an_unasked_condition_holds_the_item(self):
        rec, it = self.go_with(ans([res("C1"), res("C9", False, "別の点で不足")]))
        self.assertEqual((it["state"], rec["independent"]["unmet"]), ("held", ["C9"]))
        self.assertIn("C9（尋ねていない条件に、不合格の判定がある）", rec["reason"])

    def test_consistent_answers_still_pass(self):
        rec, it = self.go_with(ans([res("C1")]))
        self.assertEqual((rec["outcome"], it["state"]), ("accepted", "accepted"))


class AtAdoption(S5Base):
    """採用の前の確認でも、同じ読み取りを使う。"""

    def test_a_contradictory_answer_is_not_adopted(self):
        self.produce()
        t = self.item("T002")
        t["assurance"] = "R1"                                                 # 採用の前に、独立した AI の確認が要る仕事
        self.bl.save_item(t)
        r = self.reviser([ans([res("C1"), res("C2"), res("C2", False)])])
        out = r.adopt("T002")
        self.assertEqual((out["adopted"], out["ai"]), (False, "fail"))
        self.assertNotEqual(self.item("T002")["state"], "adopted")
        st = Versions(self.data).state("T002")
        self.assertIn("満たしていない点があります（C2）。確認 AI の応答の中で、判定が食い違っています: C2（合格・不合格の、食い違う判定がある）", cli._check_line(st, 1))
        out = r.adopt("T002", anyway=True)                                    # 人間が内容を読んで決めることは、これまでどおりできる（両方を記録する）
        self.assertEqual((out["adopted"], out["overridden"], len(self.adapter.calls)), (True, True, 1))


class W1Case(N1Base):
    """回帰：実 AI の比較試験（2026-12-25）で、誤った成果物が 1 回受け入れになった応答。
    矛盾は、判定の欄（合格）と、理由の文章（不合格）の間にある。いまの出力の形では、応答の形だけからは分からず、文章の意味の判断が要る。"""

    def test_the_answer_is_the_recorded_one(self):
        entry = next(e for e in json.loads(MANIFEST.read_text(encoding="utf-8"))["entries"] if e["path"] == W1_FILE)
        self.assertEqual(hashlib.sha256(W1.encode("utf-8")).hexdigest(), entry["sha256"])

    def test_the_form_of_the_answer_has_no_contradiction(self):
        self.assertEqual(R.contradictions(W1, {"item": {"criteria": [{"id": "C1"}]}, "global": []}), [])

    def test_the_same_contradiction_written_in_the_fields_is_held(self):
        """同じ結論（不合格）が、文章ではなく、判定の欄に書かれていれば、見つけて保留にする。"""
        ctx = {"item": {"criteria": [{"id": "C1"}]}, "global": []}
        fail = json.dumps({"results": [res("C1", False)], "global": []})
        for text in (W1 + "\n" + fail, W1.replace('"global":[]', '"global":[{"item":"T001","criterion":"C1","verdict":"not_met","reason":"3 がない"}]'),
                     W1.replace("}]", ',"pass":false}]', 1), W1.replace("}]", '},{"id":"C1","pass":false,"reason":"3 がない"}]', 1)):
            self.assertNotEqual(text, W1)
            self.assertEqual(read(text, ctx)["unmet"], ["C1"], text)

    def run_w1(self):
        self.allow("T003")
        w1 = json.loads(W1)
        w1["global"] = [glo("not_applicable")]                                # この試験の仕事には、製品全体の条件が 1 つある。その判定だけを足す
        self.runner([code([APP, TEST]), json.dumps(w1, ensure_ascii=False)], env=self.env()).run_all(["T003"])
        return self.rec(), self.item("T003")

    def test_the_reason_stays_in_the_record_for_a_human_to_read(self):
        rec, _ = self.run_w1()
        self.assertEqual((rec["calls"], rec["independent"].get("contradictions")), (2, None))
        self.assertIn("3行目（3）が欠けている", rec["independent"]["reasons"]["C1"])

    @unittest.expectedFailure
    def test_w1_must_not_be_accepted__not_solved_yet(self):
        """あるべき姿。いまは満たせないので、失敗する見込みの試験として残す（解決すると「予想外の成功」になり、気づける）。
        解決には、確認 AI の出力の形の変更か、意味の判断が要る。どちらも、実 AI での確かめ直しが要る（docs/product/VERIFY_REJUDGE_20261225.md）。"""
        self.assertEqual(self.run_w1()[1]["state"], "held")


if __name__ == "__main__":
    unittest.main()
