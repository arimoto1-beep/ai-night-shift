"""予備実験 QT-P02 の3条件（A・C0・C1）。モデル呼び出しは call(role, prompt, node) として外から渡す。

このモジュールは題材の公開部分だけを受け取り、正解・採点規則を参照しない。
QT-P01 の methods.py からの変更は次のとおり（B は今回使わないため除いた）。
  共通の変更1: 子の成果物の形式指定を result の中身として扱うことを、実行・検証の指示に明記する。
  共通の変更2: 検証担当に、指摘ごとの原因区分（入力不足・粒度・形式・内容）を付けさせる。記録するだけ。
  C1 だけの変更: 判断の選択肢に need_input を加え、Python が上位の範囲から入力を補う。
"""

import json

from design import parse_json, render_request

HEADER = ("あなたは架空の業務の仕事を担当するAIです。ツール、ファイル、外部の情報は使えません。"
          "このメッセージにある情報だけを使ってください。"
          "回答はJSONオブジェクト1つだけとし、Markdownのコードブロックや前後の文章を付けないでください。")

LIMITS = {"A": 1, "C0": 60, "C1": 60}  # 1実行あたりの呼び出し上限（形式修復・再試行を含む）
C_MAX_DEPTH = 3       # ルートを深さ0とする。深さ3のノードは判断を呼ばずに実行する。
C_CHILDREN = (2, 5)   # 直下の子の件数
CAUSES = ("入力不足", "粒度", "形式", "内容")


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


# ---------------------------------------------------------------- 子作業の検査（Python）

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
    # 共通の変更1: 成果物の形式指定は result の中身に当てはめる
    return ('回答形式: {"result": <この仕事の成果物>, "notes": "前提や未確定な点があれば短く。なければ空文字"}\n'
            "「成果物」に形式の指定がある場合は、その形式の値を result の中に入れてください。"
            "result と notes で包むこと自体は指定どおりの形式です。")


def _root(task):
    return {"id": "N", "goal": task["purpose"], "output": task["output_spec"], "final": True,
            "req_ids": [r["id"] for r in task["requirements"]], "data_ids": [d["id"] for d in task["data"]],
            "inputs": {}}


# ---------------------------------------------------------------- A 通常方式

def method_a(task, call, trace):
    trace["nodes"].append({"id": "N", "depth": 0, "decision": "direct"})
    return call("direct", f"{HEADER}\n\n{render_request(task)}", "N")


# ---------------------------------------------------------------- C クイック思考方式（C0・C1）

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


def decide_prompt(task, node, forced=None, requestable=None):
    """requestable は C1 で入力不足を要求できる出所の一覧 [(ID, 説明)]。C0 と強制分割では None。"""
    lo, hi = C_CHILDREN
    force = ""
    if forced:
        force = ("\n\nこの仕事は1回の実行では検証に2回不合格でした。指摘:\n" + "\n".join(f"- {p}" for p in forced)
                 + '\ndecision は "split" とし、直下の子作業に分けてください。')
    need, choices, form = "", '"execute" か "split"', ""
    if requestable:
        need = ("\n\n入力の確認: このまま実行するにも子作業に分けるにも、この仕事に渡された入力データと先行作業の成果物"
                "だけでは必要な情報が足りない場合は、decision を \"need_input\" とし、missing に不足している情報の出所を"
                "挙げてください。出所は次の一覧のIDから選んでください。足りている場合は need_input を使わないでください。\n"
                + "\n".join(f"- {sid}: {desc}" for sid, desc in requestable))
        choices = '"execute"、"split"、"need_input" のいずれか'
        form = ('\nneed_input の場合（childrenは空配列）:\n'
                '{"observations":{"parts":true,"stages":true,"volume":false},"decision":"need_input",'
                '"reason":"一文","missing":[{"source":"D4","reason":"何のために必要か"}],"children":[]}')
    return f"""{HEADER}

あなたは仕事の進め方を決める担当です。次の仕事を、このまま1回の呼び出しで実行するか、直下の子作業に分けるかを決めてください。decision は {choices} です。
「成功しそうか」という見込みではなく、次の観察できる観点で判断してください。
- parts: 成果物が、互いに独立して作れる複数の部分からなるか
- stages: 途中の結果を作ってから、それを使って次の結果を作る段階があるか
- volume: 一度に照合・計算する項目が多く、見落としが起きやすい量か
分ける場合は、直下の子作業だけを{lo}〜{hi}件挙げてください。孫以下の細かい分解は考えないでください。各子作業は、必要なら後でその担当がさらに分けます。子作業の成果物は、後でこの仕事の担当が統合します。
子作業のidは C1, C2, ... の順にし、依存先は自分より前の子作業だけにしてください。この仕事の要件IDは、すべていずれかの子作業に含めてください。子作業の担当には、指定した入力データと要件の原文、この仕事の先行作業の成果物、依存先の子作業の成果物が渡されます。{need}{force}

回答形式（executeの場合、childrenは空配列）:
{{"observations":{{"parts":true,"stages":true,"volume":false}},"decision":"split","reason":"一文","children":[{{"id":"C1","goal":"子作業の目的","requirement_ids":["R1"],"data_ids":["D1"],"depends_on":[],"output":"成果物の内容と形式"}}]}}{form}

===== 判断する仕事 =====
{_contract(task, node)}"""


def verify_prompt(task, node, output):
    wrapper = ("" if node["final"] else
               # 共通の変更1: 包み方を指摘しない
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
    value = parse_json(call("verify", verify_prompt(task, node, output), node["id"]))
    ok = isinstance(value, dict) and value.get("pass") is True
    raw = value.get("problems") if isinstance(value, dict) and isinstance(value.get("problems"), list) else []
    problems = [p.get("detail", _json(p)) if isinstance(p, dict) else str(p) for p in raw]
    causes = {}
    for p in raw:  # 共通の変更2: 原因区分は記録だけに使い、再試行・再分割の指示には含めない
        cause = p.get("cause") if isinstance(p, dict) else None
        cause = cause if cause in CAUSES else "区分なし"
        causes[cause] = causes.get(cause, 0) + 1
    record["verifications"].append({"pass": ok, "parsed": value is not None, "problems": len(problems),
                                    "causes": causes})
    if not ok and not problems:
        problems = ["検証担当が不合格と判断しました（具体的な指摘なし）。" if value is not None
                    else "検証結果を読み取れませんでした。"]
    return ok, problems


def _decide_checker(node, allow_need):
    def check(value):
        allowed = ("execute", "split", "need_input") if allow_need else ("execute", "split")
        if not isinstance(value, dict) or value.get("decision") not in allowed:
            return [f"decision は {' / '.join(allowed)} のいずれかにしてください。"]
        if value["decision"] == "execute":
            return []
        if value["decision"] == "need_input":
            missing = value.get("missing")
            if (not isinstance(missing, list) or not missing
                    or not all(isinstance(m, dict) and isinstance(m.get("source"), str) for m in missing)):
                return ['need_input の場合は missing を {"source": "ID", "reason": "..."} の空でない配列にしてください。']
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


class Solver:
    """C0・C1 の再帰。C1 は need_input の経路だけが異なる。"""

    def __init__(self, task, call, trace, need_input):
        self.task, self.call, self.trace, self.need_input = task, call, trace, need_input
        self.data_names = {d["id"]: d["name"] for d in task["data"]}

    def requestable(self, node, ctx):
        """C1 で要求できる出所: この仕事にない入力データと、完了済みで未受領の兄弟・祖先の兄弟の成果物。"""
        items = [(d, f"入力データ「{self.data_names[d]}」") for d in self.data_names if d not in node["data_ids"]]
        items += [(oid, f"完了済みの作業「{goal}」の成果物") for oid, (goal, _) in ctx["done"].items()
                  if ctx["labels"][oid] not in node["inputs"]]
        return items

    def supplement(self, node, missing, ctx):
        """要求された出所を上位の範囲から補う。データは祖先のどこかにある（ルートは全データを持つ）。"""
        resolved, unresolved = [], []
        for item in missing:
            sid = item.get("source", "").strip()
            if sid in self.data_names:
                if sid in node["data_ids"]:
                    unresolved.append({"source": sid, "why": "already_given"})
                    continue
                level = next(i for i, scope in enumerate(reversed(ctx["scopes"])) if sid in scope)
                node["data_ids"] = [d for d in self.data_names if d in node["data_ids"] or d == sid]
                resolved.append({"source": sid, "kind": "data",
                                 "found_at": "parent" if level == 0 else "root" if level == len(ctx["scopes"]) - 1
                                 else f"ancestor+{level}"})
            elif sid in ctx["done"]:
                label = ctx["labels"][sid]
                if label in node["inputs"]:
                    unresolved.append({"source": sid, "why": "already_given"})
                    continue
                node["inputs"][label] = ctx["done"][sid][1]
                resolved.append({"source": sid, "kind": "output", "found_at": "completed_work"})
            elif sid in ctx["pending"]:
                unresolved.append({"source": sid, "why": "later_sibling"})
            else:
                unresolved.append({"source": sid, "why": "unknown_source"})
        return resolved, unresolved

    def decide(self, node, record, ctx, forced):
        requestable = self.requestable(node, ctx) if self.need_input and not forced else None
        value, errors, repaired = _ask_structured(
            self.call, "decide", decide_prompt(self.task, node, forced, requestable), node["id"],
            _decide_checker(node, bool(requestable)))
        record["repaired"] = record.get("repaired", False) or repaired
        if value is None or value["decision"] != "need_input":
            return value
        event = {"requested": [m.get("source") for m in value["missing"]], "reason": value.get("reason"),
                 "requestable": [i for i, _ in requestable]}
        event["resolved"], event["unresolved"] = self.supplement(node, value["missing"], ctx)
        record["need_input"] = event
        if not event["resolved"]:
            event["outcome"] = "unresolved_execute"   # 補えなければ理由を記録して実行する
            return {"decision": "execute", "observations": value.get("observations"), "reason": value.get("reason")}
        # 補充は1ノード1回まで。補充後に判断をやり直す。
        requestable = self.requestable(node, ctx)
        again, errors, repaired = _ask_structured(
            self.call, "decide", decide_prompt(self.task, node, None, requestable), node["id"],
            _decide_checker(node, bool(requestable)))
        record["repaired"] = record["repaired"] or repaired
        if again is not None and again["decision"] == "need_input":
            event["outcome"] = "repeat_request_execute"
            event["repeat_requested"] = [m.get("source") for m in again["missing"]]
            return {"decision": "execute", "observations": again.get("observations"), "reason": again.get("reason")}
        event["outcome"] = "supplemented"
        return again

    def solve(self, node, depth, ctx, forced=None, previous=None, forced_causes=None):
        record = {"id": node["id"], "depth": depth, "req_ids": list(node["req_ids"]),
                  "data_ids_given": list(node["data_ids"]), "decision": None, "observations": None,
                  "reason": None, "forced_split": bool(forced), "forced_causes": forced_causes, "fallback": None,
                  "children": [], "verifications": [], "retries": 0, "accepted_unverified": False}
        self.trace["nodes"].append(record)
        output = self._solve(node, depth, ctx, forced, previous, record)
        record["data_ids_final"] = list(node["data_ids"])
        record["inputs_final"] = list(node["inputs"])
        record["output"] = output
        return output

    def _solve(self, node, depth, ctx, forced, previous, record):
        decision, value = "execute", None
        if depth < C_MAX_DEPTH:
            value = self.decide(node, record, ctx, forced)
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
                self.task, self.call, node, record,
                lambda fb: self.call("execute", execute_prompt(self.task, node, fb), node["id"]))
            if ok:
                return output
            if depth < C_MAX_DEPTH and not forced:
                record["resplit"] = True
                causes = record["verifications"][-1]["causes"]
                return self.solve(node, depth, ctx, forced=problems, previous=output, forced_causes=causes)
            record["accepted_unverified"] = True
            return output

        outputs, labels = {}, {}
        for child in value["children"]:
            cid = f"{node['id']}.{child['id']}"
            labels[child["id"]] = f"{cid}（{child['goal']}）"
            inputs = dict(node["inputs"])
            for dep in child["depends_on"]:
                inputs[labels[dep]] = outputs[dep]
            sub = {"id": cid, "goal": child["goal"], "output": child["output"], "final": False,
                   "req_ids": child["requirement_ids"], "data_ids": child["data_ids"], "inputs": inputs}
            record["children"].append(cid)
            done = dict(ctx["done"])
            done.update({f"{node['id']}.{k}": (c["goal"], outputs[k]) for c in value["children"]
                         for k in [c["id"]] if k in outputs})
            child_ctx = {"scopes": ctx["scopes"] + [list(node["data_ids"])], "done": done,
                         "labels": {**ctx["labels"], **{f"{node['id']}.{k}": v for k, v in labels.items()}},
                         "pending": {f"{node['id']}.{c['id']}" for c in value["children"]
                                     if c["id"] not in outputs and c["id"] != child["id"]}}
            outputs[child["id"]] = self.solve(sub, depth + 1, child_ctx)
        labeled = {labels[k]: v for k, v in outputs.items()}
        output, ok, _ = _run_and_check(
            self.task, self.call, node, record,
            lambda fb: self.call("integrate", integrate_prompt(self.task, node, labeled)
                                 + (_feedback(fb) if fb else ""), node["id"]))
        record["accepted_unverified"] = not ok
        return output


def _feedback(fb):
    return ("\n\n===== 前回の統合結果と検証での指摘 =====\n" + fb["output"] + "\n指摘:\n"
            + "\n".join(f"- {p}" for p in fb["problems"])
            + "\n指摘が正しいか入力データで確かめ、必要な修正をした成果物を返してください。")


def _method_c(need_input):
    def method(task, call, trace):
        root = _root(task)
        ctx = {"scopes": [], "done": {}, "labels": {}, "pending": set()}
        return Solver(task, call, trace, need_input).solve(root, 0, ctx)
    return method


METHODS = {"A": method_a, "C0": _method_c(False), "C1": _method_c(True)}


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
    return {"nodes": len({n["id"] for n in nodes}), "max_depth": max(depths, default=0),
            "splits": sum(n.get("decision") == "split" for n in nodes),
            "forced_splits": sum(bool(n.get("forced_split")) for n in nodes),
            "retries": sum(n.get("retries", 0) for n in nodes),
            "unverified": sum(bool(n.get("accepted_unverified")) for n in nodes)}


def need_input_stats(trace):
    """入力不足の指標。定義は計画書 §6 による。"""
    nodes = (trace or {}).get("nodes") or []
    events = [n["need_input"] for n in nodes if n.get("need_input")]
    causes = {}
    for n in nodes:
        for v in n.get("verifications", []):
            for cause, k in v.get("causes", {}).items():
                causes[cause] = causes.get(cause, 0) + k
    supplemented = [n for n in nodes if (n.get("need_input") or {}).get("resolved")]
    success = sum(n["need_input"].get("outcome") == "supplemented"
                  and not any(v.get("causes", {}).get("入力不足") for v in _node_verifications(nodes, n["id"]))
                  for n in supplemented)
    return {
        "verify_input_shortage_problems": causes.get("入力不足", 0),
        "verify_failures_with_input_shortage": sum(
            1 for n in nodes for v in n.get("verifications", []) if not v["pass"] and v.get("causes", {}).get("入力不足")),
        "problem_causes": causes,
        "need_input_requests": len(events),
        "requested_items": sum(len(e["requested"]) for e in events),
        "resolved_items": sum(len(e["resolved"]) for e in events),
        "unresolved_items": sum(len(e["unresolved"]) for e in events),
        "unresolved_reasons": _count(u["why"] for e in events for u in e["unresolved"]),
        "outcomes": _count(e.get("outcome") for e in events),
        "supplement_success": success,
        "supplement_failure": len(supplemented) - success,
        "forced_splits": sum(bool(n.get("forced_split")) for n in nodes),
        "forced_splits_after_input_shortage": sum(
            bool(n.get("forced_split")) and bool((n.get("forced_causes") or {}).get("入力不足")) for n in nodes),
        "unverified": sum(bool(n.get("accepted_unverified")) for n in nodes),
    }


def _node_verifications(nodes, node_id):
    return [v for n in nodes if n["id"] == node_id for v in n.get("verifications", [])]


def _count(values):
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out
