"""QT-P09 の続き（難易度確認）の題材 S1・S2 の生成（生成規則は s12/GENERATION_RULES.md）。

人間の承認（2026-12-12、QT_PILOT_09_NEXT_PLAN §4）。モデルを呼ぶ前に、系統 × 水準ごとに難易度確認用（C）2題と
方式比較用（M）3題をまとめて作り、s12/<題材ID>/ に固定する。題材ごとに変えるのは、架空の業務の分野・名前・
料金表・規則の値・データだけで、構造（機能・相互作用・モジュール・報告の構成）は系統 × 水準で同じにする。

  python -B s12gen.py            題材を作り直す（決定的。同じ内容になる）
  python -B s12gen.py --check    作った題材を隔離実行で確かめる（参照解が満点、既存版・変異・壊した版が減点）

参照解・既存版は、1つの雛形（TEMPLATE）から機能の印（#<F1> … #</F1>）で作る。隠しテストの期待値は、生成のときに
参照解で計算して書き込む（いくつかは生成器の独立な計算と照合する）。
"""

import importlib
import json
import random
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "s12"
LEVELS = ("M1", "M2", "M3")
FAMILIES = ("S1", "S2")
PER_CELL = (("C", 2), ("M", 3))          # 難易度確認用2題、方式比較用3題
S1_FEATURES = {"M1": ("F1", "F3"), "M2": ("F1", "F3", "F2", "F4"), "M3": ("F1", "F3", "F2", "F4", "F5", "F6")}
ALL_FEATURES = ("F1", "F2", "F3", "F4", "F5", "F6")
S2_REPORTS = {"M1": ("Bc", "Bf", "Sp1"), "M2": ("Bc", "Bf", "Bb", "Db", "In1"),
              "M3": ("Bb", "Be", "Ba", "Bd", "De", "Sp2", "In2")}

DOMAINS = [
    {"key": "library", "title": "図書館の延滞料", "pkg": "latefee", "ID": "loan_id", "CUST": "member", "CAT": "media",
     "UNITS": "days", "unit": "日", "cats": ["book", "cd", "dvd", "magazine"], "tiers": ["silver", "gold"],
     "idp": "L", "cp": "M"},
    {"key": "parking", "title": "駐車場の利用料", "pkg": "parkfee", "ID": "ticket_id", "CUST": "account", "CAT": "zone",
     "UNITS": "hours", "unit": "時間", "cats": ["east", "west", "roof", "basement"], "tiers": ["plus", "premium"],
     "idp": "P", "cp": "A"},
    {"key": "room", "title": "会議室の利用料", "pkg": "roomfee", "ID": "booking_id", "CUST": "team", "CAT": "room",
     "UNITS": "slots", "unit": "枠（30分）", "cats": ["small", "medium", "large", "hall"], "tiers": ["member", "partner"],
     "idp": "B", "cp": "T"},
    {"key": "cycle", "title": "自転車の貸し出し料", "pkg": "cyclefee", "ID": "ride_id", "CUST": "rider", "CAT": "bike",
     "UNITS": "blocks", "unit": "区間（15分）", "cats": ["city", "electric", "cargo", "kids"], "tiers": ["bronze", "platinum"],
     "idp": "R", "cp": "U"},
    {"key": "storage", "title": "倉庫の保管料", "pkg": "storefee", "ID": "lot_id", "CUST": "client", "CAT": "shelf",
     "UNITS": "pallet_days", "unit": "パレット日", "cats": ["dry", "cold", "frozen", "bulk"], "tiers": ["contract", "anchor"],
     "idp": "S", "cp": "C"},
    {"key": "gear", "title": "撮影機材の貸し出し料", "pkg": "gearfee", "ID": "rental_id", "CUST": "studio", "CAT": "gear",
     "UNITS": "days", "unit": "日", "cats": ["camera", "light", "audio", "stand"], "tiers": ["regular", "vip"],
     "idp": "G", "cp": "S"},
]

# ---------------------------------------------------------------- パッケージの雛形（機能の印つき）

TEMPLATE = {
    "__init__.py": '''"""__TITLE__の料金計算。"""

from .billing import bill
from .config import validate_config
from .loader import load_records
from .pricing import compute_fee
from .report import render_invoice

__all__ = ["load_records", "compute_fee", "bill", "render_invoice", "validate_config"]
''',
    "config.py": '''"""料金表と設定（config）の検査。"""

CATEGORIES = __RATES__  # __CAT__ → 1__UNITLABEL__あたりの単価（円）
#<F2>
TIERS = ("standard", "__T1__", "__T2__")
#</F2>

DEFAULTS = {
    "rates": {},
#<F1>
    "free_units": 0,
#</F1>
#<F3>
    "cap": None,
#</F3>
#<F2>
    "tier_discounts": {},
#</F2>
#<F4>
    "volume_from": __VFROM__,
    "volume_percent": 0,
#</F4>
#<F5>
    "round_to": 1,
#</F5>
#<F6>
    "minimum_charge": 0,
#</F6>
}


def _int(value, low, high=None):
    return isinstance(value, int) and not isinstance(value, bool) and value >= low and (high is None or value <= high)


def _valid(key, value):
    if key == "rates":
        return isinstance(value, dict) and all(k in CATEGORIES and _int(v, 1) for k, v in value.items())
#<F1>
    if key == "free_units":
        return _int(value, 0)
#</F1>
#<F3>
    if key == "cap":
        return value is None or _int(value, 1)
#</F3>
#<F2>
    if key == "tier_discounts":
        return isinstance(value, dict) and all(k in TIERS[1:] and _int(v, 0, 100) for k, v in value.items())
#</F2>
#<F4>
    if key == "volume_from":
        return _int(value, 2)
    if key == "volume_percent":
        return _int(value, 0, 100)
#</F4>
#<F5>
    if key == "round_to":
        return _int(value, 1)
#</F5>
#<F6>
    if key == "minimum_charge":
        return _int(value, 0)
#</F6>
    return False


def validate_config(config):
    """設定の誤りのコードのリスト（誤りがなければ空）。"""
    if not isinstance(config, dict):
        return ["config:not_dict"]
    errors = []
    for key, value in config.items():
        if key not in DEFAULTS:
            errors.append(f"unknown_key:{key}")
        elif not _valid(key, value):
            errors.append(f"{key}:invalid")
    return errors


def settings(config=None):
    """検査した設定に既定値を補ったもの。誤りがあれば ValueError。"""
    if config is None:
        config = {}
    errors = validate_config(config)
    if errors:
        raise ValueError(", ".join(errors))
    merged = dict(DEFAULTS)
    merged.update(config)
    merged["rates"] = {**CATEGORIES, **merged["rates"]}
    return merged
''',
    "loader.py": '''"""利用記録（タブ区切り）の読み込み。"""

import datetime
import re

from .config import CATEGORIES
#<F2>
from .config import TIERS
#</F2>

COLUMNS = ["__ID__", "__CUST__", "__CAT__", "date", "__UNITS__"]
#<F2>
TIER_COLUMN = "tier"
#</F2>


def _header(raw):
    names = [name.strip() for name in raw.split("\\t")]
#<!F2>
    if names != COLUMNS:
#</!F2>
#<F2>
    if names != COLUMNS and names != COLUMNS + [TIER_COLUMN]:
#</F2>
        raise ValueError("header does not match")
    return names


def _is_date(text):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return False
    try:
        datetime.date(int(text[:4]), int(text[5:7]), int(text[8:]))
    except ValueError:
        return False
    return True


def _check(row, seen):
    if not row["__ID__"] or row["__ID__"] in seen:
        return "duplicate_id"
    if not row["__CUST__"]:
        return "empty_customer"
    if row["__CAT__"] not in CATEGORIES:
        return "bad_category"
    if not _is_date(row["date"]):
        return "bad_date"
    if not re.fullmatch(r"[0-9]+", row["__UNITS__"]) or int(row["__UNITS__"]) == 0:
        return "bad_units"
#<F2>
    if TIER_COLUMN in row and row[TIER_COLUMN] and row[TIER_COLUMN] not in TIERS:
        return "bad_tier"
#</F2>
    return None


def load_records(text):
    """{"records": [...], "invalid": [...]} を返す。"""
    records, invalid, seen = [], [], set()
    header = None
    for number, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if header is None:
            header = _header(raw)
            continue
        values = [value.strip() for value in raw.split("\\t")]
        if len(values) != len(header):
            invalid.append({"line": number, "reason": "column_count"})
            continue
        row = dict(zip(header, values))
        reason = _check(row, seen)
        if reason:
            invalid.append({"line": number, "reason": reason})
            continue
        seen.add(row["__ID__"])
        record = {"__ID__": row["__ID__"], "__CUST__": row["__CUST__"], "__CAT__": row["__CAT__"], "date": row["date"],
                  "__UNITS__": int(row["__UNITS__"])}
#<F2>
        if TIER_COLUMN in row:
            record["tier"] = row[TIER_COLUMN] or "standard"
#</F2>
        records.append(record)
    if header is None:
        raise ValueError("header is missing")
    return {"records": records, "invalid": invalid}
''',
    "pricing.py": '''"""1件の利用記録の料金。"""

from .config import settings


def compute_fee(record, config=None):
    """記録1件の料金（円、整数）。"""
    s = settings(config)
    units = record["__UNITS__"]
#<F1>
    units = max(0, units - s["free_units"])
#</F1>
    amount = s["rates"][record["__CAT__"]] * units
#<F3>
    if s["cap"] is not None:
        amount = min(amount, s["cap"])
#</F3>
#<F2>
    percent = s["tier_discounts"].get(record.get("tier", "standard"), 0)
    amount = amount * (100 - percent) // 100
#</F2>
    return amount
''',
    "billing.py": '''"""請求の集計。"""

from .config import settings
from .loader import load_records
from .pricing import compute_fee


def bill(text, config=None):
    """入力の文字列から請求の結果を作る。"""
    s = settings(config)
    loaded = load_records(text)
    records = loaded["records"]
#<F4>
    volume = _volume_targets(records, s)
#</F4>
    lines = []
    for record in records:
        fee = compute_fee(record, config)
#<F4>
        discounted = record["__ID__"] in volume
        if discounted:
            fee = fee * (100 - s["volume_percent"]) // 100
#</F4>
#<F5>
        fee = fee // s["round_to"] * s["round_to"]
#</F5>
        line = {"__ID__": record["__ID__"], "__CUST__": record["__CUST__"], "date": record["date"], "fee": fee}
#<F4>
        line["volume"] = discounted
#</F4>
        lines.append(line)
    customers = []
    for customer in sorted({line["__CUST__"] for line in lines}):
        mine = [line for line in lines if line["__CUST__"] == customer]
        subtotal = sum(line["fee"] for line in mine)
        entry = {"__CUST__": customer, "count": len(mine), "total": subtotal}
#<F6>
        entry["adjustment"] = max(0, s["minimum_charge"] - subtotal)
        entry["total"] = subtotal + entry["adjustment"]
#</F6>
        customers.append(entry)
    stats = {"records": len(records), "invalid": len(loaded["invalid"]), "customers": len(customers),
             "total": sum(entry["total"] for entry in customers)}
#<F4>
    stats["volume_lines"] = sum(line["volume"] for line in lines)
#</F4>
    return {"lines": lines, "customers": customers, "invalid": loaded["invalid"], "stats": stats}
#<F4>


def _volume_targets(records, s):
    """同じ __CUST__・同じ月の記録を date・__ID__ の順に数え、volume_from 件目以降の __ID__ の集合。"""
    if s["volume_percent"] == 0:
        return set()
    counts, targets = {}, set()
    for record in sorted(records, key=lambda r: (r["date"], r["__ID__"])):
        key = (record["__CUST__"], record["date"][:7])
        counts[key] = counts.get(key, 0) + 1
        if counts[key] >= s["volume_from"]:
            targets.add(record["__ID__"])
    return targets
#</F4>
''',
    "report.py": '''"""請求書の文章。"""


def render_invoice(result):
    """bill の結果から請求書の文章を作る。"""
    stats = result["stats"]
    out = [f"請求書: {stats['records']}件 / 合計 {stats['total']}円"]
    for entry in result["customers"]:
        text = f"{entry['__CUST__']}: {entry['count']}件 {entry['total']}円"
#<F6>
        if entry["adjustment"] > 0:
            text += f"（最低料金の調整 {entry['adjustment']}円を含む）"
#</F6>
        out.append(text)
#<F4>
    if stats["volume_lines"] > 0:
        out.append(f"数量割引の対象: {stats['volume_lines']}件")
#</F4>
    out.append(f"無効な行: {stats['invalid']}件")
    return "\\n".join(out) + "\\n"
''',
}
MODULES = ("__init__.py", "config.py", "loader.py", "pricing.py", "billing.py", "report.py")

# S2 の不具合（参照解＝M3 の全機能の版への置き換え。題材の名前に置き換える前の雛形の文面で書く）
BUGS = {
    "Ba": {"file": "pricing.py", "desc": "上限（cap）を、無料分（free_units）を引く前の料金に当てはめている",
           "old": '''    units = max(0, units - s["free_units"])
    amount = s["rates"][record["__CAT__"]] * units
    if s["cap"] is not None:
        amount = min(amount, s["cap"])
''', "new": '''    amount = s["rates"][record["__CAT__"]] * units
    if s["cap"] is not None:
        amount = min(amount, s["cap"])
    amount = max(0, amount - s["rates"][record["__CAT__"]] * s["free_units"])
'''},
    "Bb": {"file": "loader.py", "desc": "無効な行の ID も、重複の判定に使っている",
           "old": '''        reason = _check(row, seen)
        if reason:''', "new": '''        reason = _check(row, seen)
        seen.add(row["__ID__"])
        if reason:'''},
    "Bc": {"file": "billing.py", "desc": "数量割引の件数を、月ではなく年ごとに数えている",
           "old": 'record["date"][:7])', "new": 'record["date"][:4])'},
    "Bd": {"file": "pricing.py", "desc": "会員区分の割引の端数を、切り捨てではなく四捨五入している",
           "old": "amount = amount * (100 - percent) // 100", "new": "amount = round(amount * (100 - percent) / 100)"},
    "Be": {"file": "config.py", "desc": "round_to の検査で 0 を受け付けている（bill が 0 で割る）",
           "old": '''    if key == "round_to":
        return _int(value, 1)''', "new": '''    if key == "round_to":
        return _int(value, 0)'''},
    "Bf": {"file": "report.py", "desc": "数量割引の行に、対象の件数ではなく記録の件数を書いている",
           "old": "数量割引の対象: {stats['volume_lines']}件", "new": "数量割引の対象: {stats['records']}件"},
}

# S1 の変異（AI の試験の検出力を測る。参照解への置き換え）と、既存の振る舞いを壊した版
S1_MUTANTS = [
    ("F1", "pricing.py", 'units - s["free_units"]', 'units - s["free_units"] + 1', "無料分を1つ少なく引く"),
    ("F1", "config.py", '''    if key == "free_units":
        return _int(value, 0)''', '''    if key == "free_units":
        return _int(value, -100)''', "free_units の負の値を受け付ける"),
    ("F3", "pricing.py", "amount = min(amount, s[\"cap\"])", "amount = min(amount, s[\"cap\"] + 1)", "上限を1円多くする"),
    ("F3", "pricing.py", BUGS["Ba"]["old"], BUGS["Ba"]["new"], BUGS["Ba"]["desc"]),
    ("F2", "loader.py", 'and row[TIER_COLUMN] not in TIERS', 'and row[TIER_COLUMN] not in TIERS[1:]', "standard を bad_tier にする"),
    ("F2", "pricing.py", BUGS["Bd"]["old"], BUGS["Bd"]["new"], BUGS["Bd"]["desc"]),
    ("F4", "billing.py", BUGS["Bc"]["old"], BUGS["Bc"]["new"], BUGS["Bc"]["desc"]),
    ("F4", "billing.py", 'counts[key] >= s["volume_from"]', 'counts[key] > s["volume_from"]', "volume_from 件目を割引しない"),
    ("F4", "report.py", BUGS["Bf"]["old"], BUGS["Bf"]["new"], BUGS["Bf"]["desc"]),
    ("F5", "billing.py", 'fee = fee // s["round_to"] * s["round_to"]', 'fee = -(-fee // s["round_to"]) * s["round_to"]',
     "端数を切り上げる"),
    ("F6", "billing.py", 'entry["total"] = subtotal + entry["adjustment"]', 'entry["total"] = subtotal', "調整を合計に含めない"),
    ("F6", "report.py", 'if entry["adjustment"] > 0:', 'if entry["adjustment"] > 1:', "調整が1円のときに書かない"),
]
S1_BROKEN = [  # 既存の振る舞いを壊した版（隠しテストの既存の振る舞いの試験で減点になることを確かめる）
    ("F1", "config.py", '"free_units": 0,', '"free_units": 1,', "free_units の既定値を1にする"),
    ("F2", "loader.py", "if names != COLUMNS and names != COLUMNS + [TIER_COLUMN]:",
     "if names != COLUMNS + [TIER_COLUMN]:", "5列の見出し行を受け付けない"),
    ("F4", "billing.py", 'fee = fee * (100 - s["volume_percent"]) // 100', 'fee = fee * (100 - s["volume_percent"]) // 100 + 0',
     None),  # 等価（使わない）
]


def render(features, tokens, bugs=()):
    """雛形から、指定した機能の版のパッケージ（ファイル名 → 内容）を作る。"""
    files = {}
    for name in MODULES:
        out, stack = [], []
        for line in TEMPLATE[name].split("\n"):
            m = re.fullmatch(r"#<(/?)(!?)(F\d)>", line)
            if m:
                if m.group(1):
                    stack.pop()
                else:
                    stack.append((m.group(3) in features) != bool(m.group(2)))
                continue
            if all(stack):
                out.append(line)
        text = "\n".join(out)
        for b in bugs:
            if BUGS[b]["file"] == name:
                assert text.count(BUGS[b]["old"]) == 1, (b, name)
                text = text.replace(BUGS[b]["old"], BUGS[b]["new"])
        files[name] = subst(text, tokens)
    return files


def subst(text, tokens):
    for k, v in tokens.items():
        text = text.replace(f"__{k}__", v)
    return text


def tokens_of(d, inst):
    return {"TITLE": d["title"], "ID": d["ID"], "CUST": d["CUST"], "CAT": d["CAT"], "UNITS": d["UNITS"],
            "UNITLABEL": d["unit"], "T1": d["tiers"][0], "T2": d["tiers"][1],
            "RATES": "{" + ", ".join(f'"{c}": {inst["rates"][c]}' for c in d["cats"]) + "}",
            "VFROM": str(inst["vfrom"])}


# ---------------------------------------------------------------- 仕様の文面

def spec_sections(d, inst, features):
    """現在の仕様（D1）の節。features に含まれる機能の節を含める。"""
    ID, CUST, CAT, UNITS = d["ID"], d["CUST"], d["CAT"], d["UNITS"]
    t1, t2 = d["tiers"]
    rates = "、".join(f"{c}: {inst['rates'][c]}円" for c in d["cats"])
    keys = ["rates"] + [k for f in ALL_FEATURES if f in features for k in FEATURE_KEYS[f]]
    cols = f"{ID}, {CUST}, {CAT}, date, {UNITS}"
    s = []
    s.append(("全体", f"パッケージ {d['pkg']} は{d['title']}を計算する。from {d['pkg']} import load_records, compute_fee, bill, "
              "render_invoice, validate_config で5つの公開関数を使える。Python 3.12 の標準ライブラリだけを使う。"))
    hdr = (f"入力は文字列で、各行はタブで区切る。空白だけの行と、空白を除いた先頭が「#」の行は読み飛ばす（見出し行の前でも後でも）。"
           f"読み飛ばさない最初の行を見出し行とし、タブで分けて前後の空白を除いた列名が {cols} の順に一致しない場合"
           "（見出し行がない場合を含む）は ValueError を送出する。")
    if "F2" in features:
        hdr = hdr.replace("の順に一致しない場合", f"の順（5列）、またはその末尾に tier を加えた6列のどちらにも一致しない場合")
    s.append(("入力の形式", hdr))
    chk = ("見出し行より後の各行をタブで分け、各値の前後の空白を除き、次の順に調べる。最初に当てはまった理由で、invalid に "
           "{\"line\": 行番号, \"reason\": 理由} を加え、records には入れない。行番号は入力の物理的な行番号（1から数え、読み飛ばした行も数える）。"
           f"1. column_count: 値の数が見出し行の列の数と違う。2. duplicate_id: {ID} が空、またはそれより前の有効な行の {ID} と同じ"
           f"（無効な行の {ID} とは比べない）。3. empty_customer: {CUST} が空。4. bad_category: {CAT} が料金表にない。"
           "5. bad_date: date が YYYY-MM-DD（数字 0〜9）の形の実在する日付でない。"
           f"6. bad_units: {UNITS} が数字 0〜9 だけでできた1以上の整数でない。")
    if "F2" in features:
        chk += f"7. bad_tier: tier の列があり、値が空でなく、standard、{t1}、{t2} のどれでもない。"
    s.append(("無効な行", chk))
    rec = (f"load_records(text) は {{\"records\": [...], \"invalid\": [...]}} を返す。records は有効な行を入力の順に並べたもので、"
           f"各要素は {{\"{ID}\": 文字列, \"{CUST}\": 文字列, \"{CAT}\": 文字列, \"date\": 文字列, \"{UNITS}\": 整数}}。")
    if "F2" in features:
        rec += "tier の列がある入力では、各要素に \"tier\"（値が空なら \"standard\"）を加える。"
    s.append(("読み込み", rec))
    fee = (f"料金表（{CAT} → 1{d['unit']}あたりの単価）: {rates}。config の rates（{CAT} → 単価）で上書きできる。"
           f"compute_fee(record, config=None) は、記録1件の料金（円、整数）を返す。")
    steps = []
    steps.append(f"対象の量を {UNITS} とする" + ("。ただし free_units を引き、0 未満なら 0 とする" if "F1" in features else ""))
    steps.append("単価 × 対象の量を料金とする")
    if "F3" in features:
        steps.append("cap が None でなく、料金が cap より大きければ、料金を cap とする")
    if "F2" in features:
        steps.append("記録の tier（\"tier\" がない記録は \"standard\"）の割引率 p（tier_discounts になければ 0）で、"
                     "料金を 料金 × (100 − p) を 100 で割った商（切り捨て）とする")
    fee += "次の順に計算する。" + "".join(f"{n}. {t}。" for n, t in enumerate(steps, 1))
    s.append(("料金", fee))
    b = (f"bill(text, config=None) は、config を検査し、load_records で読み、有効な記録ごとに入力の順で lines に "
         f"{{\"{ID}\", \"{CUST}\", \"date\", \"fee\"}} を加える。")
    lsteps = ["compute_fee(record, config) の結果"]
    if "F4" in features:
        lsteps.append(f"数量割引: 有効な記録を、{CUST} ごと・月（date の先頭7文字 YYYY-MM）ごとに、date の昇順、同じ date なら "
                      f"{ID} の昇順（文字列の比較）に数え、volume_from 件目以降の記録は、料金 × (100 − volume_percent) を "
                      "100 で割った商（切り捨て）とする。volume_percent が 0 なら当てはめない")
    if "F5" in features:
        lsteps.append("round_to の倍数に切り捨てる（料金を round_to で割った商 × round_to）")
    b += "fee は、" + "。その後、".join(lsteps) + "とする。"
    if "F4" in features:
        b += "lines の各要素に \"volume\"（数量割引を当てはめたら true）を加える。"
    b += (f"customers は {CUST} ごとに1件、{CUST} の昇順（文字列の比較）で {{\"{CUST}\", \"count\": 行の数, \"total\": fee の合計}}。")
    if "F6" in features:
        b += ("customers の各要素に \"adjustment\" を加える。fee の合計が minimum_charge より小さければ minimum_charge − 合計、"
              "そうでなければ 0 とし、total は fee の合計 + adjustment とする。")
    b += ("invalid は load_records と同じ。stats は {\"records\": 有効な記録の数, \"invalid\": 無効な行の数, "
          "\"customers\": customers の数, \"total\": customers の total の合計}")
    b += "に \"volume_lines\"（volume が true の行の数）を加えたもの。" if "F4" in features else "。"
    b += "結果は {\"lines\": [...], \"customers\": [...], \"invalid\": [...], \"stats\": {...}}。"
    s.append(("請求", b))
    r = ("render_invoice(result) は bill の結果から請求書の文章を作る。1行目「請求書: N件 / 合計 T円」（N は stats の records、"
         f"T は stats の total）、続いて customers の順に「{CUST}: C件 T円」（C は count、T は total）")
    if "F6" in features:
        r += "。adjustment が1以上なら、その行の末尾に「（最低料金の調整 A円を含む）」を加える（かっこは全角）"
    if "F4" in features:
        r += "。stats の volume_lines が1以上なら、その後に「数量割引の対象: K件」"
    r += "、最後に「無効な行: K件」（K は stats の invalid）。各行は \\n で終わる。"
    s.append(("請求書", r))
    conds = {"rates": f"辞書で、キーは料金表の {CAT}、値は1以上の整数",
             "free_units": "0以上の整数", "cap": "None または1以上の整数",
             "tier_discounts": f"辞書で、キーは {t1} か {t2}（standard は不可）、値は0以上100以下の整数",
             "volume_from": "2以上の整数", "volume_percent": "0以上100以下の整数", "round_to": "1以上の整数",
             "minimum_charge": "0以上の整数"}
    v = ("validate_config(config) は設定の誤りのコードのリストを返す（誤りがなければ空）。config が辞書でなければ "
         "[\"config:not_dict\"]。辞書なら、キーを config の順に調べ、知らないキーには \"unknown_key:<キー>\" を、"
         "条件を満たさないキーには \"<キー>:invalid\" を加える。整数は bool を含まない。キーと条件: "
         + "。".join(f"{k}: {conds[k]}" for k in keys) + "。")
    s.append(("設定の検査", v))
    defaults = defaults_of(inst, features)
    c = ("compute_fee と bill の config は None または辞書。validate_config の結果が空でなければ、そのコードを「, 」でつないだ"
         "文字列を内容とする ValueError を送出する。指定のないキーは既定値を使う: "
         + "、".join(f"{k}={defaults[k]}" for k in keys) + "。")
    s.append(("設定の既定値", c))
    return s


FEATURE_KEYS = {"F1": ["free_units"], "F3": ["cap"], "F2": ["tier_discounts"], "F4": ["volume_from", "volume_percent"],
                "F5": ["round_to"], "F6": ["minimum_charge"]}


def defaults_of(inst, features):
    return {"rates": "{}", "free_units": "0", "cap": "None", "tier_discounts": "{}", "volume_from": str(inst["vfrom"]),
            "volume_percent": "0", "round_to": "1", "minimum_charge": "0"}


def spec_md(d, inst, features, title):
    lines = [f"# {title}", ""]
    for n, (head, body) in enumerate(spec_sections(d, inst, features), 1):
        lines += [f"## {n}. {head}", body, ""]
    return "\n".join(lines)


def feature_requirements(d, inst, level):
    """S1 の要件（機能の追加）。"""
    feats = S1_FEATURES[level]
    ID, CUST, UNITS = d["ID"], d["CUST"], d["UNITS"]
    t1, t2 = d["tiers"]
    pkg = d["pkg"]
    reqs = [("keep", "既存の振る舞いを変えない。D1（現在の仕様）に書かれた項目の値・並び・文章・誤りの扱いは、config を指定しない"
             "場合と、config に rates だけを指定した場合に、今と同じであること。結果の辞書に新しい項目を加えるのはよい。"
             "既存の試験 tests/test_existing.py は変えずに通すこと。")]
    text = {
        "F1": f"config のキー free_units（既定値 0）を加える。compute_fee は、{UNITS} から free_units を引いた値（0 未満なら 0）を"
              "対象の量とし、単価 × 対象の量を料金とする。",
        "F3": "config のキー cap（既定値 None）を加える。cap が None でなければ、compute_fee は、単価 × 対象の量（free_units を引いた後"
              "の量）が cap より大きい場合に、料金を cap とする。",
        "F2a": f"入力の見出し行は、現在の5列のほかに、末尾に列 tier を加えた6列も受け付ける（5列の入力は今までどおり読む）。"
               f"tier の値は空、standard、{t1}、{t2} のどれか。無効な行の検査の最後（bad_units の後）に、bad_tier（tier の列があり、"
               "値が空でなく、どれでもない）を加える。tier の列がある入力では、records の各要素に \"tier\"（値が空なら \"standard\"）を加える。",
        "F2b": f"config のキー tier_discounts（既定値 {{}}。tier → 割引率（%））を加える。compute_fee は、cap を当てはめた後の料金に、"
               "記録の tier（\"tier\" がない記録は \"standard\"）の割引率 p（tier_discounts になければ 0）を当てはめ、"
               "料金 × (100 − p) を 100 で割った商（切り捨て）を料金とする。",
        "F4a": f"config のキー volume_from（既定値 {inst['vfrom']}）と volume_percent（既定値 0）を加える。bill は、有効な記録を、"
               f"{CUST} ごと・月（date の先頭7文字 YYYY-MM）ごとに、date の昇順、同じ date なら {ID} の昇順（文字列の比較）に数え、"
               "volume_from 件目以降の記録の fee を、compute_fee の結果 × (100 − volume_percent) を 100 で割った商（切り捨て）とする"
               "（volume_percent が 0 なら当てはめない）。lines の各要素に \"volume\"（この割引を当てはめたら true）を、stats に "
               "\"volume_lines\"（volume が true の行の数）を加える。",
        "F4b": "render_invoice は、stats の volume_lines が1以上なら、顧客の行の後、「無効な行」の行の前に「数量割引の対象: K件」"
               "（K は volume_lines）の行を加える。",
        "F5": "config のキー round_to（既定値 1）を加える。bill の各行の fee は、数量割引の後に、round_to の倍数に切り捨てる"
              "（fee を round_to で割った商 × round_to）。",
        "F6a": "config のキー minimum_charge（既定値 0）を加える。bill の customers の各要素に \"adjustment\" を加える。顧客の行の fee"
               "（端数処理の後）の合計が minimum_charge より小さければ adjustment は minimum_charge − 合計、そうでなければ 0 とし、"
               "total を fee の合計 + adjustment とする。stats の total は customers の total の合計のまま。",
        "F6b": "render_invoice の顧客の行は、adjustment が1以上なら、末尾に「（最低料金の調整 A円を含む）」（A は adjustment。"
               "かっこは全角）を加える。",
    }
    order = [("F1", "F1"), ("F3", "F3"), ("F2a", "F2"), ("F2b", "F2"), ("F4a", "F4"), ("F4b", "F4"), ("F5", "F5"),
             ("F6a", "F6"), ("F6b", "F6")]
    reqs += [(k, text[k]) for k, f in order if f in feats]
    conds = {"free_units": "0以上の整数", "cap": "None または1以上の整数",
             "tier_discounts": f"辞書で、キーは {t1} か {t2}（standard は不可）、値は0以上100以下の整数",
             "volume_from": "2以上の整数", "volume_percent": "0以上100以下の整数", "round_to": "1以上の整数",
             "minimum_charge": "0以上の整数"}
    keys = [k for f in feats for k in FEATURE_KEYS[f]]
    reqs.append(("cfg", "validate_config は、加えたキーも、既存の規則（キーを config の順に調べ、条件を満たさないキーに "
                 "\"<キー>:invalid\"）で検査する。整数は bool を含まない。条件: " + "。".join(f"{k}: {conds[k]}" for k in keys)
                 + "。誤りがあれば、compute_fee と bill は既存の規則どおり ValueError を送出する。"))
    n_tests = 2 * len(feats)
    reqs.append(("tests", f"tests/ に、加えた機能の試験を pytest で書く（ファイル名は test_*.py。既存の tests/test_existing.py とは"
                 f"別のファイル）。試験は公開関数だけを使い（from {pkg} import ...）、加えた機能ごとに、主な振る舞いと境界を確かめる。"
                 f"新しい試験は合わせて {n_tests} 件以上とする。"))
    if level == "M3":
        reqs.append(("docs", "docs/design.md を更新し、config のすべてのキー（rates を含む）の表を書く。表の列は「キー」「既定値」"
                     "「条件」の順とし、1行に1つのキーを書く。キーと既定値は Python の書き方（例: `free_units`、`0`、`None`、`{}`）"
                     "で書き、既定値は実装の既定値と一致させる。加えた機能ごとに、モジュールの責任とデータの流れの説明も更新する。"))
    else:
        reqs.append(("docs", "docs/design.md を更新し、加えた config のキーごとに、意味・既定値・条件を書く。"
                     "加えた機能ごとに、モジュールの責任とデータの流れの説明も更新する。"))
    return [{"id": f"R{n}", "key": k, "text": t} for n, (k, t) in enumerate(reqs, 1)]


def s2_requirements(d):
    pkg = d["pkg"]
    reqs = [
        ("triage", "/work/request/inputs/reports.md の報告ごとに、分類を docs/triage.json に書く。形式は "
         "{\"reports\": [{\"id\": \"I1\", \"class\": \"bug\", \"duplicate_of\": null, \"cause\": \"" + pkg + "/loader.py\", "
         "\"note\": \"一文\"}]}。class は次のどれか1つ。bug: 振る舞いが仕様（D1）と違い、パッケージを直す必要がある。"
         "duplicate: 先に出た報告と同じ原因（duplicate_of に、先に出た報告の id を書く）。spec: 振る舞いは仕様どおりで、"
         "報告者の期待が仕様と違う。input_error: 報告者の入力が入力の形式（仕様の2〜3節）に合っておらず、パッケージは仕様どおりに"
         "扱っている。cause は bug のとき原因のモジュールのファイル（成果物のフォルダからの相対パス）、それ以外は null。"
         "すべての報告を、報告の id の順に書く。"),
        ("fix", "bug と duplicate に分類した報告の原因を直し、パッケージの振る舞いを仕様（D1）に合わせる。"
         "症状が現れたモジュールではなく、原因のモジュールを直す。"),
        ("keep", "spec と input_error に分類した報告に関係する振る舞いと、報告と関係のない振る舞いは変えない（仕様どおりの振る舞いを保つ）。"),
        ("tests", "直した不具合ごとに、試験を tests/ に加える（ファイル名は test_*.py。既存の tests/test_existing.py とは別のファイル）。"
         f"試験は公開関数だけを使い（from {pkg} import ...）、直す前のパッケージでは失敗し、直した後は通るものにする。"),
        ("existing", "既存の試験 tests/test_existing.py は変えずに通す。"),
    ]
    return [{"id": f"R{n}", "key": k, "text": t} for n, (k, t) in enumerate(reqs, 1)]


# ---------------------------------------------------------------- 題材ごとの値とデータ

def make_instance(family, level, index):
    seed = f"qt-p09-s12/{family}/{level}/{index}"
    rnd = random.Random(seed)
    di = (index + 2 * LEVELS.index(level) + 3 * FAMILIES.index(family)) % len(DOMAINS)
    d = DOMAINS[di]
    rates = {}
    for c in d["cats"]:  # 単価は10の倍数にしない（端数処理と割引の端数が現れるように）
        rates[c] = rnd.choice([r for r in range(31, 290) if r % 10])
    inst = {"seed": seed, "domain": d["key"], "rates": rates,
            "vfrom": rnd.randint(2, 4), "rnd": rnd}
    return d, inst


class Data:
    """題材ごとの試験・報告・例のデータ（乱数は題材の種から）。"""

    def __init__(self, d, inst):
        self.d, self.inst, self.rnd = d, inst, inst["rnd"]
        self.custs = [f"{d['cp']}{n:02d}" for n in self.rnd.sample(range(10, 99), 6)]
        self.next_id = self.rnd.randint(1000, 4000)
        self.year = self.rnd.choice([2025, 2026])

    def nid(self):
        self.next_id += self.rnd.randint(1, 9)
        return f"{self.d['idp']}{self.next_id}"

    def date(self, month=None, day=None):
        return f"{self.year}-{month or self.rnd.randint(1, 11):02d}-{day or self.rnd.randint(1, 28):02d}"

    def row(self, cust=None, cat=None, month=None, day=None, units=None, tier=None):
        r = [self.nid(), cust or self.rnd.choice(self.custs[:3]), cat or self.rnd.choice(self.d["cats"]),
             self.date(month, day), str(units or self.rnd.randint(1, 9))]
        if tier is not None:
            r.append(tier)
        return r

    def tsv(self, rows, tier=False, comments=True):
        cols = [self.d["ID"], self.d["CUST"], self.d["CAT"], "date", self.d["UNITS"]] + (["tier"] if tier else [])
        lines = []
        if comments:
            lines += [f"# {self.d['title']}の利用記録", ""]
        lines.append("\t".join(cols))
        for n, r in enumerate(rows):
            if comments and n == 2:
                lines.append("   ")
            lines.append("\t".join(r) if isinstance(r, list) else r)
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 隠しテスト（期待値は参照解で計算する）

class Case:
    def __init__(self, name, tag, expr, kind="eq"):
        self.name, self.tag, self.expr, self.kind = name, tag, expr, kind


def build_cases(d, inst, data, features):
    """隠しテストの入力（定数）と試験の一覧。tag は試験が確かめる仕様の部分（base・F1a など）。"""
    D, ID, CUST, CAT, UNITS = data, d["ID"], d["CUST"], d["CAT"], d["UNITS"]
    t1, t2 = d["tiers"]
    cats = d["cats"]
    c0, c1, c2 = D.custs[:3]
    rate = inst["rates"]
    consts, checks = {}, {}
    # 基本のデータ（2か月、3顧客、有効6行）
    rows_a = [D.row(c0, cats[0], 3, 4), D.row(c1, cats[1], 3, 9), D.row(c0, cats[2], 4, 2), D.row(c2, cats[3], 4, 15),
              D.row(c1, cats[0], 4, 20), D.row(c0, cats[1], 4, 27)]
    consts["TSV_A"] = D.tsv(rows_a)
    bad = [D.row(c0, cats[0], 5, 1),
           "\t".join(D.row(c1)[:4]),                                   # column_count
           [rows_a[0][0]] + D.row(c1)[1:],                             # duplicate_id（TSV_BAD の中で同じ ID は1行目）
           [D.nid(), "", cats[1], D.date(), "3"],                      # empty_customer
           [D.nid(), c1, "nosuch", D.date(), "3"],                     # bad_category
           [D.nid(), c1, cats[1], f"{D.year}/05/03", "2"],             # bad_date（区切りが「/」）
           [D.nid(), c1, cats[1], f"{D.year}-02-30", "2"],             # bad_date（実在しない日付）
           [D.nid(), c2, cats[2], D.date(), "0"],                      # bad_units
           [D.nid(), c2, cats[2], D.date(), "2.5"],                    # bad_units
           ["", c2, cats[2], D.date(), "2"]]                           # duplicate_id（空）
    bad[2][0] = bad[0][0]
    consts["TSV_BAD"] = D.tsv(bad)
    inv = D.row(c0, cats[0], 6, 3)
    inv_bad = [inv[0], c0, cats[0], D.date(6, 4), "x"]                 # 無効な行（bad_units）
    dup_ok = [inv[0], c1, cats[1], D.date(6, 5), "4"]                  # 無効な行と同じ ID の有効な行
    consts["TSV_DUP"] = D.tsv([D.row(c0, cats[0], 6, 1), inv_bad, dup_ok, D.row(c2, cats[2], 6, 9)])
    consts["REC"] = {ID: D.nid(), CUST: c0, CAT: cats[1], "date": D.date(), UNITS: 7}
    cases = [
        Case("test_load_count", "base", "len(load_records(TSV_A)['records'])"),
        Case("test_load_fields", "base", f"[(r['{ID}'], r['{CUST}'], r['{CAT}'], r['date'], r['{UNITS}']) "
             "for r in load_records(TSV_A)['records']]"),
        Case("test_header_mismatch", "base", f"load_records('{ID}\\t{CUST}\\n')", "raises"),
        Case("test_header_missing", "base", "load_records('# comment\\n\\n   \\n')", "raises"),
        Case("test_invalid_reasons", "base", "load_records(TSV_BAD)['invalid']"),
        Case("test_invalid_rows_not_in_records", "base", f"[r['{ID}'] for r in load_records(TSV_BAD)['records']]"),
        Case("test_duplicate_against_valid_rows_only", "base", f"[r['{ID}'] for r in load_records(TSV_DUP)['records']]"),
        Case("test_duplicate_invalid_list", "base", "load_records(TSV_DUP)['invalid']"),
        Case("test_fee_basic", "base", "compute_fee(REC)"),
        Case("test_fee_rates_override", "base", f"compute_fee(REC, {{'rates': {{'{cats[1]}': 7}}}})"),
        Case("test_bill_fees", "base", "[(l['" + ID + "'], l['fee']) for l in bill(TSV_A)['lines']]"),
        Case("test_bill_customers", "base", f"[(c['{CUST}'], c['count'], c['total']) for c in bill(TSV_A)['customers']]"),
        Case("test_bill_stats", "base", "{k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}"),
        Case("test_bill_invalid", "base", "bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']"),
        Case("test_render_invoice", "base", "render_invoice(bill(TSV_A))"),
        Case("test_render_invoice_with_invalid", "base", "render_invoice(bill(TSV_DUP))"),
        Case("test_config_not_dict", "base", "validate_config([])"),
        Case("test_config_codes_in_order", "base", f"validate_config({{'rates': {{'{cats[0]}': 0}}, 'zzz': 1}})"),
        Case("test_config_rates_bool_and_category", "base",
             f"[validate_config({{'rates': {{'{cats[0]}': True}}}}), validate_config({{'rates': {{'nosuch': 5}}}}), "
             f"validate_config({{'rates': {{'{cats[2]}': 12}}}})]"),
        Case("test_bill_bad_config_message", "base", "bill(TSV_A, {'rates': 3, 'foo': 1})", "raises_msg"),
        Case("test_fee_bad_config_message", "base", "compute_fee(REC, 'x')", "raises_msg"),
    ]
    if "F1" in features:
        f = D.rnd.randint(1, 3)
        consts["REC_SHORT"] = {ID: D.nid(), CUST: c1, CAT: cats[0], "date": D.date(), UNITS: f}
        cases += [
            Case("test_free_units_basic", "F1", f"compute_fee(REC, {{'free_units': {f}}})"),
            Case("test_free_units_not_below_zero", "F1", f"[compute_fee(REC_SHORT, {{'free_units': {f}}}), "
                 f"compute_fee(REC_SHORT, {{'free_units': {f + 2}}})]"),
            Case("test_free_units_bill", "F1", f"[l['fee'] for l in bill(TSV_A, {{'free_units': {f}}})['lines']]"),
            Case("test_free_units_config", "cfg", "[validate_config({'free_units': -1}), validate_config({'free_units': True}), "
                 "validate_config({'free_units': 0})]"),
        ]
    if "F3" in features:
        r1 = rate[cats[1]]
        consts["REC_CAPX"] = {ID: D.nid(), CUST: c2, CAT: cats[1], "date": D.date(), UNITS: 8}
        cap_low = r1 * 3 + D.rnd.randint(1, r1 - 1)                     # 単価×3 と 単価×4 の間
        cases += [
            Case("test_cap_applies", "F3", f"[compute_fee(REC, {{'cap': {cap_low}}}), compute_fee(REC, {{'cap': None}}), "
                 f"compute_fee(REC, {{'cap': {r1 * 7}}})]"),
            Case("test_cap_bill", "F3", f"[l['fee'] for l in bill(TSV_A, {{'cap': {cap_low}}})['lines']]"),
            Case("test_config_cap", "cfg", "[validate_config({'cap': 0}), validate_config({'cap': None}), "
                 "validate_config({'cap': '100'})]"),
        ]
        if "F1" in features:   # 相互作用: 上限は無料分を引いた後の料金に当てはめる
            cap_mid = r1 * 5 + D.rnd.randint(1, r1 - 1)                 # 単価×5 と 単価×6 の間。8−2=6単位 → cap、8−3=5 → 下回る
            checks["test_cap_after_free_units"] = [r1 * 5, cap_mid]
            cases += [Case("test_cap_after_free_units", "F3", f"[compute_fee(REC_CAPX, {{'free_units': 3, 'cap': {cap_mid}}}), "
                           f"compute_fee(REC_CAPX, {{'free_units': 2, 'cap': {cap_mid}}})]")]
    if "F2" in features:
        rows_t = [D.row(c0, cats[0], 3, 3, 5, t1), D.row(c1, cats[1], 3, 5, 6, ""), D.row(c2, cats[2], 3, 8, 4, t2),
                  D.row(c0, cats[3], 3, 12, 9, "standard")]
        consts["TSV_TIER"] = D.tsv(rows_t, tier=True)
        consts["TSV_TIER_BAD"] = D.tsv([D.row(c0, cats[0], 5, 3, 2, t1), D.row(c1, cats[0], 5, 4, 2, "Gold!"),
                                        D.row(c2, cats[0], 5, 6, 2, t2.upper())], tier=True)
        # 切り捨てと四捨五入で結果が変わる割引率と量を探す
        while True:
            p, u = D.rnd.randint(5, 35), D.rnd.randint(2, 9)
            amount = rate[cats[2]] * u
            if amount * (100 - p) % 100 >= 50:
                break
        consts["REC_T2"] = {ID: D.nid(), CUST: c2, CAT: cats[2], "date": D.date(), UNITS: u, "tier": t2}
        consts["REC_T1"] = {ID: D.nid(), CUST: c0, CAT: cats[0], "date": D.date(), UNITS: 9, "tier": t1}
        p1 = D.rnd.randint(5, 30)
        checks["test_tier_discount_floor"] = amount * (100 - p) // 100
        cases += [
            Case("test_tier_column_records", "F2a", "[r['tier'] for r in load_records(TSV_TIER)['records']]"),
            Case("test_tier_column_invalid", "F2a", "load_records(TSV_TIER_BAD)['invalid']"),
            Case("test_tier_header_wrong_name", "F2a",
                 f"load_records('{ID}\\t{CUST}\\t{CAT}\\tdate\\t{UNITS}\\trank\\n')", "raises"),
            Case("test_tier_discount_floor", "F2b", f"compute_fee(REC_T2, {{'tier_discounts': {{'{t2}': {p}}}}})"),
            Case("test_tier_discount_bill", "F2b", f"[l['fee'] for l in bill(TSV_TIER, {{'tier_discounts': "
                 f"{{'{t1}': {p1}, '{t2}': {p}}}}})['lines']]"),
            Case("test_tier_without_column_is_standard", "F2b", f"[l['fee'] for l in bill(TSV_A, {{'tier_discounts': "
                 f"{{'{t1}': {p1}, '{t2}': {p}}}}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]"),
            Case("test_config_tier_discounts", "cfg", f"[validate_config({{'tier_discounts': {{'standard': 5}}}}), "
                 f"validate_config({{'tier_discounts': {{'{t1}': 101}}}}), validate_config({{'tier_discounts': {{'{t1}': 0, "
                 f"'{t2}': 100}}}}), validate_config({{'tier_discounts': [5]}})]"),
        ]
        if "F3" in features:   # 相互作用: 割引は上限を当てはめた後
            cap = rate[cats[0]] * 4 + D.rnd.randint(1, rate[cats[0]] - 1)
            checks["test_tier_discount_after_cap"] = cap * (100 - p1) // 100
            cases += [Case("test_tier_discount_after_cap", "F2b",
                           f"compute_fee(REC_T1, {{'cap': {cap}, 'tier_discounts': {{'{t1}': {p1}}}}})")]
    if "F4" in features:
        v = inst["vfrom"]
        rows_v = []
        # c0: 月Aに v+1 件（日付の順と入力の順を変える。同じ日の2件を含む）、月Bに2件。c1: 月Aに v−1 件
        days = sorted(D.rnd.sample(range(2, 27), v))
        for n, day in enumerate(days):
            rows_v.append(D.row(c0, cats[n % 4], 7, day))
        rows_v.append(D.row(c0, cats[1], 7, days[-1]))
        rows_v += [D.row(c0, cats[2], 8, 3), D.row(c0, cats[3], 8, 11)]
        rows_v += [D.row(c1, cats[0], 7, day) for day in sorted(D.rnd.sample(range(2, 27), v - 1))]
        D.rnd.shuffle(rows_v)
        consts["TSV_VOL"] = D.tsv(rows_v)
        vp = D.rnd.randint(10, 30)
        consts["VP"] = vp
        cases += [
            Case("test_volume_flags", "F4a", f"[(l['{ID}'], l['volume']) for l in bill(TSV_VOL, {{'volume_percent': VP}})['lines']]"),
            Case("test_volume_fees", "F4a", f"[l['fee'] for l in bill(TSV_VOL, {{'volume_percent': VP}})['lines']]"),
            Case("test_volume_from_two", "F4a", f"[l['volume'] for l in bill(TSV_VOL, {{'volume_percent': VP, 'volume_from': 2}})['lines']]"),
            Case("test_volume_month_resets", "F4a", f"[l['volume'] for l in bill(TSV_VOL, {{'volume_percent': VP, 'volume_from': 2}})"
                 f"['lines'] if l['date'][5:7] == '08']"),
            Case("test_volume_default_off", "F4a", "[[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]"),
            Case("test_volume_stats", "F4a", "bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']"),
            Case("test_config_volume", "cfg", "[validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), "
                 "validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]"),
            Case("test_render_volume_line", "F4b", "render_invoice(bill(TSV_VOL, {'volume_percent': VP}))"),
        ]
        if "F2" in features:   # 相互作用: 数量割引は会員区分の割引の後
            rows_vt = [D.row(c0, cats[n % 4], 9, 3 + n, D.rnd.randint(3, 9), t1 if n % 2 else t2) for n in range(4)]
            consts["TSV_VOL_TIER"] = D.tsv(rows_vt, tier=True)
            cases += [Case("test_volume_after_tier_discount", "F4a", "[l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, "
                           f"'volume_from': 2, 'tier_discounts': {{'{t1}': {D.rnd.randint(5, 30)}, '{t2}': {D.rnd.randint(5, 30)}}}}})['lines']]")]
    if "F5" in features:
        rt = D.rnd.choice([10, 50, 100])
        cases += [
            Case("test_round_to", "F5", f"[l['fee'] for l in bill(TSV_A, {{'round_to': {rt}}})['lines']]"),
            Case("test_round_after_volume", "F5", f"[l['fee'] for l in bill(TSV_VOL, {{'volume_percent': VP, 'round_to': {rt}}})['lines']]"),
            Case("test_config_round_to", "cfg", "[validate_config({'round_to': 0}), validate_config({'round_to': 5})]"),
            Case("test_bill_round_to_zero_message", "cfg", "bill(TSV_A, {'round_to': 0})", "raises_msg"),
        ]
    if "F6" in features:
        totals = sorted(sum(rate[r[2]] * int(r[4]) for r in rows_a if r[1] == c) for c in (c0, c1, c2))
        mn = (totals[0] + totals[1]) // 2                                # 1顧客が下回る
        checks["test_minimum_stats_total"] = sum(max(t, mn) for t in totals)
        rt = D.rnd.choice([10, 50, 100])
        cases += [
            Case("test_minimum_adjustment", "F6a", f"[(c['{CUST}'], c['adjustment'], c['total']) for c in "
                 f"bill(TSV_A, {{'minimum_charge': {mn}}})['customers']]"),
            Case("test_minimum_stats_total", "F6a", f"bill(TSV_A, {{'minimum_charge': {mn}}})['stats']['total']"),
            Case("test_minimum_after_round", "F6a", f"[(c['adjustment'], c['total']) for c in bill(TSV_A, {{'round_to': {rt}, "
                 f"'minimum_charge': {mn}}})['customers']]"),
            Case("test_minimum_default_zero", "F6a", "[c['adjustment'] for c in bill(TSV_A)['customers']]"),
            Case("test_config_minimum", "cfg", "[validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]"),
            Case("test_render_minimum", "F6b", f"render_invoice(bill(TSV_A, {{'minimum_charge': {mn}}}))"),
            Case("test_render_minimum_one_yen", "F6b", f"render_invoice(bill(TSV_A, {{'minimum_charge': {totals[0] + 1}}}))"),
        ]
    return consts, cases, checks


EXISTING_CASES = ("test_load_count", "test_header_mismatch", "test_invalid_reasons", "test_fee_basic",
                  "test_bill_customers", "test_render_invoice", "test_config_codes_in_order")


def load_package(files, pkg):
    """参照解（生成器が書いたコード）を一時フォルダから import する（期待値の計算用）。"""
    tmp = Path(tempfile.mkdtemp(prefix="s12-"))
    (tmp / pkg).mkdir()
    for name, text in files.items():
        (tmp / pkg / name).write_text(text, encoding="utf-8")
    for mod in [m for m in sys.modules if m == pkg or m.startswith(pkg + ".")]:
        del sys.modules[mod]
    sys.path.insert(0, str(tmp))
    try:
        module = importlib.import_module(pkg)
    finally:
        sys.path.remove(str(tmp))
    return module, tmp


def evaluate(module, consts, expr):
    ns = {n: getattr(module, n) for n in module.__all__}
    ns.update(json.loads(json.dumps(consts)))
    try:
        return ("value", eval(expr, ns))
    except ValueError as e:
        return ("ValueError", str(e))
    except Exception as e:  # noqa: BLE001
        return (type(e).__name__, str(e))


def test_source(pkg, consts, cases, results, mapping=None, header=None):
    lines = [f'"""{header}"""' if header else None, "", "import pytest", "",
             f"from {pkg} import bill, compute_fee, load_records, render_invoice, validate_config", ""]
    lines = [x for x in lines if x is not None]
    for name, value in consts.items():
        lines.append(f"{name} = {value!r}")
    lines.append("")
    for case in cases:
        kind, value = results[case.name]
        lines += ["", f"def {case.name}():"]
        if case.kind == "eq":
            assert kind == "value", (case.name, kind, value)
            lines.append(f"    assert ({case.expr}) == {value!r}")
        elif case.kind == "raises":
            assert kind == "ValueError", (case.name, kind, value)
            lines += ["    with pytest.raises(ValueError):", f"        {case.expr}"]
        else:
            assert kind == "ValueError", (case.name, kind, value)
            lines += ["    with pytest.raises(ValueError) as error:", f"        {case.expr}",
                      f"    assert str(error.value) == {value!r}"]
        lines.append("")
    if mapping is not None:
        lines += ["", f"REQUIREMENTS = {json.dumps(mapping, ensure_ascii=False, indent=1)}", ""]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- 説明書（既存版）

def design_md(d, inst, features):
    pkg = d["pkg"]
    keys = ["rates"] + [k for f in ALL_FEATURES if f in features for k in FEATURE_KEYS[f]]
    defaults = defaults_of(inst, features)
    lines = [f"# {pkg} の設計", "", f"{d['title']}を計算するパッケージ。仕様の詳細は仕様書のとおり。", "",
             "## モジュール", "",
             "| モジュール | 責任 |", "| --- | --- |",
             f"| `{pkg}/__init__.py` | 公開関数の入口 |",
             f"| `{pkg}/config.py` | 料金表（CATEGORIES）、設定の既定値（DEFAULTS）、validate_config、settings |",
             f"| `{pkg}/loader.py` | load_records（見出し行と無効な行の検査） |",
             f"| `{pkg}/pricing.py` | compute_fee（記録1件の料金） |",
             f"| `{pkg}/billing.py` | bill（行・顧客・統計の集計） |",
             f"| `{pkg}/report.py` | render_invoice（請求書の文章） |", "",
             "## データの流れ", "",
             "入力の文字列 → load_records → records → compute_fee（1件ずつ） → bill（lines・customers・stats） → render_invoice。",
             "設定は settings で検査し、既定値を補ってから使う。", "",
             "## 設定のキー", ""]
    lines += [f"- `{k}`（既定値 `{defaults[k]}`）" for k in keys]
    lines += ["", "## 無効な行の理由", "", "column_count, duplicate_id, empty_customer, bad_category, bad_date, bad_units"
              + (", bad_tier" if "F2" in features else ""), ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- S2 の報告

def s2_reports(d, inst, data, ref_files, bug_files, kinds):
    """報告の文面と正解。例の観測値は不具合のある版、期待値は仕様（参照解）から計算する。"""
    D, ID, CUST, CAT, UNITS = data, d["ID"], d["CUST"], d["CAT"], d["UNITS"]
    pkg, cats, t1, t2 = d["pkg"], d["cats"], *d["tiers"]
    c0, c1, c2 = D.custs[3:6]
    ref, _ = load_package(ref_files, pkg)
    bugs_all = [k for k in kinds if k.startswith("B")]

    def run(files, consts, expr):
        module, _ = load_package(files, pkg)
        return evaluate(module, consts, expr)

    def show(res):
        kind, value = res
        return f"{kind}: {value}" if kind != "value" else (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))

    reports, answer = [], {}
    bug_of = {}
    order = list(kinds)
    D.rnd.shuffle(order)
    for dup in [k for k in order if k.startswith("D")]:   # 重複の報告は、元の報告より後に置く
        orig = "B" + dup[1]
        if order.index(dup) < order.index(orig):
            i, j = order.index(dup), order.index(orig)
            order[i], order[j] = order[j], order[i]
    for n, kind in enumerate(order, 1):
        rid = f"I{n}"
        consts, expr, expect_text, body = {}, None, None, None
        if kind == "Ba":
            r = inst["rates"][cats[1]]
            rec = {ID: D.nid(), CUST: c0, CAT: cats[1], "date": D.date(), UNITS: 7}
            cfg = {"free_units": 2, "cap": r * 6 - D.rnd.randint(1, r - 1)}
            consts = {"rec": rec}
            expr = f"compute_fee(rec, {cfg!r})"
            body = f"無料分と上限を両方指定すると、料金が安すぎる。{UNITS} が7、free_units が2なので、上限より安い 単価×5 になるはず。"
        elif kind == "Bd":
            while True:
                u, p = D.rnd.randint(4, 9), D.rnd.randint(5, 35)
                rec = {ID: D.nid(), CUST: c1, CAT: cats[3], "date": D.date(), UNITS: u, "tier": t2}
                cfg = {"free_units": 1, "cap": inst["rates"][cats[3]] * (u - 2) + D.rnd.randint(1, inst["rates"][cats[3]] - 1),
                       "tier_discounts": {t2: p}}
                consts = {"rec": rec}
                expr = f"compute_fee(rec, {cfg!r})"
                exp = evaluate(ref, consts, expr)
                obs = [run(render_files(d, inst, ALL_FEATURES, bs), consts, expr)
                       for bs in (bugs_all, [b for b in bugs_all if b != "Bd"], [b for b in bugs_all if b != "Ba"])]
                if all(o != exp for o in obs) and len({o for o in map(str, obs)}) == 3:
                    break
            body = f"会員区分 {t2} の割引をつけると、料金が仕様の計算と合わない。"
        elif kind in ("Bb", "Db"):
            bad_id = D.nid()
            rows = [D.row(c0, cats[0], 6, 2), [bad_id, c0, cats[1], D.date(6, 3), "two"], [bad_id, c1, cats[2], D.date(6, 7), "3"],
                    D.row(c2, cats[3], 6, 8)]
            consts = {"text": D.tsv(rows, comments=False)}
            if kind == "Bb":
                expr = "render_invoice(bill(text))"
                body = "請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。"
            else:
                expr = "load_records(text)['invalid']"
                body = f"load_records が、正しい行を duplicate_id にしている。同じ {ID} の前の行は無効な行なのに。"
        elif kind == "Bc":
            v = inst["vfrom"]
            rows = [D.row(c0, cats[n % 4], 4, 2 + 3 * n) for n in range(v)] + [D.row(c0, cats[0], 5, 6)]
            consts = {"text": D.tsv(rows, comments=False)}
            expr = f"[(l['{ID}'], l['date'], l['volume']) for l in bill(text, {{'volume_percent': 20}})['lines']]"
            body = f"数量割引が、月が変わっても続いている。{c0} の5月の最初の記録にも割引がついている。"
        elif kind == "Be":
            rows = [D.row(c0, cats[0], 2, 3), D.row(c1, cats[1], 2, 9)]
            consts = {"text": D.tsv(rows, comments=False)}
            expr = "bill(text, {'round_to': 0})"
            body = "端数処理の設定 round_to に 0 を指定したら、bill が止まった。"
        elif kind == "De":
            consts = {}
            expr = "validate_config({'round_to': 0, 'minimum_charge': 100})"
            body = "validate_config で設定を事前に確かめたが、round_to が 0 の設定でも誤りがないと言われた。"
        elif kind == "Bf":
            rows = [D.row(c0, cats[n % 4], 3, 2 + n) for n in range(inst["vfrom"] + 1)] + [D.row(c1, cats[1], 3, 9)]
            consts = {"text": D.tsv(rows, comments=False)}
            expr = "render_invoice(bill(text, {'volume_percent': 15}))"
            body = "請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。"
        elif kind == "Sp1":
            rec = {ID: D.nid(), CUST: c1, CAT: cats[2], "date": D.date(), UNITS: 2}
            consts = {"rec": rec}
            expr = "compute_fee(rec, {'free_units': 3})"
            body = "無料分より短い利用の料金が 0 円になる。短くても、最低1単位分の料金は請求するべきだと思う。"
            expect_text = f"{inst['rates'][cats[2]]}（1単位分）"
        elif kind == "Sp2":
            rows = [D.row(c0, cats[0], 5, 2, 4), D.row(c1, cats[1], 5, 4, 3)]
            consts = {"text": D.tsv(rows, comments=False)}
            expr = f"[l['fee'] for l in bill(text, {{'tier_discounts': {{'{t1}': 10, '{t2}': 20}}}})['lines']]"
            body = (f"{c0} は {t2} の会員なのに、tier_discounts を指定しても割引されない。入力のファイルは今までの5列の形式のまま。")
            expect_text = f"{c0} の行に {t2} の割引（20%）がついた値"
        elif kind in ("In1", "In2"):
            good = D.row(c0, cats[0], 7, 1)
            if kind == "In1":
                badrow = [D.nid(), c1, cats[1], f"{D.year}/07/02", "3"]
                note = "2行目の日付"
            else:
                badrow = " ".join([D.nid(), c1, cats[1], D.date(7, 2), "3"])
                note = "2行目"
            consts = {"text": D.tsv([good, badrow], comments=False)}
            expr = "[len(load_records(text)['records']), load_records(text)['invalid']]"
            body = f"2件の記録を読ませたのに、1件しか読まれない。{note}は正しく書いたはず。"
            expect_text = "2件とも records に入る"
        files_now = render_files(d, inst, ALL_FEATURES, bugs_all)
        observed = run(files_now, consts, expr)
        expected = evaluate(ref, consts, expr)
        if kind.startswith(("B", "D")):
            assert observed != expected, (kind, observed, expected)
            answer[rid] = {"class": "duplicate" if kind.startswith("D") else "bug",
                           "cause": f"{pkg}/{BUGS['B' + kind[1]]['file']}" if kind.startswith("B") else None,
                           "bug": "B" + kind[1]}
            bug_of[kind] = rid
        else:
            assert observed == expected, (kind, observed, expected)
            answer[rid] = {"class": "spec" if kind.startswith("Sp") else "input_error", "cause": None}
        text = [f"## {rid}", "", body, ""]
        for name, value in consts.items():
            if isinstance(value, str):
                text += [f"入力（{name}。タブ区切り。行の終わりは改行）:", "```", value.rstrip("\n"), "```"]
            else:
                text += [f"{name} = {json.dumps(value, ensure_ascii=False)}"]
        if kind == "Bd":
            expect_text = show(expected)
        elif kind.startswith(("B", "D")):
            expect_text = EXPECT_HINT[kind]
        text += ["", f"呼び出し: `{expr}`", "", "結果:", "```", show(observed).rstrip("\n"), "```", "",
                 f"期待（報告者）: {expect_text}", ""]
        reports.append("\n".join(text))
    for rid, a in answer.items():
        if a["class"] == "duplicate":
            a["duplicate_of"] = next(r for r, b in answer.items() if b["class"] == "bug" and b.get("bug") == a["bug"])
        else:
            a["duplicate_of"] = None
        a["accept"] = [[a["class"], a["duplicate_of"]]]
    # Bd の報告の例は Ba と Bd の両方が原因（修正どうしが影響する組）。Bd の報告が Ba の報告より先にあるときは、
    # Ba の報告を「先に出た報告と同じ原因」（Bd の報告の重複）とする分類も、定義に合うので正解とする（2026-12-12 の欠陥の修正）
    if "Ba" in bug_of and "Bd" in bug_of and int(bug_of["Bd"][1:]) < int(bug_of["Ba"][1:]):
        answer[bug_of["Ba"]]["accept"].append(["duplicate", bug_of["Bd"]])
    md = "\n".join([f"# {pkg} への報告", "", "利用者から届いた報告です。報告の id は届いた順です。", ""] + reports)
    return md, answer


EXPECT_HINT = {"Bb": "正しい3行が請求書に数えられること", "Db": "数字でない量の行だけが無効になること",
               "Bc": "月ごとに数え直されること", "Ba": "上限より安い 単価×5 の料金", "Bf": "volume が true の行の数",
               "Be": "仕様どおりの扱い（設定の誤りなら、その誤りが分かるように知らせること）", "De": "round_to の誤りが分かること"}


def render_files(d, inst, features, bugs=()):
    return render(set(features), tokens_of(d, inst), bugs)


# ---------------------------------------------------------------- 題材を作る

def build(family, level, index):
    d, inst = make_instance(family, level, index)
    data = Data(d, inst)
    pkg = d["pkg"]
    set_name = "C" if index < 2 else "M"
    tid = f"{family}-{level}-{set_name}{index + 1 if index < 2 else index - 1}"
    full = set(S1_FEATURES[level]) if family == "S1" else set(ALL_FEATURES)
    base_feats = set() if family == "S1" else set(ALL_FEATURES)
    ref_code = render_files(d, inst, full)
    kinds = S2_REPORTS[level] if family == "S2" else ()
    bugs = [k for k in kinds if k.startswith("B")]
    existing_code = render_files(d, inst, base_feats, bugs)
    consts, cases, checks = build_cases(d, inst, data, full)
    ref_mod, _ = load_package(ref_code, pkg)
    results = {c.name: evaluate(ref_mod, consts, c.expr) for c in cases}
    independent_checks(d, inst, consts, results, checks)
    # 既存の試験（既存版の機能の範囲の基本の試験の一部）
    ex_cases = [c for c in cases if c.name in EXISTING_CASES]
    ex_mod, _ = load_package(existing_code, pkg)
    ex_results = {c.name: evaluate(ex_mod, consts, c.expr) for c in ex_cases}
    ex_consts = {k: v for k, v in consts.items() if any(k in c.expr for c in ex_cases)}
    existing_tests = test_source(pkg, ex_consts, ex_cases, ex_results, header="既存の試験（変えずに通すこと）。")
    # 要件
    if family == "S1":
        reqs = feature_requirements(d, inst, level)
        key_to_id = {r["key"]: r["id"] for r in reqs}
        mapping = {c.name: [key_to_id["keep"] if c.tag == "base" else key_to_id[c.tag]] for c in cases}
        spec = spec_md(d, inst, base_feats, f"{pkg} の現在の仕様")
        mutants = [{"id": f"M{n}", "file": f"{pkg}/{f}", "old": subst(o, tokens_of(d, inst)), "new": subst(nw, tokens_of(d, inst)),
                    "description": desc}
                   for n, (feat, f, o, nw, desc) in enumerate([m for m in S1_MUTANTS if m[0] in full], 1)]
        broken = [{"id": f"X{n}", "file": f"{pkg}/{f}", "old": subst(o, tokens_of(d, inst)), "new": subst(nw, tokens_of(d, inst)),
                   "description": desc}
                  for n, (feat, f, o, nw, desc) in enumerate([b for b in S1_BROKEN if b[0] in full and b[4]], 1)]
        purpose = f"{d['title']}を計算する既存のパッケージ {pkg} に、依頼された機能を加える。既存の振る舞いは変えない。"
        answer, reports_md = None, None
    else:
        reqs = s2_requirements(d)
        spec = spec_md(d, inst, full, f"{pkg} の仕様")
        reports_md, answer = s2_reports(d, inst, data, ref_code, None, kinds)
        mutants = [{"id": f"M{n}", "file": f"{pkg}/{BUGS[b]['file']}", "old": subst(BUGS[b]["old"], tokens_of(d, inst)),
                    "new": subst(BUGS[b]["new"], tokens_of(d, inst)), "description": BUGS[b]["desc"], "bug": b}
                   for n, b in enumerate(bugs, 1)]
        broken = []
        # 既存版（不具合あり）で結果が変わる試験は R2（不具合の修正）、変わらない試験は R3（仕様どおりの振る舞いの維持）
        bug_mod, _ = load_package(existing_code, pkg)
        mapping = {c.name: ["R2" if evaluate(bug_mod, consts, c.expr) != results[c.name] else "R3"] for c in cases}
        purpose = (f"{d['title']}を計算する既存のパッケージ {pkg} への利用者の報告を調べ、報告を分類し、本当の不具合を直す。"
                   "仕様どおりの振る舞いは変えない。")
    for m in mutants + broken:  # 変異と壊した版は、参照解にちょうど1回現れる文面の置き換え
        assert ref_code[m["file"].split("/", 1)[1]].count(m["old"]) == 1, (tid, m["id"])
    files_layout = (f"{pkg}/", "tests/", "docs/")
    output_spec = (f"成果物は、/work/deliverable/ にある既存のパッケージを直接変更して作る（最初から {pkg}/、tests/test_existing.py、"
                   f"docs/design.md がある）。配置: {pkg}/ : Python のパッケージ（モジュールの分け方は今のまま）。tests/ : pytest の試験"
                   "（ファイル名は test_*.py。既存の tests/test_existing.py は変えない）。docs/ : 説明書（docs/design.md"
                   + ("、報告の分類 docs/triage.json" if family == "S2" else "") + "）。Python 3.12 の標準ライブラリだけを使う。"
                   "これら以外のファイルは作らない。")
    data_list = [{"id": "D1", "name": "現在の仕様" if family == "S1" else "仕様", "file": "spec.md"},
                 {"id": "D2", "name": "入力の例", "file": "sample.tsv"}]
    if family == "S2":
        data_list.append({"id": "D3", "name": "利用者の報告", "file": "reports.md"})
    sample_rows = [data.row(data.custs[n % 3], tier=(data.rnd.choice(["", d["tiers"][0], d["tiers"][1]]) if family == "S2" else None))
                   for n in range(8)]
    sample = data.tsv(sample_rows, tier=family == "S2")
    initial = {f"{pkg}/{k}": v for k, v in existing_code.items()}
    initial["tests/test_existing.py"] = existing_tests
    initial["docs/design.md"] = design_md(d, inst, base_feats)
    hidden_mapping = mapping
    task = {"id": tid, "family": family, "level": level, "set": set_name, "domain": d["key"], "seed": inst["seed"],
            "package": pkg, "purpose": purpose, "output_spec": output_spec, "requirements": reqs, "data": data_list,
            "layout": list(files_layout), "features": sorted(full) if family == "S1" else sorted(ALL_FEATURES),
            "reports": list(kinds), "metrics": metrics(family, level, reqs, initial, spec, reports_md)}
    folder = OUT / tid
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "inputs").mkdir(parents=True)
    write(folder / "inputs" / "spec.md", spec)
    write(folder / "inputs" / "sample.tsv", sample)
    if reports_md:
        write(folder / "inputs" / "reports.md", reports_md)
    for rel, text in initial.items():
        write(folder / "existing" / rel, text)
    for rel, text in ref_code.items():
        write(folder / "ref" / pkg / rel, text)
    hidden_text = test_source(pkg, consts, cases, results, hidden_mapping, header=f"{tid} の隠しテスト（実験用AIには渡さない）。")
    write(folder / "hidden" / "test_hidden.py", hidden_text)
    write(folder / "mutants.json", json.dumps(mutants, ensure_ascii=False, indent=1) + "\n")
    write(folder / "broken.json", json.dumps(broken, ensure_ascii=False, indent=1) + "\n")
    if answer:
        write(folder / "answer.json", json.dumps(answer, ensure_ascii=False, indent=1) + "\n")
    write(folder / "task.json", json.dumps(task, ensure_ascii=False, indent=1) + "\n")
    return task


def independent_checks(d, inst, consts, results, checks):
    """期待値のいくつかを、参照解を使わない計算と照合する（参照解の誤りを見つける）。"""
    rate = inst["rates"]
    CUST, CAT, UNITS = d["CUST"], d["CAT"], d["UNITS"]
    rec = consts["REC"]
    assert results["test_fee_basic"] == ("value", rate[rec[CAT]] * rec[UNITS])
    rows = [line.split("\t") for line in consts["TSV_A"].splitlines() if line.strip() and not line.startswith("#")][1:]
    assert results["test_bill_fees"] == ("value", [(r[0], rate[r[2]] * int(r[4])) for r in rows])
    by = {}
    for r in rows:
        by.setdefault(r[1], []).append(rate[r[2]] * int(r[4]))
    assert results["test_bill_customers"] == ("value", [(c, len(v), sum(v)) for c, v in sorted(by.items())])
    for name, expected in checks.items():
        assert results[name] == ("value", expected), (name, results[name], expected)


def metrics(family, level, reqs, initial, spec, reports_md):
    m = {"requirements": len(reqs),
         "existing_chars": sum(len(t) for t in initial.values()),
         "input_chars": sum(len(t) for t in initial.values()) + len(spec) + len(reports_md or "") + sum(len(r["text"]) for r in reqs)}
    if family == "S1":
        feats = S1_FEATURES[level]
        m.update({"features": len(feats), "interactions": {"M1": 1, "M2": 3, "M3": 5}[level],
                  "modules_changed": {"M1": 2, "M2": 5, "M3": 5}[level],
                  "consistency_pairs": {"M1": 1, "M2": 1, "M3": 2}[level],
                  "branching_decisions": 0})
    else:
        kinds = S2_REPORTS[level]
        m.update({"reports": len(kinds), "bugs": sum(k.startswith("B") for k in kinds),
                  "cross_module_bugs": sum(k in ("Bb", "Be") for k in kinds),
                  "interacting_fix_pairs": 1 if {"Ba", "Bd"} <= set(kinds) else 0,
                  "duplicates": sum(k.startswith("D") for k in kinds), "spec": sum(k.startswith("Sp") for k in kinds),
                  "input_errors": sum(k.startswith("In") for k in kinds), "branching_decisions": len(kinds)})
    return m


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def all_ids():
    out = []
    for family in FAMILIES:
        for level in LEVELS:
            for index in range(5):
                out.append((family, level, index))
    return out


def main():
    tasks = [build(*key) for key in all_ids()]
    index = [{"id": t["id"], "family": t["family"], "level": t["level"], "set": t["set"], "domain": t["domain"],
              "metrics": t["metrics"]} for t in tasks]
    write(OUT / "index.json", json.dumps(index, ensure_ascii=False, indent=1) + "\n")
    for t in index:
        print(t["id"], t["domain"], t["metrics"]["input_chars"], t["metrics"]["requirements"])


if __name__ == "__main__":
    main()
