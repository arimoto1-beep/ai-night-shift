"""予備実験 QT-P07 の採点と集計。モデルは呼び出さない。規則は実行前に固定する（QT-P07 計画書 §5、2026-12-11 承認）。

QT-P05 の evaluate.py（タグ research/qt-pilot-05）を複製し、qt_p07() を加えた。既存の抽出規則・採点は変えていない。

評価項目（実行ごと、方式ごと）
  正確性: 最終成果物の完全正答と要件ごとの充足（design.grade）。子作業の成果物の値の正誤（node_eval、参照値との比較）。
  誤った不合格: 検証の不合格のうち、検証された成果物がそのノードの目的・出力の指定（CR では完了条件も）に照らして
    正しかったもの。node_eval で抽出でき、誤りが0件なら自動で「誤った不合格」、誤りがあれば「正しい不合格」。
    抽出できない成果物（販売だけの金額など、採点のキーにない値）は、開発AIが参照値と原文で判定し manual_labels.json に記録する。
    不合格はすべて、段階0と同じ分類 A〜D も開発AIが記録する（A 要件の範囲の不一致、B 責任範囲外の確認、
    C 出力の境界のあいまいさ、D その他）。
  要求の欠落: (1) 要件IDの網羅性（機械的）: 分割ごとに、親の要件IDがすべて、子作業の requirement_ids
    （CR は integration・common も）に含まれるか。(2) 意味的な充足（開発AIの判定）: 分割ごとに、親の要件の文の各部分が、
    どれかの子作業の目的・出力（CR は完了条件）か統合の段階に含まれているか。要件ごとに「充足」「一部欠落」「欠落」。
    (3) 最終成果物で満たされなかった要件（design.grade）。(1) と (2) は区別して示す。
  再実行回数: 検証の不合格による再実行（retries）と強制分割（forced_splits）。
  分解ノード数・トークン数・費用: tree_stats・呼び出しの記録から。
人間が求めた観点（2026-12-11）
  観点1 同じ要件を複数の子作業に割り当てた分割で、その重複が必要だったか（開発AIの判定。要件ごとに「必要」「不要」。
    必要＝各子作業の目的が、その要件の文の異なる部分を使う）。
  観点2 CR の子作業の完了条件と、実際に要求された成果物（親が統合で使う内容、出力の指定）が一致していたか（開発AIの判定）。
  観点3 CR で統合の段階に振り分けた要件が、最終成果物で満たされたか（design.grade の要件ごとの結果）。
  観点4 大きな手戻り: 不合格のあとに行った呼び出し（同じノードとその子孫、次の同じノードの検証まで）の回数と換算額。
    強制分割を伴うもの、分割したノード（統合の検証）での不合格によるものを「大きな手戻り」として別に数える。
改善とみなす条件（CR を CT と比べる）: 次の4つをすべて満たすこと。
  (1) 最終成果物の完全正答の数が減らない。
  (2) 要求の欠落がない: 最終成果物で満たされなかった要件の延べ数が増えず、CR の分割に意味的な「欠落」がない。
  (3) 誤った不合格の数が減る。
  (4) 1実行あたりの再実行回数（再実行＋強制分割）が増えない。
  費用・トークン・ノード数は判定に含めず記述的に示す。件数が少ないため、差は記述的に扱う。
  この判定は CR 全体の効果であり、個々の変更要素（4項目・振り分け・検証の範囲）の効果は分けられない。

以下は QT-P04・QT-P05 の説明のまま。

予備実験 QT-P04 の中間成果物の評価と、最終統合担当の行動の集計。モデルは呼び出さない。

QT-P03 の evaluate.py（タグ research/qt-pilot-03）を複製し、次を事前に変更した（QT-P04 計画書 §6）。
  返品前の金額を表すキー sales_amount を売上金額（revenue）として読まない（QT-P03 で誤判定1件）。
  JSON として読めない成果物を json_invalid として記録し、内容の誤りと分ける（開発AIが原文で確認する）。
  写した入力データの行を数える: 成果物の中の1つのオブジェクトまたは配列が、販売ID・返品ID と、
    その行のほかの項目の値2つ以上を同時に持つとき、その行を「写した行」とする。
以下は QT-P03 の説明のまま。

QT-P02 の evaluate.py を複製し、QT-P02 で見つかった限界に事前に対応した（QT-P03 計画書 §5）。
  集合の項目（無効な販売・無効な返品・発注対象）は、成果物に現れたIDを担当範囲とみなし、その範囲に限って比べる。
    有効な行の一覧から補完した集合は、全IDを担当範囲とする。従来の全体との比較も併記する。
  「S051: 数量が0」のような文字列は、先頭のIDが既知のIDなら、そのIDとして読む。
F2 の規則は使わないが、QT-P02 と同じまま残した。

抽出規則は実験前に固定する（QT-P02 計画書 §6）。成果物の JSON を再帰的にたどり、既知のID
（商品コード、販売ID、返品ID、講座ID）に結び付いた値だけを、下の固定のキー名で取り出す。
抽出できなかった成果物は「抽出不能」とし、開発AIが原文を確認して判定と根拠を別に記録する。
"""

import json
import re
from pathlib import Path

import design

MANUAL = Path(__file__).resolve().parent / "manual_labels.json"

# ---------------------------------------------------------------- 抽出規則（固定）

F1_FIELD_KEYS = {
    "net_quantity": {"net_quantity", "純販売数量", "net_qty", "net_sales_quantity"},
    "revenue": {"revenue", "売上金額", "net_revenue"},
    "ending_stock": {"ending_stock", "月末在庫", "end_stock", "closing_stock", "ending_inventory"},
}
F1_CODE_KEYS = {"code", "コード", "item", "item_code", "商品コード", "product_code"}
F1_SET_KEYS = {
    "invalid_sales": {"invalid_sales", "invalid_sale_ids", "無効な販売", "無効な販売ID", "無効販売"},
    "invalid_returns": {"invalid_returns", "invalid_return_ids", "無効な返品", "無効な返品ID", "無効返品"},
    "reorder": {"reorder", "reorder_items", "発注対象", "発注が必要な商品"},
}
F1_VALID_KEYS = {  # 有効な行の一覧。無効の一覧が出力にない場合だけ、全IDとの差で無効の集合とする
    "invalid_sales": {"valid_sales", "valid_sale_ids", "有効な販売"},
    "invalid_returns": {"valid_returns", "valid_return_ids", "有効な返品"},
}
F1_TOTAL_KEYS = {"total_revenue", "売上金額の合計", "total_sales"}
F1_ID_KEYS = {"id", "sale_id", "販売ID", "return_id", "返品ID", "code", "コード"}
F2_SESSION_KEYS = {"session", "session_id", "講座ID", "講座", "id"}
F2_DAY_KEYS = {"day", "日", "実施日"}
F2_SLOT_KEYS = {"slot", "時間枠"}
F2_ROOM_KEYS = {"room", "教室"}


def unwrap(text):
    """子の成果物 {"result":..., "notes":...} の中身を返す。result が JSON 文字列ならそれも読む。"""
    value = design.parse_json(text)
    if isinstance(value, dict) and "result" in value and set(value) <= {"result", "notes"}:
        value = value["result"]
        if isinstance(value, str):
            value = design.parse_json(value) or value
    return value


def _int(value):
    if isinstance(value, bool):
        return "invalid"
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        return int(value)
    return None if value is None else "invalid"


ID_TOKEN = re.compile(r"[A-Za-z]+\d+")


def _lead(text, known):
    """文字列そのもの、または先頭のIDが既知のIDならそのID。そのままの文字列は QT-P02 と同じく採る。"""
    if not known or text in known:
        return text
    m = ID_TOKEN.match(text.strip())
    return m[0] if m and m[0] in known else text


def _ids(value, known=None):
    if not isinstance(value, list):
        return None
    out = []
    for v in value:
        if isinstance(v, str):
            out.append(_lead(v, known))
        elif isinstance(v, dict):
            key = next((k for k in v if k in F1_ID_KEYS and isinstance(v[k], str)), None)
            if key:
                out.append(_lead(v[key], known))
    return set(out)


def mentioned_ids(value, known):
    """成果物の中（キーと文字列）に現れた既知のID。担当範囲の推定に使う。"""
    found = set()

    def visit(x):
        if isinstance(x, dict):
            for k, v in x.items():
                found.update(t for t in ID_TOKEN.findall(str(k)) if t in known)
                visit(v)
        elif isinstance(x, list):
            for v in x:
                visit(v)
        elif isinstance(x, str):
            found.update(t for t in ID_TOKEN.findall(x) if t in known)
    visit(value)
    return found


def _walk(value, visit):
    if isinstance(value, dict):
        visit(value)
        for v in value.values():
            _walk(v, visit)
    elif isinstance(value, list):
        for v in value:
            _walk(v, visit)


def extract_f1(value, codes, all_ids=None, derived=None):
    """事実表の項目 → 値。最初に見つかった値を採り、後で異なる値が出たら矛盾として数える。
    all_ids は {"invalid_sales": 全販売ID, "invalid_returns": 全返品ID}（有効一覧からの補完に使う）。
    derived に集合を渡すと、有効一覧から補完した項目名を入れる。"""
    facts, conflicts, valid = {}, 0, {}
    known = set(codes) | set().union(*(all_ids or {}).values())

    def put(key, v):
        nonlocal conflicts
        if key not in facts:
            facts[key] = v
        elif facts[key] != v:
            conflicts += 1

    def item(code, row):
        for field, keys in F1_FIELD_KEYS.items():
            k = next((k for k in row if k in keys), None)
            if k is not None:
                put(f"items.{code}.{field}", _int(row[k]))

    def visit(d):
        for k, v in d.items():
            for name, keys in F1_SET_KEYS.items():
                if k in keys and _ids(v, known) is not None:
                    put(name, _ids(v, known))
            for name, keys in F1_VALID_KEYS.items():
                if k in keys and _ids(v, known) is not None and name not in valid:
                    valid[name] = _ids(v, known)
            if k in F1_TOTAL_KEYS:
                put("total_revenue", _int(v))
            if k in codes and isinstance(v, dict):
                item(k, v)
            for field, keys in F1_FIELD_KEYS.items():  # {"revenue": {"P01": 100, ...}} の形
                if k in keys and isinstance(v, dict):
                    for code, x in v.items():
                        if code in codes and not isinstance(x, (dict, list)):
                            put(f"items.{code}.{field}", _int(x))
        code = next((d[k] for k in d if k in F1_CODE_KEYS and isinstance(d[k], str) and d[k] in codes), None)
        if code:
            item(code, d)

    _walk(value, visit)
    for name, ids in valid.items():
        if name not in facts and all_ids:
            facts[name] = all_ids[name] - ids
            if derived is not None:
                derived.add(name)
    return facts, conflicts


def f1_truth(answer):
    truth = {"invalid_sales": set(answer["invalid_sales"]), "invalid_returns": set(answer["invalid_returns"]),
             "reorder": set(answer["reorder"]), "total_revenue": answer["total_revenue"]}
    for code, row in answer["items"].items():
        for field, v in row.items():
            truth[f"items.{code}.{field}"] = v
    return truth


def _all_ids(inst):
    return {"invalid_sales": {row[0] for row in inst["data"]["sales"]},
            "invalid_returns": {row[0] for row in inst["data"]["returns"]}}


def classify(value, expected):
    if value is None:
        return "欠落"
    return "正" if value == expected else "誤"


def _day(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    m = re.fullmatch(r"\s*(\d+)\s*(日目)?\s*", value) if isinstance(value, str) else None
    return int(m[1]) if m else None


def extract_f2(value, data):
    """講座ID → (日, 時間枠, 教室)。3つすべて読めたものを完全な配置、それ以外を部分的な配置とする。"""
    ids = {s["id"] for s in data["sessions"]}
    rooms = {r for r, *_ in data["rooms"]}
    full, partial, conflicts = {}, set(), 0

    def place(sid, row):
        nonlocal conflicts
        day = _day(next((row[k] for k in row if k in F2_DAY_KEYS), None))
        slot = next((row[k] for k in row if k in F2_SLOT_KEYS), None)
        room = next((row[k] for k in row if k in F2_ROOM_KEYS), None)
        cell = (day, slot if slot in design.F2_SLOTS else None, room if room in rooms else None)
        if None in cell:
            if any(x is not None for x in cell):
                partial.add(sid)
            return
        if sid in full and full[sid] != cell:
            conflicts += 1
        full.setdefault(sid, cell)

    def visit(d):
        sid = next((d[k] for k in d if k in F2_SESSION_KEYS and isinstance(d[k], str) and d[k] in ids), None)
        if sid:
            place(sid, d)
        for k, v in d.items():
            if k in ids and isinstance(v, dict):
                place(k, v)

    _walk(value, visit)
    return full, partial - set(full), conflicts


# ---------------------------------------------------------------- 写した入力データの行（QT-P04）

def _scalars(container):
    items = container.values() if isinstance(container, dict) else container
    return {str(v) for v in items if isinstance(v, (str, int, float)) and not isinstance(v, bool)}


def copied_rows(value, inst):
    """成果物の中で、入力データの行（販売・返品）を写したオブジェクト・配列の行IDの集合。"""
    rows = {str(r[0]): {str(x) for x in r[1:]} for key in ("sales", "returns") for r in inst["data"][key]}
    found = set()

    def visit(x):
        if isinstance(x, (dict, list)):
            vals = _scalars(x)
            for rid in vals & rows.keys():
                if len(rows[rid] & (vals - {rid})) >= 2:
                    found.add(rid)
            for v in (x.values() if isinstance(x, dict) else x):
                visit(v)
    visit(value)
    return found


# ---------------------------------------------------------------- 中間成果物の判定

def _final_nodes(trace):
    """ノードIDごとに最後の記録（強制分割後はその結果）を返す。"""
    out = {}
    for n in trace.get("nodes", []):
        if "output" in n:
            out[n["id"]] = n
    return out


def node_eval(inst, node, data):
    value = unwrap(node["output"])
    if inst["family"] == "F1":
        copied = copied_rows(value, inst)
        extra = {"json_invalid": design.parse_json(node["output"]) is None, "output_chars": len(node["output"]),
                 "copied_rows": len(copied)}
        codes, all_ids, derived = set(inst["answer"]["items"]), _all_ids(inst), set()
        facts, conflicts = extract_f1(value, codes, all_ids, derived)
        truth = f1_truth(inst["answer"])
        universe = {"invalid_sales": all_ids["invalid_sales"], "invalid_returns": all_ids["invalid_returns"],
                    "reorder": codes}
        marks, marks_full, sets = {}, {}, {}
        for k, v in facts.items():
            marks_full[k] = classify(v, truth[k])
            if not isinstance(v, set):
                marks[k] = marks_full[k]
                continue
            # 担当範囲: 有効一覧から補完した集合は全ID、それ以外は成果物に現れたID
            scope = universe[k] if k in derived else mentioned_ids(value, universe[k]) | v
            expected = truth[k] & scope
            marks[k] = "正" if v == expected else "誤"
            sets[k] = {"scope": len(scope), "false_positive": len(v - truth[k]),
                       "missed_in_scope": len(expected - v), "missed_full": len(truth[k] - v),
                       "derived_from_valid": k in derived}
        counts = {c: sum(m == c for m in marks.values()) for c in ("正", "誤", "欠落")}
        counts_full = {c: sum(m == c for m in marks_full.values()) for c in ("正", "誤", "欠落")}
        wrong = sorted(k for k, m in marks.items() if m == "誤")
        return {"extracted": len(facts), "counts": counts, "counts_full_comparison": counts_full,
                "conflicts": conflicts, "sets": sets, "wrong": wrong, "unextractable": not facts, **extra}
    full, partial, conflicts = extract_f2(value, data)
    scope = [r for r in node["req_ids"] if r != "R1"]
    _, involved = design.f2_violations(data, full, detail=True)
    bad = set().union(*(involved[r] for r in scope)) if scope else set()
    return {"extracted": len(full), "partial": len(partial), "conflicts": conflicts,
            "counts": {"違反なし": len(set(full) - bad), "違反あり": len(set(full) & bad)},
            "scope_requirements": scope, "unextractable": not full and not partial}


# ---------------------------------------------------------------- 最終統合担当の行動

def integrator_f1(inst, final_value, child_values):
    truth = f1_truth(inst["answer"])
    final, _ = extract_f1(final_value, set(inst["answer"]["items"]), _all_ids(inst))
    kids = [extract_f1(v, set(inst["answer"]["items"]), _all_ids(inst))[0] for v in child_values]
    classes = {}
    for key, expected in truth.items():
        got = final.get(key)
        values = [k[key] for k in kids if k.get(key) is not None]
        if got is None:
            cls = "欠落"
        elif not values:
            cls = "新規算出(正)" if got == expected else "新規算出(誤)"
        elif got in values:
            cls = "引継ぎ(正)" if got == expected else "引継ぎ(誤)"
        elif got == expected:
            cls = "修正"
        elif expected in values:
            cls = "改悪"
        else:
            cls = "変更(誤→誤)"
        classes[key] = cls
    return classes


def integrator_f2(inst, data, final_value, child_values):
    final, _ = design.f2_parse(data, final_value if isinstance(final_value, dict) else None)
    _, final_bad = design.f2_violations(data, final, detail=True)
    final_bad = set().union(*final_bad.values())
    kids = []
    for v in child_values:
        full, _, _ = extract_f2(v, data)
        _, bad = design.f2_violations(data, full, detail=True)
        kids.append((full, set().union(*bad.values())))
    classes = {}
    for s in data["sessions"]:
        sid = s["id"]
        places = [(full[sid], sid not in bad) for full, bad in kids if sid in full]
        if sid not in final:
            cls = "欠落"
        elif not places:
            cls = "新規算出"
        elif final[sid] in [p for p, _ in places]:
            cls = "引継ぎ"
        else:
            child_ok, final_ok = any(ok for _, ok in places), sid not in final_bad
            cls = ("修正" if final_ok and not child_ok else "改悪" if child_ok and not final_ok
                   else "変更(違反なし)" if final_ok else "変更(違反のまま)")
        classes[sid] = cls
    return classes


def evaluate_run(run, calls):
    inst = design.instances()[run["instance"]]
    data = design.load_data(inst)
    nodes = _final_nodes(run["trace"])
    per_node = {nid: node_eval(inst, n, data) for nid, n in nodes.items() if nid != "N"}
    totals = {c: sum(e["counts"].get(c, 0) for e in per_node.values()) for c in ("正", "誤")}
    result = {"nodes": per_node, "totals": totals,
              "copied_rows": sum(e.get("copied_rows", 0) for e in per_node.values()),
              "json_invalid_nodes": sorted(nid for nid, e in per_node.items() if e.get("json_invalid")),
              "wrong": {nid: e["wrong"] for nid, e in per_node.items() if e.get("wrong")},
              "unextractable_nodes": sorted(nid for nid, e in per_node.items() if e["unextractable"])}
    root = nodes.get("N")
    if root and root.get("decision") == "split" and run.get("final_text") is not None:
        children = [nodes[c]["output"] for c in root["children"] if c in nodes]
        child_values = [unwrap(t) for t in children]
        final_value = design.parse_json(run["final_text"])
        classes = (integrator_f1(inst, final_value, child_values) if inst["family"] == "F1"
                   else integrator_f2(inst, data, final_value, child_values))
        tally = {}
        for c in classes.values():
            tally[c] = tally.get(c, 0) + 1
        integ = [c for c in calls if c["role"] == "integrate" and c["node"] == "N"]
        result["integrator"] = {"classes": dict(sorted(tally.items())), "fields": len(classes),
                                "detail": classes,
                                "output_tokens": [c.get("tokens", {}).get("output") for c in integ]}
    return result


# ---------------------------------------------------------------- QT-P07 の評価項目と観点（実行前に固定）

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
    """不合格のあとの手戻り: 同じノードとその子孫への呼び出し（次の同じノードの検証まで）。"""
    used, forced = [], False
    for c in calls[i + 1:]:
        if c["node"] == node or c["node"].startswith(node + "."):
            used.append(c)
            forced = forced or (c["node"] == node and c["role"].startswith("decide"))
            if c["node"] == node and c["role"] == "verify":
                break
    return {"calls": len(used), "api_usd": round(sum(c.get("api_usd") or 0 for c in used), 6), "forced_split": forced}


def verifications(run, manual):
    inst = design.instances()[run["instance"]]
    data = design.load_data(inst)
    calls = run["call_records"]
    out = []
    for i, c in enumerate(calls):
        if c["role"] != "verify":
            continue
        v = design.parse_json(c.get("text"))
        ok = isinstance(v, dict) and v.get("pass") is True
        prod = _produced_before(calls, i, c["node"])
        kind = "integrate" if prod and prod["role"].startswith("integrate") else "execute"
        row = {"index": i, "node": c["node"], "depth": c["node"].count("."), "kind": kind, "pass": ok,
               "causes": [p.get("cause") for p in (v or {}).get("problems", []) if isinstance(p, dict)]
               if isinstance(v, dict) and isinstance(v.get("problems"), list) else []}
        if not ok:
            e = node_eval(inst, {"output": (prod or {}).get("text") or "", "req_ids": []}, data)
            auto = (None if e["unextractable"] or e.get("json_invalid") else e["counts"]["誤"] == 0)
            lab = manual.get(f"{run['run_id']}/{i}", {})
            wrong = lab.get("wrong_rejection", auto)
            row.update(auto_output_correct=auto, auto_wrong=e["wrong"], wrong_rejection=wrong,
                       wrong_rejection_source="manual" if "wrong_rejection" in lab else "auto" if auto is not None
                       else "unlabeled", cls=lab.get("class"), note=lab.get("note"),
                       rework=_rework(calls, i, c["node"]))
            row["large"] = kind == "integrate" or row["rework"]["forced_split"]  # 統合の検証での不合格か強制分割
        out.append(row)
    return out


def splits(run, manual):
    out = []
    seen = {}
    for n in (run.get("trace") or {}).get("nodes", []):
        plan = n.get("plan")
        if not plan:
            continue
        seen[n["id"]] = seen.get(n["id"], 0) + 1
        key = f"{run['run_id']}/{n['id']}/{seen[n['id']]}"
        parent = set(n.get("req_ids") or [])
        kids = [set(ch.get("requirement_ids") or []) for ch in plan["children"]]
        integ = {i.get("requirement_id") for i in plan.get("integration") or [] if isinstance(i, dict)}
        common = set(plan.get("common") or [])
        count = {}
        for k in kids:
            for r in k:
                count[r] = count.get(r, 0) + 1
        lab = manual.get(key, {})
        out.append({"key": key, "node": n["id"], "depth": n.get("depth"), "forced": bool(n.get("forced_split")),
                    "parent_reqs": sorted(parent), "children": len(kids),
                    "shared": sorted(r for r, k in count.items() if k > 1),
                    "integration": sorted(integ), "common": sorted(common),
                    "id_coverage_ok": parent <= set().union(*kids, integ, common),
                    "children_with_all": sum(len(parent) > 1 and k >= parent for k in kids),
                    "shared_needed": lab.get("shared_needed"), "semantic": lab.get("semantic"),
                    "done_when_match": lab.get("done_when_match"), "note": lab.get("note")})
    return out


def qt_p07(runs_by_id, rows):
    manual = load_manual()
    per_run, groups = {}, {}
    for row in rows:
        run = runs_by_id[row["run_id"]]
        vs = verifications(run, manual["verifications"])
        sp = splits(run, manual["splits"])
        grade = row.get("grade") or {}
        reqs = grade.get("requirements") or {}
        moved = [{"node": s["node"], "requirement": r, "final_satisfied": reqs.get(r)}
                 for s in sp for r in s["integration"]]
        fails = [v for v in vs if not v["pass"]]
        semantic = [lab for s in sp for lab in (s["semantic"] or {}).values()]
        per_run[row["run_id"]] = {
            "method": row["method"], "all_correct": grade.get("all_correct"),
            "unmet_requirements": sorted(r for r, ok in reqs.items() if not ok),
            "verifications": len(vs), "failures": len(fails),
            "failures_at_integration": sum(v["kind"] == "integrate" for v in fails),
            "wrong_rejections": sum(v["wrong_rejection"] is True for v in fails),
            "unlabeled_failures": sum(v["wrong_rejection"] is None for v in fails),
            "failure_classes": {c: sum(v.get("cls") == c for v in fails) for c in ("A", "B", "C", "D")},
            "reruns": (row["tree"]["retries"] + row["tree"]["forced_splits"]),
            "rework_calls": sum(v["rework"]["calls"] for v in fails),
            "rework_usd": round(sum(v["rework"]["api_usd"] for v in fails), 6),
            "large_rework": sum(v["large"] for v in fails),
            "large_rework_usd": round(sum(v["rework"]["api_usd"] for v in fails if v["large"]), 6),
            "splits": len(sp), "splits_with_shared": sum(bool(s["shared"]) for s in sp),
            "id_coverage_failures": sum(not s["id_coverage_ok"] for s in sp),
            "semantic_lost": semantic.count("欠落"), "semantic_partial": semantic.count("一部欠落"),
            "semantic_unlabeled_splits": sum(s["semantic"] is None for s in sp),
            "moved_to_integration": moved,
            "verification_detail": vs, "split_detail": sp}
    for method in sorted({r["method"] for r in per_run.values()}):
        xs = [r for r in per_run.values() if r["method"] == method]
        total = lambda k: sum(r[k] for r in xs)
        groups[method] = {"runs": len(xs), "all_correct": sum(bool(r["all_correct"]) for r in xs),
                          "unmet_requirements": sum(len(r["unmet_requirements"]) for r in xs),
                          **{k: total(k) for k in ("verifications", "failures", "failures_at_integration",
                                                    "wrong_rejections", "unlabeled_failures", "reruns",
                                                    "rework_calls", "large_rework", "splits", "splits_with_shared",
                                                    "id_coverage_failures", "semantic_lost", "semantic_partial",
                                                    "semantic_unlabeled_splits")},
                          "rework_usd": round(sum(r["rework_usd"] for r in xs), 6),
                          "large_rework_usd": round(sum(r["large_rework_usd"] for r in xs), 6),
                          "reruns_per_run": round(sum(r["reruns"] for r in xs) / len(xs), 3),
                          "failure_classes": {c: sum(r["failure_classes"][c] for r in xs) for c in ("A", "B", "C", "D")},
                          "moved_to_integration": sum(len(r["moved_to_integration"]) for r in xs),
                          "moved_satisfied": sum(m["final_satisfied"] is True for r in xs for m in r["moved_to_integration"])}
    result = {"per_run": per_run, "groups": groups}
    if {"CT", "CR"} <= set(groups):
        ct, cr = groups["CT"], groups["CR"]
        conditions = {
            "1_all_correct_not_fewer": cr["all_correct"] >= ct["all_correct"],
            "2_no_requirement_loss": cr["unmet_requirements"] <= ct["unmet_requirements"] and cr["semantic_lost"] == 0,
            "3_fewer_wrong_rejections": cr["wrong_rejections"] < ct["wrong_rejections"],
            "4_reruns_not_more": cr["reruns_per_run"] <= ct["reruns_per_run"]}
        complete = (ct["unlabeled_failures"] == 0 and cr["unlabeled_failures"] == 0
                    and cr["semantic_unlabeled_splits"] == 0)
        result["improvement"] = {"conditions": conditions, "labels_complete": complete,
                                 "improvement": all(conditions.values()) if complete else None}
    return result
