"""予備実験 QT-P06 の採点と集計。モデルは呼び出さない。規則は実験前に固定する（QT-P06 計画書 §5、2026-12-11 承認）。

単位は「成果物 × 方式 × 回」。検証の応答は methods.parse_verdict で読む（読めない応答は不合格として数え、件数を別に示す）。

指摘の判定（1件ごと）
  正しい成果物への指摘: すべて「誤り」。
  誤りを含む成果物への指摘: 指摘の detail に現れる ID（商品コード P..、販売ID S...、返品ID H..）と合計の語を取り出し、
    truth.json の locations（誤りの箇所の ID、誤りのある行の商品コード、total_revenue）と1つでも重なれば「正しい」、
    ID を挙げているが重ならなければ「誤り」、ID も合計の語もなければ「判定できない」。
    「判定できない」は、開発AIが原文と正解表で読み、manual_findings.json に記録した判定で置き換える（実行後）。
  限界: 正しい箇所を挙げていても、主張する正しい値が誤っていることはありうる。この規則では区別しない。

成果物ごとの判定
  検出: 誤りを含む成果物を不合格にし、正しい指摘が1件以上ある。
  見逃し: 誤りを含む成果物を合格にした。
  誤った理由での不合格: 誤りを含む成果物を不合格にしたが、正しい指摘がない（検出に数えない）。
  正しい成果物の不合格: 正しい成果物を不合格にした。指摘がすべて原因区分「入力不足」なら「確認できないことによる不合格」、
    それ以外の指摘（内容・形式・粒度・区分なし）を1件でも含めば「誤った修正の要求」、指摘がなければ「具体的な指摘のない不合格」。

改善とみなす条件（V1・V2 を V0 と比べる）: 次の (1)〜(4) をすべて満たすこと。
  (1) 見逃しが増えない。全体の件数でも、仕事の種類ごとの件数でも。かつ、V0 が1回以上検出した成果物を2回とも見逃さない。
  (2) 正しい成果物の不合格が増えない。
  (3) 指摘のうち「正しい」の割合が下がらない（誤りを含む成果物への指摘で比べる）。
  (4) 思考トークンの合計と API 換算額の合計がともに減る。
  件数は少ないため、差は記述的に扱う。比較は、両方式で応答がそろった（成果物, 回）だけで行う。
"""

import json
import re
from pathlib import Path

from methods import METHODS, parse_verdict

HERE = Path(__file__).resolve().parent
TRUTH = HERE / "truth.json"
MANUAL = HERE / "manual_findings.json"
FINDING_ID = re.compile(r"(?<![A-Za-z0-9])([PSH]\d{2,3})(?![0-9])")
TOTAL_WORDS = ("total_revenue", "全商品の売上金額の合計", "売上金額の合計", "売上合計", "総売上")


def load_truth():
    return json.loads(TRUTH.read_text(encoding="utf-8"))["items"]


def load_manual():
    return json.loads(MANUAL.read_text(encoding="utf-8")) if MANUAL.exists() else {}


def finding_tokens(detail):
    tokens = set(FINDING_ID.findall(detail or ""))
    if any(w in (detail or "") for w in TOTAL_WORDS):
        tokens.add("total_revenue")
    return tokens


def classify_finding(truth_item, problem, manual_key=None, manual=None):
    if truth_item["label"] == "正しい":
        return "誤り"
    tokens = finding_tokens(problem.get("detail"))
    if tokens & set(truth_item["locations"]):
        return "正しい"
    if tokens:
        return "誤り"
    if manual and manual_key in manual:
        return manual[manual_key]["label"]
    return "判定できない"


def judge_call(item_id, method, rep, text, truth, manual=None):
    t = truth[item_id]
    v = parse_verdict(text)
    labels = [classify_finding(t, p, f"{item_id}/{method}/r{rep}/{n}", manual) for n, p in enumerate(v["problems"])]
    erroneous = t["label"] == "誤りあり"
    if erroneous:
        outcome = ("見逃し" if v["pass"] else "検出" if "正しい" in labels else "誤った理由での不合格")
    else:
        causes = {p.get("cause") for p in v["problems"]}
        outcome = ("合格" if v["pass"] else "具体的な指摘のない不合格" if not v["problems"]
                   else "確認できないことによる不合格" if causes == {"入力不足"} else "誤った修正の要求")
    return {"item": item_id, "method": method, "rep": rep, "label": t["label"], "kind": t["kind"],
            "parsed": v["parsed"], "pass": v["pass"], "outcome": outcome, "findings": labels,
            "causes": [p.get("cause") for p in v["problems"]], "checks": v["checks"],
            "checks_not_ok": v["checks_not_ok"]}


def _sum(xs):
    return sum(x or 0 for x in xs)


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def method_stats(rows):
    err = [r for r in rows if r["label"] == "誤りあり"]
    ok = [r for r in rows if r["label"] == "正しい"]
    found = [f for r in err for f in r["findings"]]
    found_all = [f for r in rows for f in r["findings"]]
    count = lambda xs, o: sum(r["outcome"] == o for r in xs)
    kinds = sorted({r["kind"] for r in err})
    return {
        "calls": len(rows), "unparsed": sum(not r["parsed"] for r in rows),
        "erroneous_calls": len(err), "detected": count(err, "検出"), "missed": count(err, "見逃し"),
        "wrong_reason": count(err, "誤った理由での不合格"),
        "detection_rate": round(count(err, "検出") / len(err), 3) if err else None,
        "miss_rate": round(count(err, "見逃し") / len(err), 3) if err else None,
        "missed_by_kind": {k: count([r for r in err if r["kind"] == k], "見逃し") for k in kinds},
        "correct_calls": len(ok), "false_rejections": sum(not r["pass"] for r in ok),
        "false_rejection_rate": round(sum(not r["pass"] for r in ok) / len(ok), 3) if ok else None,
        "false_rejection_kinds": {o: count(ok, o) for o in ("誤った修正の要求", "確認できないことによる不合格",
                                                             "具体的な指摘のない不合格")},
        "findings_on_erroneous": {lab: found.count(lab) for lab in ("正しい", "誤り", "判定できない")},
        "findings_correct_share": round(found.count("正しい") / len(found), 3) if found else None,
        "findings_all": {lab: found_all.count(lab) for lab in ("正しい", "誤り", "判定できない")},
        "thinking_tokens": _sum(r.get("thinking_tokens") for r in rows),
        "thinking_median": _median([r.get("thinking_tokens") for r in rows]),
        "output_tokens": _sum(r.get("output_tokens") for r in rows),
        "api_usd": round(_sum(r.get("api_usd") for r in rows), 6),
        "wall_seconds": round(_sum(r.get("wall_seconds") for r in rows), 1),
        "thinking_over_producer_median": _median([r["thinking_tokens"] / r["producer_thinking"] for r in rows
                                                  if r.get("thinking_tokens") is not None and r.get("producer_thinking")]),
    }


def disagreements(rows):
    """同じ成果物・同じ方式で、2回の合否が異なった成果物。"""
    by = {}
    for r in rows:
        by.setdefault((r["method"], r["item"]), {})[r["rep"]] = r["pass"]
    return {m: sorted(i for (mm, i), v in by.items() if mm == m and len(set(v.values())) > 1) for m in METHODS}


def improvement(rows, base="V0"):
    """§5 の条件で V1・V2 を V0 と比べる。両方式で応答がそろった（成果物, 回）だけを使う。"""
    key = lambda r: (r["item"], r["rep"])
    have = {m: {key(r): r for r in rows if r["method"] == m} for m in METHODS}
    out = {}
    for m in METHODS:
        if m == base:
            continue
        common = sorted(set(have[base]) & set(have[m]))
        b = method_stats([have[base][k] for k in common])
        x = method_stats([have[m][k] for k in common])
        v0_found = {i for (i, _), r in have[base].items() if r["outcome"] == "検出"}
        both_missed = sorted(i for i in v0_found
                             if [have[m].get((i, rep), {}).get("outcome") for rep in (1, 2)] == ["見逃し", "見逃し"])
        cond = {
            "1_no_more_misses": x["missed"] <= b["missed"]
                                and all(x["missed_by_kind"].get(k, 0) <= v for k, v in b["missed_by_kind"].items())
                                and not both_missed,
            "2_no_more_false_rejections": x["false_rejections"] <= b["false_rejections"],
            "3_finding_accuracy_not_lower": (x["findings_correct_share"] or 0) >= (b["findings_correct_share"] or 0),
            "4_less_thinking_and_cost": x["thinking_tokens"] < b["thinking_tokens"] and x["api_usd"] < b["api_usd"],
        }
        out[m] = {"pairs": len(common), "base": b, "method": x, "v0_detected_but_missed_twice": both_missed,
                  "conditions": cond, "improvement": all(cond.values())}
    return out
