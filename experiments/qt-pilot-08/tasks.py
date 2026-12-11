"""予備実験 QT-P08 の題材・正解・採点（計画書 §3）。採点で AI の判断は使わない。

T1 要求仕様の作成、T2 テストケースの作成、T3 小規模なプログラム開発（T3a）。題材の文書・正解・採点は開発AIが
モデルを呼ぶ前に作って固定する。題材の規模は A の結果で調整しない。実行側には public だけを渡す。
T3 の採点だけは、生成されたコードを sandbox.py の隔離したコンテナで実行する（人間の承認 2026-12-11）。
render_request と parse_json は QT-P07 の design.py と同じ（methods.py の指示の作り方を変えないため）。
"""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS_FILE = HERE / "tasks.json"
TASK_IDS = ("T1", "T2", "T3")


# ---------------------------------------------------------------- QT-P07 の design.py と同じ部分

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


# ---------------------------------------------------------------- T1 要求仕様の作成

# (文番号, 分類, 文)。分類: item:<ID>（要求の事項。1つの文に複数あれば item:<ID>+<ID>）、oos、issue:<ID>、bg（背景など）
T1_MEMO = [
    ("M01", "bg", "総務課では、ノートPC、プロジェクター、カメラなどの備品を社員に貸し出している。"),
    ("M02", "bg", "現在は紙の台帳で管理しており、返却漏れや所在不明が年に数件発生している。"),
    ("M03", "bg", "昨年度は監査で台帳の記入漏れを指摘された。"),
    ("M04", "item:Q01", "社員は、社員番号でログインして備品の貸出を申請できるようにしてほしい。"),
    ("M05", "item:Q02+Q03", "申請画面では、備品の種類で絞り込めることと、各備品が貸出中かどうかが一覧で分かることが必要だ。"),
    ("M06", "issue:I3", "1人が同時に借りられる備品は3点までとする。"),
    ("M07", "item:Q04+Q05", "貸出期間は最長14日とし、申請時に返却予定日を入力させる。"),
    ("M08", "item:Q06", "課長以上の承認がなければ、ノートPCは貸し出さない。"),
    ("M09", "bg", "以前、無断で持ち出されたPCが戻らなかったことがあった。"),
    ("M10", "item:Q07", "返却予定日の2日前に、借りている社員へメールで知らせてほしい。"),
    ("M11", "item:Q08", "返却予定日を過ぎた場合は、本人と総務課の両方に毎日メールを送る。"),
    ("M12", "item:Q09", "返却予定日を過ぎている社員は、返却するまで新しい貸出を申請できないようにする。"),
    ("M13", "item:Q10", "総務課の担当者は、備品の登録・変更・廃棄をシステム上で行えるようにする。"),
    ("M14", "item:Q11", "備品にはそれぞれ管理番号のバーコードを貼っているので、貸出と返却の受付はバーコードの読み取りでできるようにしたい。"),
    ("M15", "item:Q12+Q13", "貸出の履歴は5年間保存し、総務課が社員別・備品別に検索できるようにする。"),
    ("M16", "bg", "監査の際に、過去の貸出状況をすぐに示せるようにしたいからだ。"),
    ("M17", "item:Q14", "毎月1日に、前月の貸出件数と延滞件数を備品の種類別に集計したレポートを総務課に送る。"),
    ("M18", "issue:I4", "システムは社内ネットワークからだけ利用でき、社外からは接続できないようにする。"),
    ("M19", "item:Q15", "申請画面は、100人が同時に使っても3秒以内に表示されること。"),
    ("M20", "item:Q16", "社員のログインには、既存の社内認証基盤を使うこと。"),
    ("M21", "issue:I1", "貸出期間の延長も、できればある程度認めたい。"),
    ("M22", "oos", "備品の購入の申請や発注は、このシステムでは扱わない。"),
    ("M23", "oos", "会議室の予約は別のシステムがあるので、対象外とする。"),
    ("M24", "bg", "会議室の予約システムは昨年導入され、評判がよい。"),
    ("M25", "item:Q17", "備品が故障していた場合は、返却時に故障の内容を記録できるようにする。"),
    ("M26", "item:Q18", "故障の記録がある備品は、修理が済むまで貸出の対象にしない。"),
    ("M27", "issue:I2", "貸出の申請は、なるべく早く承認されるようにしてほしい。"),
    ("M28", "bg", "総務課の担当者は2名で、ほかの業務と兼務している。"),
    ("M29", "item:Q19", "運用開始は来年4月1日とする。"),
    ("M30", "bg", "4月は新入社員が入るため、貸出が増える時期でもある。"),
    ("M31", "bg", "打ち合わせには、総務課から2名、情報システム課から1名が出席した。"),
    ("M32", "item:Q20", "返却の受付をしたら、借りていた社員に返却完了のメールを送る。"),
    ("M33", "issue:I3", "情報システム課からは、1人が同時に借りられる備品を5点までにしたいという意見があった。"),
    ("M34", "oos", "社外への持ち出しの許可の手続きは、今回は対象外とすることで合意した。"),
    ("M35", "item:Q21", "スマートフォンからも申請できるようにする。"),
    ("M36", "issue:I4", "ただし、社外からもスマートフォンで申請できるようにしてほしいという要望も出た。"),
    ("M37", "item:Q22", "障害でシステムが止まった場合でも、翌営業日の始業までに復旧できること。"),
    ("M38", "oos", "備品の減価償却の計算は経理のシステムで行うため、このシステムでは扱わない。"),
    ("M39", "item:Q23", "総務課の担当者は、社員に代わって貸出の申請を登録できるようにする。"),
    ("M40", "bg", "情報システム課の担当者は、来月から別の案件にも参加する予定である。"),
    ("M41", "issue:I5", "返却の遅れが多い社員には、何らかの制限をかけることも検討したい。"),
    ("M42", "item:Q24+Q25", "操作の記録（誰が、いつ、何をしたか）を残し、総務課長が閲覧できるようにする。"),
    ("M43", "bg", "次回の打ち合わせは12月上旬に行う予定である。"),
    ("M44", "oos", "備品の位置をGPSで追跡する機能は、費用がかかるため今回は見送る。"),
    ("M45", "item:Q26", "個人情報として扱う項目は、社員番号・氏名・所属・メールアドレスに限る。"),
]
T1_SPLIT = "M31"  # ここから打ち合わせメモ
# 数値の条件: 文番号 → 受入条件に含まれるべき数値と単位（メモの表記のまま）
T1_NUMBERS = {"M07": ["14日"], "M10": ["2日前"], "M15": ["5年"], "M17": ["1日"], "M19": ["100人", "3秒"],
              "M29": ["4月1日"]}


def t1_truth():
    items, oos, issues, bg, multi = {}, [], {}, [], {}
    for sid, kind, _ in T1_MEMO:
        if kind.startswith("item:"):
            ids = kind[5:].split("+")
            for q in ids:
                items.setdefault(q, []).append(sid)
            if len(ids) > 1:
                multi[sid] = len(ids)
        elif kind == "oos":
            oos.append(sid)
        elif kind.startswith("issue:"):
            issues.setdefault(kind[6:], []).append(sid)
        else:
            bg.append(sid)
    return {"items": items, "multi": multi, "oos": oos, "issues": issues, "background": bg, "numbers": T1_NUMBERS}


def t1_public():
    first = [f"{sid} {text}" for sid, _, text in T1_MEMO if sid < T1_SPLIT]
    second = [f"{sid} {text}" for sid, _, text in T1_MEMO if sid >= T1_SPLIT]
    return {
        "id": "T1",
        "title": "社内備品貸出システムの要求仕様の作成",
        "purpose": ("架空の会社の総務課が作った依頼メモと、情報システム課との打ち合わせメモから、"
                    "社内備品貸出システムの要求仕様（要求の一覧、対象外の事項、未決事項）をまとめる。"
                    "各文の先頭の M で始まる番号は文番号である。"),
        "data": [
            {"id": "D1", "name": "依頼メモ（総務課）", "text": "\n".join(first)},
            {"id": "D2", "name": "打ち合わせメモ（総務課・情報システム課、11月20日）", "text": "\n".join(second)},
        ],
        "requirements": [
            {"id": "R1", "text": ("依頼メモと打ち合わせメモにある要求（機能・非機能・制約）を、漏れなく requirements に挙げる。"
                                  "各要求の sources には、その要求の根拠になった文の文番号を挙げる。")},
            {"id": "R2", "text": "1件の要求には1つの事項だけを書く。1つの文に複数の事項が含まれるときは、事項ごとに別の要求に分ける。"},
            {"id": "R3", "text": ("数値で示された条件（日数・期間・時刻・人数・日付など）は、その要求の acceptance に、"
                                  "メモの数値と単位のまま書く。")},
            {"id": "R4", "text": "メモで対象外・見送りとされた事項は out_of_scope に挙げ、要求にしない。"},
            {"id": "R5", "text": ("互いに食い違う記述と、解釈が一つに決まらない記述は open_questions に挙げ、関係する文の文番号を"
                                  "すべて sources に挙げる。これらの文は、確定した要求の根拠（requirements の sources）にしない。")},
            {"id": "R6", "text": "背景・経緯・予定・出席者などを述べた文は、要求の根拠にしない（requirements の sources に含めない）。"},
        ],
        "output_spec": (
            '次の形式のJSONオブジェクト1つ。type は "機能"・"非機能"・"制約" のどれか。sources は文番号の文字列の配列。\n'
            '{"requirements":[{"id":"REQ-01","type":"機能","statement":"要求の文","acceptance":["受入条件"],'
            '"sources":["M04"]}],"out_of_scope":[{"statement":"対象外の事項","sources":["M22"]}],'
            '"open_questions":[{"question":"確認したいこと","sources":["M21"]}]}'),
    }


def _sources(entry):
    raw = entry.get("sources") if isinstance(entry, dict) else None
    if isinstance(raw, str):
        raw = [raw]
    out = set()
    for s in raw if isinstance(raw, list) else []:
        for n in re.findall(r"[MＭ]\s*([0-9０-９]{1,2})", str(s)):
            n = n.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
            out.add(f"M{int(n):02d}")
    return out


def _norm(text):
    return re.sub(r"\s+", "", str(text)).translate(str.maketrans("０１２３４５６７８９", "0123456789"))


def grade_t1(output, truth):
    def entries(key):
        value = output.get(key) if isinstance(output, dict) else None
        return [e for e in value if isinstance(e, dict)] if isinstance(value, list) else []
    reqs, oos, qs = entries("requirements"), entries("out_of_scope"), entries("open_questions")
    req_src = [_sources(r) for r in reqs]
    cited = set().union(*req_src) if req_src else set()
    covered = [q for q, ss in truth["items"].items() if cited & set(ss)]
    multi_ok = [s for s, n in truth["multi"].items() if sum(s in src for src in req_src) >= n]
    numbers = [(s, tok) for s, toks in truth["numbers"].items() for tok in toks]
    def acceptance(r):
        acc = r.get("acceptance")
        return _norm(" ".join(map(str, acc)) if isinstance(acc, list) else acc or "")
    num_ok = [(s, tok) for s, tok in numbers if any(s in src and tok in acceptance(r) for r, src in zip(reqs, req_src))]
    oos_cited = set().union(*[_sources(e) for e in oos]) if oos else set()
    oos_ok = [s for s in truth["oos"] if s in oos_cited and s not in cited]
    q_src = [_sources(e) for e in qs]
    issue_ok = [i for i, ss in truth["issues"].items() if any(set(ss) <= src for src in q_src) and not cited & set(ss)]
    bg_ok = [s for s in truth["background"] if s not in cited]
    parts = {"R1": (len(covered), len(truth["items"])), "R2": (len(multi_ok), len(truth["multi"])),
             "R3": (len(num_ok), len(numbers)), "R4": (len(oos_ok), len(truth["oos"])),
             "R5": (len(issue_ok), len(truth["issues"])), "R6": (len(bg_ok), len(truth["background"]))}
    detail = {"requirements": len(reqs), "out_of_scope": len(oos), "open_questions": len(qs),
              "missing_items": sorted(set(truth["items"]) - set(covered)),
              "multi_failed": sorted(set(truth["multi"]) - set(multi_ok)),
              "numbers_failed": [f"{s}:{t}" for s, t in numbers if (s, t) not in num_ok],
              "oos_failed": sorted(set(truth["oos"]) - set(oos_ok)),
              "issues_failed": sorted(set(truth["issues"]) - set(issue_ok)),
              "background_cited": sorted(set(truth["background"]) - set(bg_ok))}
    fmt = isinstance(output, dict) and all(isinstance(output.get(k), list)
                                           for k in ("requirements", "out_of_scope", "open_questions"))
    return parts, fmt, detail


def t1_reference(truth):
    reqs = []
    memo = {s: t for s, _, t in T1_MEMO}
    for n, (q, ss) in enumerate(sorted(truth["items"].items()), 1):
        acc = [memo[ss[0]]] + truth["numbers"].get(ss[0], [])
        reqs.append({"id": f"REQ-{n:02d}", "type": "機能", "statement": memo[ss[0]], "acceptance": acc, "sources": ss})
    return {"requirements": reqs,
            "out_of_scope": [{"statement": memo[s], "sources": [s]} for s in truth["oos"]],
            "open_questions": [{"question": " / ".join(memo[s] for s in ss), "sources": ss}
                               for ss in truth["issues"].values()]}


# ---------------------------------------------------------------- T2 テストケースの作成

T2_SPEC = """配送料金を計算する関数 shipping_fee の仕様。入力は次の5項目で、出力は料金（整数、円）またはエラーの文字列である。
- weight_g: 荷物の重さ（グラム）。1以上30000以下の整数だけが有効。
- zone: 配送の地域区分。大文字の "A"・"B"・"C" だけが有効（小文字や他の文字は無効）。
- member: 会員区分。"一般"・"会員"・"法人" だけが有効。
- express: 速達にするかどうか。true または false。
- order_amount: 同時に購入した商品の合計金額（円）。0以上の整数だけが有効。

規則1 入力の検査。次の順に判定し、最初に当てはまったエラーの文字列だけを返す。
  (1) weight_g が整数でない、1未満、または30000を超える → "ERROR_WEIGHT"
  (2) zone が無効 → "ERROR_ZONE"
  (3) member が無効 → "ERROR_MEMBER"
  (4) order_amount が整数でない、または0未満 → "ERROR_AMOUNT"
  (5) express が true で、weight_g が10000を超える → "ERROR_EXPRESS"（10000グラムちょうどは速達にできる）
規則2 送料無料。エラーでなく、order_amount が10000以上で、express が false なら、料金は0。速達の場合は送料無料にならない。
規則3 基本料金（重さの区分）。1〜1000グラム: 500円、1001〜5000グラム: 800円、5001〜10000グラム: 1200円、10001〜30000グラム: 2000円。
規則4 地域の加算。A: 0円、B: 300円、C: 600円。基本料金に加える（これを小計とする）。
規則5 速達の加算。express が true なら、小計の50%（1円未満切り捨て）を小計に加える。
規則6 会員の割引。会員は10%引き、法人は20%引き、一般は割引なし。ただし法人の割引は、order_amount が3000以上の場合だけ行う（3000未満の法人は割引なし）。割引は速達の加算の後の金額に対して行い、1円未満は切り捨てる。
規則7 最後に、料金の10円未満を切り捨てる。

例1: weight_g=1200, zone="B", member="一般", express=false, order_amount=0 → 800+300=1100 → 1100
例2: weight_g=800, zone="C", member="会員", express=true, order_amount=500 → 500+600=1100 → 速達 1100+550=1650 → 10%引き 1485 → 1480"""

T2_INPUT_KEYS = ("weight_g", "zone", "member", "express", "order_amount")
# 変異版: 規則を1つずつ壊した版。グループは要件に対応する（R1 境界、R2 優先順位と組み合わせ、R3 無効な入力、R5 基本の規則）
T2_MUTANTS = {
    "b1_band1000": "R1", "b2_band5000": "R1", "b3_band10000": "R1", "b4_upper30000": "R1", "b5_lower1": "R1",
    "b6_free10000": "R1", "b7_corp3000": "R1", "b8_express10000": "R1",
    "p1_zone_before_weight": "R2", "p2_free_with_express": "R2", "p3_express_before_amount": "R2",
    "p4_corp_any_amount": "R2", "p5_express_base_only": "R2",
    "v1_member_unchecked": "R3", "v2_negative_amount": "R3", "v3_float_weight": "R3", "v4_lowercase_zone": "R3",
    "v5_float_amount": "R3",
    "r1_rates_swapped": "R5", "r2_round_nearest": "R5", "r3_zone_c_500": "R5", "r4_express_full": "R5",
    "r5_zone_b_zero": "R5",
}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def t2_fee(inp, m=None):
    """参照実装（m=None）と変異版。開発AIが書いた採点用のコードで、生成されたコードではない。"""
    w, z, mem, ex, amt = (inp[k] for k in T2_INPUT_KEYS)
    zones = {"A", "B", "C", "a", "b", "c"} if m == "v4_lowercase_zone" else {"A", "B", "C"}
    if m == "v4_lowercase_zone" and isinstance(z, str):
        z = z.upper()
    if m == "v1_member_unchecked" and mem not in ("一般", "会員", "法人"):
        mem = "一般"
    if m == "v3_float_weight" and isinstance(w, float):
        w = int(w)
    if m == "v5_float_amount" and isinstance(amt, float):
        amt = int(amt)
    if m == "v2_negative_amount" and _is_int(amt) and amt < 0:
        amt = 0
    low = 2 if m == "b5_lower1" else 1
    high = 29999 if m == "b4_upper30000" else 30000
    checks = [("w", lambda: not _is_int(w) or w < low or w > high, "ERROR_WEIGHT"),
              ("z", lambda: z not in zones, "ERROR_ZONE"),
              ("m", lambda: mem not in ("一般", "会員", "法人"), "ERROR_MEMBER"),
              ("a", lambda: not _is_int(amt) or amt < 0, "ERROR_AMOUNT"),
              ("e", lambda: ex is True and (w >= 10000 if m == "b8_express10000" else w > 10000), "ERROR_EXPRESS")]
    if m == "p1_zone_before_weight":
        checks[0], checks[1] = checks[1], checks[0]
    if m == "p3_express_before_amount":
        checks[3], checks[4] = checks[4], checks[3]
    for name, bad, code in checks:
        if name == "e" and not _is_int(w):
            continue
        if bad():
            return code
    free_line = (amt > 10000) if m == "b6_free10000" else (amt >= 10000)
    if free_line and (ex is False or m == "p2_free_with_express"):
        return 0
    b1 = (w < 1000) if m == "b1_band1000" else (w <= 1000)
    b2 = (w < 5000) if m == "b2_band5000" else (w <= 5000)
    b3 = (w < 10000) if m == "b3_band10000" else (w <= 10000)
    base = 500 if b1 else 800 if b2 else 1200 if b3 else 2000
    add = {"A": 0, "B": 0 if m == "r5_zone_b_zero" else 300, "C": 500 if m == "r3_zone_c_500" else 600}[z]
    sub = base + add
    if ex is True:
        sub += (base if m == "p5_express_base_only" else sub) // (1 if m == "r4_express_full" else 2)
    rate = {"一般": 0, "会員": 20 if m == "r1_rates_swapped" else 10, "法人": 10 if m == "r1_rates_swapped" else 20}[mem]
    corp_ok = (amt > 3000) if m == "b7_corp3000" else (amt >= 3000)
    if mem == "法人" and not corp_ok and m != "p4_corp_any_amount":
        rate = 0
    fee = sub * (100 - rate) // 100
    return (fee + 5) // 10 * 10 if m == "r2_round_nearest" else fee - fee % 10


def t2_public():
    return {
        "id": "T2",
        "title": "配送料金の計算のテストケースの作成",
        "purpose": ("架空の通信販売の会社で使う、配送料金を計算する関数 shipping_fee の仕様書から、"
                    "仕様の誤った実装を見つけられるテストケースの一覧を作る。プログラムは書かず、テストケースだけを作る。"),
        "data": [{"id": "D1", "name": "shipping_fee の仕様書", "text": T2_SPEC}],
        "requirements": [
            {"id": "R1", "text": ("各規則の区切りの値（重さの区分の区切り、重さの下限と上限、送料無料と法人の割引の金額の区切り、"
                                  "速達にできる重さの上限）について、区切りの値とその前後の値をケースに含める。")},
            {"id": "R2", "text": ("規則の優先順位と組み合わせ（エラーの判定の順序、送料無料と速達の関係、法人の割引の金額の条件、"
                                  "速達の加算と地域の加算の組み合わせ）を確かめるケースを含める。")},
            {"id": "R3", "text": "無効な入力（範囲外の値、区分にない値、整数でない値、小文字の地域区分）のケースを含める。"},
            {"id": "R4", "text": "各ケースの expected を、仕様書どおりに正しく書く。"},
            {"id": "R5", "text": ("基本の規則（すべての地域区分、すべての会員区分、速達の有無、10円未満の切り捨て）を"
                                  "一通り確かめるケースを含める。")},
            {"id": "R6", "text": "ケースは40件以内とする。各ケースの input には5項目をすべて、仕様書の型（数値・文字列・真偽値）で書く。"},
        ],
        "output_spec": (
            '次の形式のJSONオブジェクト1つ。expected は料金の整数か、エラーの文字列。\n'
            '{"cases":[{"id":"TC01","input":{"weight_g":1200,"zone":"B","member":"一般","express":false,'
            '"order_amount":0},"expected":1100,"purpose":"このケースで確かめること"}]}'),
    }


def _t2_case(case):
    if not isinstance(case, dict) or not isinstance(case.get("input"), dict):
        return None
    inp = case["input"]
    if set(inp) != set(T2_INPUT_KEYS) or not isinstance(inp["express"], bool):
        return None
    if not isinstance(inp["zone"], str) or not isinstance(inp["member"], str):
        return None
    if not all(isinstance(inp[k], (int, float)) and not isinstance(inp[k], bool) for k in ("weight_g", "order_amount")):
        return None
    exp = case.get("expected")
    if isinstance(exp, float) and exp.is_integer():
        exp = int(exp)
    return inp, exp


def grade_t2(output, truth):
    cases = output.get("cases") if isinstance(output, dict) else None
    cases = cases if isinstance(cases, list) else []
    parsed = [_t2_case(c) for c in cases]
    valid = [p for p in parsed if p is not None]
    correct = [inp for inp, exp in valid if exp == t2_fee(inp)]
    killed = {m: any(t2_fee(inp, m) != t2_fee(inp) for inp in correct) for m in T2_MUTANTS}
    parts = {}
    for req in ("R1", "R2", "R3", "R5"):
        ms = [m for m, g in T2_MUTANTS.items() if g == req]
        parts[req] = (sum(killed[m] for m in ms), len(ms))
    parts["R4"] = (len(correct), len(cases)) if cases else (0, 1)
    parts["R6"] = (int(bool(cases) and len(cases) <= truth["max_cases"] and len(valid) == len(cases)), 1)
    parts = dict(sorted(parts.items()))
    detail = {"cases": len(cases), "valid_format": len(valid), "expected_correct": len(correct),
              "mutants_survived": sorted(m for m, k in killed.items() if not k),
              "wrong_expected": [{"input": inp, "expected": exp, "correct": t2_fee(inp)}
                                 for inp, exp in valid if exp != t2_fee(inp)][:20]}
    return parts, isinstance(output, dict) and isinstance(output.get("cases"), list), detail


def t2_reference():
    """変異版をすべて検出できるケースの例（模擬実行と、変異版が検出可能であることの確認に使う）。"""
    def c(w, z="A", m="一般", e=False, a=0):
        return {"weight_g": w, "zone": z, "member": m, "express": e, "order_amount": a}
    pool = [c(1), c(0), c(1000), c(1001), c(5000), c(5001), c(10000), c(10001), c(30000), c(30001),
            c(10000, e=True), c(10001, e=True), c(500, a=9999), c(500, a=10000), c(500, a=10001),
            c(500, m="法人", a=2999), c(500, m="法人", a=3000), c(500, m="法人", a=3001),
            c(0, z="D"), c(500, a=10000, e=True), c(20000, e=True, a=-1), c(1500.5), c(500, a=100.5),
            c(500, z="a"), c(500, m="ゲスト"), c(500, a=-1), c(800, z="C", m="会員", e=True, a=500),
            c(1200, z="B"), c(1200, z="C"), c(3000, z="B", e=True), c(700, z="B", m="会員"),
            c(2000, z="C", m="法人", a=5000), c(800, z="B", m="会員", e=True)]
    cases = [{"id": f"TC{i:02d}", "input": inp, "expected": t2_fee(inp), "purpose": "参照"}
             for i, inp in enumerate(pool, 1)]
    return {"cases": cases}


# ---------------------------------------------------------------- T3 小規模なプログラム開発（T3a）

T3_SPEC = """会議室の予約を検査・集計する Python のモジュールの仕様。標準ライブラリだけを使う。モジュールを読み込んだだけで
出力・入力・ファイルやネットワークの操作をしてはならない。次の7つの関数を、この名前と引数で定義する。
時刻は「0時0分からの分」の整数で表す（例: 09:30 → 570）。予約は次のキーを持つ辞書で表す。
  {"id": 予約ID（文字列）, "date": "YYYY-MM-DD", "start": 開始（分）, "end": 終了（分）, "room": 会議室ID（文字列）, "people": 人数（整数）}

関数1 parse_line(line)
  予約の1行の文字列 "予約ID,日付,開始,終了,会議室ID,人数" を読み、予約の辞書を返す。例: "B001,2026-12-01,09:00,10:30,R1,6" →
  {"id": "B001", "date": "2026-12-01", "start": 540, "end": 630, "room": "R1", "people": 6}。
  各項目の前後の空白は取り除く。次のどれかに当てはまる行は無効とし、None を返す。
  - カンマで区切った項目が6個でない。予約IDまたは会議室IDが空。
  - 日付が YYYY-MM-DD の形（数字4桁-2桁-2桁）でない、または暦に存在しない日付。
  - 開始・終了が HH:MM の形（数字2桁:2桁）でない、時が00〜23でない、または分が 00・15・30・45 のどれでもない。
  - 開始が終了より前でない（同じ時刻も無効）。
  - 人数が数字だけでできていない、または1未満。
関数2 overlaps(a, b)
  2つの予約が、同じ会議室・同じ日付で、時間が重なるとき True を返す。一方の終了と他方の開始が同じ時刻なら重ならない。
関数3 find_conflicts(reservations)
  予約のリストから、重なっている予約の組をすべて返す。各組は2つの予約IDを昇順に並べたリスト [ID, ID]。
  組のリストは昇順（1つ目のID、次に2つ目のID）に並べる。重なりがなければ空のリスト。
関数4 check_capacity(reservations, rooms)
  rooms は会議室IDから定員（整数）への辞書。会議室が rooms にない予約と、人数が定員を超える予約の予約IDを、昇順のリストで返す。
関数5 usage_minutes(reservations, date)
  指定の日付の予約について、会議室ごとの利用時間（終了−開始の合計、分）を、会議室IDから分への辞書で返す。
  その日の予約がない会議室は含めない。
関数6 accept(lines, rooms)
  予約の行のリストを先頭から順に処理し、受け付ける予約を決める。結果を次の辞書で返す。
  {"accepted": [受け付けた予約ID（処理した順）], "rejected": {予約ID: 理由}, "invalid_lines": [無効な行の行番号],
   "duplicate_lines": [重複した行の行番号]}。行番号は1から数える。各行は次の順に判定する。
  (1) parse_line で None になる行は invalid_lines に入れる。
  (2) 予約IDが、それより前の有効な行（受け付けた行と、理由つきで受け付けなかった行）と同じ行は duplicate_lines に入れる。
  (3) 会議室が rooms にない → 理由 "ROOM"。(4) 人数が定員を超える → 理由 "CAPACITY"。
  (5) すでに受け付けた予約と重なる → 理由 "CONFLICT"。(6) それ以外は受け付ける。
関数7 free_slots(reservations, room, date, open_min=540, close_min=1080, min_len=30)
  指定の会議室・日付について、営業時間（open_min から close_min まで）のうち予約のない時間帯を、[開始, 終了] のリストで
  開始の昇順に返す。長さが min_len 分未満の時間帯は含めない。営業時間の外にはみ出した予約は、営業時間の内側の部分だけを使う。
  予約どうしが重なっていても、どちらかの予約がある時間は予約のある時間とする。"""


def t3_reference_code():
    """参照実装（開発AIが書いた採点用のコード）。隠しテストの期待値はこの関数群から作る。"""
    return r'''
import re
from datetime import date as _date


def parse_line(line):
    if not isinstance(line, str):
        return None
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != 6:
        return None
    rid, day, start, end, room, people = parts
    if not rid or not room:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return None
    try:
        _date(int(day[:4]), int(day[5:7]), int(day[8:]))
    except ValueError:
        return None

    def minutes(text):
        m = re.fullmatch(r"(\d{2}):(\d{2})", text)
        if not m or int(m[1]) > 23 or m[2] not in ("00", "15", "30", "45"):
            return None
        return int(m[1]) * 60 + int(m[2])
    s, e = minutes(start), minutes(end)
    if s is None or e is None or s >= e:
        return None
    if not re.fullmatch(r"\d+", people) or int(people) < 1:
        return None
    return {"id": rid, "date": day, "start": s, "end": e, "room": room, "people": int(people)}


def overlaps(a, b):
    return a["room"] == b["room"] and a["date"] == b["date"] and a["start"] < b["end"] and b["start"] < a["end"]


def find_conflicts(reservations):
    pairs = []
    for i in range(len(reservations)):
        for j in range(i + 1, len(reservations)):
            if overlaps(reservations[i], reservations[j]):
                pairs.append(sorted([reservations[i]["id"], reservations[j]["id"]]))
    return sorted(pairs)


def check_capacity(reservations, rooms):
    return sorted(r["id"] for r in reservations if r["room"] not in rooms or r["people"] > rooms[r["room"]])


def usage_minutes(reservations, date):
    out = {}
    for r in reservations:
        if r["date"] == date:
            out[r["room"]] = out.get(r["room"], 0) + r["end"] - r["start"]
    return out


def accept(lines, rooms):
    result = {"accepted": [], "rejected": {}, "invalid_lines": [], "duplicate_lines": []}
    seen, taken = set(), []
    for n, line in enumerate(lines, 1):
        r = parse_line(line)
        if r is None:
            result["invalid_lines"].append(n)
            continue
        if r["id"] in seen:
            result["duplicate_lines"].append(n)
            continue
        seen.add(r["id"])
        if r["room"] not in rooms:
            result["rejected"][r["id"]] = "ROOM"
        elif r["people"] > rooms[r["room"]]:
            result["rejected"][r["id"]] = "CAPACITY"
        elif any(overlaps(r, t) for t in taken):
            result["rejected"][r["id"]] = "CONFLICT"
        else:
            result["accepted"].append(r["id"])
            taken.append(r)
    return result


def free_slots(reservations, room, date, open_min=540, close_min=1080, min_len=30):
    busy = sorted((max(r["start"], open_min), min(r["end"], close_min)) for r in reservations
                  if r["room"] == room and r["date"] == date)
    busy = [b for b in busy if b[0] < b[1]]
    slots, cursor = [], open_min
    for s, e in busy:
        if s > cursor and s - cursor >= min_len:
            slots.append([cursor, s])
        cursor = max(cursor, e)
    if close_min - cursor >= min_len and cursor < close_min:
        slots.append([cursor, close_min])
    return slots
'''


def _r(rid, day, s, e, room, people=4):
    return {"id": rid, "date": day, "start": s, "end": e, "room": room, "people": people}


def t3_test_inputs():
    """隠しテストの入力（期待値は参照実装で求める）。関数ごとに要件 R1〜R7 に対応する。"""
    d1, d2 = "2026-12-01", "2026-12-02"
    rs = [_r("B01", d1, 540, 600, "R1"), _r("B02", d1, 570, 630, "R1"), _r("B03", d1, 600, 660, "R1"),
          _r("B04", d1, 540, 600, "R2"), _r("B05", d2, 540, 600, "R1"), _r("A10", d1, 590, 700, "R1")]
    rooms = {"R1": 6, "R2": 10}
    tests = [
        ("R1", "parse_line", ["B001,2026-12-01,09:00,10:30,R1,6"]),
        ("R1", "parse_line", [" B002 , 2026-12-31 , 23:00 , 23:45 , R2 , 12 "]),
        ("R1", "parse_line", ["B003,2026-02-29,09:00,10:00,R1,3"]),
        ("R1", "parse_line", ["B004,2028-02-29,09:00,10:00,R1,3"]),
        ("R1", "parse_line", ["B005,2026-12-01,10:00,10:00,R1,3"]),
        ("R1", "parse_line", ["B006,2026-12-01,09:10,10:00,R1,3"]),
        ("R1", "parse_line", ["B007,2026-12-01,24:00,24:30,R1,3"]),
        ("R1", "parse_line", ["B008,2026-12-01,9:00,10:00,R1,3"]),
        ("R1", "parse_line", ["B009,2026-12-01,09:00,10:00,R1,0"]),
        ("R1", "parse_line", ["B010,2026-12-01,09:00,10:00,R1,3,extra"]),
        ("R1", "parse_line", [",2026-12-01,09:00,10:00,R1,3"]),
        ("R1", "parse_line", ["B012,2026/12/01,09:00,10:00,R1,3"]),
        ("R1", "parse_line", ["B013,2026-12-01,09:00,10:00,R1,-2"]),
        ("R2", "overlaps", [rs[0], rs[1]]),
        ("R2", "overlaps", [rs[0], rs[2]]),
        ("R2", "overlaps", [rs[0], rs[3]]),
        ("R2", "overlaps", [rs[0], rs[4]]),
        ("R2", "overlaps", [_r("X", d1, 600, 660, "R1"), _r("Y", d1, 540, 720, "R1")]),
        ("R3", "find_conflicts", [rs]),
        ("R3", "find_conflicts", [[rs[0], rs[2], rs[3]]]),
        ("R3", "find_conflicts", [[]]),
        ("R4", "check_capacity", [[_r("C1", d1, 540, 600, "R1", 6), _r("C2", d1, 540, 600, "R1", 7),
                                   _r("A0", d1, 540, 600, "R9", 1), _r("C3", d1, 540, 600, "R2", 10)], rooms]),
        ("R4", "check_capacity", [[], rooms]),
        ("R5", "usage_minutes", [rs, d1]),
        ("R5", "usage_minutes", [rs, "2026-12-03"]),
        ("R5", "usage_minutes", [rs, d2]),
        ("R6", "accept", [["B01,2026-12-01,09:00,10:00,R1,4", "B02,2026-12-01,09:30,10:30,R1,4",
                           "B03,2026-12-01,10:00,11:00,R1,4", "bad line", "B01,2026-12-01,13:00,14:00,R1,2",
                           "B04,2026-12-01,09:00,10:00,R3,2", "B05,2026-12-01,09:00,10:00,R2,11",
                           "B06,2026-12-01,09:00,10:00,R2,10"], rooms]),
        ("R6", "accept", [["B02,2026-12-01,09:30,10:30,R1,4", "B02,2026-12-01,11:00,12:00,R1,4",
                           "B07,2026-12-01,09:45,10:00,R1,9", "B08,2026-12-01,10:15,10:45,R1,3",
                           "B09,2026-12-31,09:00,09:15,R1,1"], rooms]),
        ("R6", "accept", [["B10,2026-12-01,09:00,10:00,R9,4", "B10,2026-12-01,10:00,11:00,R1,4",
                           "B11,2026-12-01,09:00,10:00,R1,7", "B12,2026-12-01,09:00,10:00,R1,6"], rooms]),
        ("R6", "accept", [[], rooms]),
        ("R7", "free_slots", [rs, "R1", d1]),
        ("R7", "free_slots", [rs, "R2", d1]),
        ("R7", "free_slots", [rs, "R3", d1]),
        ("R7", "free_slots", [[_r("E1", d1, 480, 560, "R1"), _r("E2", d1, 1050, 1200, "R1")], "R1", d1]),
        ("R7", "free_slots", [rs, "R1", d1, 540, 1080, 60]),
        ("R7", "free_slots", [[_r("E3", d1, 560, 600, "R1"), _r("E4", d1, 615, 660, "R1")], "R1", d1, 540, 700, 20]),
    ]
    return tests


def t3_tests():
    ns = {}
    exec(compile(t3_reference_code(), "reference.py", "exec"), ns)
    out = []
    for i, (req, func, args) in enumerate(t3_test_inputs(), 1):
        expect = json.loads(json.dumps(ns[func](*json.loads(json.dumps(args))), ensure_ascii=False))
        out.append({"id": f"H{i:02d}", "req": req, "func": func, "args": args, "expect": expect})
    return out


T3_FUNCS = ("parse_line", "overlaps", "find_conflicts", "check_capacity", "usage_minutes", "accept", "free_slots")


def t3_public():
    return {
        "id": "T3",
        "title": "会議室予約の検査・集計モジュールの開発",
        "purpose": ("架空の会社の会議室予約について、予約の行を読み、重なり・定員を検査し、利用時間や空き時間を集計する "
                    "Python のモジュールを、仕様書どおりに書く。コードは実行できないので、仕様書から正しく書く。"),
        "data": [{"id": "D1", "name": "モジュールの仕様書", "text": T3_SPEC}],
        "requirements": [
            {"id": "R1", "text": "関数1 parse_line を仕様書どおりに実装する（有効な行の変換と、無効な行の判定）。"},
            {"id": "R2", "text": "関数2 overlaps を仕様書どおりに実装する。"},
            {"id": "R3", "text": "関数3 find_conflicts を仕様書どおりに実装する（組の作り方と並べ方を含む）。"},
            {"id": "R4", "text": "関数4 check_capacity を仕様書どおりに実装する。"},
            {"id": "R5", "text": "関数5 usage_minutes を仕様書どおりに実装する。"},
            {"id": "R6", "text": "関数6 accept を仕様書どおりに実装する（判定の順序を含む）。"},
            {"id": "R7", "text": "関数7 free_slots を仕様書どおりに実装する（既定の引数、営業時間の外の扱い、短い時間帯の除外を含む）。"},
            {"id": "R8", "text": ("モジュール全体: 7つの関数を仕様書の名前と引数で1つのモジュールに定義する。標準ライブラリだけを使い、"
                                  "読み込んだだけで出力・入力・ファイルやネットワークの操作をしない。")},
        ],
        "output_spec": ('次の形式のJSONオブジェクト1つ。code はモジュール全体の Python のソースコード（文字列）。\n'
                        '{"code":"import re\\n\\ndef parse_line(line):\\n    ..."}'),
    }


def grade_t3(output, truth, runner=None):
    code = output.get("code") if isinstance(output, dict) else None
    tests = truth["tests"]
    reqs = sorted({t["req"] for t in tests})
    if not isinstance(code, str) or not code.strip():
        parts = {r: (0, sum(t["req"] == r for t in tests)) for r in reqs}
        parts["R8"] = (0, 1)
        return parts, False, {"no_code": True}
    if runner is None:
        import sandbox
        runner = sandbox.run
    run = runner(code, [{k: t[k] for k in ("id", "func", "args", "expect")} for t in tests])
    report = run.get("report") or {}
    ok = {r["id"]: bool(r.get("ok")) for r in report.get("results", [])}
    parts = {r: (sum(ok.get(t["id"], False) for t in tests if t["req"] == r), sum(t["req"] == r for t in tests))
             for r in reqs}
    defined = report.get("load_error") is None and bool(report.get("results"))
    missing = sorted({t["func"] for t in tests for r in report.get("results", [])
                      if r["id"] == t["id"] and "missing function" in (r.get("error") or "")})
    parts["R8"] = (int(defined and not missing), 1)
    detail = {"load_error": report.get("load_error"), "missing_functions": missing,
              "failed_tests": [{"id": r["id"], "got": r.get("got"), "error": r.get("error")}
                               for r in report.get("results", []) if not r.get("ok")][:40],
              "sandbox": {k: run.get(k) for k in ("exit_code", "timed_out", "output_truncated", "container_left_after_run",
                                                   "stdout_bytes")},
              "code_chars": len(code)}
    return dict(sorted(parts.items())), True, detail


# ---------------------------------------------------------------- 共通

def build():
    t1 = t1_truth()
    t2 = {"max_cases": 40, "mutants": T2_MUTANTS}
    t3 = {"tests": t3_tests()}
    insts = {
        "T1": {"id": "T1", "kind": "要求仕様の作成", "public": t1_public(), "truth": t1,
               "reference": t1_reference(t1)},
        "T2": {"id": "T2", "kind": "テストケースの作成", "public": t2_public(), "truth": t2,
               "reference": t2_reference()},
        "T3": {"id": "T3", "kind": "小規模なプログラム開発", "public": t3_public(), "truth": t3,
               "reference": {"code": t3_reference_code()}},
    }
    for inst in insts.values():
        inst["meta"] = {"request_chars": len(render_request(inst["public"])),
                        "requirements": len(inst["public"]["requirements"])}
    insts["T1"]["meta"].update(sentences=len(T1_MEMO), items=len(t1["items"]), out_of_scope=len(t1["oos"]),
                               issues=len(t1["issues"]), background=len(t1["background"]))
    insts["T2"]["meta"].update(mutants=len(T2_MUTANTS))
    insts["T3"]["meta"].update(hidden_tests=len(t3["tests"]))
    doc = {"note": ("予備実験 QT-P08 の題材（計画書 §3）。truth・reference は採点専用で、実行側には public だけを渡す。"
                    "T2 の参照実装と変異版、T3 の参照実装は tasks.py にある。"),
           "instances": insts}
    TASKS_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    _CACHE.clear()
    return doc


_CACHE = {}


def instances():
    if not _CACHE:
        _CACHE.update(json.loads(TASKS_FILE.read_text(encoding="utf-8"))["instances"])
    return _CACHE


def public(inst_id):
    return instances()[inst_id]["public"]


def grade_output(inst, output, runner=None):
    if inst["id"] == "T1":
        parts, fmt, detail = grade_t1(output, inst["truth"])
    elif inst["id"] == "T2":
        parts, fmt, detail = grade_t2(output, inst["truth"])
    else:
        parts, fmt, detail = grade_t3(output, inst["truth"], runner)
    scores = {r: (k / n if n else 0.0) for r, (k, n) in parts.items()}
    reqs = {r: k == n and n > 0 for r, (k, n) in parts.items()}
    return {"format_ok": fmt, "requirements": reqs, "req_scores": {r: round(s, 4) for r, s in scores.items()},
            "parts": {r: list(v) for r, v in parts.items()}, "score": round(sum(scores.values()) / len(scores), 4),
            "all_correct": all(reqs.values()), "requirement_rate": round(sum(reqs.values()) / len(reqs), 4),
            "detail": detail}


def grade(inst_id, final_text, runner=None):
    output = parse_json(final_text)
    return {**grade_output(instances()[inst_id], output, runner), "parsed": output is not None}


def check_t1_memo():
    """文番号が連続し、すべての文に分類があること。"""
    ids = [s for s, _, _ in T1_MEMO]
    assert ids == [f"M{i:02d}" for i in range(1, len(ids) + 1)], ids
    for s in T1_NUMBERS:
        assert any(sid == s and kind.startswith("item:") for sid, kind, _ in T1_MEMO), s
    for s, toks in T1_NUMBERS.items():
        text = next(t for sid, _, t in T1_MEMO if sid == s)
        assert all(tok in text for tok in toks), (s, toks)
    return True


if __name__ == "__main__":
    check_t1_memo()
    for key, inst in build()["instances"].items():
        print(key, inst["meta"])
