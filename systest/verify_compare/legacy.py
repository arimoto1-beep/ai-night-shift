"""比較試験の「変更前」：段階 1 の前（コミット cb3bb3b）の、確認 AI への入力の組み立て。凍結した写しで、製品の変更に追従させない。

- LEGACY_VERIFY_RULES：当時の run.VERIFY_RULES。
- legacy_report：当時の code.report（no_exec の場合）。
- legacy_prompt：当時の run.verify_prompt（製品全体の条件・参考情報のない場合）。
tests/test_verify_compare.py が、この写しから作った入力の指紋を固定している（書き換えると、試験が不合格になる）。
"""

LEGACY_VERIFY_RULES = """あなたは、成果物が完了の条件を満たしているかを、独立して確かめる担当です。作り手の説明や根拠は渡されていません。下の成果物の本文だけを見て、条件ごとに判定してください。
厳しく見てください：条件を満たしていると成果物から読み取れない場合、具体性がなく役に立たない場合、確かめられない場合は pass を false にし、理由を書く。
製品全体に適用する条件は、条件ごとに verdict を次のどれかにする：met＝この成果物に適用され、満たしている／not_met＝この成果物に適用されるのに、満たしていない／not_applicable＝この成果物では直接の確認対象にならない（理由を書く。製品全体としてその条件を達成したことを意味しない）。成果物が単独で達成できない製品そのものの性質は、not_applicable でよい。適用されるのに満たしていないものを、対象外にしてはいけない。
出力は JSON だけ：{"results":[{"id":"C1","pass":true,"reason":"理由"}],"global":[{"item":"T001","criterion":"C1","verdict":"met|not_met|not_applicable","reason":"理由"}]}
"""

LEGACY_NOT_RUN_NOTE = ("AI夜勤は、確認コマンドを実行していません（テスト未実施）。この環境では、AI が作ったコードを実行しない設定です。"
                "次のコマンドを、対象プロジェクトの既存の開発環境で実行して確かめ、結果を `ans confirm` で記録してください。"
                "**人間による確認は、AI夜勤が機械的に検証した結果ではありません。**")

LEGACY_STATE_JA = {"implemented_unverified": "実装済み・実行未確認（AI の申告）", "not_implemented": "未実装（AI が、実装できていないと答えました）"}


def legacy_report(summary, files, d, proposed, cstates):
    L = ["# 結果の要約", "", str(summary).strip(), "", "## 変更したファイル", ""]
    for k, lab in (("added", "追加"), ("modified", "変更"), ("deleted", "削除")):
        L += [f"- {lab}: {p}" for p in d[k]]
    if not any(d.values()):
        L.append("（変更はありません）")
    for p in d["added"] + d["modified"]:
        L += ["", f"### {p}", "", "```", files[p], "```"]
    if cstates:
        L += ["", "## 完了条件ごとの状態（AI の申告と、確認の有無）", ""] + [f"- {k}: {LEGACY_STATE_JA[v]}" for k, v in cstates.items()]
        L += ["", "実装済みという AI の申告は、要求を満たしたことの証明ではありません。"]
    L += ["", "## 確認コマンド（AI夜勤は実行していません：テスト未実施）", "", LEGACY_NOT_RUN_NOTE, ""]
    L += (["```"] + list(proposed) + ["```"]) if proposed else ["（AI は、確認コマンドを提案していません。対象プロジェクトの標準のテスト方法で確かめてください）"]
    return "\n".join(L)


def legacy_prompt(item, deliverable):
    L = [LEGACY_VERIFY_RULES, "## 仕事", f"{item['title']} — {item['purpose']}", "完了の条件:"] + [f"  {c['id']}: {c['text']}" for c in item["criteria"]]
    L += ["\n## 成果物の本文", deliverable]
    return "\n".join(L)
