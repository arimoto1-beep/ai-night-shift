"""AI サービスのインタフェース（最小）と、試験用の Fake。実 AI のアダプタは S2 では未接続（未承認）。"""
from dataclasses import dataclass, field


@dataclass
class Request:
    profile: str
    purpose: str          # "organize" | "audit"
    prompt: str
    context: dict = field(default_factory=dict)   # Fake 用の構造化入力（実 AI は prompt だけを使う）
    tools: tuple = ()      # S2 の text_only：ツールなし


@dataclass
class Result:
    status: str            # ok | limit | auth | error | safety
    text: str = ""
    usage: dict = field(default_factory=lambda: {"input_tokens": "unknown", "output_tokens": "unknown"})
    model: str = "unknown"
    stop_reason: str = "unknown"
    note: str = ""
    evidence: dict = field(default_factory=dict)   # 起動時の確認の証跡（認証情報・本文を含まない）。実 AI のアダプタだけが付ける
    quota: dict = None     # 利用枠の信号（S6-1）：応答のストリームから取れた値だけ。取れなければ None（0 や「余裕あり」として扱わない）
    basis: str = ""        # status が limit のときの根拠の種類：signal_rejected（利用枠の信号が拒否）／text_match（応答の文言に語を含む）／空（記録なし）。断定の強さを区別する


class FakeAdapter:
    """決まった応答を返す。開発・試験で AI を呼ばない。responses は文字列／Result／関数(req)->str|Result の列。"""
    name = "fake"

    def __init__(self, responses=()):
        self.responses = list(responses)
        self.calls = []

    def preflight(self):
        return {"auth": "fake", "extra_billing_risk": False, "quota_signal": "unknown"}

    def invoke(self, req):
        self.calls.append(req)
        if not self.responses:
            return Result("error", "", stop_reason="no scripted response")
        r = self.responses.pop(0)
        if callable(r):
            r = r(req)
        return r if isinstance(r, Result) else Result("ok", r, model="fake")


class RuleFake:
    """決定的な簡易 Fake（`ans plan --fake`）：1件の原文＝1つの Item、すべての断片を要求にする。意味の理解はしない。"""
    name = "fake"

    def preflight(self):
        return {"auth": "fake", "extra_billing_risk": False, "quota_signal": "unknown"}

    def invoke(self, req):
        import json
        if req.purpose == "fix":
            import re
            ids = list(req.context.get("hint", [])) + re.findall(r"T\d{3}", req.context["text"].upper())
            txt = req.context["text"]
            if ids and re.search(r"必要ない|いらない|不要", txt):
                ops = [{"op": "cancel", "item": ids[0], "reason": txt}]
            elif ids and re.search(r"先に", txt):
                ops = [{"op": "move", "item": ids[0], "where": "top"}]
            elif ids and re.search(r"製品全体", txt):
                ops = [{"op": "scope", "item": ids[0], "scope": "product_wide"}]
            elif len(ids) == 2 and re.search(r"一緒", txt):
                ops = [{"op": "merge", "from": ids[1], "into": ids[0]}]
            else:
                return Result("ok", json.dumps({"ops": [], "clarify": "どの仕事のことか（例：T002）と、どうしたいかを教えてください"}, ensure_ascii=False), model="fake")
            return Result("ok", json.dumps({"ops": ops, "clarify": ""}, ensure_ascii=False), model="fake")
        if req.purpose == "classify":
            return Result("ok", json.dumps({"needs": [{"item": i["id"], "needs": "text_only" if i["kind"] in ("investigate", "verify") else "workspace_files"}
                                                      for i in req.context["items"]]}, ensure_ascii=False), model="fake")
        if req.purpose == "verify":       # 試験用：すべて合格
            c = req.context["ctx"]
            return Result("ok", json.dumps({"results": [{"id": x["id"], "pass": True, "reason": "（試験用）"} for x in c["item"]["criteria"]],
                                           "global": [{"item": g["id"], "criterion": x["id"], "verdict": "met", "reason": "（試験用）"}
                                                      for g in c["global"] for x in g["criteria"]]}, ensure_ascii=False), model="fake")
        if req.purpose == "run":          # 試験用：すべての条件を「満たした」として返す。意味の理解も実行もしない
            c = req.context["ctx"]
            return Result("ok", json.dumps({"status": "done", "summary": "（試験用の結果）", "deliverable": "（試験用の成果物）",
                                           "criteria": [{"id": x["id"], "met": True, "evidence": "（試験用）"} for x in c["item"]["criteria"]],
                                           "global": [{"item": g["id"], "criterion": x["id"], "result": "met", "evidence": "（試験用）"}
                                                      for g in c["global"] for x in g["criteria"]]}, ensure_ascii=False), model="fake")
        if req.purpose == "revise":       # 試験用：決まった書き方の指示だけを機械的に操作へ直す（意味は理解しない）
            import re
            out = []
            for n, t in enumerate(req.context["instructions"], 1):
                m = re.search(r"P(\d+)を「(.*)」に", t)
                d = re.search(r"P(\d+)を削除", t)
                a = re.search(r"P(\d+)の後に「(.*)」", t)
                if m:
                    out.append({"n": n, "kind": "deliverable", "ops": [{"op": "replace", "para": f"P{m.group(1)}", "text": m.group(2)}], "question": ""})
                elif d:
                    out.append({"n": n, "kind": "deliverable", "ops": [{"op": "delete", "para": f"P{d.group(1)}"}], "question": ""})
                elif a:
                    out.append({"n": n, "kind": "deliverable", "ops": [{"op": "insert_after", "para": f"P{a.group(1)}", "text": a.group(2)}], "question": ""})
                elif "目的" in t:
                    out.append({"n": n, "kind": "requirement", "ops": [], "question": ""})
                elif "別件" in t:
                    out.append({"n": n, "kind": "new_request", "ops": [], "question": ""})
                elif "全体" in t:
                    out.append({"n": n, "kind": "too_broad", "ops": [], "question": ""})
                elif "全部" in t:
                    out.append({"n": n, "kind": "deliverable", "ops": [{"op": "replace", "para": f"P{i + 1}", "text": "直した"} for i in range(len(req.context["blocks"]))], "question": ""})
                else:
                    out.append({"n": n, "kind": "unclear", "ops": [], "question": "どの部分を、どう直したいですか"})
            return Result("ok", json.dumps({"instructions": out}, ensure_ascii=False), model="fake")
        if req.purpose == "code":         # 試験用：決まった1ファイルを返す（意味の理解も実行もしない）
            c = req.context["ctx"]
            return Result("ok", json.dumps({"status": "done", "summary": "（試験用の結果）", "changes": [{"path": "README.txt", "content": "（試験用）\n"}],
                                           "run": ["python -m unittest"], "criteria": [{"id": x["id"], "met": True, "evidence": "（試験用）"} for x in c["item"]["criteria"]],
                                           "global": [{"item": g["id"], "criterion": x["id"], "result": "not_applicable", "evidence": "（試験用）"}
                                                      for g in c["global"] for x in g["criteria"]]}, ensure_ascii=False), model="fake")
        if req.purpose == "code_revise":
            return Result("ok", json.dumps({"instructions": [{"n": n, "kind": "unclear", "question": "どの部分を、どう直したいですか"}
                                                             for n, _ in enumerate(req.context["instructions"], 1)], "summary": "", "changes": [], "run": []}, ensure_ascii=False), model="fake")
        if req.purpose == "audit":
            return Result("ok", json.dumps({"missed": []}), model="fake")
        items = []
        for i, (eid, frs) in enumerate(req.context["entries"].items(), 1):
            if not frs:
                continue
            title = frs[0]["text"][:30]
            items.append({"ref": f"n{i}", "action": "create", "title": title, "purpose": frs[0]["text"], "kind": "develop", "needs": "workspace_files",
                          "criteria": [{"text": f["text"], "fragments": [f["id"]]} for f in frs],
                          "depends_on": [], "relates_to": [], "questions": []})
        return Result("ok", json.dumps({"items": items, "dispositions": []}, ensure_ascii=False), model="fake")
