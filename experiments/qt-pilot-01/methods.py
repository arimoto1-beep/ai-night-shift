"""予備実験 QT-P01 の3方式。モデル呼び出しは call(role, prompt, node) として外から渡す。

このモジュールは題材の公開部分（design.public）だけを受け取り、正解・採点規則を参照しない。
"""

import json

from design import parse_json, render_request

HEADER = ("あなたは架空の業務の仕事を担当するAIです。ツール、ファイル、外部の情報は使えません。"
          "このメッセージにある情報だけを使ってください。"
          "回答はJSONオブジェクト1つだけとし、Markdownのコードブロックや前後の文章を付けないでください。")

LIMITS = {"A": 1, "B": 13, "C": 60}  # 1実行あたりの呼び出し上限（形式修復・再試行を含む）
B_MAX_STEPS = 10
C_MAX_DEPTH = 3       # ルートを深さ0とする。深さ3のノードは判断を呼ばずに実行する。
C_CHILDREN = (2, 5)   # 直下の子の件数


class CallLimit(Exception):
    """1実行の呼び出し上限に達した。"""


class Rejected(Exception):
    """分解案が形式修復後も受理できなかった。"""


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


# ---------------------------------------------------------------- 計画・子作業の検査（Python）

def check_steps(steps, req_ids, data_ids, prefix, count):
    """分解案の構造を検査し、問題点の一覧を返す。空なら受理。"""
    if not isinstance(steps, list):
        return ["作業の一覧が配列ではありません。"]
    errors = []
    if not count[0] <= len(steps) <= count[1]:
        errors.append(f"作業の件数は{count[0]}〜{count[1]}件にしてください（現在{len(steps)}件）。")
    seen, covered = [], set()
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
        for key, allowed in (("requirement_ids", req_ids), ("data_ids", data_ids), ("depends_on", seen)):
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

def _contract(task, node):
    lines = []
    if node["id"] != "N":
        lines += ["## 全体の仕事の目的", task["purpose"], ""]
    lines += ["## この仕事", f"目的: {node['goal']}", f"成果物: {node['output']}", "",
              render_request(task, node["data_ids"], node["req_ids"], with_output=False).split("\n", 2)[2]]
    if node["inputs"]:
        lines += ["", "## 先行作業の成果物"]
        for label, text in node["inputs"].items():
            lines += [f"### {label}", text]
    return "\n".join(lines)


def _answer_format(node):
    if node["final"]:
        return "回答は「成果物」に指定された形式のJSONオブジェクトだけにしてください。"
    return '回答形式: {"result": <この仕事の成果物>, "notes": "前提や未確定な点があれば短く。なければ空文字"}'


def _root(task):
    return {"id": "N", "goal": task["purpose"], "output": task["output_spec"], "final": True,
            "req_ids": [r["id"] for r in task["requirements"]], "data_ids": [d["id"] for d in task["data"]],
            "inputs": {}}


# ---------------------------------------------------------------- A 通常方式

def method_a(task, call, trace):
    trace["nodes"].append({"id": "N", "depth": 0, "decision": "direct"})
    return call("direct", f"{HEADER}\n\n{render_request(task)}", "N")


# ---------------------------------------------------------------- B 一括分解方式

def plan_prompt(task):
    return f"""{HEADER}

次の仕事に取りかかる前に、仕事全体を最後まで細かく分解した作業計画を作ってください。
計画の各作業は、別のAIがそれぞれ1回の呼び出しで実行します。各作業の担当には、その作業で指定した入力データと要件の原文、依存する先行作業の成果物だけが渡されます。全作業の完了後、別の呼び出しで元の仕事全体と全作業の成果物から最終成果物を作ります。
- 各作業は、1回で確実に実行できる小さな単位にしてください。
- 作業は{B_MAX_STEPS}件以内とし、idは W1, W2, ... の順にしてください。依存先は自分より前の作業だけにしてください。
- すべての要件IDが、少なくとも一つの作業の requirement_ids に含まれるようにしてください。
- 最終成果物を組み立てるだけの作業は不要です。

回答形式:
{{"steps":[{{"id":"W1","goal":"作業の目的","requirement_ids":["R1"],"data_ids":["D1"],"depends_on":[],"output":"成果物の内容と形式"}}]}}

===== 仕事 =====
{render_request(task)}"""


def execute_prompt(task, node, feedback=None):
    intro = ("次の仕事を実行してください。" if node["id"] == "N"
             else "あなたは大きな仕事の一部を担当します。次の担当分を実行してください。")
    text = f"{HEADER}\n\n{intro}\n\n{_contract(task, node)}\n\n{_answer_format(node)}"
    if feedback:
        text += ("\n\n===== 前回の成果物と検証での指摘 =====\n" + feedback["output"] + "\n指摘:\n"
                 + "\n".join(f"- {p}" for p in feedback["problems"])
                 + "\n指摘が正しいか入力データで確かめ、必要な修正をした成果物を返してください。")
    return text


def integrate_prompt(task, node, outputs):
    parts = "\n\n".join(f"### {label}\n{text}" for label, text in outputs.items())
    return (f"{HEADER}\n\n次の仕事は、複数の作業に分けて進めました。各作業の成果物を統合し、この仕事の成果物を作ってください。"
            "成果物に誤りや不足があれば、入力データと要件に基づいて修正してください。\n\n"
            f"{_contract(task, node)}\n\n## 分担した作業の成果物\n{parts}\n\n{_answer_format(node)}")


def method_b(task, call, trace):
    root = _root(task)
    head = {"id": "N", "depth": 0, "decision": "plan", "children": []}
    trace["nodes"].append(head)
    checker = lambda v: check_steps(v.get("steps") if isinstance(v, dict) else None,
                                    root["req_ids"], root["data_ids"], "W", (1, B_MAX_STEPS))
    plan, errors, repaired = _ask_structured(call, "plan", plan_prompt(task), "N", checker)
    trace["plan"] = {"accepted": plan is not None, "errors": errors, "repaired": repaired}
    if plan is None:
        raise Rejected("plan_rejected")
    outputs = {}
    for step in plan["steps"]:
        node = {"id": f"N.{step['id']}", "goal": step["goal"], "output": step["output"], "final": False,
                "req_ids": step["requirement_ids"], "data_ids": step["data_ids"],
                "inputs": {f"{d}（{_goal(plan, d)}）": outputs[d] for d in step["depends_on"]}}
        head["children"].append(node["id"])
        outputs[step["id"]] = call("execute", execute_prompt(task, node), node["id"])
        trace["nodes"].append({"id": node["id"], "depth": 1, "decision": "execute",
                               "req_ids": node["req_ids"], "depends_on": step["depends_on"]})
    labeled = {f"{k}（{_goal(plan, k)}）": v for k, v in outputs.items()}
    return call("integrate", integrate_prompt(task, root, labeled), "N")


def _goal(plan, step_id):
    return next(s["goal"] for s in plan["steps"] if s["id"] == step_id)


# ---------------------------------------------------------------- C クイック思考方式

def decide_prompt(task, node, forced=None):
    lo, hi = C_CHILDREN
    force = ""
    if forced:
        force = ("\n\nこの仕事は1回の実行では検証に2回不合格でした。指摘:\n" + "\n".join(f"- {p}" for p in forced)
                 + '\ndecision は "split" とし、直下の子作業に分けてください。')
    return f"""{HEADER}

あなたは仕事の進め方を決める担当です。次の仕事を、このまま1回の呼び出しで実行するか、直下の子作業に分けるかを決めてください。
「成功しそうか」という見込みではなく、次の観察できる観点で判断してください。
- parts: 成果物が、互いに独立して作れる複数の部分からなるか
- stages: 途中の結果を作ってから、それを使って次の結果を作る段階があるか
- volume: 一度に照合・計算する項目が多く、見落としが起きやすい量か
分ける場合は、直下の子作業だけを{lo}〜{hi}件挙げてください。孫以下の細かい分解は考えないでください。各子作業は、必要なら後でその担当がさらに分けます。子作業の成果物は、後でこの仕事の担当が統合します。
子作業のidは C1, C2, ... の順にし、依存先は自分より前の子作業だけにしてください。この仕事の要件IDは、すべていずれかの子作業に含めてください。子作業の担当には、指定した入力データと要件の原文、この仕事の先行作業の成果物、依存先の子作業の成果物が渡されます。{force}

回答形式（executeの場合、childrenは空配列）:
{{"observations":{{"parts":true,"stages":true,"volume":false}},"decision":"split","reason":"一文","children":[{{"id":"C1","goal":"子作業の目的","requirement_ids":["R1"],"data_ids":["D1"],"depends_on":[],"output":"成果物の内容と形式"}}]}}

===== 判断する仕事 =====
{_contract(task, node)}"""


def verify_prompt(task, node, output):
    return f"""{HEADER}

あなたは検証担当です。次の成果物が、この仕事の要件と成果物の指定を満たしているかを確認してください。必要な値は入力データから自分で確かめてください。この仕事の要件に含まれない点は判定しないでください。
回答形式: {{"pass": true, "problems": [{{"requirement_id": "R1", "detail": "具体的な誤りと正しい内容"}}]}}
problems には不合格の根拠となる具体的な誤りだけを挙げ、合格なら空配列にしてください。

===== 検証する仕事 =====
{_contract(task, node)}

===== 成果物 =====
{output}"""


def _verify(task, call, node, output, record):
    value = parse_json(call("verify", verify_prompt(task, node, output), node["id"]))
    ok = isinstance(value, dict) and value.get("pass") is True
    problems = value.get("problems") if isinstance(value, dict) and isinstance(value.get("problems"), list) else []
    problems = [p.get("detail", _json(p)) if isinstance(p, dict) else str(p) for p in problems]
    record["verifications"].append({"pass": ok, "parsed": value is not None, "problems": len(problems)})
    if not ok and not problems:
        problems = ["検証担当が不合格と判断しました（具体的な指摘なし）。" if value is not None
                    else "検証結果を読み取れませんでした。"]
    return ok, problems


def _decide_checker(node):
    def check(value):
        if not isinstance(value, dict) or value.get("decision") not in ("execute", "split"):
            return ['decision は "execute" か "split" にしてください。']
        if value["decision"] == "execute":
            return []
        return check_steps(value.get("children"), node["req_ids"], node["data_ids"], "C", C_CHILDREN)
    return check


def _run_and_check(task, call, node, record, produce):
    """成果物を作って検証し、不合格なら指摘付きで1回だけやり直す。"""
    output = produce(None)
    ok, problems = _verify(task, call, node, output, record)
    if not ok:
        record["retries"] += 1
        output = produce({"output": output, "problems": problems})
        ok, problems = _verify(task, call, node, output, record)
    return output, ok, problems


def solve(task, call, node, depth, trace, forced=None, previous=None):
    record = {"id": node["id"], "depth": depth, "req_ids": node["req_ids"], "decision": None,
              "observations": None, "reason": None, "forced_split": bool(forced), "fallback": None,
              "children": [], "verifications": [], "retries": 0, "accepted_unverified": False}
    trace["nodes"].append(record)
    decision = "execute"
    if depth < C_MAX_DEPTH:
        value, errors, repaired = _ask_structured(call, "decide", decide_prompt(task, node, forced),
                                                  node["id"], _decide_checker(node))
        record["repaired"] = repaired
        if value is None:
            record["fallback"] = "invalid_decision"
            if previous is not None:  # 強制分割に失敗したら、前の成果物を未検証のまま採用する
                record["accepted_unverified"] = True
                return previous
        else:
            decision = "split" if forced else value["decision"]
            record.update(observations=value.get("observations"), reason=value.get("reason"))
            if forced and value["decision"] != "split":
                record["fallback"] = "forced_split_refused"
                record["accepted_unverified"] = True
                return previous
    record["decision"] = decision

    if decision == "execute":
        output, ok, problems = _run_and_check(
            task, call, node, record,
            lambda fb: call("execute", execute_prompt(task, node, fb), node["id"]))
        if ok:
            return output
        if depth < C_MAX_DEPTH and not forced:
            record["resplit"] = True
            return solve(task, call, node, depth, trace, forced=problems, previous=output)
        record["accepted_unverified"] = True
        return output

    outputs = {}
    for child in value["children"]:
        cid = f"{node['id']}.{child['id']}"
        inputs = dict(node["inputs"])
        for dep in child["depends_on"]:
            inputs[f"{node['id']}.{dep}（{_child_goal(value, dep)}）"] = outputs[dep]
        sub = {"id": cid, "goal": child["goal"], "output": child["output"], "final": False,
               "req_ids": child["requirement_ids"], "data_ids": child["data_ids"], "inputs": inputs}
        record["children"].append(cid)
        outputs[child["id"]] = solve(task, call, sub, depth + 1, trace)
    labeled = {f"{node['id']}.{k}（{_child_goal(value, k)}）": v for k, v in outputs.items()}
    output, ok, _ = _run_and_check(
        task, call, node, record,
        lambda fb: call("integrate", integrate_prompt(task, node, labeled)
                        + (_feedback(fb) if fb else ""), node["id"]))
    record["accepted_unverified"] = not ok
    return output


def _child_goal(value, child_id):
    return next(c["goal"] for c in value["children"] if c["id"] == child_id)


def _feedback(fb):
    return ("\n\n===== 前回の統合結果と検証での指摘 =====\n" + fb["output"] + "\n指摘:\n"
            + "\n".join(f"- {p}" for p in fb["problems"])
            + "\n指摘が正しいか入力データで確かめ、必要な修正をした成果物を返してください。")


def method_c(task, call, trace):
    return solve(task, call, _root(task), 0, trace)


METHODS = {"A": method_a, "B": method_b, "C": method_c}


def run_method(name, task, call):
    """方式を1回実行する。呼び出し上限に達した場合は最終成果物なしで終える。"""
    counter = Counter(call, LIMITS[name])
    result = {"final_text": None, "trace": {"nodes": []}, "failure": None}
    try:
        result["final_text"] = METHODS[name](task, counter, result["trace"])
    except CallLimit as exc:
        result["failure"] = f"call_limit:{exc}"
    except Rejected as exc:
        result["failure"] = str(exc)
    result["calls"] = counter.used
    return result


def tree_stats(trace):
    nodes = (trace or {}).get("nodes") or []
    depths = [n.get("depth", 0) for n in nodes]
    return {"nodes": len({n["id"] for n in nodes}), "max_depth": max(depths, default=0),
            "splits": sum(n.get("decision") in ("split", "plan") for n in nodes),
            "forced_splits": sum(bool(n.get("forced_split")) for n in nodes),
            "retries": sum(n.get("retries", 0) for n in nodes),
            "unverified": sum(bool(n.get("accepted_unverified")) for n in nodes)}

