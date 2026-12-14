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
        if req.purpose == "audit":
            return Result("ok", json.dumps({"missed": []}), model="fake")
        items = []
        for i, (eid, frs) in enumerate(req.context["entries"].items(), 1):
            if not frs:
                continue
            title = frs[0]["text"][:30]
            items.append({"ref": f"n{i}", "action": "create", "title": title, "purpose": frs[0]["text"], "kind": "develop",
                          "criteria": [{"text": f["text"], "fragments": [f["id"]]} for f in frs],
                          "depends_on": [], "relates_to": [], "questions": []})
        return Result("ok", json.dumps({"items": items, "dispositions": []}, ensure_ascii=False), model="fake")
