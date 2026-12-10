"""予備実験 QT-P04 の中間成果物の評価と、最終統合担当の行動の集計。モデルは呼び出さない。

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

import re

import design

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
