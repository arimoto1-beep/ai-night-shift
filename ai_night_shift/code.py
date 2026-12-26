"""作業領域・コード実行の仕事（案P：AI はツールなしで変更を返し、コアが検証して適用し、隔離環境で確認コマンドを実行する）。
E-1・E-2：Fake の環境で機械検査する。実環境は未構築。複雑なパッチ処理は作らない（ファイルの全文か削除だけ）。"""
import ast
import json
import re

from . import workspace as W
from .prompts import extract_json
from .secrets import scan

CODE_RULES = """あなたは「AI夜勤」の実行担当です。下の「仕事」を、ファイルの変更として行ってください。ツールは使えません。ファイルは見られませんが、現在の内容は下に全部あります。
守ること：
1. 変更は changes に書く。変えるファイルだけを、{"path":"相対パス","content":"ファイルの全文"} で書く（新しいファイルも同じ）。消すなら {"path":"…","delete":true}。変えないファイルは書かない。パスは作業領域の中の相対パスだけ。
2. 動かして確かめたいことは run に書く（確認コマンド。最大3つ。例：python -m unittest）。コアが、隔離された環境で実行して、結果を次の回に渡す。通信はできない。自分では実行できない。
3. 完了の条件（C1…）を1つずつ、確認コマンドの結果などの根拠で確かめて書く。確かめていない条件を met にしない。
4. 製品全体の条件・利用者の修正・別の仕事が必要な時の扱いは、文章の仕事と同じ。書く文は IT の知識がない人が読んで分かる言葉にする。
5. 完了できない時は status を incomplete にして、incomplete.kind と理由を書く（kind は too_large／missing_info／cannot_do／missing_capability／missing_feature／other）。
出力は JSON だけ：
{"status":"done|incomplete","summary":"結果の短い要約（利用者向け）","changes":[…],"run":["確認コマンド"],"criteria":[{"id":"C1","met":true,"evidence":"根拠"}],
 "global":[{"item":"T001","criterion":"C1","result":"met|not_met|not_applicable","evidence":"根拠"}],"incomplete":{"kind":"…","reason":"理由"},
 "discoveries":[{"title":"…","purpose":"…","kind":"develop|investigate|verify|other","needs":"text_only|external_info|file_survey|workspace_files|code_exec","criteria":["…"],"reason":"…","blocks_current":false}]}
"""
REVISE_RULES = """あなたは「AI夜勤」の編集担当です。利用者が、できあがったコードの成果物について、直したい点をふだんの言葉で伝えました。ツールは使えません。現在のファイルは下に全部あります。
指示ごとに kind を選ぶ：deliverable（この仕事の目的・完了条件を変えずに、コードや内容を直す）／requirement（仕事で何を達成するかを変える依頼。直さない）／new_request（別の新しい頼みごと。直さない）／too_broad（全体を作り直さないと直せない。直さない）／unclear（どこをどう直したいか決められない。question に利用者が答えられる質問を1つ）。
deliverable の指示だけを、changes（変えるファイルの全文か delete）に反映する。変えないファイルは書かない。確認したいコマンドは run（最大3つ）。
出力は JSON だけ：{"instructions":[{"n":1,"kind":"deliverable","question":""}],"summary":"直した内容の短い要約","changes":[…],"run":[…]}
"""


# no_exec（コードを実行しない）での、1・2・3 の読み替え。完了条件の met は「実装した」の意味（実行して確かめたことではない）。
NOEXEC_RULES = {
    "2.": "2. この環境では、あなたも、コアも、確認コマンドを実行しない。run には、人間が対象プロジェクトの環境で実行して確かめるための、確認コマンドの提案を書く（最大3つ。例：python -m unittest）。",
    "3.": "3. 完了の条件（C1…）を1つずつ、書いたコードがその条件を実装しているかどうかで書く。met は「実装した」の意味で、実行して確かめたことではない（実行しないことを理由に false にしない）。実装していない・できない条件だけを met false にして、理由を書く。evidence には、どのファイルのどの部分で実装したかを書く。実装したと書くことは、要求を満たした証明ではなく、人間が確かめる。",
}

STATE_JA = {"implemented_unverified": "実装済み・実行未確認（AI の申告）", "verified_pass": "確認済み・合格（AI 自身が作った確認コマンドが成功。要求を満たした証明ではありません）",
            "verified_fail": "確認済み・不合格", "not_implemented": "未実装（AI が、実装できていないと答えました）"}


def criteria_states(obj, tests, executes=True):
    """完了条件ごとの状態：implemented_unverified／verified_pass／verified_fail／not_implemented。AI の申告（met）と、コアが実行した確認コマンドの結果から決める。"""
    out = {}
    ran = bool(executes and tests)
    for c in obj.get("criteria") or []:
        if not isinstance(c, dict):
            continue
        if c.get("met") is not True:
            st = "not_implemented"
        elif not ran:
            st = "implemented_unverified"
        else:
            st = "verified_pass" if all(t["ok"] for t in tests) else "verified_fail"
        out[str(c.get("id"))] = st
    return out


def _files_text(files):
    return "\n".join(f"### {p}\n```\n{c}\n```" for p, c in files.items()) or "（ファイルはまだありません）"


def _tests_text(tests):
    return "\n".join(f"- `{t['command']}` → " + ("成功" if t["ok"] else "失敗（終了コード " + str(t["exit"]) + ("、時間切れ" if t["timed_out"] else "") + "）") + (f"\n  出力: {t['output']}" if t["output"] else "") for t in tests)


def check_state(tests, executes=True):
    """確認コマンドの状態（人間による確認とは別）：not_run＝テスト未実施／ai_pass＝AI夜勤によるテスト合格／ai_fail＝AI夜勤によるテスト不合格。"""
    if not executes or not tests:
        return "not_run"
    return "ai_pass" if all(t["ok"] for t in tests) else "ai_fail"


NOT_RUN_NOTE = ("AI夜勤は、確認コマンドを実行していません（テスト未実施）。この環境では、AI が作ったコードを実行しない設定です。"
                "次のコマンドを、対象プロジェクトの既存の開発環境で実行して確かめ、結果を `ans confirm` で記録してください。"
                "**人間による確認は、AI夜勤が機械的に検証した結果ではありません。**")


def code_prompt(ctx, files, tests=None, feedback="", executes=True):
    from .run import run_prompt
    base = run_prompt(ctx).split("\n## 仕事", 1)[1]        # 仕事・修正・全体の条件・参考情報・利用者の以前の指示は、文章の仕事と同じ書き方
    rules = CODE_RULES
    if not executes:
        for n, new in NOEXEC_RULES.items():
            rules = re.sub(r"^" + re.escape(n) + r".*$", new, rules, count=1, flags=re.M)
    L = [rules, "\n## 仕事" + base, "\n## 現在のファイル", _files_text(files)]
    if tests:
        L += ["\n## 前回の変更の後の、確認コマンドの結果（コアが隔離環境で実行）", _tests_text(tests)]
    if feedback:
        L.append("\n## 前回の出力の問題（直して、JSON だけをもう一度出力）\n" + feedback)
    return "\n".join(L)


def revise_code_prompt(ctx, files, instructions, tests, feedback=""):
    it = ctx["item"]
    L = [REVISE_RULES, "## 仕事", f"{it['title']} — {it['purpose']}", "完了の条件:"] + [f"  {c['id']}: {c['text']}" for c in it["criteria"]]
    if ctx["corrections"]:
        L += ["\n## 利用者の修正（仕事そのものについて。尊重すること）"] + [f"- {t}" for t in ctx["corrections"]]
    L += ["\n## 現在のファイル", _files_text(files)]
    if tests:
        L += ["\n## 現在の確認コマンドの結果", _tests_text(tests)]
    L += ["\n## 利用者の指示"] + [f"{i}. {t}" for i, t in enumerate(instructions, 1)]
    if feedback:
        L.append("\n## 前回の出力の問題（直して、JSON だけをもう一度出力）\n" + feedback)
    return "\n".join(L)


def run_checks(env, ws, commands, limits, origin="ai_generated"):
    """確認コマンドを、環境（隔離）で実行する。出力に機密の疑いがあれば、表示しない。"""
    out = []
    for c in commands:
        r = env.run(ws, c, limits)
        txt = str(r.get("stdout", ""))[-1500:]
        out.append({"command": c, "origin": origin, "exit": r.get("exit"), "timed_out": bool(r.get("timed_out")), "seconds": r.get("seconds", 0.0),
                    "ok": r.get("exit") == 0 and not r.get("timed_out"),
                    "output": "（機密の疑いがあるため表示しません）" if scan(txt) else txt})
    return out


def commands_of(obj, limit=3):
    cs = [str(c).strip() for c in (obj.get("run") or []) if str(c).strip()]
    return [c for c in cs if len(c) <= 200][:limit] if isinstance(obj.get("run") or [], list) else []


# 段階 1（機械による事実確認）：本文の中で、情報の出どころを 3 つに分けて示す。機械の事実は「事実」だけを書き、「合格」「確認済み」とは書かない。
SOURCES_NOTE = ("この本文は、出どころの違う情報を分けて書いています。「自己申告」＝作り手の AI が書いたこと（確かめていません）。"
                "「機械が確認した事実」＝AI夜勤のプログラムが、実際のファイルを読み取って確かめたこと。"
                "独立した AI の確認の判断は、この本文には含まれません（この本文を見て行い、実行の記録に別に残ります）。")
FACT_HEAD = "## 機械が確認した事実（AI夜勤のプログラムが、作業領域の実際のファイルを読み取った結果）"
FACT_NOTE = ("この節は、AI の申告ではありません。AI夜勤のプログラム（Python）が、変更を作業領域に書き込んだ後で、実際のファイルを読み直して確かめた事実です。"
             "この読み取りでは、何も実行していません。確かめたのは、ファイルの有無・大きさ・行数・形式・内容の文字だけです。"
             "**内容が仕事の目的に合っているか、動かした時に正しく動くかは、機械は確かめていません（成果物全体の品質を保証するものではありません）。**")


def _format_fact(path, text):
    """拡張子で決まる形式として、読めるかどうか（読むだけ。実行しない）。対象でなければ None。"""
    low = path.lower()
    if low.endswith(".json"):
        try:
            json.loads(text)
            return "JSON として読める"
        except ValueError:
            return "JSON として読めない"
    if low.endswith(".py"):
        try:
            ast.parse(text)
            return "Python の構文として読める（構文だけ。実行はしていません）"
        except (SyntaxError, ValueError):
            return "Python の構文として読めない"
    return None


def file_facts(path, text):
    """1 つのファイルについて、機械が確認した事実を 1 行の文にする。text は、作業領域から読み取った内容（workspace.snapshot）。"""
    if text == "":
        return "存在する。空のファイル（0 バイト）"
    lines = text.split("\n")
    body = lines[:-1] if text.endswith("\n") else lines
    parts = [f"{len(text.encode('utf-8'))} バイト", f"{len(body)} 行", "末尾の改行あり" if text.endswith("\n") else "末尾の改行なし",
             f"空の行 {sum(1 for x in body if not x.strip())} 行"]
    if "\r" in text:
        parts.append("改行に CR を含む")
    fmt = _format_fact(path, text)
    return "存在する。" + "、".join(parts) + (f"。形式：{fmt}" if fmt else "")


def fact_lines(files, d):
    """「機械が確認した事実」の節。files：作業領域から読み取った {パス: 内容}、d：実行の前との差分（どちらも Python が作ったもの）。"""
    L = [FACT_HEAD, "", FACT_NOTE, ""]
    for k, lab in (("added", "追加"), ("modified", "変更"), ("deleted", "削除")):
        L += [f"- {lab}: {p}" for p in d[k]]
    if not any(d.values()):
        L.append("（変更はありません）")
    L.append("作業領域では、この一覧のほかに、追加・変更・削除されたファイルはありません。")
    for p in d["added"] + d["modified"]:
        text = files.get(p)
        if text is None:
            L += ["", f"### {p}", "", "- 存在する。テキストとして読めないため、内容は表示しません"]
            continue
        L += ["", f"### {p}", "", "- " + file_facts(p, text), "- 内容（読み取ったそのまま。末尾の改行 1 つは、表示から除いています）:", "",
              "```", text[:-1] if text.endswith("\n") else text, "```"]
    for p in d["deleted"]:
        L += ["", f"### {p}", "", "- 作業領域に存在しない（削除された）"]
    return L


def report(summary, files, d, tests, proposed=None, executes=True, cstates=None):
    """利用者が読む成果物の本文（Python が組み立てる）。作り手の AI の自己申告と、機械が確認した事実を、見出しで分ける。"""
    L = ["# 結果の要約（作り手の AI の自己申告）", "", str(summary).strip(), "", SOURCES_NOTE, ""] + fact_lines(files, d)
    if cstates:
        L += ["", "## 完了条件ごとの状態（作り手の AI の自己申告と、確認の有無）", ""] + [f"- {k}: {STATE_JA[v]}" for k, v in cstates.items()]
        L += ["", "実装済みという AI の申告は、要求を満たしたことの証明ではありません。"]
    if not executes:
        L += ["", "## 確認コマンド（AI夜勤は実行していません：テスト未実施）", "", NOT_RUN_NOTE, ""]
        L += (["```"] + list(proposed) + ["```"]) if proposed else ["（AI は、確認コマンドを提案していません。対象プロジェクトの標準のテスト方法で確かめてください）"]
        return "\n".join(L)
    L += ["", "## 確認コマンドの結果（隔離された環境で実行）", "",
          "これは、AI 自身が作った確認コマンドの結果です。**あらかじめ定めた検証基準への合格ではなく、成功しても、ご依頼を満たした証明にはなりません。**", ""]
    L += [(_tests_text(tests) if tests else "（確認コマンドは実行していません。動かして確かめたわけではありません）")]
    return "\n".join(L)


def execute(r, it, ctx, rec, feedback):
    """Runner._execute から。戻り値：(結果の JSON 文字列, 停止理由)。Guard が変更を退けたら BadResult。"""
    from .ledger import BudgetStop, ResponseFailure
    from .run import BadResult, validate_result
    env, iid = r.env, it["id"]
    can_run = getattr(env, "executes", True)
    ws = env.prepare_workspace(it)
    cap, base = r.policy.get("max_calls_per_item", 3), rec["calls"]
    rounds = max(1, min(r.policy.get("max_code_rounds", 2), cap - base - 1))      # 独立した確認の1回を残す
    limits = {"seconds": r.policy.get("code_run_seconds", 60), "network": "blocked"}   # 生成コードの通信は遮断（AI サービスへの通信とは別）
    tests, obj, used, fb, proposed = [], None, 0, feedback, []
    while used < rounds:
        r._check(iid)
        try:
            files = W.snapshot(ws.path)
        except W.ChangeRejected as e:
            return json.dumps({"status": "incomplete", "summary": "", "incomplete": {"kind": "too_large", "reason": str(e.args[0])}}, ensure_ascii=False), "end_turn"
        res = r.call("code", code_prompt(ctx, files, tests, fb, can_run), {"item": iid, "ctx": ctx, "files": files, "tests": tests, "round": used + 1})
        used += 1
        if res.status != "ok":
            raise ResponseFailure(res.status)
        try:
            cur = extract_json(res.text)
            if isinstance(cur, dict) and cur.get("status") == "done":
                cur.setdefault("deliverable", "（本文は、実際の変更と確認の結果から組み立てます）")
            cur = validate_result(cur)
            ch = W.validate_changes(cur.get("changes") or [], files) if cur["status"] == "done" else []
        except (ValueError, W.ChangeRejected, BadResult) as e:
            errs = e.args[0] if e.args and isinstance(e.args[0], list) else [str(e)]
            if obj is not None:
                break                                   # 2回目以降の不備：前の回の結果を使う
            err = BadResult(errs)
            err.calls = used
            raise err
        obj = cur
        if cur["status"] != "done":
            break
        W.apply_changes(ws.path, ch)
        cmds = commands_of(cur)
        if not can_run:                                     # 実行しない方式：提案として残し、1回で終える
            proposed = cmds
            break
        tests = run_checks(env, ws, cmds, limits) if cmds else []
        if all(t["ok"] for t in tests):
            break
        fb = ""
    rec["calls"] += used - 1                               # 呼び出しの1回分は _run が数える
    now = W.snapshot(ws.path)
    d = W.diff(ws.baseline, W.manifest(ws.path))
    if obj["status"] == "done":
        obj["deliverable"] = report(obj.get("summary", ""), now, d, tests, proposed, can_run, criteria_states(obj, tests, can_run))
    obj["code"] = {"files": now, "tests": tests, "tests_ok": (all(t["ok"] for t in tests) if tests else None), "diff": d,
                   "skipped": ws.skipped, "check_state": check_state(tests, can_run), "proposed_checks": proposed, "executes": can_run,
                   "criteria_state": criteria_states(obj, tests, can_run)}
    return json.dumps(obj, ensure_ascii=False), "end_turn"

