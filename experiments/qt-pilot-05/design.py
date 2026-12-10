"""予備実験 QT-P05 の題材・正解・採点。モデルは呼び出さない。

QT-P04（タグ research/qt-pilot-04）の design.py を複製した。変えたのは説明文と tasks.json の注記だけで、
生成規則・シード・採点規則は変えていない（QT-P03・QT-P04 の tasks.json の題材と同一であることを試験で確認する）。
以下は QT-P04 の注記のまま。QT-P04 は QT-P03 の design.py を同じ方針で複製していた。
以下は QT-P02 の説明のまま。

題材はシード付きの生成器で作る。生成した題材を Haiku の成績で選別しない。
実行側の AI に渡すのは public の内容だけで、answer・reference と採点規則は渡さない。
題材の規則と要件文は QT-P01 の T1（F1）・T2（F2）と同じで、規模と罠の数だけを変える。
"""

import json
import random
import re
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS_FILE = HERE / "tasks.json"

LEVELS = ("L2", "L3", "L4", "L5")
SEEDS = {"screen": 1000, "compare": 2000}  # 難易度確認用と方式比較用。水準ごとに +番号

# ---------------------------------------------------------------- F1 在庫照合

F1_LEVELS = {  # 商品数, 販売行数, 返品行数
    "L2": (10, 60, 20), "L3": (15, 100, 30), "L4": (20, 150, 40), "L5": (25, 200, 50),
}
F1_NAMES = ["ボールペン黒", "ノートA5", "付箋75mm", "クリアファイル", "修正テープ", "ホッチキス針", "ボールペン赤",
            "ノートB5", "付箋50mm", "消しゴム", "シャープペンシル", "シャープ芯", "定規30cm", "はさみ", "スティックのり",
            "セロハンテープ", "封筒長形3号", "便箋", "輪ゴム", "ダブルクリップ", "ゼムクリップ", "蛍光ペン黄",
            "油性マーカー黒", "電卓", "穴あけパンチ"]
MONTH = "2026-11"
SALE_TRAPS = ("unknown_code", "zero_quantity", "negative_quantity", "out_of_month", "nonexistent_date")
RETURN_TRAPS = ("invalid_sale", "unknown_sale", "before_sale", "out_of_month", "over_quantity", "over_cumulative",
                "zero_quantity")


def _csv(header, rows):
    return "\n".join([header, *(",".join(str(v) for v in row) for row in rows)])


def _day(n):
    return f"{MONTH}-{n:02d}"


def f1_generate(level, seed):
    n_items, n_sales, n_returns = F1_LEVELS[level]
    rng = random.Random(seed)
    codes = [f"P{i:02d}" for i in range(1, n_items + 1)]

    prices = []
    for code in codes:
        base = rng.randrange(60, 401, 10)
        if rng.random() < 0.3:  # 古い価格行
            prices.append((code, f"2026-0{rng.randint(3, 6)}-01", base - rng.randrange(10, 31, 10)))
        prices.append((code, f"2026-{rng.randint(7, 10):02d}-{rng.choice((1, 15)):02d}", base))
        if rng.random() < 0.5:  # 月内の価格改定
            prices.append((code, _day(rng.randint(5, 25)), base + rng.choice((-1, 1)) * rng.randrange(10, 31, 10)))
        if rng.random() < 0.2:  # 翌月以降の価格改定（11月には適用されない）
            prices.append((code, "2026-12-01", base + rng.randrange(10, 31, 10)))

    receipts = sorted(((_day(rng.randint(2, 28)), code, rng.randrange(10, 41, 5))
                       for code in rng.sample(codes, max(3, n_items * 7 // 10))))

    # 販売: 無効行は各種類を1件以上含め、全体の約1/6とする
    n_bad = max(len(SALE_TRAPS), n_sales // 6)
    traps = list(SALE_TRAPS) + [rng.choice(SALE_TRAPS) for _ in range(n_bad - len(SALE_TRAPS))]
    rng.shuffle(traps)
    kinds = [None] * (n_sales - n_bad) + traps
    rng.shuffle(kinds)
    days = sorted(rng.randint(1, 30) for _ in range(n_sales))
    sales = []
    for i, (kind, day) in enumerate(zip(kinds, days), 1):
        code, qty, when = rng.choice(codes), str(rng.randint(1, 10)), _day(day)
        if kind == "unknown_code":
            code = f"P{rng.randint(n_items + 1, n_items + 5):02d}"
        elif kind == "zero_quantity":
            qty = "0"
        elif kind == "negative_quantity":
            qty = f"-{rng.randint(1, 5)}"
        elif kind == "out_of_month":
            when = rng.choice(("2026-10-31", "2026-10-30", "2026-12-01"))
        elif kind == "nonexistent_date":
            when = "2026-11-31"
        sales.append((f"S{i:03d}", when, code, qty))

    valid = [s for s, k in zip(sales, kinds) if k is None]
    invalid = [s for s, k in zip(sales, kinds) if k is not None]
    by_id = {s[0]: s for s in sales}

    def later(sale, extra=0):
        start = int(sale[1][-2:])
        return _day(min(30, start + rng.randint(0, 6) + extra))

    returns = []  # (販売ID, 返品日, 数量, 順序の制約キー)
    pool = rng.sample(valid, len(valid))
    n_bad_r = max(len(RETURN_TRAPS), n_returns // 2)
    rtraps = list(RETURN_TRAPS) + [rng.choice(RETURN_TRAPS) for _ in range(n_bad_r - len(RETURN_TRAPS))]
    pairs = []
    for kind in rtraps:
        if kind == "invalid_sale":
            s = rng.choice(invalid)
            returns.append((s[0], _day(rng.randint(2, 30)), "1"))
        elif kind == "unknown_sale":
            returns.append((f"S{rng.randint(n_sales + 1, n_sales + 40):03d}", _day(rng.randint(2, 30)), "1"))
        elif kind == "before_sale":
            s = next(x for x in pool if int(x[1][-2:]) >= 3)
            pool.remove(s)
            returns.append((s[0], _day(int(s[1][-2:]) - rng.randint(1, 2)), "1"))
        elif kind == "out_of_month":
            s = pool.pop()
            returns.append((s[0], f"2026-12-0{rng.randint(1, 5)}", "1"))
        elif kind == "over_quantity":
            s = pool.pop()
            returns.append((s[0], later(s), str(int(s[3]) + rng.randint(1, 3))))
        elif kind == "over_cumulative":
            s = next(x for x in pool if int(x[3]) >= 2)
            pool.remove(s)
            first = rng.randint(1, int(s[3]) - 1)
            a = (s[0], later(s), str(first))
            b = (s[0], later(s), str(int(s[3]) - first + rng.randint(1, 2)))
            returns += [a, b]
            pairs.append((a, b))
        elif kind == "zero_quantity":
            s = pool.pop()
            returns.append((s[0], later(s), "0"))
    while len(returns) < n_returns:
        s = pool.pop()
        q = int(s[3])
        if q >= 3 and rng.random() < 0.3:  # 同じ販売への有効な返品2件（累計は数量以下）
            a, b = (s[0], later(s), "1"), (s[0], later(s), str(rng.randint(1, q - 1)))
            returns += [a, b]
            pairs.append((a, b))
        else:
            returns.append((s[0], later(s), str(rng.randint(1, min(q, 3)))))
    returns = returns[:n_returns] if len(returns) > n_returns else returns
    rng.shuffle(returns)
    for a, b in pairs:  # 累計の判定に使う組は、返品ID順で先の行を前に置く
        if a in returns and b in returns and returns.index(a) > returns.index(b):
            i, j = returns.index(a), returns.index(b)
            returns[i], returns[j] = returns[j], returns[i]
    returns = [(f"H{i:02d}", sid, d, q) for i, (sid, d, q) in enumerate(returns, 1)]

    data = {"codes": codes, "prices": prices, "receipts": receipts, "sales": sales, "returns": returns,
            "items": [(c, F1_NAMES[i], 0, 0) for i, c in enumerate(codes)]}
    # 月初在庫と発注点: 月末在庫が発注点を下回る・等しい・上回る商品を混ぜる
    flows = _f1_flows(data)
    kinds = ["below"] * (n_items * 3 // 10) + ["equal"] * max(2, n_items // 5)
    kinds += ["above"] * (n_items - len(kinds))
    rng.shuffle(kinds)
    items = []
    for i, code in enumerate(codes):
        sold, back, received = flows[code]
        start = max(rng.randint(15, 60), sold - received - back + rng.randint(0, 10))
        end = start + received - sold + back
        point = {"below": end + rng.randint(1, 8), "equal": end, "above": max(1, end - rng.randint(1, 10))}[kinds[i]]
        if point == end and kinds[i] == "above":
            point = end - 1 if end > 1 else end + 5
        items.append((code, F1_NAMES[i], start, point))
    data["items"] = items
    return data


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
    return day is not None and day.strftime("%Y-%m") == MONTH


def _f1_classify(data):
    """販売・返品の有効性と無効の理由を、要件 R1・R2 の規則で判定する。"""
    codes = {c for c, *_ in data["items"]} or set(data["codes"])
    sales, sale_reasons = {}, {}
    for sid, d, code, qty in data["sales"]:
        day, n = _real_day(d), _positive(qty)
        if _in_month(day) and code in codes and n:
            sales[sid] = (day, code, n)
        else:
            sale_reasons[sid] = ("nonexistent_date" if day is None else "out_of_month" if not _in_month(day)
                                 else "unknown_code" if code not in codes else "bad_quantity")
    returned, valid_returns, return_reasons = {}, [], {}
    for rid, sid, d, qty in data["returns"]:
        day, n = _real_day(d), _positive(qty)
        sale = sales.get(sid)
        if sale and _in_month(day) and day >= sale[0] and n and returned.get(sid, 0) + n <= sale[2]:
            returned[sid] = returned.get(sid, 0) + n
            valid_returns.append((sid, n))
        else:
            return_reasons[rid] = (
                "invalid_sale" if sid in sale_reasons else "unknown_sale" if not sale
                else "out_of_month" if not _in_month(day) else "before_sale" if day < sale[0]
                else "bad_quantity" if not n else "over_quantity" if n > sale[2] else "over_cumulative")
    return sales, valid_returns, sale_reasons, return_reasons


def _f1_flows(data):
    sales, valid_returns, *_ = _f1_classify(data)
    flows = {}
    for code in data["codes"]:
        sold = sum(n for _, c, n in sales.values() if c == code)
        back = sum(n for sid, n in valid_returns if sales[sid][1] == code)
        received = sum(n for _, c, n in data["receipts"] if c == code)
        flows[code] = (sold, back, received)
    return flows


def _price(prices, code, day):
    rows = [(date.fromisoformat(d), p) for c, d, p in prices if c == code and date.fromisoformat(d) <= day]
    return max(rows)[1]


def f1_answer(data):
    sales, valid_returns, sale_reasons, return_reasons = _f1_classify(data)
    items = {}
    for code, _, stock, _ in data["items"]:
        sold = sum(n for _, c, n in sales.values() if c == code)
        back = sum(n for sid, n in valid_returns if sales[sid][1] == code)
        revenue = (sum(n * _price(data["prices"], c, d) for d, c, n in sales.values() if c == code)
                   - sum(n * _price(data["prices"], code, sales[sid][0])
                         for sid, n in valid_returns if sales[sid][1] == code))
        received = sum(n for _, c, n in data["receipts"] if c == code)
        items[code] = {"net_quantity": sold - back, "revenue": revenue, "ending_stock": stock + received - sold + back}
    reorder = [code for code, _, _, point in data["items"] if items[code]["ending_stock"] < point]
    return {"invalid_sales": list(sale_reasons), "invalid_returns": list(return_reasons), "items": items,
            "reorder": reorder, "total_revenue": sum(v["revenue"] for v in items.values())}


def f1_public(data):
    n = len(data["items"])
    return {
        "id": "F1",
        "title": "文具店の月次在庫・売上の照合",
        "purpose": ("架空の文具店について、2026年11月の販売・返品・入荷の記録を照合し、"
                    "商品別の純販売数量・売上金額・月末在庫と、発注が必要な商品をまとめる。"),
        "data": [
            {"id": "D1", "name": "商品マスタ（月初在庫は2026-11-01開店時点）",
             "text": _csv("コード,品名,月初在庫,発注点", data["items"])},
            {"id": "D2", "name": "価格表", "text": _csv("コード,適用開始日,単価", data["prices"])},
            {"id": "D3", "name": "入荷記録（すべて有効）", "text": _csv("入荷日,コード,数量", data["receipts"])},
            {"id": "D4", "name": "販売記録", "text": _csv("販売ID,販売日,コード,数量", data["sales"])},
            {"id": "D5", "name": "返品記録", "text": _csv("返品ID,販売ID,返品日,数量", data["returns"])},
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
            f'次の形式のJSONオブジェクト1つ。金額・数量は整数。itemsには商品マスタの全{n}商品を含める。\n'
            '{"invalid_sales":["販売ID"],"invalid_returns":["返品ID"],'
            '"items":{"P01":{"net_quantity":0,"revenue":0,"ending_stock":0}},'
            '"reorder":["コード"],"total_revenue":0}'),
    }


def grade_f1(output, answer):
    """要件ごとの充足と、原子的な項目（集合2・商品×3値・発注集合・合計）の正答数を返す。"""
    n = len(answer["items"])
    checks = {f"R{i}": False for i in range(1, 8)}
    fields = {"total": 4 + 3 * n, "correct": 0}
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
        checks[req] = correct[key] == n
    checks["R6"] = ids("reorder") == set(answer["reorder"])
    checks["R7"] = exact(output.get("total_revenue"), answer["total_revenue"])
    fields["correct"] = checks["R1"] + checks["R2"] + sum(correct.values()) + checks["R6"] + checks["R7"]
    format_ok = all(k in output for k in ("invalid_sales", "invalid_returns", "items", "reorder", "total_revenue"))
    revenues = [row.get("revenue") for row in got.values() if isinstance(row, dict)]
    internal = {"missing_items": sorted(set(answer["items"]) - set(got)),
                "total_matches_items": (all(type(v) is int for v in revenues) and bool(revenues)
                                        and output.get("total_revenue") == sum(revenues))}
    return {"format_ok": format_ok, "requirements": checks, "fields": fields, "internal": internal,
            "reorder_sorted": output.get("reorder") == sorted(output.get("reorder") or []) if checks["R6"] else None}


# ---------------------------------------------------------------- F2 研修時間割

F2_LEVELS = {  # 講座数, 日数, 教室数, 講師数, 受講順序の組, 実施日の指定
    "L2": (14, 3, 3, 5, 6, 3), "L3": (18, 3, 4, 6, 8, 4), "L4": (22, 4, 4, 7, 10, 5), "L5": (26, 4, 5, 8, 12, 6),
}
F2_SLOTS = ("午前1", "午前2", "午後1", "午後2")
F2_ROOMS = [("大会議室", 30, "プロジェクター"), ("小会議室", 12, "なし"), ("PC教室", 16, "PC・プロジェクター"),
            ("中会議室", 20, "プロジェクター"), ("第2PC教室", 12, "PC")]
F2_TITLES = ["情報セキュリティ基礎", "表計算入門", "表計算応用", "ビジネス文書", "労務管理", "評価面談の進め方",
             "データ分析入門", "情報セキュリティ実践", "プレゼン基礎", "コンプライアンス", "会議の進め方", "文書管理",
             "顧客対応基礎", "顧客対応応用", "問題解決の基礎", "時間管理", "財務の基礎", "予算管理", "安全衛生",
             "ハラスメント防止", "新任リーダー研修", "プロジェクト管理", "業務改善", "交渉の基礎", "データベース入門",
             "クラウド活用"]
F2_COACHES = ["青木", "石川", "上田", "江口", "小野", "加藤", "木村", "工藤"]
F2_GROUPS = ("新人", "中堅", "管理職")


def _f2_fits(need, equip):
    return need == "なし" or need in equip


def f2_generate(level, seed):
    """隠した実行可能解から制約を作る。解は実行側に渡さない。"""
    n, n_days, n_rooms, n_coaches, n_prereq, n_fixed = F2_LEVELS[level]
    rng = random.Random(seed)
    rooms = F2_ROOMS[:n_rooms]
    times = [(d, s) for d in range(1, n_days + 1) for s in F2_SLOTS]
    coaches = F2_COACHES[:n_coaches]
    while True:
        sessions, assign, ok = [], {}, True
        for i in range(n):
            sid = f"K{i + 1:02d}"
            r = rng.random()
            groups = (tuple(sorted(rng.sample(F2_GROUPS, 1 if r < 0.4 else 2 if r < 0.8 else 3),
                                   key=F2_GROUPS.index)))
            need = rng.choices(("なし", "プロジェクター", "PC"), (35, 40, 25))[0]
            coach = coaches[i % n_coaches] if i < n_coaches else rng.choice(coaches)
            cells = []
            for t in times:
                busy = [k for k, (dd, ss, _) in assign.items() if (dd, ss) == t]
                if any(sessions_by(sessions, k)["coach"] == coach or set(sessions_by(sessions, k)["groups"]) & set(groups)
                       for k in busy):
                    continue
                used = {assign[k][2] for k in busy}
                cells += [(*t, room) for room, cap, equip in rooms if room not in used and _f2_fits(need, equip)]
            if not cells:
                ok = False
                break
            cell = rng.choice(cells)
            cap = next(c for room, c, _ in rooms if room == cell[2])
            sessions.append({"id": sid, "title": F2_TITLES[i], "coach": coach, "people": rng.randint(6, cap),
                             "need": need, "groups": groups})
            assign[sid] = cell
        if ok:
            break

    order = lambda k: times.index(assign[k][:2])
    absent = {}
    for coach in coaches:
        used = {assign[s["id"]][:2] for s in sessions if s["coach"] == coach}
        free = [t for t in times if t not in used]
        spots = set(rng.sample(free, min(len(free), rng.randint(3, 6))))
        idle_days = [d for d in range(1, n_days + 1) if all(t not in used for t in times if t[0] == d)]
        if idle_days and rng.random() < 0.7:
            day = rng.choice(idle_days)
            spots |= {t for t in times if t[0] == day}
        absent[coach] = spots

    candidates = [(a["id"], b["id"]) for a in sessions for b in sessions
                  if order(a["id"]) < order(b["id"]) and set(a["groups"]) & set(b["groups"])]
    candidates.sort(key=lambda p: (order(p[1]) - order(p[0]), p))  # 時間の近い組を優先する
    prereq = []
    for pair in candidates:
        if len(prereq) >= n_prereq:
            break
        if rng.random() < 0.35 and pair not in prereq:
            prereq.append(pair)
    prereq.sort(key=lambda p: (p[0], p[1]))
    fixed = {k: assign[k][0] for k in sorted(rng.sample([s["id"] for s in sessions], n_fixed))}
    return {"days": n_days, "rooms": rooms, "sessions": sessions, "absent": absent, "prereq": prereq,
            "fixed": fixed, "reference": assign}


def sessions_by(sessions, sid):
    return next(s for s in sessions if s["id"] == sid)


def f2_public(data):
    n, days = len(data["sessions"]), data["days"]
    absent = []
    for coach in sorted(data["absent"], key=F2_COACHES.index):
        spots = sorted(data["absent"][coach], key=lambda x: (x[0], F2_SLOTS.index(x[1])))
        if spots:
            absent.append((coach, "・".join(f"{d}日目{s}" for d, s in spots)))
    slot_text = "\n".join(f"{d}日目: {', '.join(F2_SLOTS)}" for d in range(1, days + 1))
    day_list = "、".join(str(d) for d in range(1, days + 1))
    return {
        "id": "F2",
        "title": f"社内研修{days}日間の時間割作成",
        "purpose": f"架空の会社の社内研修について、{n}講座を{days}日間の時間枠と{len(data['rooms'])}教室に割り当てる時間割を作る。",
        "data": [
            {"id": "D1", "name": "時間枠（この順に時刻が早い）", "text": f"{slot_text}\n各講座は1つの時間枠を使う。"},
            {"id": "D2", "name": "教室", "text": _csv("教室,定員,設備", data["rooms"])},
            {"id": "D3", "name": "講座",
             "text": _csv("講座ID,講座名,講師,受講者数,必要設備,受講グループ",
                          [(s["id"], s["title"], s["coach"], s["people"], s["need"], "・".join(s["groups"]))
                           for s in data["sessions"]])},
            {"id": "D4", "name": "講師の不在", "text": _csv("講師,不在の時間枠", absent)},
            {"id": "D5", "name": "受講順序", "text": _csv("先に受講する講座,後に受講する講座", data["prereq"])},
            {"id": "D6", "name": "実施日の指定", "text": _csv("講座ID,実施日", data["fixed"].items())},
        ],
        "requirements": [
            {"id": "R1", "text": f"全{n}講座を、それぞれ一度だけ、D1の時間枠とD2の教室に割り当てる。"},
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
            f'次の形式のJSONオブジェクト1つ。scheduleには全{n}講座を1件ずつ含める。dayは整数（{day_list}のいずれか）。\n'
            '{"schedule":[{"session":"K01","day":1,"slot":"午前1","room":"大会議室"}]}'),
    }


def f2_violations(data, assign, detail=False):
    """assign: 講座ID→(日, 時間枠, 教室)。R2〜R9の違反数（detail=True なら違反に関わる講座も）を返す。"""
    rooms = {r: (cap, eq) for r, cap, eq in data["rooms"]}
    info = {s["id"]: s for s in data["sessions"]}
    v = {f"R{i}": 0 for i in range(2, 10)}
    involved = {f"R{i}": set() for i in range(2, 10)}

    def hit(req, *ks):
        v[req] += 1
        involved[req].update(ks)

    items = sorted((k, x) for k, x in assign.items() if k in info)
    for i, (a, (da, sa, ra)) in enumerate(items):
        s = info[a]
        cap, equip = rooms.get(ra, (0, ""))
        if s["people"] > cap:
            hit("R3", a)
        if not _f2_fits(s["need"], equip):
            hit("R4", a)
        if (da, sa) in data["absent"].get(s["coach"], ()):
            hit("R6", a)
        if a in data["fixed"] and data["fixed"][a] != da:
            hit("R9", a)
        for b, (db, sb, rb) in items[i + 1:]:
            if (da, sa) != (db, sb):
                continue
            if ra == rb:
                hit("R2", a, b)
            if s["coach"] == info[b]["coach"]:
                hit("R5", a, b)
            if set(s["groups"]) & set(info[b]["groups"]):
                hit("R8", a, b)
    pos = lambda d, s: (d - 1) * len(F2_SLOTS) + F2_SLOTS.index(s)
    for first, then in data["prereq"]:
        if first in assign and then in assign and pos(*assign[first][:2]) >= pos(*assign[then][:2]):
            hit("R7", first, then)
    return (v, involved) if detail else v


def f2_parse(data, output):
    """出力を割当に変換する。不正な行・重複・欠落は R1 の違反として数える。"""
    ids = {s["id"] for s in data["sessions"]}
    rooms = {r for r, *_ in data["rooms"]}
    days = range(1, data["days"] + 1)
    rows = output.get("schedule") if isinstance(output, dict) else None
    assign, bad = {}, 0
    for row in rows if isinstance(rows, list) else []:
        ok = (isinstance(row, dict) and row.get("session") in ids and type(row.get("day")) is int
              and row.get("day") in days and row.get("slot") in F2_SLOTS and row.get("room") in rooms)
        if not ok or row["session"] in assign:
            bad += 1
            continue
        assign[row["session"]] = (row["day"], row["slot"], row["room"])
    return assign, bad + len(ids - set(assign))


def grade_f2(output, data):
    assign, r1 = f2_parse(data, output)
    violations = {"R1": r1, **f2_violations(data, assign)}
    rows = output.get("schedule") if isinstance(output, dict) else None
    return {"format_ok": isinstance(rows, list), "requirements": {k: n == 0 for k, n in violations.items()},
            "violations": violations}


def f2_count_solutions(data, limit=100_000, node_limit=2_000_000):
    """実行可能解の数を上限付きで数える（難度の参考値）。前方検査と最小領域優先で探索する。"""
    times = [(d, s) for d in range(1, data["days"] + 1) for s in F2_SLOTS]
    pos = {t: i for i, t in enumerate(times)}
    info = {s["id"]: s for s in data["sessions"]}
    domains = {}
    for sid, s in info.items():
        domains[sid] = [(d, sl, room) for d, sl in times for room, cap, equip in data["rooms"]
                        if s["people"] <= cap and _f2_fits(s["need"], equip)
                        and (d, sl) not in data["absent"].get(s["coach"], ())
                        and (sid not in data["fixed"] or data["fixed"][sid] == d)]
    links = {k: [] for k in info}
    for a, b in data["prereq"]:
        links[a].append((b, "after"))   # b は a より後
        links[b].append((a, "before"))  # a は b より前
    count, nodes = 0, 0

    def conflicts(sid, cell, other, ocell):
        if cell[:2] == ocell[:2] and (cell[2] == ocell[2] or info[sid]["coach"] == info[other]["coach"]
                                      or set(info[sid]["groups"]) & set(info[other]["groups"])):
            return True
        for o, rel in links[sid]:
            if o == other and ((rel == "after" and pos[ocell[:2]] <= pos[cell[:2]])
                               or (rel == "before" and pos[ocell[:2]] >= pos[cell[:2]])):
                return True
        return False

    def search(doms):
        nonlocal count, nodes
        if count >= limit or nodes >= node_limit:
            return
        if not doms:
            count += 1
            return
        sid = min(doms, key=lambda k: (len(doms[k]), k))
        rest = {k: v for k, v in doms.items() if k != sid}
        for cell in doms[sid]:
            nodes += 1
            pruned = {}
            for k, v in rest.items():
                kept = [c for c in v if not conflicts(sid, cell, k, c)]
                if not kept:
                    break
                pruned[k] = kept
            else:
                search(pruned)
            if count >= limit or nodes >= node_limit:
                return

    mean_domain = round(sum(len(v) for v in domains.values()) / len(domains), 1)
    search(domains)
    return {"count": count, "capped": count >= limit or nodes >= node_limit, "limit": limit,
            "complete": count < limit and nodes < node_limit, "mean_candidate_cells": mean_domain}


# ---------------------------------------------------------------- 共通

def instance_id(family, level, purpose):
    return f"{family}-{level}-{purpose}"


def make_instance(family, level, purpose):
    seed = SEEDS[purpose] + LEVELS.index(level) + (0 if family == "F1" else 100)
    if family == "F1":
        data = f1_generate(level, seed)
        answer = f1_answer(data)
        _, _, sale_reasons, return_reasons = _f1_classify(data)
        meta = {"sale_reasons": _tally(sale_reasons.values()), "return_reasons": _tally(return_reasons.values()),
                "boundary_items": sum(answer["items"][c]["ending_stock"] == p for c, _, _, p in data["items"]),
                "price_changes_in_month": sum(d.startswith(MONTH) for _, d, _ in data["prices"])}
        return {"id": instance_id(family, level, purpose), "family": family, "level": level, "purpose": purpose,
                "seed": seed, "public": f1_public(data), "data": _jsonable(data), "answer": answer, "meta": meta}
    data = f2_generate(level, seed)
    reference = {"schedule": [{"session": k, "day": d, "slot": s, "room": r}
                              for k, (d, s, r) in sorted(data["reference"].items())]}
    return {"id": instance_id(family, level, purpose), "family": family, "level": level, "purpose": purpose,
            "seed": seed, "public": f2_public(data), "data": _jsonable(data), "reference": reference,
            "meta": {"feasible_solutions": f2_count_solutions(data)}}


def _tally(values):
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


def _jsonable(data):
    out = dict(data)
    if "absent" in out:
        out["absent"] = {k: sorted([list(t) for t in v], key=lambda t: (t[0], F2_SLOTS.index(t[1])))
                         for k, v in out["absent"].items()}
        out["reference"] = {k: list(v) for k, v in out["reference"].items()}
        out["fixed"] = dict(out["fixed"])
    return json.loads(json.dumps(out, ensure_ascii=False))


def load_data(inst):
    """tasks.json の data を採点用の形に戻す。"""
    data = dict(inst["data"])
    if inst["family"] == "F2":
        data["rooms"] = [tuple(r) for r in data["rooms"]]
        data["absent"] = {k: {tuple(t) for t in v} for k, v in data["absent"].items()}
        data["prereq"] = [tuple(p) for p in data["prereq"]]
        data["reference"] = {k: tuple(v) for k, v in data["reference"].items()}
    return data


_CACHE = {}


def instances():
    if not _CACHE:
        _CACHE.update(json.loads(TASKS_FILE.read_text(encoding="utf-8"))["instances"])
    return _CACHE


def public(inst_id):
    return instances()[inst_id]["public"]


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


def grade_output(inst, output):
    if inst["family"] == "F1":
        result = grade_f1(output, inst["answer"])
    else:
        result = grade_f2(output, load_data(inst))
    reqs = result["requirements"]
    return {**result, "all_correct": all(reqs.values()), "requirement_rate": sum(reqs.values()) / len(reqs)}


def grade(inst_id, final_text):
    output = parse_json(final_text)
    return {**grade_output(instances()[inst_id], output), "parsed": output is not None}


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


COMPARE_TASK = ("F1", "L4", "compare")  # QT-P03〜QT-P05 で使う唯一の題材


def build():
    """F1-L4-compare だけを生成し、正解の整合を確認して tasks.json に書き出す。"""
    inst = make_instance(*COMPARE_TASK)
    assert grade_output(inst, inst["answer"])["all_correct"], inst["id"]
    inst["meta"]["request_chars"] = len(render_request(inst["public"]))
    doc = {"note": ("予備実験 QT-P05 の題材（QT-P02〜QT-P04 の F1-L4-compare と同一）。answer・data は採点専用で、"
                    "実行側には public だけを渡す。"),
           "instances": {inst["id"]: inst}}
    TASKS_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    _CACHE.clear()
    return doc


if __name__ == "__main__":
    for key, inst in build()["instances"].items():
        print(key, inst["meta"])
