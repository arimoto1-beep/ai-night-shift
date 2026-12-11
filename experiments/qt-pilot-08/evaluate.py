"""予備実験 QT-P08 の評価項目と判定の規則。モデルは呼び出さない。規則は実行前に固定する（計画書 §6、2026-12-11 承認）。

機械的な採点（tasks.grade）と、開発AIの定性的な判定（manual_labels.json）は区別して扱う。
  機械的な採点: 題材ごとの採点の値（0〜1）、完全正答、要件ごとの充足、完走、呼び出し、分解ノード、トークン、費用、時間、
    再実行と強制分割、要件IDの網羅性。
  開発AIの判定: 検証の不合格が誤った不合格か（新しい題材では子作業を自動で採点できないため、不合格はすべて手作業で判定する）、
    不合格の分類 A〜D（QT-P07 と同じ規則）、分割ごと・要件ごとの意味的な充足（「充足」「一部欠落」「欠落」）。
    人間による独立した判定は行っていない（研究上の制約）。
完走: 実行が完了し（停止・無効でない）、呼び出しの上限に達せず、最終成果物がある。完走しなかった実行の採点の値は0とする。
分解しない判断（根で分割しない）も正常な結果として数える。

判定の規則（題材ごとに判定し、3題材を並べて示す。全体をまとめた1つの結論は出さない）
  規則1（H27）題材ごとに、CR の採点の平均が A の平均以上で、CR の完全正答の数が A 以上なら「A 以上の品質」。
  規則2（H28）判定しない。A に対する費用の倍率と品質の差を並べる。
  規則3（H29）3題材の合計で、CT と比べて CR が、(1) 完全正答の数が減らない、(2) 最終成果物で満たされなかった要件の延べ数が
    増えず、意味的な欠落がない、(3) 誤った不合格が増えない、(4) 1実行あたりの再実行＋強制分割が増えない、をすべて満たし、
    かつ採点の平均が CT より0.1以上低い題材がないなら「CR を暫定的な基本方式として維持できる」。
    開発AIの判定がそろうまで、(2) の意味的な欠落と (3) は判定せず、規則3の結論は null とする。
"""

import json
from pathlib import Path

import tasks

MANUAL = Path(__file__).resolve().parent / "manual_labels.json"
METHODS = ("A", "CT", "CR")


def load_manual():
    if not MANUAL.exists():
        return {"verifications": {}, "splits": {}}
    doc = json.loads(MANUAL.read_text(encoding="utf-8"))
    return {"verifications": doc.get("verifications", {}), "splits": doc.get("splits", {})}


def _produced_before(calls, i, node):
    for c in reversed(calls[:i]):
        if c["node"] == node and c["role"].split("_")[0] in ("execute", "integrate"):
            return c
    return None


def _rework(calls, i, node):
    """不合格のあとの手戻り: 同じノードとその子孫への呼び出し（次の同じノードの検証まで）。QT-P07 と同じ。"""
    used, forced = [], False
    for c in calls[i + 1:]:
        if c["node"] == node or c["node"].startswith(node + "."):
            used.append(c)
            forced = forced or (c["node"] == node and c["role"].startswith("decide"))
            if c["node"] == node and c["role"] == "verify":
                break
    return {"calls": len(used), "api_usd": round(sum(c.get("api_usd") or 0 for c in used), 6), "forced_split": forced}


def verifications(run, manual):
    calls = run["call_records"]
    out = []
    for i, c in enumerate(calls):
        if c["role"] != "verify":
            continue
        v = tasks.parse_json(c.get("text"))
        ok = isinstance(v, dict) and v.get("pass") is True
        prod = _produced_before(calls, i, c["node"])
        kind = "integrate" if prod and prod["role"].startswith("integrate") else "execute"
        row = {"index": i, "node": c["node"], "depth": c["node"].count("."), "kind": kind, "pass": ok}
        if not ok:
            lab = manual.get(f"{run['run_id']}/{i}", {})
            row.update(wrong_rejection=lab.get("wrong_rejection"), cls=lab.get("class"), note=lab.get("note"),
                       rework=_rework(calls, i, c["node"]))
            row["large"] = kind == "integrate" or row["rework"]["forced_split"]
        out.append(row)
    return out


def splits(run, manual):
    out, seen = [], {}
    for n in (run.get("trace") or {}).get("nodes", []):
        plan = n.get("plan")
        if not plan:
            continue
        seen[n["id"]] = seen.get(n["id"], 0) + 1
        key = f"{run['run_id']}/{n['id']}/{seen[n['id']]}"
        parent = set(n.get("req_ids") or [])
        kids = [set(ch.get("requirement_ids") or []) for ch in plan["children"]]
        integ = {i.get("requirement_id") for i in plan.get("integration") or [] if isinstance(i, dict)}
        common = set(x for x in plan.get("common") or [] if isinstance(x, str))
        count = {}
        for k in kids:
            for r in k:
                count[r] = count.get(r, 0) + 1
        lab = manual.get(key, {})
        out.append({"key": key, "node": n["id"], "depth": n.get("depth"), "forced": bool(n.get("forced_split")),
                    "parent_reqs": sorted(parent), "children": len(kids),
                    "shared": sorted(r for r, k in count.items() if k > 1), "integration": sorted(integ),
                    "id_coverage_ok": parent <= set().union(*kids, integ, common),
                    "semantic": lab.get("semantic"), "note": lab.get("note")})
    return out


def _plan_shape(run):
    """分解の形（機械的な規則、計画書 §6）: 範囲分割を含む／含まない、強制分割の有無、根で分割しない。"""
    nodes = (run.get("trace") or {}).get("nodes") or []
    kinds = [n.get("split_kind") for n in nodes if n.get("decision") == "split"]
    if run["method"] == "A":
        return "direct"
    if not kinds:
        return "no_split"
    if "range" in kinds:
        return "range_and_stage" if any(k != "range" for k in kinds) else "range"
    return "stage"


def qt_p08(runs_by_id, rows):
    manual = load_manual()
    per_run = {}
    for row in rows:
        run = runs_by_id[row["run_id"]]
        grade = row.get("grade") or {}
        reqs = grade.get("requirements") or {}
        entry = {"task": row["task"], "method": row["method"], "completed": row["completed"],
                 "score": grade.get("score", 0.0) if row["completed"] else 0.0,
                 "all_correct": bool(grade.get("all_correct")) and row["completed"],
                 "unmet_requirements": sorted(r for r, ok in reqs.items() if not ok) if row["completed"]
                 else [r["id"] for r in tasks.public(row["task"])["requirements"]],
                 "failure": row.get("failure"), "status": row["status"], "shape": _plan_shape(run),
                 "root_not_split": row["root_decision"] in ("execute", "direct"),
                 "api_usd": row["api_usd"], "processing_seconds": row["processing_seconds"] or 0,
                 "calls": row["calls"], "nodes": row["tree"]["nodes"]}
        if row["method"] != "A":
            vs = verifications(run, manual["verifications"])
            sp = splits(run, manual["splits"])
            fails = [v for v in vs if not v["pass"]]
            semantic = [lab for s in sp for lab in (s["semantic"] or {}).values()]
            entry.update(
                verifications=len(vs), failures=len(fails),
                failures_at_integration=sum(v["kind"] == "integrate" for v in fails),
                wrong_rejections=sum(v["wrong_rejection"] is True for v in fails),
                unlabeled_failures=sum(v["wrong_rejection"] is None for v in fails),
                failure_classes={c: sum(v.get("cls") == c for v in fails) for c in ("A", "B", "C", "D")},
                reruns=row["tree"]["retries"] + row["tree"]["forced_splits"],
                rework_calls=sum(v["rework"]["calls"] for v in fails),
                rework_usd=round(sum(v["rework"]["api_usd"] for v in fails), 6),
                large_rework=sum(v["large"] for v in fails),
                splits=len(sp), id_coverage_failures=sum(not s["id_coverage_ok"] for s in sp),
                semantic_lost=semantic.count("欠落"), semantic_partial=semantic.count("一部欠落"),
                semantic_unlabeled_splits=sum(s["semantic"] is None for s in sp),
                verification_detail=vs, split_detail=sp)
        per_run[row["run_id"]] = entry
    groups = {}
    for task in tasks.TASK_IDS:
        for method in METHODS:
            xs = [r for r in per_run.values() if r["task"] == task and r["method"] == method]
            if not xs:
                continue
            g = {"runs": len(xs), "completed": sum(r["completed"] for r in xs),
                 "all_correct": sum(r["all_correct"] for r in xs),
                 "score_mean": round(sum(r["score"] for r in xs) / len(xs), 4),
                 "scores": [r["score"] for r in xs],
                 "unmet_requirements": sum(len(r["unmet_requirements"]) for r in xs),
                 "api_usd_mean": round(sum(r["api_usd"] for r in xs) / len(xs), 6),
                 "seconds_mean": round(sum(r["processing_seconds"] for r in xs) / len(xs), 1),
                 "calls_mean": round(sum(r["calls"] for r in xs) / len(xs), 2),
                 "nodes_mean": round(sum(r["nodes"] for r in xs) / len(xs), 2),
                 "root_not_split": sum(r["root_not_split"] for r in xs),
                 "shapes": {s: sum(r["shape"] == s for r in xs) for s in sorted({r["shape"] for r in xs})},
                 "call_limit_hits": sum(str(r["failure"] or "").startswith("call_limit") for r in xs)}
            if method != "A":
                for k in ("verifications", "failures", "failures_at_integration", "wrong_rejections",
                          "unlabeled_failures", "reruns", "rework_calls", "large_rework", "splits",
                          "id_coverage_failures", "semantic_lost", "semantic_partial", "semantic_unlabeled_splits"):
                    g[k] = sum(r[k] for r in xs)
                g["rework_usd"] = round(sum(r["rework_usd"] for r in xs), 6)
                g["reruns_per_run"] = round(g["reruns"] / len(xs), 3)
                g["failure_classes"] = {c: sum(r["failure_classes"][c] for r in xs) for c in ("A", "B", "C", "D")}
            groups[f"{task}/{method}"] = g
    result = {"per_run": per_run, "groups": groups, "rule1": {}, "rule2": {}}
    for task in tasks.TASK_IDS:
        a, ct, cr = (groups.get(f"{task}/{m}") for m in METHODS)
        if a and cr:
            result["rule1"][task] = {"cr_score_ge_a": cr["score_mean"] >= a["score_mean"],
                                     "cr_all_correct_ge_a": cr["all_correct"] >= a["all_correct"],
                                     "at_least_a": cr["score_mean"] >= a["score_mean"]
                                     and cr["all_correct"] >= a["all_correct"]}
        if a:
            result["rule2"][task] = {m: {"usd_ratio_to_a": round(g["api_usd_mean"] / a["api_usd_mean"], 2)
                                         if a["api_usd_mean"] else None,
                                         "seconds_ratio_to_a": round(g["seconds_mean"] / a["seconds_mean"], 2)
                                         if a["seconds_mean"] else None,
                                         "score_diff_from_a": round(g["score_mean"] - a["score_mean"], 4)}
                                     for m, g in (("CT", ct), ("CR", cr)) if g}
    ct = [groups[f"{t}/CT"] for t in tasks.TASK_IDS if f"{t}/CT" in groups]
    cr = [groups[f"{t}/CR"] for t in tasks.TASK_IDS if f"{t}/CR" in groups]
    if ct and cr:
        tot = lambda gs, k: sum(g[k] for g in gs)
        runs_ct, runs_cr = tot(ct, "runs"), tot(cr, "runs")
        complete = tot(ct, "unlabeled_failures") == 0 and tot(cr, "unlabeled_failures") == 0 \
            and tot(cr, "semantic_unlabeled_splits") == 0
        cond = {"1_all_correct_not_fewer": tot(cr, "all_correct") >= tot(ct, "all_correct"),
                "2_no_requirement_loss": (tot(cr, "unmet_requirements") <= tot(ct, "unmet_requirements")
                                          and (tot(cr, "semantic_lost") == 0 if complete else None)),
                "3_wrong_rejections_not_more": (tot(cr, "wrong_rejections") <= tot(ct, "wrong_rejections")
                                                if complete else None),
                "4_reruns_not_more": tot(cr, "reruns") / runs_cr <= tot(ct, "reruns") / runs_ct,
                "5_no_task_score_drop_0_1": all(groups[f"{t}/CR"]["score_mean"] > groups[f"{t}/CT"]["score_mean"] - 0.1
                                                for t in tasks.TASK_IDS if f"{t}/CR" in groups and f"{t}/CT" in groups)}
        result["rule3"] = {"conditions": cond, "labels_complete": complete,
                           "totals": {m: {k: tot(gs, k) for k in ("runs", "all_correct", "unmet_requirements",
                                                                   "wrong_rejections", "reruns", "semantic_lost")}
                                      for m, gs in (("CT", ct), ("CR", cr))},
                           "maintain_cr": (all(cond.values()) if complete else None)}
    return result
