"""予備実験 QT-P06 の検証の3方式（V0・V1・V2）。モデル呼び出しは run.py が行う。

どの方式も、受け取るのは現行の検証と同じ情報（仕事の記述＝全体の目的・担当分の目的と成果物の指定・入力データ・
要件・先行作業の成果物、および検証する成果物）だけである。正解表（truth.json）や既知の誤りは読まない。
題材固有の規則（価格表の適用など）は加えない（QT-P06 計画書 §4・§6）。
  V0 現行: QT-P03〜QT-P05 の methods.verify_prompt と同じ指示文（ログの指示と同一であることを試験で確かめる）。
  V1 対象の明示: 仕事の記述の「要件」と「成果物」から確認項目の一覧を機械的に作って示し、成果物の値と根拠を
     入力データ・先行作業の成果物と照らして確かめさせる。仕事を最初から解き直すことは求めない。
  V2 対象の明示＋機械的な確認: V1 に加え、Python が題材によらない確認（JSON として読めるか、入力にないID、
     配列の重複、数字だけの文字列の値）を行い、その結果を渡す。
"""

import json
import re

HEADER = ("あなたは架空の業務の仕事を担当するAIです。ツール、ファイル、外部の情報は使えません。"
          "このメッセージにある情報だけを使ってください。"
          "回答はJSONオブジェクト1つだけとし、Markdownのコードブロックや前後の文章を付けないでください。")
WRAPPER = ('\n成果物は {"result": ..., "notes": ...} の形で包まれています。成果物の指定（形式を含む）は result の中身に'
           "当てはめて判定し、包み方そのものは指摘しないでください。")
CAUSES = ("cause は指摘ごとに次のいずれか1つにしてください。\n"
          "- 入力不足: この仕事に渡された入力データ・先行作業の成果物に、要件を満たすのに必要な情報がない\n"
          "- 粒度: 担当範囲が広すぎて、一部の項目の処理が抜けている・省略されている\n"
          "- 形式: 成果物の形・項目名・型が指定と違う\n"
          "- 内容: 値・判定・計算の誤り")
METHODS = ("V0", "V1", "V2")


# ---------------------------------------------------------------- V0 現行（QT-P03〜QT-P05 と同じ）

def v0_prompt(contract, output, final):
    wrapper = "" if final else WRAPPER
    return f"""{HEADER}

あなたは検証担当です。次の成果物が、この仕事の要件と成果物の指定を満たしているかを確認してください。必要な値は入力データから自分で確かめてください。この仕事の要件に含まれない点は判定しないでください。{wrapper}
回答形式: {{"pass": true, "problems": [{{"requirement_id": "R1", "cause": "内容", "detail": "具体的な誤りと正しい内容"}}]}}
problems には不合格の根拠となる具体的な誤りだけを挙げ、合格なら空配列にしてください。
{CAUSES}

===== 検証する仕事 =====
{contract}

===== 成果物 =====
{output}"""


# ---------------------------------------------------------------- V1 対象の明示

def requirements(contract):
    """仕事の記述の「## 要件」の行 → [(ID, 本文)]。"""
    part = contract.split("\n## 要件\n", 1)[1].split("\n\n", 1)[0]
    return re.findall(r"^- (R\d+): (.*)$", part, re.M)


def output_spec(contract):
    """仕事の記述の「成果物: 」の指定（複数行のこともある）。"""
    return contract.split("\n成果物: ", 1)[1].split("\n\n\n## 入力データ", 1)[0].strip()


def spec_keys(spec):
    """成果物の指定に引用符付きで現れる項目名（IDの例は除く）。"""
    keys = []
    for k in re.findall(r'"([^"]+)"\s*:', spec):
        if not re.fullmatch(r"[A-Z]+\d+", k) and k not in keys:
            keys.append(k)
    return keys


def checklist(contract):
    items = [f"要件 {rid}: {text}\n   → 成果物の該当する値・判定が、この規則どおりに入力データ・先行作業の成果物から導かれているか"
             for rid, text in requirements(contract)]
    keys = spec_keys(output_spec(contract))
    items.append("成果物の指定（上の「成果物」）: 形・項目名・型が指定どおりか。指定された範囲の対象が漏れなく含まれているか"
                 + (f"（項目: {', '.join(keys)}）" if keys else ""))
    return items


V1_RULES = (
    "確かめ方:\n"
    "- この仕事を最初から解き直して別の成果物を作り、それと比べることはしないでください。\n"
    "- 成果物に書かれた値と根拠（判定の理由、使った値、内訳、途中の値）を、入力データ・先行作業の成果物の"
    "該当箇所と照らして確かめてください。根拠が書かれていない値は、入力データの該当箇所から、その値が規則どおりかを確かめてください。\n"
    "- 疑わしい箇所を見つけたら、入力データで確かめてから指摘してください。\n"
    "- この仕事の要件に含まれない点は判定しないでください。")
V1_FORMAT = ('回答形式: {"checks": [{"item": 1, "ok": true, "note": "確かめた箇所と結果を20字程度で"}], "pass": true, '
             '"problems": [{"requirement_id": "R1", "cause": "内容", "detail": "具体的な誤りと正しい内容"}]}\n'
             "checks には確認項目ごとに1つずつ入れてください。pass は、すべての確認項目が ok のときだけ true にしてください。\n"
             "problems には不合格の根拠となる具体的な誤りだけを挙げ、合格なら空配列にしてください。")


def _structured(contract, output, final, extra=""):
    wrapper = "" if final else WRAPPER
    items = "\n".join(f"{n}. {text}" for n, text in enumerate(checklist(contract), 1))
    return f"""{HEADER}

あなたは検証担当です。次の成果物が、この仕事の要件と成果物の指定を満たしているかを、下の確認項目ごとに確かめてください。{wrapper}
{V1_RULES}

===== 確認項目 =====
{items}
{extra}
{V1_FORMAT}
{CAUSES}

===== 検証する仕事 =====
{contract}

===== 成果物 =====
{output}"""


def v1_prompt(contract, output, final):
    return _structured(contract, output, final)


# ---------------------------------------------------------------- V2 機械的な確認

ID_TOKEN = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,3})(\d{2,4})(?![0-9])")
ROW_ID = re.compile(r"^([A-Z]{1,3}\d{2,4}),", re.M)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NUMERIC = re.compile(r"-?\d+(\.\d+)?")


def parse_json(text):
    """前後の空白とコードフェンスだけを除いて JSON オブジェクトとして読む（QT-P03〜QT-P05 と同じ寛容さ）。"""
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


def _strings(value, path="$"):
    """(path, key か値か, 文字列) を再帰的に返す。"""
    if isinstance(value, dict):
        for k, v in value.items():
            yield path, "key", str(k)
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(value, list):
        for n, v in enumerate(value):
            yield from _strings(v, f"{path}[{n}]")
    elif isinstance(value, str):
        yield path, "value", value


def known_ids(contract):
    """入力データ・先行作業の成果物に現れるIDと、入力データの行IDの形（接頭辞と桁数）。"""
    inputs = contract.split("\n## 入力データ\n", 1)[1] if "\n## 入力データ\n" in contract else ""
    known = {m[0] for m in ID_TOKEN.finditer(inputs)}
    shapes = {(m[1], len(m[2])) for m in (ID_TOKEN.fullmatch(r) for r in ROW_ID.findall(inputs)) if m}
    if not shapes:  # 入力データの表がなければ、先行作業の成果物に現れるIDの形を使う
        shapes = {(m[1], len(m[2])) for m in ID_TOKEN.finditer(inputs)}
    return known, shapes


def mech_checks(contract, output):
    """題材によらない機械的な確認。結果は V2 の指示に入れ、集計にも使う。"""
    value = parse_json(output)
    result = {"json_ok": value is not None, "unknown_ids": [], "duplicates": [], "numeric_strings": []}
    known, shapes = known_ids(contract)
    texts = list(_strings(value)) if value is not None else [("$", "value", output)]
    for _, _, text in texts:
        for m in ID_TOKEN.finditer(text):
            if (m[1], len(m[2])) in shapes and m[0] not in known and m[0] not in result["unknown_ids"]:
                result["unknown_ids"].append(m[0])

    def walk(v, path="$"):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{path}.{k}")
        elif isinstance(v, list):
            keys = [x if isinstance(x, str) else _row_key(x) for x in v]
            seen = set()
            for k in keys:
                if k is not None and k in seen and f"{path}: {k}" not in result["duplicates"]:
                    result["duplicates"].append(f"{path}: {k}")
                seen.add(k)
            for n, x in enumerate(v):
                walk(x, f"{path}[{n}]")
        elif isinstance(v, str) and NUMERIC.fullmatch(v.strip()) and not DATE.fullmatch(v.strip()):
            result["numeric_strings"].append(path)
    if value is not None:
        walk(value)
    result["ok"] = result["json_ok"] and not (result["unknown_ids"] or result["duplicates"] or result["numeric_strings"])
    return result


def _row_key(row):
    """配列の要素がオブジェクトのとき、最初の項目がIDの形ならその値を行のキーとする。"""
    if isinstance(row, dict) and row:
        first = next(iter(row.values()))
        if isinstance(first, str) and ID_TOKEN.fullmatch(first):
            return first
    return None


def _list(items, limit=20):
    return "なし" if not items else "、".join(items[:limit]) + (f" ほか{len(items) - limit}件" if len(items) > limit else "")


def mech_text(mech):
    return ("===== 機械的な確認の結果（Python が確認済み） =====\n"
            f"- JSON として読める: {'はい' if mech['json_ok'] else 'いいえ'}\n"
            f"- 入力データ・先行作業の成果物にないID: {_list(mech['unknown_ids'])}\n"
            f"- 配列の中の重複: {_list(mech['duplicates'])}\n"
            f"- 数字だけの文字列になっている値: {_list(mech['numeric_strings'])}\n"
            "これらの点は確認済みとして扱い、確かめ直さないでください。問題があると示された点は、要件・成果物の指定に照らして"
            "誤りであれば problems に含めてください。残りの確認（値と判定の正しさ）に集中してください。\n")


def v2_prompt(contract, output, final, mech=None):
    mech = mech or mech_checks(contract, output)
    return _structured(contract, output, final, "\n" + mech_text(mech))


PROMPTS = {"V0": v0_prompt, "V1": v1_prompt, "V2": v2_prompt}


def build_prompt(method, contract, output, final):
    return PROMPTS[method](contract, output, final)


# ---------------------------------------------------------------- 検証の応答の読み取り（全方式で共通）

def parse_verdict(text):
    value = parse_json(text)
    raw = value.get("problems") if isinstance(value, dict) and isinstance(value.get("problems"), list) else []
    problems = []
    for p in raw:
        if isinstance(p, dict):
            problems.append({"requirement_id": p.get("requirement_id"), "cause": p.get("cause"),
                             "detail": str(p.get("detail", json.dumps(p, ensure_ascii=False)))})
        else:
            problems.append({"requirement_id": None, "cause": None, "detail": str(p)})
    checks = value.get("checks") if isinstance(value, dict) and isinstance(value.get("checks"), list) else None
    return {"parsed": value is not None, "pass": isinstance(value, dict) and value.get("pass") is True,
            "problems": problems, "checks": len(checks) if checks is not None else None,
            "checks_not_ok": sum(isinstance(c, dict) and c.get("ok") is False for c in checks) if checks else 0}
