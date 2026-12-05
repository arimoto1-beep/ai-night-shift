"""A fixed, offline example of recursive decomposition and planned integration."""

from .contracts import Request
from .mock import ScriptedAdapter, Step


def example():
    def contract(objective, path, covers=(), inputs=()):
        return {"objective": objective, "outputs": [{"name": "out", "path": path}],
                "criteria": [{"id": "c", "kind": "semantic", "description": objective}],
                "covers": list(covers), "inputs": list(inputs)}

    def step(task, role, **payload):
        return Step.response(task, role, payload)

    def leaf(task, content):
        return [step(task, "decide", action="execute", reason="入力が揃った"),
                step(task, "execute", outcome="ok", reason="出力を作成", outputs={"out": content}),
                step(task, "verify", outcome="pass", reason="契約と一致", criteria={"c": "pass"})]

    request = Request("demo-01", "固定資料をもとに、会議の日付と次の作業を短くまとめる。",
                      ("固定資料の範囲で記述する",), (("notes.txt", "日付 2026-12-05\n次の作業 見積り"),))
    asset = {"name": "source.txt", "source": "asset:notes.txt"}
    collect = {"name": "collected.txt", "source": "collect", "slot": "out"}
    # The registered ID t2 is visible to the second-level planner.
    upstream = collect | {"source": "t2"}
    facts = {"name": "facts.txt", "source": "facts", "slot": "out"}
    summary = "# 会議メモ\n2026-12-05\n次の作業　見積り\n"
    outline = [step("root", "interpret", contract=contract("会議メモを作る", "memo.md")),
               step("root", "decide", action="split", reason="収集と要約を分ける"),
               step("root", "split", children=[
                   {"key": "collect", "contract": contract("資料から記載事項を収集", "collected.txt", ("c",), (asset,))},
                   {"key": "summarize", "contract": contract("収集事項を短いメモにする", "summary.md", ("c",), (collect,))},
               ], output_map={"out": {"child": "summarize", "slot": "out"}}),
               step("root", "review_split", passed=True, reason="範囲と依存を確認")]
    outline += leaf("root/collect", "2026-12-05、見積り")
    outline += [step("root/summarize", "decide", action="split", reason="要点と体裁を分ける"),
                step("root/summarize", "split", children=[
                    {"key": "facts", "contract": contract("日付と次の作業を抽出", "facts.txt", ("c",), (upstream,))},
                    {"key": "assemble", "contract": contract("抽出事項を見出し付きで整える", "draft.md", ("c",), (facts,))},
                ], output_map={"out": {"child": "assemble", "slot": "out"}}),
                step("root/summarize", "review_split", passed=True, reason="出力担当と前提を確認")]
    outline += leaf("root/summarize/facts", "2026-12-05\n見積り")
    outline += leaf("root/summarize/assemble", summary)
    outline += [step(task, "verify_parent", outcome="pass", reason="元の要求と一致", criteria={"c": "pass"})
                for task in ("root/summarize", "root")]
    return request, ScriptedAdapter(outline)
