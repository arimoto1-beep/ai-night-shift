"""予備実験 QT-P08 の3方式（A・CT・CR）。

QT-P07 の methods.py（タグ research/qt-pilot-07）を複製し、次の2点だけを変えた（QT-P08 計画書 §2）。
  (1) CT・CR の判断の指示にある範囲分割の例「販売ID S001〜S075」を、題材によらない「項目ID I001〜I075」に置き換えた。
  (2) 題材の読み込みを design.py から tasks.py に替えた（parse_json・render_request は同じ内容）。
  それ以外の指示文と木の作り方は QT-P07 と同じ（試験で確認する）。CONCISE_RULES は S 用で、CT・CR では使わない。
以下は QT-P07 の説明のまま。

QT-P05 の methods.py（タグ research/qt-pilot-05）を複製し、CR（責任範囲の分離）を加えた（QT-P07 計画書 §4）。
  CT は QT-P05 の CT と同じ指示文・同じ木の作り方（試験で確認する）。CTL・CTS のコードは残しているが使わない。
  CR は終了条件（4つの質問）、再実行、強制分割は CT と同じで、次だけが異なる。
    (1) 子作業を、入力（data_ids・depends_on）・出力（output）・変換目的（goal）・完了条件（done_when）で定義させる。
    (2) 親の要件IDを、子作業（requirement_ids）・統合の段階（integration）・共通の制約（common）に振り分けさせ、
        すべてがどれかに入っていることを Python が検査する（要件IDの網羅性。意味の充足は別に評価する）。
    (3) 子作業には4項目と共通の制約を渡し、振り分けた要件の原文は参考として添える。
    (4) 子作業の検証は、完了条件・出力の指定・共通の制約で判定させる。先行作業の成果物の値は正しいものとして扱う。
    (5) 統合と根（N）の検証は現行と同じ。統合の段階で満たす要件は、統合の指示と検証で明示する。
以下は QT-P05 の説明のまま。

予備実験 QT-P05 の2条件（CT・CTL）。モデル呼び出しは call(role, prompt, node) として外から渡す。

このモジュールは題材の公開部分だけを受け取り、正解・採点規則を参照しない。
QT-P04 の methods.py（タグ research/qt-pilot-04）を複製し、条件を CT・CTL にした（QT-P05 計画書 §6）。
  CTL の指示文と木の作り方は CT と同じで、違いは実行担当の effort だけである。effort は run.py が役割ごとに決める。
  CTS（簡潔な受け渡し S）は条件から外した（コードは QT-P04 のまま残している）。
以下は QT-P04 の説明のまま。
QT-P03 の methods.py（タグ research/qt-pilot-03）を複製し、次のとおり変更した（QT-P04 計画書 §5）。
  S（簡潔な受け渡し）を、T・P と独立した切り替えとして加えた。
    (1) 最終成果物以外の成果物の書き方の規則（簡潔な構造化データ、入力データは行IDで参照）を、
        実行担当・統合担当の回答形式と、判断担当が子作業の output を決める説明に加える。
    (2) 子が先行作業の成果物を受け取るとき、その成果物を作ったノードが受け取っていた入力データの表を、
        子の入力データに Python が自動で加える（判断担当の指定に追加するだけで、削らない）。
  CT は QT-P03 の CT と同じ指示文（試験で確認する）。検証担当の指示文と最終成果物の形式は両条件で同じ。
  C0・CP・CTP の条件は外した（判断・受け渡しのコードは QT-P03 のまま残している）。
"""

import json
import re

from tasks import parse_json, render_request

HEADER = ("あなたは架空の業務の仕事を担当するAIです。ツール、ファイル、外部の情報は使えません。"
          "このメッセージにある情報だけを使ってください。"
          "回答はJSONオブジェクト1つだけとし、Markdownのコードブロックや前後の文章を付けないでください。")

CONDITIONS = {  # 条件 → (終了条件 T を使うか, 受け渡し P を使うか, 簡潔な受け渡し S を使うか, 責任範囲の分離 R を使うか)
    "CT": (True, False, False, False), "CR": (True, False, False, True)}
LIMITS = {"A": 1, **{name: 60 for name in CONDITIONS}}  # 1実行あたりの呼び出し上限（形式修復・再試行を含む）
C_MAX_DEPTH = 3       # ルートを深さ0とする。深さ3のノードは判断を呼ばずに実行する。
C_CHILDREN = (2, 5)   # 直下の子の件数
CAUSES = ("入力不足", "粒度", "形式", "内容")
QUESTIONS = ("q_input", "q_output", "q_simple", "q_capacity")
CONCISE_RULES = (  # S の成果物の書き方の規則（計画書 §5）
    "成果物の書き方:\n"
    "- 後続の作業が使う値だけを、キーと値の構造化データ（JSON）で返す。説明の文章や計算の過程は書かない"
    "（前提や未確定な点は notes に短く書く）。\n"
    "- 入力データの行や項目を写さない。入力データの行は、その表のID（販売ID・返品ID・商品コードなど）で参照する。\n"
    "- 2つに分ける判定は、例外側のIDだけを挙げ、残りはすべてもう一方であることを明記する"
    "（例: 無効な販売IDの一覧だけを返し、ほかの販売はすべて有効とする）。\n"
    "- 自分で判定・計算した値（判定の結果、適用した単価、集計値）は省略しない。行ごとの値は、後続の作業が"
    "行ごとに使う場合だけ返し、それ以外は後続が使う単位（例: 商品ごと）に集計して返す。")
YES, NO = {"yes", "はい", "true"}, {"no", "いいえ", "false"}


class CallLimit(Exception):
    """1実行の呼び出し上限に達した。"""


class Counter:
    def __init__(self, call, limit):
        self.call, self.limit, self.used = call, limit, 0

    def __call__(self, role, prompt, node):
        if self.used >= self.limit:
            raise CallLimit(role)
        self.used += 1
        return self.call(role, prompt, node)


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def input_id(label):
    """先行作業の成果物の見出し「N.C1（目的）」から ID「N.C1」を取り出す。"""
    return label.split("（", 1)[0]


# ---------------------------------------------------------------- T の判断規則（Python）

def answer_value(item):
    """質問への答えを True/False に直す。読めなければ None。"""
    value = item.get("answer") if isinstance(item, dict) else item
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        return True if text in YES else False if text in NO else None
    return None


def t_rule(answers):
    """4つとも yes なら実行、q_capacity だけが no なら範囲分割、それ以外は分割（計画書 §4）。"""
    if all(answers[q] for q in QUESTIONS):
        return "execute"
    if all(answers[q] for q in QUESTIONS[:3]):
        return "range_split"
    return "split"


# ---------------------------------------------------------------- 子作業の検査（Python）

def check_steps(steps, req_ids, data_ids, prefix, count, input_ids=None):
    """分解案の構造を検査し、問題点の一覧を返す。空なら受理。input_ids は P のときの選べる先行成果物のID。"""
    if not isinstance(steps, list):
        return ["作業の一覧が配列ではありません。"]
    errors = []
    if not count[0] <= len(steps) <= count[1]:
        errors.append(f"作業の件数は{count[0]}〜{count[1]}件にしてください（現在{len(steps)}件）。")
    seen, covered = [], set()
    keys = (("requirement_ids", req_ids), ("data_ids", data_ids), ("depends_on", seen))
    if input_ids is not None:
        keys += (("input_ids", input_ids),)
    for n, step in enumerate(steps, 1):
        expected = f"{prefix}{n}"
        if not isinstance(step, dict):
            errors.append(f"{n}件目がオブジェクトではありません。")
            continue
        if step.get("id") != expected:
            errors.append(f"{n}件目のidは{expected}にしてください。")
        for key in ("goal", "output"):
            if not isinstance(step.get(key), str) or not step[key].strip():
                errors.append(f"{expected}の{key}が空です。")
        for key, allowed in keys:
            value = step.get(key)
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                errors.append(f"{expected}の{key}は文字列の配列にしてください。")
            elif set(value) - set(allowed):
                errors.append(f"{expected}の{key}に使えないID {sorted(set(value) - set(allowed))} があります。")
        if isinstance(step.get("requirement_ids"), list):
            covered |= {v for v in step["requirement_ids"] if isinstance(v, str)}
        seen.append(expected)
    missing = sorted(set(req_ids) - covered)
    if missing:
        errors.append(f"要件 {missing} がどの作業にも含まれていません。")
    return errors


REQ_ID = re.compile(r"^R\d+$")


def check_steps_r(value, req_ids, data_ids, count, inherited=()):
    """CR の分解案の検査。子作業の4項目と、要件IDの振り分けの網羅性（計画書 §4 (2)）。空なら受理。
    inherited は親から受け継いだ共通の制約のID。挙げてもよいが、振り分けの対象ではない。
    common には要件IDのほか、短い文の制約も入れてよい（2026-12-11 の修正。§14 の記録を参照）。
    要件IDの形（R と数字）の項目だけを要件IDとして扱い、網羅性の検査に使う。"""
    if not isinstance(value, dict):
        return ["JSONオブジェクトにしてください。"]
    steps = value.get("children")
    errors = [e for e in check_steps(steps, list(req_ids) + list(inherited), data_ids, "C", count)
              if not e.startswith("要件 ")]
    if isinstance(steps, list):
        for n, step in enumerate(steps, 1):
            done = step.get("done_when") if isinstance(step, dict) else None
            if not isinstance(done, list) or not done or not all(isinstance(d, str) and d.strip() for d in done):
                errors.append(f"C{n}の done_when（完了条件）は空でない文字列の配列にしてください。")
    integ, common = value.get("integration"), value.get("common")
    if not isinstance(integ, list) or not all(isinstance(i, dict) and isinstance(i.get("requirement_id"), str)
                                              for i in integ):
        errors.append('integration は {"requirement_id": "要件ID", "reason": "一文"} の配列にしてください（なければ空配列）。')
        integ = []
    if not isinstance(common, list) or not all(isinstance(c, str) and c.strip() for c in common):
        errors.append("common は要件IDか短い文の配列にしてください（なければ空配列）。")
        common = []
    named = {i["requirement_id"] for i in integ} | {c for c in common if REQ_ID.match(c.strip())}
    if named - set(req_ids) - set(inherited):
        errors.append(f"integration・common に使えない要件ID {sorted(named - set(req_ids) - set(inherited))} があります。")
    covered = named.copy()
    for step in steps if isinstance(steps, list) else []:
        if isinstance(step, dict) and isinstance(step.get("requirement_ids"), list):
            covered |= {r for r in step["requirement_ids"] if isinstance(r, str)}
    missing = sorted(set(req_ids) - covered)
    if missing:
        errors.append(f"要件 {missing} が、どの子作業の requirement_ids にも、integration にも、common にも含まれていません。")
    return errors


def _ask_structured(call, role, prompt, node, checker):
    """構造化応答を得る。検査に落ちたら1回だけ形式修復を求める。(値, 問題点, 修復の有無)"""
    text = call(role, prompt, node)
    value = parse_json(text)
    errors = checker(value) if value is not None else ["JSONオブジェクトとして読めません。"]
    if not errors:
        return value, [], False
    retry = (f"{prompt}\n\n===== 前回の回答の問題 =====\n" + "\n".join(f"- {e}" for e in errors)
             + f"\n\n===== 前回の回答 =====\n{text}\n\n問題を直した回答だけを返してください。")
    text = call(role + "_repair", retry, node)
    value = parse_json(text)
    errors = checker(value) if value is not None else ["JSONオブジェクトとして読めません。"]
    return (value if not errors else None), errors, True


# ---------------------------------------------------------------- 共通のプロンプト部品

def _data_text(task, data_ids):
    return "\n".join(f"### {d['id']} {d['name']}\n{d['text']}\n" for d in task["data"] if d["id"] in data_ids)


def _req_lines(task, ids, reasons=None):
    reasons = reasons or {}
    return [f"- {r['id']}: {r['text']}" + (f"（統合の段階で満たす理由: {reasons[r['id']]}）" if reasons.get(r["id"]) else "")
            for r in task["requirements"] if r["id"] in ids]


def _contract_r(task, node):
    """CR の子作業の定義（入力・出力・変換目的・完了条件、共通の制約、参考の要件、統合の段階で満たす要件）。"""
    lines = ["## 全体の仕事の目的", task["purpose"], "",
             "## この仕事", f"変換目的: {node['goal']}", f"出力: {node['output']}", "完了条件:"]
    lines += [f"- K{n}: {c}" for n, c in enumerate(node["done_when"], 1)]
    lines += ["", "## 入力データ", _data_text(task, node["data_ids"])]
    if node.get("common_ids") or node.get("common_texts"):
        lines += ["## 共通の制約（必ず守る）"] + _req_lines(task, node.get("common_ids") or [])
        lines += [f"- {c}" for c in node.get("common_texts") or []] + [""]
    if node.get("req_ids"):
        lines += ["## 関係する親の要件（参考。この仕事が担うのは完了条件の範囲で、要件全体を満たすかは親の作業の統合の段階で確かめる）"]
        lines += _req_lines(task, node["req_ids"]) + [""]
    if node.get("integration"):
        lines += ["## 統合の段階で満たす要件（子作業の成果物を合わせて、この仕事の完了条件の範囲で満たす）"]
        lines += _req_lines(task, list(node["integration"]), node["integration"]) + [""]
    if node["inputs"]:
        lines += ["## 先行作業の成果物"]
        for label, text in node["inputs"].items():
            lines += [f"### {label}", text]
    return "\n".join(lines).rstrip()


def _contract(task, node):
    if node.get("done_when") is not None:
        return _contract_r(task, node)
    lines = []
    if node["id"] != "N":
        lines += ["## 全体の仕事の目的", task["purpose"], ""]
    lines += ["## この仕事", f"目的: {node['goal']}", f"成果物: {node['output']}", "",
              render_request(task, node["data_ids"], node["req_ids"], with_output=False).split("\n", 2)[2]]
    if node.get("integration"):  # CR の根: 統合の段階で満たす要件を明示する
        lines += ["", "## 統合の段階で満たす要件（子作業の成果物を合わせて満たす）"]
        lines += _req_lines(task, list(node["integration"]), node["integration"])
    if node["inputs"]:
        lines += ["", "## 先行作業の成果物"]
        for label, text in node["inputs"].items():
            lines += [f"### {label}", text]
    return "\n".join(lines)


def _answer_format(node, concise=False):
    if node["final"]:
        return "回答は「成果物」に指定された形式のJSONオブジェクトだけにしてください。"
    text = ('回答形式: {"result": <この仕事の成果物>, "notes": "前提や未確定な点があれば短く。なければ空文字"}\n'
            "「成果物」に形式の指定がある場合は、その形式の値を result の中に入れてください。"
            "result と notes で包むこと自体は指定どおりの形式です。")
    return f"{text}\n{CONCISE_RULES}" if concise else text


def _root(task):
    return {"id": "N", "goal": task["purpose"], "output": task["output_spec"], "final": True,
            "req_ids": [r["id"] for r in task["requirements"]], "data_ids": [d["id"] for d in task["data"]],
            "inputs": {}, "input_data": {}}


# ---------------------------------------------------------------- A 通常方式

def method_a(task, call, trace):
    trace["nodes"].append({"id": "N", "depth": 0, "decision": "direct"})
    return call("direct", f"{HEADER}\n\n{render_request(task)}", "N")


# ---------------------------------------------------------------- C クイック思考方式（C0・CT・CP・CTP）

def execute_prompt(task, node, feedback=None, concise=False):
    intro = ("次の仕事を実行してください。" if node["id"] == "N"
             else "あなたは大きな仕事の一部を担当します。次の担当分を実行してください。")
    text = f"{HEADER}\n\n{intro}\n\n{_contract(task, node)}\n\n{_answer_format(node, concise)}"
    if feedback:
        text += ("\n\n===== 前回の成果物と検証での指摘 =====\n" + feedback["output"] + "\n指摘:\n"
                 + "\n".join(f"- {p}" for p in feedback["problems"])
                 + "\n指摘が正しいか入力データで確かめ、必要な修正をした成果物を返してください。")
    return text


def integrate_prompt(task, node, outputs, concise=False):
    parts = "\n\n".join(f"### {label}\n{text}" for label, text in outputs.items())
    return (f"{HEADER}\n\n次の仕事は、複数の作業に分けて進めました。各作業の成果物を統合し、この仕事の成果物を作ってください。"
            "成果物に誤りや不足があれば、入力データと要件に基づいて修正してください。\n\n"
            f"{_contract(task, node)}\n\n## 分担した作業の成果物\n{parts}\n\n{_answer_format(node, concise)}")


def _forced_text(forced, t_mode):
    if not forced:
        return ""
    tail = ("\n質問への答えにかかわらず、直下の子作業に分けてください（children を空にしないでください）。" if t_mode
            else '\ndecision は "split" とし、直下の子作業に分けてください。')
    return ("\n\nこの仕事は1回の実行では検証に2回不合格でした。指摘:\n" + "\n".join(f"- {p}" for p in forced) + tail)


def _handover_text(node, pass_needed, concise=False):
    """子作業に何が渡されるかの説明。P のときは input_ids の指定を求める。S のときは書き方の規則を加える。"""
    if concise:  # S は T・すべて引き継ぐ受け渡しと組み合わせる（計画書 §5）
        return ("子作業の担当には、指定した入力データと要件の原文、この仕事の先行作業の成果物、依存先の子作業の成果物が渡されます。"
                "先行作業や依存先の成果物を受け取る子作業には、その成果物を作った作業が受け取っていた入力データの表も"
                "自動で追加されます。各子作業の output（成果物の内容と形式）は、次の規則に沿って決めてください。\n"
                + CONCISE_RULES)
    if not pass_needed:
        return "子作業の担当には、指定した入力データと要件の原文、この仕事の先行作業の成果物、依存先の子作業の成果物が渡されます。"
    text = ("子作業の担当には、指定した入力データと要件の原文、input_ids に挙げた先行作業の成果物、依存先の子作業の成果物"
            "だけが渡されます。")
    if node["inputs"]:
        ids = "、".join(input_id(label) for label in node["inputs"])
        text += (f"input_ids には、この仕事の「先行作業の成果物」（{ids}）のうち、その子作業が使うもののIDを挙げてください。"
                 "挙げなかった成果物はその子作業に渡されません。")
    else:
        text += "この仕事には先行作業の成果物がないため、input_ids は空配列にしてください。"
    return text


def _child_example(pass_needed):
    inputs = '"input_ids":[],' if pass_needed else ""
    return ('{"id":"C1","goal":"子作業の目的","requirement_ids":["R1"],"data_ids":["D1"],'
            f'{inputs}"depends_on":[],"output":"成果物の内容と形式"}}')


def decide_prompt(task, node, forced=None, pass_needed=False):
    """C0・CP の判断（QT-P02 の C0 と同じ観察。CP は受け渡しの説明と input_ids だけが異なる）。"""
    lo, hi = C_CHILDREN
    return f"""{HEADER}

あなたは仕事の進め方を決める担当です。次の仕事を、このまま1回の呼び出しで実行するか、直下の子作業に分けるかを決めてください。decision は "execute" か "split" です。
「成功しそうか」という見込みではなく、次の観察できる観点で判断してください。
- parts: 成果物が、互いに独立して作れる複数の部分からなるか
- stages: 途中の結果を作ってから、それを使って次の結果を作る段階があるか
- volume: 一度に照合・計算する項目が多く、見落としが起きやすい量か
分ける場合は、直下の子作業だけを{lo}〜{hi}件挙げてください。孫以下の細かい分解は考えないでください。各子作業は、必要なら後でその担当がさらに分けます。子作業の成果物は、後でこの仕事の担当が統合します。
子作業のidは C1, C2, ... の順にし、依存先は自分より前の子作業だけにしてください。この仕事の要件IDは、すべていずれかの子作業に含めてください。{_handover_text(node, pass_needed)}{_forced_text(forced, False)}

回答形式（executeの場合、childrenは空配列）:
{{"observations":{{"parts":true,"stages":true,"volume":false}},"decision":"split","reason":"一文","children":[{_child_example(pass_needed)}]}}

===== 判断する仕事 =====
{_contract(task, node)}"""


def decide_prompt_t(task, node, forced=None, pass_needed=False, concise=False):
    """CT・CTP の判断。4つの質問に答えさせ、進め方は Python が規則で決める（計画書 §4）。"""
    lo, hi = C_CHILDREN
    return f"""{HEADER}

あなたは仕事の進め方を決める担当です。次の仕事について、下の4つの質問に "yes" か "no" で答えてください。厳密な判定は求めません。おおむね当てはまれば "yes" としてください。
- q_input（入力は明確か）: この仕事に必要な入力データと先行作業の成果物が渡されていて、何を使えばよいかを特定できるか。
- q_output（出力は明確か）: 成果物の形と項目が決まっているか。
- q_simple（変換は単純か）: 一種類の規則・計算を、入力の各項目に当てはめるだけで成果物ができるか。同じ処理を多数のデータに適用するだけなら、件数が多くても "yes" とする。途中の結果を作ってから、それを使って別の規則を当てはめる段階がある場合は "no" とする。
- q_capacity（処理上限に収まるか）: 成果物を1回の回答で出力しきれる量か。件数の多さは q_simple ではなく、この質問で扱う。
各質問には、答えの根拠を一文で添えてください。あわせて、次の2点を記録のために答えてください（進め方の決定には使いません）。
- many_items: 同じ処理を多数のデータ項目に適用する仕事か（true か false）。
- input_shortage: 渡された入力データと先行作業の成果物に、必要な情報が欠けている場合はその内容を一文で。なければ空文字。入力が足りないことと仕事が複雑なことは区別し、足りないことを q_simple の理由にしないでください。

進め方は、答えから次の規則で決まります。
- 4つとも "yes": このまま1回で実行する。children は空配列にする。
- q_capacity だけが "no": 同じ処理をデータの範囲で分ける（範囲分割）。各子作業は同じ処理を、重ならない範囲の項目に当てはめる。goal と output に担当範囲（例: 項目ID I001〜I075）を明記する。
- それ以外: 直下の子作業に分ける。
分ける場合は、直下の子作業だけを{lo}〜{hi}件挙げてください。孫以下の細かい分解は考えないでください。各子作業は、必要なら後でその担当がさらに分けます。子作業の成果物は、後でこの仕事の担当が統合します。
子作業のidは C1, C2, ... の順にし、依存先は自分より前の子作業だけにしてください。この仕事の要件IDは、すべていずれかの子作業に含めてください。{_handover_text(node, pass_needed, concise)}{_forced_text(forced, True)}

回答形式（実行する場合、childrenは空配列）:
{{"answers":{{"q_input":{{"answer":"yes","reason":"一文"}},"q_output":{{"answer":"yes","reason":"一文"}},"q_simple":{{"answer":"no","reason":"一文"}},"q_capacity":{{"answer":"yes","reason":"一文"}}}},"many_items":false,"input_shortage":"","children":[{_child_example(pass_needed)}]}}

===== 判断する仕事 =====
{_contract(task, node)}"""


R_CHILD_EXAMPLE = ('{"id":"C1","goal":"変換目的","data_ids":["D1"],"depends_on":[],"output":"成果物の内容と形式",'
                   '"done_when":["成果物について確かめられる条件"],"requirement_ids":["R1"]}')
R_SPLIT_RULES = """分ける場合は、子作業ごとに次の4項目を定めてください。
- 入力: data_ids（使う入力データ）と depends_on（成果物を使う、前の子作業）
- 出力: output（成果物の内容と形式）
- 変換目的: goal（入力を出力に変える目的）
- 完了条件: done_when（その子作業の成果物について確かめられる条件の一覧。子作業が担う範囲だけを書く）
この仕事の要件は、子作業にそのまま引き継がず、次のように振り分けてください。
- 子作業の目的に必要な要件は、その子作業の requirement_ids に入れ、その子作業が担う部分を done_when に書く。要件の一部だけを担う場合は、担う部分だけを書く。
- 子作業の成果物を合わせてはじめて満たせる要件（複数の子作業の結果を組み合わせる計算、全体にわたる集計、全体にかかる条件など）は integration に入れ、理由を一文で添える。この仕事の担当が統合の段階で満たす。子作業がその一部を担う場合は、その子作業の requirement_ids にも入れてよい。
- すべての子作業が守るべき共通の制約は common に入れる。全子作業に渡される。
この仕事の要件IDは、すべて、いずれかの子作業の requirement_ids、integration、common のどれかに含めてください。
子作業の担当には、4項目、共通の制約、requirement_ids に挙げた要件の原文（参考）、この仕事の先行作業の成果物、依存先の子作業の成果物が渡されます。子作業の成果物の検証は、その子作業の完了条件と出力の範囲で行われ、要件全体を満たすかはこの仕事の統合の段階で確かめられます。"""


def decide_prompt_r(task, node, forced=None):
    """CR の判断。4つの質問と進め方の規則は CT と同じ。子作業の定義と要件の振り分けだけが異なる（計画書 §4）。"""
    lo, hi = C_CHILDREN
    return f"""{HEADER}

あなたは仕事の進め方を決める担当です。次の仕事について、下の4つの質問に "yes" か "no" で答えてください。厳密な判定は求めません。おおむね当てはまれば "yes" としてください。
- q_input（入力は明確か）: この仕事に必要な入力データと先行作業の成果物が渡されていて、何を使えばよいかを特定できるか。
- q_output（出力は明確か）: 成果物の形と項目が決まっているか。
- q_simple（変換は単純か）: 一種類の規則・計算を、入力の各項目に当てはめるだけで成果物ができるか。同じ処理を多数のデータに適用するだけなら、件数が多くても "yes" とする。途中の結果を作ってから、それを使って別の規則を当てはめる段階がある場合は "no" とする。
- q_capacity（処理上限に収まるか）: 成果物を1回の回答で出力しきれる量か。件数の多さは q_simple ではなく、この質問で扱う。
各質問には、答えの根拠を一文で添えてください。あわせて、次の2点を記録のために答えてください（進め方の決定には使いません）。
- many_items: 同じ処理を多数のデータ項目に適用する仕事か（true か false）。
- input_shortage: 渡された入力データと先行作業の成果物に、必要な情報が欠けている場合はその内容を一文で。なければ空文字。入力が足りないことと仕事が複雑なことは区別し、足りないことを q_simple の理由にしないでください。

進め方は、答えから次の規則で決まります。
- 4つとも "yes": このまま1回で実行する。children は空配列にする。
- q_capacity だけが "no": 同じ処理をデータの範囲で分ける（範囲分割）。各子作業は同じ処理を、重ならない範囲の項目に当てはめる。goal と output に担当範囲（例: 項目ID I001〜I075）を明記する。
- それ以外: 直下の子作業に分ける。
直下の子作業だけを{lo}〜{hi}件挙げてください。孫以下の細かい分解は考えないでください。各子作業は、必要なら後でその担当がさらに分けます。子作業の成果物は、後でこの仕事の担当が統合します。
子作業のidは C1, C2, ... の順にし、依存先は自分より前の子作業だけにしてください。
{R_SPLIT_RULES}{_forced_text(forced, True)}

回答形式（実行する場合、children・integration・common は空配列）:
{{"answers":{{"q_input":{{"answer":"yes","reason":"一文"}},"q_output":{{"answer":"yes","reason":"一文"}},"q_simple":{{"answer":"no","reason":"一文"}},"q_capacity":{{"answer":"yes","reason":"一文"}}}},"many_items":false,"input_shortage":"","children":[{R_CHILD_EXAMPLE}],"integration":[{{"requirement_id":"要件ID","reason":"一文"}}],"common":[]}}

===== 判断する仕事 =====
{_contract(task, node)}"""


def verify_prompt_r(task, node, output):
    """CR の子作業（完了条件を持つノード）の検証。回答形式と原因区分は V0 と同じ（計画書 §4 (4)）。"""
    integ = ("統合の段階で満たす要件が示されている場合は、それを満たしているかも確かめてください。" if node.get("integration") else "")
    return f"""{HEADER}

あなたは検証担当です。次の成果物が、この仕事の完了条件・出力の指定・共通の制約を満たしているかを確認してください。{integ}必要な値は入力データから自分で確かめてください。この仕事の責任範囲は完了条件と出力の範囲です。関係する親の要件は参考であり、要件全体を満たしているかは判定しないでください（親の作業の統合の段階で確かめます）。先行作業の成果物の値は正しいものとして扱い、その正しさは判定しないでください。
成果物は {{"result": ..., "notes": ...}} の形で包まれています。出力の指定（形式を含む）は result の中身に当てはめて判定し、包み方そのものは指摘しないでください。
回答形式: {{"pass": true, "problems": [{{"requirement_id": "K1", "cause": "内容", "detail": "具体的な誤りと正しい内容"}}]}}
problems には不合格の根拠となる具体的な誤りだけを挙げ、合格なら空配列にしてください。requirement_id には完了条件の番号（K1 など）か要件IDを書いてください。
cause は指摘ごとに次のいずれか1つにしてください。
- 入力不足: この仕事に渡された入力データ・先行作業の成果物に、完了条件を満たすのに必要な情報がない
- 粒度: 担当範囲が広すぎて、一部の項目の処理が抜けている・省略されている
- 形式: 成果物の形・項目名・型が指定と違う
- 内容: 値・判定・計算の誤り

===== 検証する仕事 =====
{_contract(task, node)}

===== 成果物 =====
{output}"""


def verify_prompt(task, node, output):
    wrapper = ("" if node["final"] else
               '\n成果物は {"result": ..., "notes": ...} の形で包まれています。成果物の指定（形式を含む）は result の中身に'
               "当てはめて判定し、包み方そのものは指摘しないでください。")
    return f"""{HEADER}

あなたは検証担当です。次の成果物が、この仕事の要件と成果物の指定を満たしているかを確認してください。必要な値は入力データから自分で確かめてください。この仕事の要件に含まれない点は判定しないでください。{wrapper}
回答形式: {{"pass": true, "problems": [{{"requirement_id": "R1", "cause": "内容", "detail": "具体的な誤りと正しい内容"}}]}}
problems には不合格の根拠となる具体的な誤りだけを挙げ、合格なら空配列にしてください。
cause は指摘ごとに次のいずれか1つにしてください。
- 入力不足: この仕事に渡された入力データ・先行作業の成果物に、要件を満たすのに必要な情報がない
- 粒度: 担当範囲が広すぎて、一部の項目の処理が抜けている・省略されている
- 形式: 成果物の形・項目名・型が指定と違う
- 内容: 値・判定・計算の誤り

===== 検証する仕事 =====
{_contract(task, node)}

===== 成果物 =====
{output}"""


def _verify(task, call, node, output, record):
    prompt = verify_prompt_r(task, node, output) if node.get("done_when") is not None else verify_prompt(task, node, output)
    value = parse_json(call("verify", prompt, node["id"]))
    ok = isinstance(value, dict) and value.get("pass") is True
    raw = value.get("problems") if isinstance(value, dict) and isinstance(value.get("problems"), list) else []
    problems = [p.get("detail", _json(p)) if isinstance(p, dict) else str(p) for p in raw]
    causes = {}
    for p in raw:  # 原因区分は記録だけに使い、再試行・再分割の指示には含めない
        cause = p.get("cause") if isinstance(p, dict) else None
        cause = cause if cause in CAUSES else "区分なし"
        causes[cause] = causes.get(cause, 0) + 1
    record["verifications"].append({"pass": ok, "parsed": value is not None, "problems": len(problems),
                                    "causes": causes})
    if not ok and not problems:
        problems = ["検証担当が不合格と判断しました（具体的な指摘なし）。" if value is not None
                    else "検証結果を読み取れませんでした。"]
    return ok, problems


def _run_and_check(task, call, node, record, produce):
    """成果物を作って検証し、不合格なら指摘付きで1回だけやり直す。"""
    output = produce(None)
    ok, problems = _verify(task, call, node, output, record)
    if not ok:
        record["retries"] += 1
        output = produce({"output": output, "problems": problems})
        ok, problems = _verify(task, call, node, output, record)
    return output, ok, problems


class Solver:
    """C の再帰。terminate（T）・pass_needed（P）・concise（S）だけが異なる。"""

    def __init__(self, task, call, trace, terminate, pass_needed, concise=False, responsibility=False):
        self.task, self.call, self.trace = task, call, trace
        self.terminate, self.pass_needed, self.concise = terminate, pass_needed, concise
        self.responsibility = responsibility  # R: 責任範囲の分離（CR）
        self.tables = {d["id"]: len(f"### {d['id']} {d['name']}\n{d['text']}\n") for d in task["data"]}

    def _checker(self, node, forced):
        allowed_inputs = [input_id(label) for label in node["inputs"]] if self.pass_needed else None

        def steps(value):
            if self.responsibility:
                return check_steps_r(value, node["req_ids"], node["data_ids"], C_CHILDREN, node.get("common_ids") or ())
            return check_steps(value.get("children"), node["req_ids"], node["data_ids"], "C", C_CHILDREN,
                               allowed_inputs)

        def check_c0(value):
            if not isinstance(value, dict) or value.get("decision") not in ("execute", "split"):
                return ["decision は execute / split のいずれかにしてください。"]
            return [] if value["decision"] == "execute" else steps(value)

        def check_t(value):
            answers = value.get("answers") if isinstance(value, dict) else None
            if not isinstance(answers, dict):
                return ["answers に4つの質問への答えを入れてください。"]
            bad = [q for q in QUESTIONS if answer_value(answers.get(q)) is None]
            if bad:
                return [f"{', '.join(bad)} の answer は \"yes\" か \"no\" にしてください。"]
            rule = t_rule({q: answer_value(answers[q]) for q in QUESTIONS})
            return [] if rule == "execute" and not forced else steps(value)

        return check_t if self.terminate else check_c0

    def decide(self, node, record, forced):
        """(decision, value) を返す。value が None なら判断を得られなかった。"""
        prompt = (decide_prompt_r(self.task, node, forced) if self.responsibility
                  else decide_prompt_t(self.task, node, forced, self.pass_needed, self.concise) if self.terminate
                  else decide_prompt(self.task, node, forced, self.pass_needed))
        value, _, repaired = _ask_structured(self.call, "decide", prompt, node["id"], self._checker(node, forced))
        record["repaired"] = record.get("repaired", False) or repaired
        if value is None:
            return None, None
        if self.terminate:
            answers = {q: answer_value(value["answers"][q]) for q in QUESTIONS}
            rule = t_rule(answers)
            record.update(questions=answers,
                          question_reasons={q: (value["answers"][q].get("reason")
                                                if isinstance(value["answers"][q], dict) else None)
                                            for q in QUESTIONS},
                          many_items=value.get("many_items"), input_shortage=value.get("input_shortage"),
                          rule=rule)
            decision = "execute" if rule == "execute" else "split"
        else:
            record.update(observations=value.get("observations"), reason=value.get("reason"),
                          rule=value["decision"])
            decision = value["decision"]
        return decision, value

    def solve(self, node, depth, forced=None, previous=None, forced_causes=None):
        record = {"id": node["id"], "depth": depth, "req_ids": list(node["req_ids"]),
                  "data_ids": list(node["data_ids"]), "decision": None, "rule": None, "split_kind": None,
                  "forced_split": bool(forced), "forced_causes": forced_causes, "fallback": None,
                  "inputs_received": [input_id(label) for label in node["inputs"]],
                  "inputs_chars": sum(len(t) for t in node["inputs"].values()),
                  "data_added": list(node.get("data_added", [])),
                  "data_added_chars": sum(self.tables[d] for d in node.get("data_added", [])),
                  "children": [], "child_input_ids": {}, "verifications": [], "retries": 0,
                  "accepted_unverified": False}
        if node.get("done_when") is not None:
            record.update(done_when=list(node["done_when"]), common_ids=list(node.get("common_ids") or []),
                          common_texts=list(node.get("common_texts") or []))
        self.trace["nodes"].append(record)
        output = self._solve(node, depth, forced, previous, record)
        record["output"] = output
        return output

    def _solve(self, node, depth, forced, previous, record):
        decision, value = "execute", None
        if depth < C_MAX_DEPTH:
            decision, value = self.decide(node, record, forced)
            if value is None:
                record["fallback"] = "invalid_decision"
                if previous is not None:  # 強制分割に失敗したら、前の成果物を未検証のまま採用する
                    record["accepted_unverified"] = True
                    return previous
                decision = "execute"
            elif forced:
                if decision != "split" and not self.terminate:
                    record["fallback"] = "forced_split_refused"
                    record["accepted_unverified"] = True
                    return previous
                decision = "split"  # 強制分割は終了条件より優先する（T でも children は検査済み）
        record["decision"] = decision
        if decision == "split":
            record["split_kind"] = ("forced" if forced else
                                    "range" if record.get("rule") == "range_split" else "normal")

        if decision == "execute":
            output, ok, problems = _run_and_check(
                self.task, self.call, node, record,
                lambda fb: self.call("execute", execute_prompt(self.task, node, fb, self.concise), node["id"]))
            if ok:
                return output
            if depth < C_MAX_DEPTH and not forced:
                record["resplit"] = True
                causes = record["verifications"][-1]["causes"]
                return self.solve(node, depth, forced=problems, previous=output, forced_causes=causes)
            record["accepted_unverified"] = True
            return output

        record["plan"] = {  # 分解の記録（評価用。指示には影響しない）
            "children": [{k: child.get(k) for k in ("id", "goal", "output", "requirement_ids", "data_ids", "depends_on",
                                                    "done_when")} for child in value["children"]],
            "integration": value.get("integration") if self.responsibility else None,
            "common": value.get("common") if self.responsibility else None}
        common_ids = list(node.get("common_ids") or [])
        common_texts = list(node.get("common_texts") or [])
        if self.responsibility:
            node["integration"] = {i["requirement_id"]: str(i.get("reason") or "") for i in value.get("integration") or []}
            for c in (c.strip() for c in value.get("common") or []):
                target = common_ids if REQ_ID.match(c) else common_texts
                if c not in target:
                    target.append(c)
        outputs, labels, produced = {}, {}, {}
        for child in value["children"]:
            cid = f"{node['id']}.{child['id']}"
            labels[child["id"]] = f"{cid}（{child['goal']}）"
            if self.pass_needed:  # P: 選ばれた先行成果物だけを渡す
                chosen = set(child.get("input_ids") or [])
                inputs = {label: text for label, text in node["inputs"].items() if input_id(label) in chosen}
                record["child_input_ids"][cid] = sorted(chosen)
            else:                 # C0・CT・CTS: 親が受け取った先行成果物をすべて引き継ぐ（QT-P02 と同じ）
                inputs = dict(node["inputs"])
            sources = {label: node["input_data"].get(label, []) for label in inputs}  # 成果物 → 作成時の入力データ
            for dep in child["depends_on"]:
                inputs[labels[dep]] = outputs[dep]
                sources[labels[dep]] = produced[dep]
            data_ids, added = list(child["data_ids"]), []
            if self.concise:      # S (2): 受け取る成果物の参照先の表を自動で加える
                wanted = set().union(*sources.values()) if sources else set()
                added = [d["id"] for d in self.task["data"] if d["id"] in wanted and d["id"] not in data_ids]
                data_ids += added
            sub = {"id": cid, "goal": child["goal"], "output": child["output"], "final": False,
                   "req_ids": child["requirement_ids"], "data_ids": data_ids, "inputs": inputs,
                   "input_data": sources, "data_added": added}
            if self.responsibility:
                sub.update(done_when=list(child["done_when"]), common_ids=common_ids, common_texts=common_texts)
            record["children"].append(cid)
            outputs[child["id"]] = self.solve(sub, depth + 1)
            produced[child["id"]] = data_ids
        labeled = {labels[k]: v for k, v in outputs.items()}
        output, ok, _ = _run_and_check(
            self.task, self.call, node, record,
            lambda fb: self.call("integrate", integrate_prompt(self.task, node, labeled, self.concise)
                                 + (_feedback(fb) if fb else ""), node["id"]))
        record["accepted_unverified"] = not ok
        return output


def _feedback(fb):
    return ("\n\n===== 前回の統合結果と検証での指摘 =====\n" + fb["output"] + "\n指摘:\n"
            + "\n".join(f"- {p}" for p in fb["problems"])
            + "\n指摘が正しいか入力データで確かめ、必要な修正をした成果物を返してください。")


def _method_c(terminate, pass_needed, concise, responsibility=False):
    def method(task, call, trace):
        return Solver(task, call, trace, terminate, pass_needed, concise, responsibility).solve(_root(task), 0)
    return method


METHODS = {"A": method_a, **{name: _method_c(*flags) for name, flags in CONDITIONS.items()}}


def run_method(name, task, call, result=None):
    """方式を1回実行する。呼び出し上限に達した場合は最終成果物なしで終える。
    result を渡すと、外側の例外で中断しても途中までの trace が残る。"""
    counter = Counter(call, LIMITS[name])
    result = result if result is not None else {}
    result.update(final_text=None, trace={"nodes": []}, failure=None)
    try:
        result["final_text"] = METHODS[name](task, counter, result["trace"])
    except CallLimit as exc:
        result["failure"] = f"call_limit:{exc}"
    result["calls"] = counter.used
    return result


def tree_stats(trace):
    nodes = (trace or {}).get("nodes") or []
    depths = [n.get("depth", 0) for n in nodes]
    kinds = [n.get("split_kind") for n in nodes if n.get("decision") == "split"]
    return {"nodes": len({n["id"] for n in nodes}), "max_depth": max(depths, default=0),
            "splits": len(kinds), "range_splits": kinds.count("range"), "forced_splits": kinds.count("forced"),
            "normal_splits": kinds.count("normal"),
            "executes": sum(n.get("decision") == "execute" for n in nodes),
            "retries": sum(n.get("retries", 0) for n in nodes),
            "unverified": sum(bool(n.get("accepted_unverified")) for n in nodes),
            "repaired_decisions": sum(bool(n.get("repaired")) for n in nodes),
            "invalid_decisions": sum(n.get("fallback") == "invalid_decision" for n in nodes)}


def question_stats(trace):
    """T の4つの質問の回答と判断の集計（計画書 §5、H12）。"""
    nodes = [n for n in (trace or {}).get("nodes") or [] if n.get("questions")]
    no_counts = {q: sum(not n["questions"][q] for n in nodes) for q in QUESTIONS}
    many = [n for n in nodes if n.get("many_items") is True and n["questions"]["q_simple"]]
    executed_many = [n for n in many if n.get("decision") == "execute"]
    return {"answered_nodes": len(nodes), "no_counts": no_counts,
            "rules": _count(n.get("rule") for n in nodes),
            "input_shortage_notes": sum(bool((n.get("input_shortage") or "").strip()) for n in nodes),
            "many_items_simple": len(many),
            "many_items_simple_executed": len(executed_many),
            "many_items_simple_executed_passed": sum(
                any(v["pass"] for v in n.get("verifications", [])) for n in executed_many),
            "many_items_simple_range_split": sum(n.get("rule") == "range_split" for n in many)}


def handover_stats(trace):
    """子作業に渡した先行成果物の件数と文字数、自動で加えた表の件数と文字数（計画書 §6）。"""
    nodes = [n for n in (trace or {}).get("nodes") or [] if n.get("id") != "N"]
    counts = [len(n.get("inputs_received") or []) for n in nodes]
    chars = [n.get("inputs_chars") or 0 for n in nodes]
    outputs = [len(n["output"]) for n in nodes if isinstance(n.get("output"), str)]
    return {"child_nodes": len(nodes), "inputs_total": sum(counts), "inputs_max": max(counts, default=0),
            "inputs_chars_total": sum(chars), "inputs_chars_max": max(chars, default=0),
            "child_output_chars_total": sum(outputs), "child_output_chars_max": max(outputs, default=0),
            "data_added_nodes": sum(bool(n.get("data_added")) for n in nodes),
            "data_added_tables": sum(len(n.get("data_added") or []) for n in nodes),
            "data_added_chars": sum(n.get("data_added_chars") or 0 for n in nodes)}


def cause_stats(trace):
    causes = {}
    for n in (trace or {}).get("nodes") or []:
        for v in n.get("verifications", []):
            for cause, k in v.get("causes", {}).items():
                causes[cause] = causes.get(cause, 0) + k
    return causes


def _count(values):
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out
