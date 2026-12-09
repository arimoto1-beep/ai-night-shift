"""予備実験 QT-P01 の題材・正解・採点。モデルは呼び出さない。

題材は開発AIが手書きで固定したもので、乱数や Haiku の成績による選別は行わない。
実行側の AI に渡すのは public() の内容だけで、answer と採点規則は渡さない。
"""

import json
import re
from datetime import date
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- 題材 T1 在庫照合

T1_ITEMS = [  # コード, 品名, 月初在庫, 発注点
    ("P1", "ボールペン黒", 40, 20),
    ("P2", "ノートA5", 30, 30),
    ("P3", "付箋75mm", 25, 28),
    ("P4", "クリアファイル", 50, 50),
    ("P5", "修正テープ", 18, 15),
    ("P6", "ホッチキス針", 22, 18),
]
T1_PRICES = [  # コード, 適用開始日, 単価
    ("P1", "2026-10-01", 120), ("P1", "2026-11-16", 130),
    ("P2", "2026-06-01", 170), ("P2", "2026-09-01", 180),
    ("P3", "2026-10-15", 150), ("P3", "2026-11-10", 140),
    ("P4", "2026-03-01", 55), ("P4", "2026-08-01", 60),
    ("P5", "2026-10-01", 280), ("P5", "2026-11-21", 300),
    ("P6", "2026-07-01", 90),
]
T1_RECEIPTS = [  # 入荷日, コード, 数量
    ("2026-11-05", "P1", 20), ("2026-11-08", "P4", 30), ("2026-11-12", "P2", 10),
    ("2026-11-15", "P5", 12), ("2026-11-20", "P3", 15), ("2026-11-25", "P1", 10),
    ("2026-11-27", "P6", 10),
]
T1_SALES = [  # 販売ID, 販売日, コード, 数量
    ("S01", "2026-11-01", "P1", "5"), ("S02", "2026-11-02", "P4", "8"),
    ("S03", "2026-11-03", "P2", "3"), ("S04", "2026-11-04", "P3", "4"),
    ("S05", "2026-11-05", "P7", "2"), ("S06", "2026-11-06", "P5", "3"),
    ("S07", "2026-11-07", "P1", "6"), ("S08", "2026-11-09", "P6", "4"),
    ("S09", "2026-11-10", "P3", "5"), ("S10", "2026-11-11", "P4", "0"),
    ("S11", "2026-11-12", "P2", "4"), ("S12", "2026-11-13", "P1", "7"),
    ("S13", "2026-11-14", "P5", "2"), ("S14", "2026-11-16", "P1", "4"),
    ("S15", "2026-10-31", "P2", "2"), ("S16", "2026-11-17", "P4", "12"),
    ("S17", "2026-11-18", "P6", "5"), ("S18", "2026-11-19", "P3", "3"),
    ("S19", "2026-11-20", "P5", "4"), ("S20", "2026-11-21", "P5", "2"),
    ("S21", "2026-11-22", "P2", "5"), ("S22", "2026-11-23", "P4", "10"),
    ("S23", "2026-11-24", "P1", "8"), ("S24", "2026-11-25", "P6", "-3"),
    ("S25", "2026-11-26", "P3", "2"), ("S26", "2026-11-27", "P2", "3"),
    ("S27", "2026-11-28", "P6", "6"), ("S28", "2026-11-29", "P4", "9"),
    ("S29", "2026-11-30", "P1", "3"), ("S30", "2026-11-31", "P3", "1"),
]
T1_RETURNS = [  # 返品ID, 販売ID, 返品日, 数量
    ("H01", "S07", "2026-11-08", "2"), ("H02", "S10", "2026-11-12", "1"),
    ("H03", "S16", "2026-11-18", "3"), ("H04", "S19", "2026-11-19", "1"),
    ("H05", "S20", "2026-11-23", "3"), ("H06", "S14", "2026-11-20", "1"),
    ("H07", "S09", "2026-11-15", "2"), ("H08", "S22", "2026-11-25", "4"),
    ("H09", "S22", "2026-11-28", "7"), ("H10", "S01", "2026-12-01", "1"),
]
T1_MONTH = "2026-11"


def _csv(header, rows):
    return "\n".join([header, *(",".join(str(v) for v in row) for row in rows)])


def t1_public():
    return {
        "id": "T1",
        "title": "文具店の月次在庫・売上の照合",
        "purpose": ("架空の文具店について、2026年11月の販売・返品・入荷の記録を照合し、"
                    "商品別の純販売数量・売上金額・月末在庫と、発注が必要な商品をまとめる。"),
        "data": [
            {"id": "D1", "name": "商品マスタ（月初在庫は2026-11-01開店時点）",
             "text": _csv("コード,品名,月初在庫,発注点", T1_ITEMS)},
            {"id": "D2", "name": "価格表", "text": _csv("コード,適用開始日,単価", T1_PRICES)},
            {"id": "D3", "name": "入荷記録（すべて有効）", "text": _csv("入荷日,コード,数量", T1_RECEIPTS)},
            {"id": "D4", "name": "販売記録", "text": _csv("販売ID,販売日,コード,数量", T1_SALES)},
            {"id": "D5", "name": "返品記録", "text": _csv("返品ID,販売ID,返品日,数量", T1_RETURNS)},
        ],
        "requirements": [
            {"id": "R1", "text": ("販売記録のうち無効な行の販売IDをすべて挙げる。有効な行は、販売日が2026年11月の"
                                  "実在する日付で、コードが商品マスタにあり、数量が1以上の整数である行。それ以外は無効。")},
            {"id": "R2", "text": ("返品記録のうち無効な行の返品IDをすべて挙げる。有効な行は、次をすべて満たす行。"
                                  "(a) 販売IDがR1で有効な販売行を指す。(b) 返品日が2026年11月の実在する日付で、"
                                  "その販売の販売日以降。(c) 数量が1以上の整数で、返品ID順に数えて同じ販売に対する"
                                  "有効な返品数量の累計がその販売の数量を超えない。")},
            {"id": "R3", "text": "商品別の純販売数量＝有効な販売の数量の合計−有効な返品の数量の合計。"},
            {"id": "R4", "text": ("商品別の売上金額＝有効な販売ごとの（数量×販売日に適用される単価）の合計−"
                                  "有効な返品ごとの（数量×元の販売の販売日に適用される単価）の合計。"
                                  "ある日に適用される単価は、適用開始日がその日以前の行のうち最も新しい行の単価。")},
            {"id": "R5", "text": "商品別の月末在庫＝月初在庫＋入荷数量の合計−有効な販売の数量の合計＋有効な返品の数量の合計。"},
            {"id": "R6", "text": "月末在庫が発注点を下回る商品のコードを昇順で挙げる。"},
            {"id": "R7", "text": "全商品の売上金額の合計を求める。"},
        ],
        "output_spec": (
            '次の形式のJSONオブジェクト1つ。金額・数量は整数。itemsには商品マスタの全6商品を含める。\n'
            '{"invalid_sales":["販売ID"],"invalid_returns":["返品ID"],'
            '"items":{"P1":{"net_quantity":0,"revenue":0,"ending_stock":0}},'
            '"reorder":["コード"],"total_revenue":0}'),
    }


def _real_day(text):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _positive(text):
    return int(text) if re.fullmatch(r"[0-9]+", text) and int(text) >= 1 else None


def _in_month(day):
    return day is not None and day.strftime("%Y-%m") == T1_MONTH


def _price(code, day):
    rows = [(date.fromisoformat(d), p) for c, d, p in T1_PRICES if c == code and date.fromisoformat(d) <= day]
    return max(rows)[1]


def t1_answer():
    codes = [c for c, *_ in T1_ITEMS]
    sales, invalid_sales = {}, []
    for sid, d, code, qty in T1_SALES:
        day, n = _real_day(d), _positive(qty)
        if _in_month(day) and code in codes and n:
            sales[sid] = (day, code, n)
        else:
            invalid_sales.append(sid)
    returned, valid_returns, invalid_returns = {}, [], []
    for rid, sid, d, qty in T1_RETURNS:
        day, n = _real_day(d), _positive(qty)
        sale = sales.get(sid)
        if (sale and _in_month(day) and day >= sale[0] and n
                and returned.get(sid, 0) + n <= sale[2]):
            returned[sid] = returned.get(sid, 0) + n
            valid_returns.append((sid, n))
        else:
            invalid_returns.append(rid)
    items = {}
    for code, _, stock, _ in T1_ITEMS:
        sold = sum(n for _, c, n in sales.values() if c == code)
        back = sum(n for sid, n in valid_returns if sales[sid][1] == code)
        revenue = (sum(n * _price(c, d) for d, c, n in sales.values() if c == code)
                   - sum(n * _price(code, sales[sid][0]) for sid, n in valid_returns if sales[sid][1] == code))
        received = sum(n for _, c, n in T1_RECEIPTS if c == code)
        items[code] = {"net_quantity": sold - back, "revenue": revenue,
                       "ending_stock": stock + received - sold + back}
    reorder = [code for code, _, _, point in T1_ITEMS if items[code]["ending_stock"] < point]
    return {"invalid_sales": invalid_sales, "invalid_returns": invalid_returns, "items": items,
            "reorder": reorder, "total_revenue": sum(v["revenue"] for v in items.values())}


def grade_t1(output, answer):
    """要件ごとの充足と、原子的な項目（集合2・商品18値・発注集合・合計）の正答数を返す。"""
    checks = {f"R{i}": False for i in range(1, 8)}
    fields = {"total": 22, "correct": 0}
    if not isinstance(output, dict):
        return {"format_ok": False, "requirements": checks, "fields": fields}

    def ids(key):
        value = output.get(key)
        return set(value) if isinstance(value, list) and all(isinstance(v, str) for v in value) else None

    def exact(value, expected):
        return type(value) is int and value == expected

    checks["R1"] = ids("invalid_sales") == set(answer["invalid_sales"])
    checks["R2"] = ids("invalid_returns") == set(answer["invalid_returns"])
    got = output.get("items") if isinstance(output.get("items"), dict) else {}
    per = {"net_quantity": "R3", "revenue": "R4", "ending_stock": "R5"}
    correct = {key: 0 for key in per}
    for code, expected in answer["items"].items():
        row = got.get(code) if isinstance(got.get(code), dict) else {}
        for key in per:
            correct[key] += exact(row.get(key), expected[key])
    for key, req in per.items():
        checks[req] = correct[key] == len(answer["items"])
    checks["R6"] = ids("reorder") == set(answer["reorder"])
    checks["R7"] = exact(output.get("total_revenue"), answer["total_revenue"])
    fields["correct"] = (checks["R1"] + checks["R2"] + sum(correct.values()) + checks["R6"] + checks["R7"])
    format_ok = all(k in output for k in ("invalid_sales", "invalid_returns", "items", "reorder", "total_revenue"))
    revenues = [row.get("revenue") for row in got.values() if isinstance(row, dict)]
    # 正誤と別に、成果物の内部の矛盾を記録する（統合時の不整合の指標）
    internal = {"missing_items": sorted(set(answer["items"]) - set(got)),
                "total_matches_items": (all(type(v) is int for v in revenues) and bool(revenues)
                                        and output.get("total_revenue") == sum(revenues))}
    return {"format_ok": format_ok, "requirements": checks, "fields": fields, "internal": internal,
            "reorder_sorted": output.get("reorder") == sorted(output.get("reorder") or []) if checks["R6"] else None}


# ---------------------------------------------------------------- 題材 T2 研修時間割

T2_ROOMS = [("大会議室", 30, "プロジェクター"), ("小会議室", 12, "なし"), ("PC教室", 16, "PC・プロジェクター")]
T2_DAYS = (1, 2)
T2_SLOTS = ("午前1", "午前2", "午後1", "午後2")
T2_SESSIONS = [  # ID, 講座名, 講師, 受講者数, 必要設備, 受講グループ
    ("K01", "情報セキュリティ基礎", "青木", 28, "プロジェクター", ("新人", "中堅")),
    ("K02", "表計算入門", "石川", 14, "PC", ("新人",)),
    ("K03", "表計算応用", "石川", 12, "PC", ("中堅",)),
    ("K04", "ビジネス文書", "上田", 10, "なし", ("新人",)),
    ("K05", "労務管理", "江口", 8, "なし", ("管理職",)),
    ("K06", "評価面談の進め方", "江口", 10, "プロジェクター", ("管理職",)),
    ("K07", "データ分析入門", "石川", 15, "PC", ("中堅", "管理職")),
    ("K08", "情報セキュリティ実践", "青木", 16, "PC", ("中堅",)),
    ("K09", "プレゼン基礎", "上田", 20, "プロジェクター", ("新人", "中堅")),
    ("K10", "コンプライアンス", "青木", 30, "プロジェクター", ("新人", "中堅", "管理職")),
]
T2_ABSENT = {  # 講師ごとの不在の時間枠
    "青木": {(1, "午前1"), (2, "午後2")},
    "石川": {(1, "午後1"), (1, "午後2")},
    "上田": {(2, s) for s in T2_SLOTS},
    "江口": {(1, s) for s in T2_SLOTS},
}
T2_PREREQ = [("K02", "K03"), ("K03", "K07"), ("K01", "K08"), ("K05", "K06")]
T2_FIXED_DAY = {"K01": 1, "K10": 2}
T2_REFERENCE = {  # 開発AIが作成した実行可能解の一つ（実行側には渡さない）
    "K02": (1, "午前1", "PC教室"), "K03": (1, "午前2", "PC教室"), "K04": (1, "午前2", "小会議室"),
    "K01": (1, "午後1", "大会議室"), "K09": (1, "午後2", "大会議室"), "K10": (2, "午前1", "大会議室"),
    "K05": (2, "午前2", "小会議室"), "K08": (2, "午前2", "PC教室"), "K06": (2, "午後1", "大会議室"),
    "K07": (2, "午後2", "PC教室"),
}


def t2_public():
    absent = []
    for name in ("青木", "石川", "上田", "江口"):
        spots = sorted(T2_ABSENT[name], key=lambda x: (x[0], T2_SLOTS.index(x[1])))
        absent.append((name, "・".join(f"{d}日目{s}" for d, s in spots)))
    return {
        "id": "T2",
        "title": "社内研修2日間の時間割作成",
        "purpose": "架空の会社の社内研修について、10講座を2日間の時間枠と3教室に割り当てる時間割を作る。",
        "data": [
            {"id": "D1", "name": "時間枠（この順に時刻が早い）",
             "text": "1日目: 午前1, 午前2, 午後1, 午後2\n2日目: 午前1, 午前2, 午後1, 午後2\n各講座は1つの時間枠を使う。"},
            {"id": "D2", "name": "教室", "text": _csv("教室,定員,設備", T2_ROOMS)},
            {"id": "D3", "name": "講座",
             "text": _csv("講座ID,講座名,講師,受講者数,必要設備,受講グループ",
                          [(i, t, n, c, e, "・".join(g)) for i, t, n, c, e, g in T2_SESSIONS])},
            {"id": "D4", "name": "講師の不在", "text": _csv("講師,不在の時間枠", absent)},
            {"id": "D5", "name": "受講順序", "text": _csv("先に受講する講座,後に受講する講座", T2_PREREQ)},
            {"id": "D6", "name": "実施日の指定", "text": _csv("講座ID,実施日", T2_FIXED_DAY.items())},
        ],
        "requirements": [
            {"id": "R1", "text": "全10講座を、それぞれ一度だけ、D1の時間枠とD2の教室に割り当てる。"},
            {"id": "R2", "text": "同じ日・同じ時間枠・同じ教室に2つ以上の講座を入れない。"},
            {"id": "R3", "text": "講座の受講者数が教室の定員以下になる教室を使う。"},
            {"id": "R4", "text": ("講座の必要設備を持つ教室を使う。必要設備がプロジェクターなら設備にプロジェクターを含む教室、"
                                  "PCなら設備にPCを含む教室。なしならどの教室でもよい。")},
            {"id": "R5", "text": "同じ講師の講座を、同じ日・同じ時間枠に入れない。"},
            {"id": "R6", "text": "講師が不在の時間枠に、その講師の講座を入れない。"},
            {"id": "R7", "text": "D5の受講順序の各組について、先に受講する講座を後に受講する講座より早い時間枠に入れる（同じ時間枠は不可）。"},
            {"id": "R8", "text": "受講グループが1つでも共通する講座どうしを、同じ日・同じ時間枠に入れない。"},
            {"id": "R9", "text": "D6で実施日が指定された講座は、その日に入れる。"},
        ],
        "output_spec": (
            '次の形式のJSONオブジェクト1つ。scheduleには全10講座を1件ずつ含める。dayは整数1または2。\n'
            '{"schedule":[{"session":"K01","day":1,"slot":"午前1","room":"大会議室"}]}'),
    }


def _order(day, slot):
    return T2_DAYS.index(day) * len(T2_SLOTS) + T2_SLOTS.index(slot)


def grade_t2_schedule(assign):
    """assign: 講座ID→(日, 時間枠, 教室)。R2〜R9の違反数を返す。"""
    rooms = {r: (cap, eq) for r, cap, eq in T2_ROOMS}
    info = {i: (c, n, e, set(g)) for i, _, c, n, e, g in T2_SESSIONS}
    v = {f"R{i}": 0 for i in range(2, 10)}
    items = sorted(assign.items())
    for i, (a, (da, sa, ra)) in enumerate(items):
        coach, people, need, groups = info[a]
        cap, equip = rooms[ra]
        v["R3"] += people > cap
        v["R4"] += need != "なし" and need not in equip
        v["R6"] += (da, sa) in T2_ABSENT[coach]
        v["R9"] += a in T2_FIXED_DAY and T2_FIXED_DAY[a] != da
        for b, (db, sb, rb) in items[i + 1:]:
            if (da, sa) != (db, sb):
                continue
            v["R2"] += ra == rb
            v["R5"] += coach == info[b][0]
            v["R8"] += bool(groups & info[b][3])
    for first, then in T2_PREREQ:
        if first in assign and then in assign:
            v["R7"] += _order(*assign[first][:2]) >= _order(*assign[then][:2])
    return v


def t2_parse(output):
    """出力を割当に変換する。不正な行・重複・欠落は R1 の違反として数える。"""
    ids = {s[0] for s in T2_SESSIONS}
    rooms = {r for r, *_ in T2_ROOMS}
    rows = output.get("schedule") if isinstance(output, dict) else None
    assign, bad = {}, 0
    for row in rows if isinstance(rows, list) else []:
        ok = (isinstance(row, dict) and row.get("session") in ids and type(row.get("day")) is int
              and row.get("day") in T2_DAYS and row.get("slot") in T2_SLOTS and row.get("room") in rooms)
        if not ok or row["session"] in assign:
            bad += 1
            continue
        assign[row["session"]] = (row["day"], row["slot"], row["room"])
    return assign, bad + len(ids - set(assign))


def grade_t2(output, answer=None):
    assign, r1 = t2_parse(output)
    violations = {"R1": r1, **grade_t2_schedule(assign)}
    rows = output.get("schedule") if isinstance(output, dict) else None
    return {"format_ok": isinstance(rows, list), "requirements": {k: n == 0 for k, n in violations.items()},
            "violations": violations}


def t2_count_solutions(limit=1_000_000):
    """全探索で実行可能解の数を数える（難度の参考値。上限に達したら打ち切る）。"""
    cells = [(d, s, r) for d, s, r in product(T2_DAYS, T2_SLOTS, [r for r, *_ in T2_ROOMS])]
    order = [s[0] for s in T2_SESSIONS]
    count = 0

    def place(k, assign):
        nonlocal count
        if count >= limit:
            return
        if k == len(order):
            count += 1
            return
        for cell in cells:
            assign[order[k]] = cell
            if not any(grade_t2_schedule(assign).values()):
                place(k + 1, assign)
            del assign[order[k]]

    place(0, {})
    return count


# ---------------------------------------------------------------- 共通

TASKS = {"T1": (t1_public, t1_answer, grade_t1), "T2": (t2_public, lambda: {"reference": T2_REFERENCE}, grade_t2)}


def public(task_id):
    return TASKS[task_id][0]()


def answer(task_id):
    return TASKS[task_id][1]()


def parse_json(text):
    """全方式で共通の寛容な抽出。前後の空白とコードフェンスだけを除く。失敗時は None。"""
    if not isinstance(text, str):
        return None
    value = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", value, re.S)
    if fenced:
        value = fenced[1]
    try:
        data = json.loads(value)
    except (json.JSONDecodeError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def grade(task_id, final_text):
    output = parse_json(final_text)
    result = TASKS[task_id][2](output, answer(task_id))
    reqs = result["requirements"]
    return {**result, "parsed": output is not None, "all_correct": all(reqs.values()),
            "requirement_rate": sum(reqs.values()) / len(reqs)}


def render_request(task, data_ids=None, req_ids=None, with_output=True):
    """元の要求の文面。部分を指定すると、その入力データ・要件だけを原文のまま含める。"""
    lines = [f"# 仕事: {task['title']}", task["purpose"], "", "## 入力データ"]
    for d in task["data"]:
        if data_ids is None or d["id"] in data_ids:
            lines += [f"### {d['id']} {d['name']}", d["text"], ""]
    lines.append("## 要件")
    lines += [f"- {r['id']}: {r['text']}" for r in task["requirements"] if req_ids is None or r["id"] in req_ids]
    if with_output:
        lines += ["", "## 最終成果物", task["output_spec"]]
    return "\n".join(lines)


def build():
    """tasks.json を書き出し、正解・参照解の整合を確認する。"""
    t2_ref = {"schedule": [{"session": k, "day": d, "slot": s, "room": r} for k, (d, s, r) in T2_REFERENCE.items()]}
    t1 = answer("T1")
    assert grade("T1", json.dumps(t1))["all_correct"]
    assert grade("T2", json.dumps(t2_ref))["all_correct"]
    solutions = t2_count_solutions()
    doc = {"note": "予備実験 QT-P01 の題材。answer と reference は採点専用で、実行側には渡さない。",
           "tasks": {"T1": {"public": public("T1"), "answer": t1},
                     "T2": {"public": public("T2"), "reference": t2_ref, "feasible_solutions": solutions}}}
    (HERE / "tasks.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
                                     encoding="utf-8", newline="\n")
    return doc


if __name__ == "__main__":
    doc = build()
    t1 = doc["tasks"]["T1"]["answer"]
    print("T1 invalid_sales", t1["invalid_sales"], "invalid_returns", t1["invalid_returns"])
    print("T1 items", t1["items"])
    print("T1 reorder", t1["reorder"], "total", t1["total_revenue"])
    print("T2 feasible solutions", doc["tasks"]["T2"]["feasible_solutions"])
    for tid in ("T1", "T2"):
        print(tid, "request chars", len(render_request(public(tid))))
