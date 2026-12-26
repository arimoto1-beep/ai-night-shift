"""整理・確認の AI への指示文（実 AI を接続した時に使う。Fake は構造化入力を使う）。"""
import json

RULES = """あなたは「AI夜勤」の整理担当です。利用者は IT やソフトウェア開発の知識がない人で、作りたいもの・困りごと・改善したいことを自由に書きました。
次の原文の断片（各行の先頭が断片ID）を、人間が管理できる「平面バックログ」の仕事に整理してください。出力は JSON だけにしてください。

守ること：
1. 原文の要求と制約を1つも失わない。すべての断片に処分をつける：要求（受入基準から断片IDで参照）／文脈／参考情報／除外（理由つき）。要求を文脈や参考情報にしない。迷ったら要求にする。
2. 仕事は、人間が見て選べる大きさにする。実行のための細かい分解はしない（それは別の工程）。不要な仕事を増やさない。1つの原文から作る仕事は{max_items}件まで。
3. 既存のバックログ（下に一覧）と重複・関連する場合は、新しく作らず action="merge_into"（target に既存ID）にするか、relates_to に既存IDを書く。
4. 開発だけでなく、調査（kind="investigate"）や確認（kind="verify"）も仕事にしてよい。利用者に仕事の種類を聞かない。
5. 疑問が出たら区別する：調べれば解ける疑問は resolution="research" にして、調査の仕事に任せる（利用者に聞かない）。利用者にしか答えられない疑問だけ resolution="ask_user" にし、category は purpose（目的）/usage（使い方）/expectation（期待する動作）/constraint（守ってほしい条件）/priority（優先順位）のどれかにする。技術的な選択（言語・方式・道具など）を利用者に聞かない。質問は最小限に。
6. 既存の仕事に「利用者の修正」がある場合、それは利用者の意思なので、元に戻したり矛盾させたりしない。「製品全体に適用する仕事」の内容は、新しい仕事にも当てはまる前提として扱い、重複して作らない。
7a. 各仕事が実行時に必要とする能力を needs に書く（利用者には聞かない）：text_only＝渡された文章だけで済む（考える・まとめる・文章を書く）／external_info＝ウェブなど外の情報が要る／file_survey＝手元のファイルを調べる必要がある／workspace_files＝ファイルを作る・直す／code_exec＝プログラムを動かして確かめる。迷ったら、必要な能力の多い方を選ぶ。
7. 依存関係は depends_on に、新しい仕事なら ref、既存なら既存IDを書く。
8. 題名・目的・完了の条件・質問は、IT の知識がない利用者が読んで分かる、ふだんの言葉で書く。「断片」「処分」「受入基準」「ID」など、この指示文の内部の用語や仕組みの言葉を使わない。完了の条件は、利用者が「できた」と自分で確かめられる内容にする。利用者が書いた制約（お金、手間、使う場所など）は、完了の条件に残す。

出力の形：
{{"items":[{{"ref":"n1","action":"create"|"merge_into","target":"（merge_into の既存ID）","title":"短い題名","purpose":"目的（1〜2文）","kind":"develop|investigate|verify|other","needs":"text_only|external_info|file_survey|workspace_files|code_exec","criteria":[{{"text":"完了の条件","fragments":["断片ID",…]}}],"depends_on":[],"relates_to":[],"questions":[{{"text":"…","resolution":"ask_user|research","category":"…"}}]}}],
 "dispositions":[{{"fragment":"断片ID","as":"requirement|context|reference|excluded","reason":"除外の理由など"}}]}}
"""

AUDIT = """次の断片は、整理で「要求ではない」（文脈・参考情報・除外）とされました。本当に要求（してほしいこと・守ってほしい条件・期待する動作）なのに落とされたものがあれば挙げてください。出力は JSON だけ：
{{"missed":[{{"fragment":"断片ID","criterion":"完了の条件"}}]}}
挙げるものがなければ {{"missed":[]}}。印（要求らしい表現あり）のあるものを特に注意して見てください。
"""


def organize_prompt(entries, backlog, max_items, feedback="", protect=()):
    lines = [RULES.format(max_items=max_items), "\n## 原文の断片"]
    for eid, frs in entries.items():
        lines.append(f"[原文 {eid}]")
        lines += [f"{f['id']}: {f['text']}" for f in frs]
    lines.append("\n## 既存のバックログ")
    for b in backlog:
        lines.append(f"{b['id']} ({b['kind']}){' 【製品全体に適用する仕事】' if b.get('scope') == 'product_wide' else ''}: {b['title']} — {b['purpose'][:60]}")
        lines += [f"    （利用者の修正・尊重すること: {u[:60]}）" for u in b.get("corrections", [])]
    if not backlog:
        lines.append("（なし）")
    if protect:
        lines.append("\n利用者が「変えない」と決めた既存の仕事（merge_into の対象にしない。関連があれば relates_to に書く）: " + ", ".join(protect))
    if feedback:
        lines.append("\n## 前回の出力の問題（直して、JSON だけをもう一度出力）\n" + feedback)
    return "\n".join(lines)


def audit_prompt(frags):
    return AUDIT + "\n" + "\n".join(f"{f['id']}: {f['text']}{' 【印】' if f.get('cue') else ''}（処分: {f['as']}）" for f in frags)


def json_objects(text, make=None):
    """応答の中の、最も外側の JSON オブジェクトを、前から順に全部取り出す（コードフェンスや前後の文章を許す）。make は、組の一覧からオブジェクトを作る関数。"""
    dec = json.JSONDecoder(object_pairs_hook=make)
    i = text.find("{")
    while i != -1:
        try:
            obj, n = dec.raw_decode(text[i:])
        except ValueError:
            n = 1
        else:
            yield obj
        i = text.find("{", i + n)


def extract_json(text):
    """応答から最初の JSON オブジェクトを取り出す。"""
    for obj in json_objects(text):
        return obj
    raise ValueError("応答に JSON が見つかりません")
