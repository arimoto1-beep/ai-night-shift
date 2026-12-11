"""予備実験 QT-P07 の段階0：既存ログの調査（モデルの呼び出しなし。計画書 §4）。

QT-P03〜QT-P05 の生ログ（Git 管理外の results/）を読む。
  splits     分割の判断ごとの要件の割り当て（同じ要件を複数の子作業に割り当てたか、全要件を受け取った子作業）
  failures   検証の不合格の一覧（分類のための原文の抜き出し。開発AIが読み、stage0_labels.json に分類を記録する）
  summary    機械的な集計と、stage0_labels.json の分類の集計を stage0.json に書き出す
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
SOURCES = {"P03": RESULTS / "qt-pilot-03" / "20261210-133350",
           "P04": RESULTS / "qt-pilot-04" / "20261210-180012",
           "P05": RESULTS / "qt-pilot-05" / "20261211-085738"}
LABELS = HERE / "stage0_labels.json"
CLASSES = ("A", "B", "C", "D")  # 計画書 §4 の分類（A 要件の範囲の不一致、B 責任範囲外の確認、C 出力の境界のあいまいさ、D その他）
REQ_LINE = re.compile(r"^- (R\d+): ", re.M)


def parse_json(text):
    text = (text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return None


def _calls(run_dir):
    for d in sorted(p for p in run_dir.iterdir() if p.is_dir()):
        c = json.loads((d / "call.json").read_text(encoding="utf-8"))
        yield d, c


def _runs():
    for pilot, base in SOURCES.items():
        for run_dir in sorted(p for p in base.glob("r*-*") if p.is_dir() and not p.name.endswith("-A")):
            yield pilot, run_dir


def _contract_part(prompt, mark):
    body = prompt.split(mark, 1)[-1]
    return body


def _goal(contract):
    m = re.search(r"^目的: (.*)$", contract, re.M)
    o = re.search(r"^成果物: (.*)$", contract, re.M)
    return (m.group(1) if m else ""), (o.group(1) if o else "")


def splits():
    """分割の判断ごとの要件の割り当て。"""
    rows = []
    for pilot, run_dir in _runs():
        for d, c in _calls(run_dir):
            if not c["role"].startswith("decide"):
                continue
            v = parse_json(c.get("text"))
            if not isinstance(v, dict) or not v.get("children"):
                continue
            prompt = (d / "prompt.txt").read_text(encoding="utf-8")
            parent = sorted(set(REQ_LINE.findall(_contract_part(prompt, "===== 判断する仕事 ====="))))
            if not parent:
                continue
            children = [sorted({r for r in (ch.get("requirement_ids") or []) if isinstance(r, str)})
                        for ch in v["children"] if isinstance(ch, dict)]
            count = Counter(r for ch in children for r in ch)
            rows.append({"pilot": pilot, "run": run_dir.name, "call": d.name, "node": c["node"],
                         "depth": c["node"].count("."), "parent_reqs": parent, "children": children,
                         "shared": sorted(r for r, n in count.items() if n > 1),
                         "children_with_all": sum(len(parent) > 1 and set(ch) >= set(parent) for ch in children)})
    return rows


def failures():
    """検証の不合格の一覧。続く処理は、同じノードの次の呼び出しの役割から決める
    （実行・統合ならやり直し、判断なら強制分割、なければ未検証で採用）。"""
    rows = []
    for pilot, run_dir in _runs():
        calls = list(_calls(run_dir))
        for i, (d, c) in enumerate(calls):
            if c["role"] != "verify":
                continue
            v = parse_json(c.get("text"))
            if isinstance(v, dict) and v.get("pass") is True:
                continue
            node = c["node"]
            nxt = next((c2["role"] for _, c2 in calls[i + 1:] if c2["node"] == node), None)
            follow = ("やり直し" if nxt and nxt.split("_")[0] in ("execute", "integrate") else
                      "強制分割" if nxt and nxt.startswith("decide") else "未検証で採用")
            prompt = (d / "prompt.txt").read_text(encoding="utf-8")
            contract = _contract_part(prompt, "===== 検証する仕事 =====").split("===== 成果物 =====")[0]
            goal, output = _goal(contract)
            probs = v.get("problems") if isinstance(v, dict) else None
            rows.append({"key": f"{pilot}/{run_dir.name}/{d.name}", "pilot": pilot, "node": node,
                         "goal": goal, "output_spec": output,
                         "reqs": sorted(set(REQ_LINE.findall(contract))),
                         "problems": [{"req": p.get("requirement_id"), "cause": p.get("cause"),
                                       "detail": p.get("detail")} for p in (probs or []) if isinstance(p, dict)],
                         "follow": follow, "api_usd": c.get("api_usd")})
    return rows


def summary():
    sp, fl = splits(), failures()
    labels = json.loads(LABELS.read_text(encoding="utf-8")) if LABELS.exists() else {}
    labels.pop("_note", None)
    by_pilot = {}
    for r in sp:
        b = by_pilot.setdefault(r["pilot"], {"splits": 0, "children": 0, "splits_with_shared": 0,
                                             "children_with_all": 0, "shared_req_ids": Counter()})
        b["splits"] += 1
        b["children"] += len(r["children"])
        b["splits_with_shared"] += bool(r["shared"])
        b["children_with_all"] += r["children_with_all"]
        b["shared_req_ids"].update(r["shared"])
    by_depth = Counter((r["depth"], bool(r["shared"])) for r in sp)
    cls = {p: Counter() for p in SOURCES}
    follow = {c: Counter() for c in CLASSES}
    missing = []
    for f in fl:
        lab = labels.get(f["key"])
        if not lab:
            missing.append(f["key"])
            continue
        cls[f["pilot"]][lab["class"]] += 1
        follow[lab["class"]][f["follow"]] += 1
    abc = sum(n for p in cls.values() for k, n in p.items() if k in ("A", "B", "C"))
    result = {
        "splits_by_pilot": {p: {**{k: v for k, v in b.items() if k != "shared_req_ids"},
                                "shared_req_ids": dict(sorted(b["shared_req_ids"].items()))}
                            for p, b in by_pilot.items()},
        "splits_by_depth": {f"depth{d}": {"splits": by_depth[(d, True)] + by_depth[(d, False)],
                                          "with_shared": by_depth[(d, True)]}
                            for d in sorted({d for d, _ in by_depth})},
        "failed_verifications": len(fl),
        "class_by_pilot": {p: dict(sorted(c.items())) for p, c in cls.items()},
        "class_total": dict(sorted(sum(cls.values(), Counter()).items())),
        "follow_by_class": {c: dict(v) for c, v in follow.items()},
        "abc_total": abc, "proceed_to_stage1": abc >= 5, "unlabeled": missing,
    }
    (HERE / "stage0.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                      newline="\n")
    return result


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    out = {"splits": splits, "failures": failures, "summary": summary}[cmd]()
    print(json.dumps(out, ensure_ascii=False, indent=1))
