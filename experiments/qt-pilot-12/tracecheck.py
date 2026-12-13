"""QT-P12 の新方式 CRFP：分解の時点で、要求の引き継ぎを対応表（trace）で確かめる（D1 の具体化。段階0、人間の承認 2026-12-13）。

計画書：docs/research/QUICK_THINKING_PILOT_12_PLAN_DRAFT.md（§3）。CRF（filemethod.py）を継承し、次を加える。

1. 対応表：判断担当が、分解計画（plan）と一緒に trace を書く。全体（N）の計画では、人間の要望を要求項目に分け
   （要望 ID・原文の引用・要点）、要求項目ごとに担当工程・成果物・完了条件・検証方法（と、後の工程で確かめる情報）を書く。
   要求項目の ID（R15.1 など）は Python が付けて管理する。子作業がさらに分ける場合は、親から受けた要求項目を引く。
2. 計画の検証（子の起動の前）：
   - Python の機械検査 P0〜P7（形式、要望の網羅、担当工程の割り当て、完了条件の引用、検証方法の形式、引用の実在、
     一覧の項目の網羅、検証の時点と依存）。
   - 機械検査に通れば、AI の検証（新しいセッション）を2つ行う。
     ・抽出の検証（全体の計画だけ）：人間の要望の原文から要求項目への分解を、原文と照合する。要求項目の一覧を正しいものとして
       前提にしない（人間の指示 2026-12-13）。
     ・割り当ての検証：要求項目から各工程への割り当てを、行ごとに確かめる（内容の縮小・変更、矛盾、完了条件の不足、
       検証方法の不足）。
   - 不合格なら、判断担当に問題を渡して計画を直させる（PLAN_REPAIRS 回まで）。
3. 直らなければ、その計画のまま進むが、問題を計画の未解決として記録する。未解決の影響を受ける子作業と、その子作業に
   依存する子作業は保留し（実行しない）、独立した子作業は続ける。子作業を1つでも保留したら、統合も保留する。
   保留した作業と計画の未解決は、未解決として親と最終検証に引き継ぐ（必須の要望に関われば、仕事全体は未完了）。
4. 共通の参照：子作業の実行担当と検証担当は、同じ対応表の行（nodes/<id>/trace.json）を読む。検証担当は、その時点で
   確かめる行ごとに合否を書き、Python が回答漏れ・不合格を検証の不合格にする。機械の行は Python が確かめる。
   後の工程で確かめる情報（later）は、指定の工程・時点で確かめる。最終検証の時点の行と、人間の確認の行は、
   最終検証に引き継ぎ、根拠付きの解消がなければ未解決のまま残す。
"""

import json
import re

import filemethod as fm
import finalverify as fv

PLAN_REPAIRS = 2
WHENS = ("工程の検証", "統合", "最終検証")
METHODS = ("機械", "AI", "人間")
MACHINE_KINDS = ("試験の実行", "ファイルの存在", "語の出現")
EXTRACT_RESULTS = ("網羅", "不足", "判断不能")
ROW_RESULTS = ("合格", "不合格", "判断不能")
ASSIGN_KINDS = ("内容の縮小・変更", "矛盾", "完了条件の不足", "検証方法の不足")
PLAN_KINDS = ("割り当て漏れ", "検証方法の不足", "完了条件の不足", "矛盾", "内容の縮小・変更")
INTEG = "統合"
RANGE = re.compile(r"R(\d+)\s*[〜~～\-－–ー]\s*R?(\d+)")
SPACE = re.compile(r"\s+")


def norm(text):
    return SPACE.sub(" ", str(text or "")).strip()


def expand_ranges(text):
    """「R1〜R20」のような範囲を展開した語を加える（P6 の照合のため）。"""
    text = str(text or "")
    extra = []
    for a, b in RANGE.findall(text):
        a, b = int(a), int(b)
        if a <= b <= a + 100:
            extra += [f"R{i}" for i in range(a, b + 1)]
    return text + " " + " ".join(extra)


def has_term(text, term):
    if re.fullmatch(r"R\d+", term):
        return re.search(rf"(?<![A-Za-z0-9]){term}(?!\d)", text) is not None
    return term in text


def originals(task):
    """要望の原文（依頼・要件・補足・資料）。引用の実在の照合に使う。"""
    return {rel: text for rel, text in task["request_files"].items()}


def quote_found(quote, texts):
    q = norm(quote)
    return bool(q) and len(q) >= 4 and any(q in norm(t) for t in texts.values())


# ---------------------------------------------------------------- 作業指示の文面

ROW_EXAMPLE = ('{"requirement_id":"R1","quote":"原文から改変せずに写した、この項目に当たる部分","point":"この項目の要点",'
               '"owner":"C1","artifact":"成果物のファイル（deliverable からの相対パス）と、その中の箇所","done_when":["C1-K1"],'
               '"verify":{"method":"AI","kind":"","terms":[],"when":"工程の検証","how":"確かめ方"},"later":null}')
CHILD_ROW_EXAMPLE = ('{"item":"R1.1","owner":"C1","artifact":"成果物のファイルと箇所","done_when":["C1-K1"],'
                     '"verify":{"method":"AI","kind":"","terms":[],"when":"工程の検証","how":"確かめ方"},"later":null}')
LATER_EXAMPLE = '{"what":"後で確かめる対象","owner":"確かめる工程（子作業の id か 統合）","when":"工程の検証","how":"確かめ方"}'

TRACE_COMMON = f"""- owner は、その項目の成果物を作る子作業の id です。子作業に割り当てないファイル（この仕事の担当が統合の段階で書くファイル）で満たす項目は「{INTEG}」とします。
- artifact は、その項目を満たす成果物のファイル（/work/deliverable/ からの相対パス）と、その中の箇所です。owner の子作業の files にあるファイルにしてください。
- done_when は、owner の子作業の完了条件を「C1-K2」（C1 の done_when の2番目）の形で引きます。完了条件は、要求項目の内容を狭めたり変えたりしないでください。owner が「{INTEG}」なら空配列でかまいません。
- verify は、その項目の達成を、誰が・いつ・どう確かめるかです。
  - method：機械・AI・人間のどれか。機械の検証は runner が実行し、kind は「試験の実行」（owner の試験がすべて通る）・「ファイルの存在」（artifact のファイルがある）・「語の出現」（artifact のファイルに terms の語がすべてある）だけが使えます。
  - when：工程の検証（owner の子作業の検証担当）・統合（この仕事の統合の検証担当）・最終検証（仕事の終わりの最終検証）のどれか。確かめるのに必要な成果物が、その時点でそろっていることを確かめてください。
  - 人間の確認は、夜間の無人実行では行えません。人間の検証の行は最終検証に引き継がれ、成果物の根拠で確かめられなければ未解決になります。
- 分解の時点で確定できない情報（後の工程で決まるもの）は、無理に確定しないでください。その場合は later に、後で確かめる対象・担当（子作業の id か {INTEG}）・時点・方法を書いてください。形式: {LATER_EXAMPLE}。なければ null。
- 子作業の実行担当と検証担当は、この対応表の行を読んで作業と検証をします。検証担当は、その時点で確かめる行ごとに合否を書きます。"""


def root_guide(universe):
    return f"""## 対応表（trace）の書き方（QT-P12）
plan に "trace" を加えてください。trace は、人間の要望を確かめられる単位（要求項目）に分け、要求項目ごとに1行とした配列です。runner が各行に ID（R15.1 など）を付けます。
- 対象の要望：{', '.join(universe)}。L1 は request.md の成果物の配置、R21 は request.md の「決めたことは要求仕様か設計に書く。」です。どの要望も1行以上書いてください。
- 1つの要望が複数の内容（一覧の項目・数値・条件・対象の範囲）を含む場合は、内容ごとに行を分けてください。一覧を求める要望は、原文と資料（/work/request/inputs/）から項目を数え、すべての項目（名前・引数・キーなど）を、行の point か quote に書いてください。
- quote は、要望の原文か資料から改変せずに写した、その項目に当たる部分です（runner が原文にあるかを確かめます）。point は要点です。
{TRACE_COMMON}
- 行の形式: {ROW_EXAMPLE}
"""


def child_guide(node):
    ids = [r["id"] for r in node.get("items") or []]
    return f"""## 対応表（trace）の書き方（QT-P12）
この仕事の要求項目と、その確かめ方は /work/nodes/{node['id']}/trace.json にあります。分ける場合は、plan に "trace" を加え、この仕事の要求項目（{', '.join(ids) or 'なし'}）のすべてを、1行以上で子作業に割り当ててください。item には要求項目の ID を書きます。
{TRACE_COMMON}
- 行の形式: {CHILD_ROW_EXAMPLE}
"""


PLANCHECK_RULES = """# 計画の検証担当の規則（QT-P12）

あなたは、仕事の分解計画を、子作業を始める前に検証する担当です。計画や対応表を書いた担当の判断を、正しいものとして前提にしないでください。人間の要望の原文（/work/request/request.md、/work/request/requirements.md、補足 /work/request/supplement.md、資料 /work/request/inputs/）を基準にします。
- 作業指示に挙げた対象のすべてを、1つずつ照合し、対象ごとに1件ずつ結果を書いてください。まとめて答えたり、ID を変えたりしないでください。
- 根拠の引用は、ファイルから改変せずに写してください。runner が引用を確かめます。
- 後の工程で確定する情報は、後で確かめる対象・担当・時点・方法が書かれていれば、分解の時点で確定していなくてかまいません。
- 書き出し先のファイルを書き終えたら、それ以上の作業をせずに終えてください。"""


# ---------------------------------------------------------------- 対応表の読み取りと機械検査

def _problem(check, kind, detail, items=(), children=(), requirement_ids=()):
    return {"check": check, "kind": kind, "detail": detail, "items": sorted(set(items)),
            "children": sorted(set(children)), "requirement_ids": sorted(set(requirement_ids))}


def parse_rows(plan, node, universe, root):
    """plan の trace を行の一覧にする（Python が ID を付ける）。形式の誤りは P0 の問題として返す。"""
    raw = plan.get("trace") if isinstance(plan, dict) else None
    problems, rows = [], []
    if not isinstance(raw, list) or not raw:
        return [], [_problem("P0", "割り当て漏れ", "trace（対応表）がないか、空です。")]
    items = {i["id"]: i for i in node.get("items") or []}
    counter = {}
    for n, r in enumerate(raw, 1):
        if not isinstance(r, dict):
            problems.append(_problem("P0", "割り当て漏れ", f"trace の {n} 行目がオブジェクトではありません。"))
            continue
        if root:
            rid = str(r.get("requirement_id") or "").strip()
            if rid not in universe:
                problems.append(_problem("P0", "割り当て漏れ", f"trace の {n} 行目の requirement_id {rid!r} は対象の要望ではありません。"))
                continue
            counter[rid] = counter.get(rid, 0) + 1
            row = {"id": f"{rid}.{counter[rid]}", "requirement_id": rid, "quote": str(r.get("quote") or ""),
                   "point": str(r.get("point") or "")}
        else:
            iid = str(r.get("item") or "").strip()
            if iid not in items:
                problems.append(_problem("P0", "割り当て漏れ", f"trace の {n} 行目の item {iid!r} は、この仕事の要求項目ではありません。"))
                continue
            counter[iid] = counter.get(iid, 0) + 1
            base = items[iid]
            row = {"id": iid if counter[iid] == 1 else f"{iid}/{counter[iid]}", "item": iid,
                   "requirement_id": base["requirement_id"], "quote": base["quote"], "point": base["point"]}
        verify = r.get("verify") if isinstance(r.get("verify"), dict) else {}
        later = r.get("later") if isinstance(r.get("later"), dict) else None
        row.update(owner=str(r.get("owner") or "").strip(), artifact=str(r.get("artifact") or "").strip(),
                   done_when=[str(d).strip() for d in r.get("done_when") or [] if isinstance(d, str)]
                   if isinstance(r.get("done_when"), list) else None,
                   verify={"method": str(verify.get("method") or "").strip(), "kind": str(verify.get("kind") or "").strip(),
                           "terms": [str(x) for x in verify.get("terms") or [] if isinstance(x, str)]
                           if isinstance(verify.get("terms"), list) else [],
                           "when": str(verify.get("when") or "").strip(), "how": str(verify.get("how") or "").strip()},
                   later=None if later is None else {k: str(later.get(k) or "").strip() for k in ("what", "owner", "when", "how")})
        rows.append(row)
    return rows, problems


def artifact_file(row):
    text = row["artifact"]
    m = re.match(r"\s*`?([A-Za-z0-9_./\-]+\.[A-Za-z0-9]+|[A-Za-z0-9_./\-]+/)`?", text)
    return m.group(1) if m else ""


def child_map(plan):
    return {c["id"]: c for c in plan.get("children") or [] if isinstance(c, dict)}


def dependents(children, ids):
    """ids と、それに（間接に）依存する子作業。"""
    out = set(ids)
    changed = True
    while changed:
        changed = False
        for cid, c in children.items():
            if cid not in out and set(c.get("depends_on") or []) & out:
                out.add(cid)
                changed = True
    return out


def machine_check(rows, plan, node, task, universe, terms, root):
    """P1〜P7。問題の一覧を返す。"""
    children = child_map(plan)
    probs = []
    node_files = None if node["files"] is None else set(node["files"])
    child_files = {f for c in children.values() for f in c.get("files") or []}
    # P1 要望（全体）・要求項目（子の計画）の網羅
    if root:
        have = {r["requirement_id"] for r in rows}
        for rid in universe:
            if rid not in have:
                probs.append(_problem("P1", "抽出漏れ", f"要望 {rid} の要求項目が対応表にありません。", requirement_ids=[rid]))
    else:
        have = {r["item"] for r in rows}
        for it in node.get("items") or []:
            if it["id"] not in have:
                probs.append(_problem("P1", "割り当て漏れ", f"要求項目 {it['id']} が、どの子作業にも割り当てられていません。",
                                      items=[it["id"]], requirement_ids=[it["requirement_id"]]))
    for r in rows:
        rid, iid, owner = r["requirement_id"], r["id"], r["owner"]
        where = dict(items=[iid], requirement_ids=[rid], children=[owner] if owner in children else [])
        # P2 担当工程と成果物
        f = artifact_file(r)
        if owner != INTEG and owner not in children:
            probs.append(_problem("P2", "割り当て漏れ", f"{iid} の担当工程 {owner!r} が計画にありません。", **where))
        elif not f:
            probs.append(_problem("P2", "割り当て漏れ", f"{iid} の成果物のファイルが書かれていません。", **where))
        elif owner == INTEG:
            if f in child_files:
                probs.append(_problem("P2", "割り当て漏れ", f"{iid} は統合が担当ですが、{f} は子作業のファイルです。", **where))
            elif node_files is not None and f not in node_files:
                probs.append(_problem("P2", "割り当て漏れ", f"{iid} の成果物 {f} は、この仕事のファイルにありません。", **where))
        elif f not in (children[owner].get("files") or []) and not any(
                x.endswith("/") and f.startswith(x) for x in children[owner].get("files") or []):
            probs.append(_problem("P2", "割り当て漏れ", f"{iid} の成果物 {f} は、担当工程 {owner} の files にありません。", **where))
        # P3 完了条件の引用
        if r["done_when"] is None:
            probs.append(_problem("P3", "完了条件の不足", f"{iid} の done_when が配列ではありません。", **where))
        elif owner in children:
            if not r["done_when"]:
                probs.append(_problem("P3", "完了条件の不足", f"{iid} は担当工程 {owner} の完了条件を引いていません。", **where))
            for ref in r["done_when"]:
                m = re.fullmatch(r"(C\d+)-K(\d+)", ref)
                if not m or m.group(1) != owner or not 1 <= int(m.group(2)) <= len(children[owner].get("done_when") or []):
                    probs.append(_problem("P3", "完了条件の不足", f"{iid} の完了条件 {ref!r} は、{owner} の完了条件にありません。", **where))
        # P4 検証方法の形式
        v = r["verify"]
        if v["method"] not in METHODS or v["when"] not in WHENS or not v["how"]:
            probs.append(_problem("P4", "検証方法の不足", f"{iid} の検証方法（method・when・how）が足りないか、使えない値です。", **where))
        elif v["method"] == "機械" and (v["kind"] not in MACHINE_KINDS or (v["kind"] == "語の出現" and not v["terms"])):
            probs.append(_problem("P4", "検証方法の不足", f"{iid} の機械の検証 {v['kind']!r} は runner が実行できません。", **where))
        elif v["when"] == "工程の検証" and owner == INTEG:
            probs.append(_problem("P4", "検証方法の不足", f"{iid} は統合が担当なので、工程の検証では確かめられません。", **where))
        # P5 引用の実在（全体の計画）
        if root and not quote_found(r["quote"], originals(task)):
            probs.append(_problem("P5", "内容の縮小・変更", f"{iid} の quote が、要望の原文と資料にありません。", **where))
        # P7 後の工程で確かめる情報（担当・時点・方法）
        lt = r["later"]
        if lt is not None:
            if not lt["what"] or not lt["how"] or lt["when"] not in WHENS or \
                    (lt["owner"] != INTEG and lt["owner"] not in children):
                probs.append(_problem("P7", "検証方法の不足", f"{iid} の later（後で確かめる対象・担当・時点・方法）が足りないか、"
                                      "使えない値です。", **where))
            elif lt["when"] == "工程の検証" and lt["owner"] == INTEG:
                probs.append(_problem("P7", "検証方法の不足", f"{iid} の later は統合が担当なので、工程の検証では確かめられません。", **where))
            elif lt["when"] == "工程の検証" and owner in children and lt["owner"] in children and \
                    lt["owner"] not in dependents(children, [owner]):
                probs.append(_problem("P7", "検証方法の不足", f"{iid} の later の担当 {lt['owner']} は、{owner} の成果物の後に"
                                      "動く工程ではありません。", **where))
    # P6 一覧の項目の網羅（全体の計画。Python が原文と資料から数えた項目。K1 では R15・R19。採点と同じ一覧を使う）
    if root:
        for rid, want in terms.items():
            text = " ".join(expand_ranges(r["quote"] + " " + r["point"]) for r in rows if r["requirement_id"] == rid)
            missing = [w for w in want if not has_term(text, w)]
            if missing and any(r["requirement_id"] == rid for r in rows):
                own = sorted({r["owner"] for r in rows if r["requirement_id"] == rid and r["owner"] in children})
                probs.append(_problem("P6", "抽出漏れ", f"要望 {rid} の要求項目に、原文と資料の次の項目がありません："
                                      f"{', '.join(missing)}", items=[r["id"] for r in rows if r["requirement_id"] == rid],
                                      children=own, requirement_ids=[rid]))
    return probs


# ---------------------------------------------------------------- AI の検証の答えの検査

def check_extract(value, universe, texts, rows):
    """抽出の検証の答え。要望ごとに1件。不足は、原文から確かめられる引用が必要（なければ判断不能）。"""
    raw = value.get("requirements") if isinstance(value, dict) and isinstance(value.get("requirements"), list) else []
    seen = {}
    for it in raw:
        if isinstance(it, dict) and isinstance(it.get("id"), str):
            seen.setdefault(it["id"].strip(), []).append(it)
    out, probs = {}, []
    for rid in universe:
        entries = seen.get(rid) or []
        if len(entries) != 1:
            res = {"result": "判断不能", "replaced": "回答漏れ" if not entries else "重複", "missing": [], "reason": ""}
        else:
            it = entries[0]
            res = {"result": it.get("result") if it.get("result") in EXTRACT_RESULTS else "判断不能",
                   "replaced": None if it.get("result") in EXTRACT_RESULTS else "結果が3つのどれでもない",
                   "missing": [], "reason": str(it.get("reason") or "")}
            if res["result"] == "不足":
                miss = [m for m in it.get("missing") or [] if isinstance(m, dict)]
                ok = [m for m in miss if quote_found(m.get("quote"), texts)]
                res["missing"] = [{"quote": str(m.get("quote")), "detail": str(m.get("detail") or "")} for m in ok]
                if not ok:
                    res.update(result="判断不能", replaced="不足の根拠を確かめられない")
        out[rid] = res
        if res["result"] != "網羅":
            mine = [r for r in rows if r["requirement_id"] == rid]
            detail = ("要求項目に含まれていない内容：" + "；".join(f"{m['detail']}（原文：{m['quote']}）" for m in res["missing"])
                      if res["result"] == "不足" else f"抽出の検証で判断できませんでした（{res['replaced'] or res['reason']}）。")
            probs.append(_problem("A0", "抽出漏れ" if res["result"] == "不足" else "判断不能", f"要望 {rid}：{detail}",
                                  items=[r["id"] for r in mine], requirement_ids=[rid],
                                  children=[r["owner"] for r in mine if r["owner"] != INTEG]))
    unknown = sorted(set(seen) - set(universe))
    return {"requirements": out, "unknown_ids": unknown}, probs


def check_assign(value, rows, children):
    """割り当ての検証の答え。行ごとに1件。不合格は種類と内容が必要。plan_findings は行に結び付かない問題。"""
    ids = [r["id"] for r in rows]
    by_id = {r["id"]: r for r in rows}
    raw = value.get("rows") if isinstance(value, dict) and isinstance(value.get("rows"), list) else []
    seen = {}
    for it in raw:
        if isinstance(it, dict) and isinstance(it.get("id"), str):
            seen.setdefault(it["id"].strip(), []).append(it)
    out, probs = {}, []
    for rid in ids:
        entries = seen.get(rid) or []
        r = by_id[rid]
        where = dict(items=[rid], requirement_ids=[r["requirement_id"]], children=[r["owner"]] if r["owner"] in children else [])
        if len(entries) != 1:
            res = {"result": "判断不能", "kinds": [], "detail": "", "replaced": "回答漏れ" if not entries else "重複"}
        else:
            it = entries[0]
            kinds = [k for k in it.get("kinds") or [] if k in ASSIGN_KINDS] if isinstance(it.get("kinds"), list) else []
            res = {"result": it.get("result") if it.get("result") in ROW_RESULTS else "判断不能", "kinds": kinds,
                   "detail": str(it.get("detail") or ""), "replaced": None}
            if it.get("result") not in ROW_RESULTS:
                res["replaced"] = "結果が3つのどれでもない"
            elif res["result"] == "不合格" and (not kinds or not res["detail"].strip()):
                res.update(result="判断不能", replaced="不合格の種類か内容がない")
        out[rid] = res
        if res["result"] == "不合格":
            for k in res["kinds"]:
                probs.append(_problem("A", k, f"{rid}：{res['detail']}", **where))
        elif res["result"] == "判断不能":
            probs.append(_problem("A", "判断不能", f"{rid}：割り当ての検証で判断できませんでした（{res['replaced'] or res['detail']}）。", **where))
    findings = []
    for f in value.get("plan_findings") or [] if isinstance(value, dict) and isinstance(value.get("plan_findings"), list) else []:
        if not isinstance(f, dict) or f.get("kind") not in PLAN_KINDS or not str(f.get("detail") or "").strip():
            continue
        its = [i for i in f.get("items") or [] if i in by_id] if isinstance(f.get("items"), list) else []
        findings.append({"kind": f["kind"], "detail": str(f["detail"]), "items": its})
        probs.append(_problem("A", f["kind"], f"計画：{f['detail']}", items=its,
                              requirement_ids=[by_id[i]["requirement_id"] for i in its],
                              children=[by_id[i]["owner"] for i in its if by_id[i]["owner"] in children]))
    return {"rows": out, "plan_findings": findings, "unknown_ids": sorted(set(seen) - set(ids))}, probs


# ---------------------------------------------------------------- 検証の時点ごとの確かめる行（checks）

def make_checks(rows, node_id):
    """行の検証方法と later から、確かめる項目（check）を作る。target は、確かめる工程（('node', 子の id)・('integ', この
    仕事)・('final', None)）。人間の確認は、無人の実行では最終検証に引き継ぐ。"""
    checks = []
    for r in rows:
        v = r["verify"]
        entries = [(r["id"], v["method"], v["kind"], v["terms"], v["when"], r["owner"], v["how"], r["point"])]
        if r["later"]:
            lt = r["later"]
            entries.append((f"{r['id']}-後", "AI", "", [], lt["when"], lt["owner"], lt["how"], lt["what"]))
        for cid, method, kind, terms, when, owner, how, what in entries:
            if method == "人間" or when == "最終検証":
                target = ("final", None)
            elif when == "統合" or owner == INTEG:
                target = ("integ", node_id)
            else:
                target = ("node", owner)
            checks.append({"id": cid, "row": r["id"], "requirement_id": r["requirement_id"], "method": method, "kind": kind,
                           "terms": terms, "when": when, "owner": owner, "how": how, "what": what,
                           "artifact": r["artifact"], "file": artifact_file(r), "target": list(target),
                           "quote": r["quote"]})
    return checks


def machine_result(check, files, tests):
    f = check["file"]
    if check["kind"] == "試験の実行":
        ok = bool(tests) and bool(tests.get("targets")) and not tests.get("failed") and not tests.get("collect_errors") \
            and not tests.get("runner_error")
        return ok, "試験がすべて通った" if ok else "試験が通っていない（または試験がない）"
    if check["kind"] == "ファイルの存在":
        ok = f in files or (f.endswith("/") and any(p.startswith(f) for p in files))
        return ok, "ファイルがある" if ok else f"{f} がない"
    text = files.get(f) or ""
    missing = [t for t in check["terms"] if t not in text]
    return not missing, "語がすべてある" if not missing else f"{f} に次の語がない: {', '.join(missing)}"


# ---------------------------------------------------------------- CRFP

class CRFP(fm.CRF):
    """CRF に、分解の時点の対応表と計画の検証を加えた新方式（QT-P12）。"""

    def __init__(self, task, runner, spec, terms=None):
        super().__init__(task, runner)
        self.spec = spec
        self.universe = [i["id"] for i in spec.items(task)]
        self.terms = terms if terms is not None else (spec.trace_terms(task) if hasattr(spec, "trace_terms") else {})
        self.split_nodes = set()
        self.held_ids = set()  # 保留した子作業と、統合を保留したノード（再検証などで解除しない）
        self.final_checks = []
        self.trace["plan_checks"] = []
        self.trace["held"] = []
        self.r.w.write("rules/plancheck.md", PLANCHECK_RULES)

    # ---- 判断
    def _decide_extra(self, node):
        return root_guide(self.universe) if node["id"] == "N" else (child_guide(node) if node.get("items") else None)

    def _reads(self, node, extra=()):
        reads = super()._reads(node, extra)
        if node.get("items"):
            reads = reads + [(f"nodes/{node['id']}/trace.json", "この仕事の要求項目と、その確かめ方（対応表。実行担当と検証担当が共通に参照する）")]
        return reads

    def decide(self, node, record, forced):
        plan = super().decide(node, record, forced)
        if plan is None or not plan.get("children") or (node["id"] != "N" and not node.get("items")):
            return plan
        d = self._node_dir(node)
        attempt = 2 if record.get("repaired") else 1
        prev = f"{d}/plan-{attempt}{'-forced' if forced else ''}.json"
        history = []
        rows, probs, detail = self.plan_quality(node, plan, f"{'f' if forced else ''}1")
        history.append({"plan": prev, "problems": probs, **detail})
        k = 0
        while probs and k < PLAN_REPAIRS:
            k += 1
            new, rel = self._trace_repair(node, record, prev, probs, k, forced)
            if new is None:
                history.append({"plan": rel, "invalid": True})
                break
            plan, prev = new, rel
            rows, probs, detail = self.plan_quality(node, plan, f"{'f' if forced else ''}{k + 1}")
            history.append({"plan": prev, "problems": probs, **detail})
        record["plan_check"] = {"history": history, "repairs": k, "final_problems": probs}
        self.trace["plan_checks"].append({"node": node["id"], "attempts": len(history), "repairs": k,
                                          "first_problems": len(history[0]["problems"]),
                                          "final_problems": len(probs),
                                          "first_kinds": sorted({p["kind"] for p in history[0]["problems"]}),
                                          "final_kinds": sorted({p["kind"] for p in probs})})
        node["_trace_rows"], node["_plan_problems"] = rows, probs
        return plan

    def _trace_repair(self, node, record, prev_rel, problems, k, forced):
        d = self._node_dir(node)
        plan_rel = f"{d}/plan-t{k}{'-forced' if forced else ''}.json"
        lines = ["## 計画の検証で見つかった問題（直した plan を、書き出し先に書き直してください）", f"前回の plan: /work/{prev_rel}"]
        lines += [f"- [{p['check']}・{p['kind']}] {p['detail']}" for p in problems]
        extra = "\n".join(lines) + "\n\n" + (self._decide_extra(node) or "")
        if forced:
            extra = "\n".join(["## 強制分割", fm.FORCED_HEAD] + [f"- {p}" for p in forced] + [fm.FORCED_TAIL]) + "\n\n" + extra
        tag = "decide_trace_repair" + ("-forced" if forced else "")
        rel = f"{d}/{tag}-{k}.instruction.md"
        text = fm.render_instruction(self.task, node, "decide_repair", f"t{k}", [plan_rel], self._reads(node), extra)

        def validate():
            value = fm.read_json(self.r.w.work / plan_rel)
            if value is None:
                return {"plan": None, "problems": ["JSONオブジェクトとして読めません。"]}
            errs = self.check_plan(value, node, forced)
            ok = not errs and value.get("children")
            return {"plan": value if ok else None, "problems": errs or ([] if ok else ["children が空です。"])}

        out = self.r.run_step(f"{node['id']}/{tag}/{k}", "decide_repair", node["id"], rel, text,
                              fm.Allowed(files=[plan_rel]), self._reads(node), validate)
        return out["plan"], plan_rel

    def plan_quality(self, node, plan, tag):
        """機械検査、通れば AI の検証（全体は抽出と割り当て、子の計画は割り当て）。"""
        root = node["id"] == "N"
        rows, probs = parse_rows(plan, node, self.universe, root)
        probs += machine_check(rows, plan, node, self.task, self.universe, self.terms, root) if rows else []
        detail = {"machine": [p for p in probs], "extract": None, "assign": None}
        if probs:
            return rows, probs, detail
        d = self._node_dir(node)
        rows_rel = f"{d}/trace-check-{tag}.json"
        children = child_map(plan)
        self.r.w.write(rows_rel, json.dumps({"rows": [{**r, "done_when_text": [self._dw_text(children, x) for x in r["done_when"] or []]}
                                                       for r in rows],
                                             "children": [{k: c.get(k) for k in ("id", "goal", "output", "depends_on",
                                                                                 "done_when", "files")} for c in children.values()]},
                                            ensure_ascii=False, indent=1) + "\n")
        if root:
            ext, p = self._extract_check(node, rows, rows_rel, tag)
            detail["extract"] = ext
            probs += p
        asg, p = self._assign_check(node, rows, rows_rel, tag, children)
        detail["assign"] = asg
        probs += p
        return rows, probs, detail

    @staticmethod
    def _dw_text(children, ref):
        m = re.fullmatch(r"(C\d+)-K(\d+)", ref)
        if not m or m.group(1) not in children:
            return f"{ref}: （なし）"
        dws = children[m.group(1)].get("done_when") or []
        k = int(m.group(2))
        return f"{ref}: {dws[k - 1]}" if 1 <= k <= len(dws) else f"{ref}: （なし）"

    def _check_step(self, node, name, tag, body, out_rel, validate):
        d = self._node_dir(node)
        rel = f"{d}/{name}-{tag}.instruction.md"
        text = "\n".join([f"# 作業指示（計画の検証：{'要求項目の抽出' if name == 'plancheck_extract' else '工程への割り当て'}、"
                          f"ノード: {node['id']}、{tag}）", "", body, "", "## 書き出し先（これ以外のファイルは書かない）",
                          f"- /work/{out_rel}", "", "## 終わり方", "書き出し先のファイルを書き終えたら、短く報告して終えてください。"]) + "\n"
        prompt = ("QT-P12 の計画の検証担当です。次のファイルを読み、その規則と作業指示に従って検証してください。\n"
                  f"- /work/rules/common.md と /work/rules/plancheck.md（作業の規則）\n- /work/{rel}（この検証の作業指示）")
        reads = fm.base_reads(self.task) + [(f"request/inputs/{x['file']}", f"{x['id']} {x['name']}") for x in self.task["data"]]
        # 計画の検証は、最終検証の判定と同じ上限（ターン・時間・予算）で起動する（原文と資料を読むため）
        return self.r.run_step(f"{node['id']}/{name}/{tag}", "plan_check", node["id"], rel, text,
                               fm.Allowed(files=[out_rel]), reads, validate, turns=fv.FV_TURNS, prompt=prompt,
                               limit_class="fv")

    def _extract_check(self, node, rows, rows_rel, tag):
        d = self._node_dir(node)
        out_rel = f"{d}/plancheck-extract-{tag}.json"
        body = "\n".join([
            "## 確かめること（人間の要望の原文から要求項目への分解）",
            f"判断担当が、人間の要望を要求項目に分けました（/work/{rows_rel} の rows の requirement_id・quote・point）。"
            "要望ごとに、原文が求める内容（一覧の項目・数値・条件・対象の範囲）が、要求項目に漏れなく、狭めず、変えずに含まれているかを確かめてください。",
            "要求項目の一覧を正しいものとして前提にしないでください。原文と資料（/work/request/inputs/）から自分で数えて照合してください。",
            "- 網羅：原文の内容がすべて要求項目に含まれている。",
            "- 不足：含まれていない内容がある。missing に、その内容を原文か資料から改変せずに写した引用（file と quote）と、何が足りないか（detail）を書く。",
            "- 判断不能：決められない。",
            f"対象の要望（それぞれ1件ずつ）：{', '.join(self.universe)}。L1 は request.md の成果物の配置、R21 は request.md の「決めたことは要求仕様か設計に書く。」です。",
            "", "## 読むファイル", f"- /work/{rows_rel}（判断担当の要求項目と対応表）",
            "- /work/request/request.md、/work/request/requirements.md、/work/request/supplement.md、/work/request/inputs/（人間の要望の原文と資料）",
            "", "## 書き出し方", "次の形式の JSON オブジェクトだけを書いてください。",
            '{"requirements":[{"id":"R1","result":"網羅","missing":[],"reason":"一文"},'
            '{"id":"R2","result":"不足","missing":[{"file":"request/requirements.md","quote":"原文から写した引用","detail":"足りない内容"}],"reason":"一文"}]}'])
        texts = originals(self.task)

        def validate():
            value, _ = check_extract(fm.read_json(self.r.w.work / out_rel), self.universe, texts, rows)
            return value

        value = self._check_step(node, "plancheck_extract", tag, body, out_rel, validate)
        probs = []
        for rid, res in value["requirements"].items():
            if res["result"] != "網羅":
                mine = [r for r in rows if r["requirement_id"] == rid]
                detail = ("要求項目に含まれていない内容：" + "；".join(f"{m['detail']}（原文：{m['quote']}）" for m in res["missing"])
                          if res["result"] == "不足" else f"抽出の検証で判断できませんでした（{res['replaced'] or res['reason']}）。")
                probs.append(_problem("A0", "抽出漏れ" if res["result"] == "不足" else "判断不能", f"要望 {rid}：{detail}",
                                      items=[r["id"] for r in mine], requirement_ids=[rid],
                                      children=[r["owner"] for r in mine if r["owner"] != INTEG]))
        return value, probs

    def _assign_check(self, node, rows, rows_rel, tag, children):
        d = self._node_dir(node)
        out_rel = f"{d}/plancheck-assign-{tag}.json"
        base = ("人間の要望の原文" if node["id"] == "N" else
                f"この仕事の要求項目（/work/nodes/{node['id']}/trace.json）と、人間の要望の原文")
        body = "\n".join([
            "## 確かめること（要求項目から各工程への割り当て）",
            f"/work/{rows_rel} の rows の行ごとに、{base}と照合して、次を確かめてください。children は子作業の計画です。",
            "- 内容の縮小・変更：担当工程の完了条件（done_when_text）や point が、要求項目の内容を狭めたり変えたりしていないか。",
            "- 矛盾：完了条件どうし、完了条件と原文・資料が矛盾していないか。",
            "- 完了条件の不足：完了条件を満たせば、その要求項目を満たしたと言えるか。",
            "- 検証方法の不足：検証方法と時点で、その要求項目の達成を確かめられるか。確かめるのに必要な成果物が、その時点でそろっているか。",
            "行ごとに result を「合格」「不合格」「判断不能」のどれかにし、不合格なら kinds（上の4つから）と detail を書いてください。",
            "特定の行に結び付かない問題（どの工程にも割り当てられていない作業、確かめる工程がない、など）は plan_findings に書いてください"
            f"（kind は {', '.join(PLAN_KINDS)} のどれか）。",
            f"確かめる行（それぞれ1件ずつ）：{', '.join(r['id'] for r in rows)}",
            "", "## 読むファイル", f"- /work/{rows_rel}（対応表と子作業の計画）",
            "- /work/request/request.md、/work/request/requirements.md、/work/request/supplement.md、/work/request/inputs/（人間の要望の原文と資料）",
            "", "## 書き出し方", "次の形式の JSON オブジェクトだけを書いてください。",
            '{"rows":[{"id":"R1.1","result":"合格","kinds":[],"detail":""},{"id":"R2.1","result":"不合格","kinds":["完了条件の不足"],"detail":"具体的な不足"}],'
            '"plan_findings":[{"kind":"検証方法の不足","items":["R3.1"],"detail":"具体的な問題"}]}'])

        def validate():
            value, _ = check_assign(fm.read_json(self.r.w.work / out_rel), rows, children)
            return value

        value = self._check_step(node, "plancheck_assign", tag, body, out_rel, validate)
        _, probs = check_assign({"rows": [{"id": k, **v} for k, v in value["rows"].items()],
                                 "plan_findings": value["plan_findings"]}, rows, children)
        return value, probs

    # ---- 分割（保留と、要求項目の引き継ぎ）
    def split(self, node, depth, plan, record):
        rows = node.pop("_trace_rows", None) or []
        probs = node.pop("_plan_problems", None) or []
        children = child_map(plan)
        self.split_nodes.add(node["id"])
        checks = make_checks(rows, node["id"])
        held = dependents(children, {c for p in probs for c in p["children"]})
        hold_integ = bool(held) or any(INTEG in [r["owner"] for r in rows if r["id"] in p["items"]] for p in probs)
        d = self._node_dir(node)
        self.r.w.write(f"{d}/plan-trace.json", json.dumps({"rows": rows, "checks": checks, "problems": probs,
                                                           "held": sorted(held), "hold_integration": hold_integ},
                                                          ensure_ascii=False, indent=1) + "\n")
        record["trace_rows"] = len(rows)
        record["held_children"] = sorted(f"{node['id']}.{c}" for c in held)
        record["integration_held"] = hold_integ
        node["integ_checks"] = [c for c in checks if c["target"][0] == "integ"]
        self.final_checks += [c for c in checks if c["target"][0] == "final"]
        if probs:  # 計画の検証が直らなかった：計画の未解決（親と最終検証に引き継ぐ）
            key = f"{node['id']}:plan"
            info = {"node": key, "files": [], "requirement_ids": sorted({r for p in probs for r in p["requirement_ids"]}
                                                                        or set(node["req_ids"])),
                    "done_when": node["done_when"], "file": f"{d}/plan-unresolved.json",
                    "problems": [f"計画の検証の未解決 [{p['check']}・{p['kind']}] {p['detail']}" for p in probs]}
            self.r.w.write(info["file"], json.dumps(info, ensure_ascii=False, indent=1) + "\n")
            self.unresolved[key] = info
            record["plan_unresolved"] = True
        # 以下は CRF.split と同じ（保留した子作業は実行しない。子作業に要求項目と確かめる行を渡す）
        record["plan"] = {"children": [{**{k: c.get(k) for k in ("id", "goal", "output", "requirement_ids", "data_ids",
                                                                 "depends_on", "done_when", "files")},
                                        "derived_ids": fm.derived_ids(c)} for c in plan["children"]],
                          "integration": plan.get("integration"), "common": plan.get("common")}
        node["integration"] = {i["requirement_id"]: str(i.get("reason") or "") for i in plan.get("integration") or []}
        common_ids = list(node.get("common_ids") or [])
        common_texts = list(node.get("common_texts") or [])
        for c in (c.strip() for c in plan.get("common") or []):
            target = common_ids if fm.REQ_ID.match(c) else common_texts
            if c not in target:
                target.append(c)
        files_of, child_files = {}, []
        for child in plan["children"]:
            cid = f"{node['id']}.{child['id']}"
            files_of[child["id"]] = list(child["files"])
            child_files += list(child["files"])
            if child["id"] in held:
                self._hold(cid, child, probs, depth + 1)
                continue
            reads = list(node["reads"])
            for dep in child["depends_on"]:
                reads += [(f, f"{node['id']}.{dep}") for f in files_of[dep]]
            items = [r for r in rows if r["owner"] == child["id"]]
            sub = {"id": cid, "goal": child["goal"], "output": child["output"], "final": False,
                   "req_ids": child["requirement_ids"], "data_ids": child["data_ids"], "reads": reads,
                   "files": list(child["files"]), "done_when": list(child["done_when"]),
                   "common_ids": common_ids, "common_texts": common_texts,
                   "items": items, "checks": [c for c in checks if c["target"] == ["node", child["id"]]]}
            if items or sub["checks"]:
                self.r.w.write(f"nodes/{cid}/trace.json", json.dumps(
                    {"items": items, "checks": sub["checks"],
                     "note": "この仕事の要求項目（親の対応表から）と、この仕事の検証で確かめる行。実行担当と検証担当が共通に参照する。"},
                    ensure_ascii=False, indent=1) + "\n")
            record["children"].append(cid)
            self.solve(sub, depth + 1)
            current, _ = self.r.w.scan()
            for f in child["files"]:
                self.baseline[f] = current.get(f"deliverable/{f}")
        if node["id"] == "N":
            self.root_child_files = list(child_files)
        if hold_integ:  # 統合も保留：この仕事を未解決として親と最終検証に引き継ぐ
            record["decision_note"] = "integration_held"
            self.held_ids.add(node["id"])
            return self.mark_unresolved(node, record, [f"保留：計画の検証の未解決のため、統合を行わなかった"
                                                       f"（保留した子作業: {', '.join(record['held_children']) or 'なし'}）"])
        self.integrate(node, record, child_files)

    def _hold(self, cid, child, probs, depth):
        mine = [p for p in probs if child["id"] in p["children"]]
        rec = {"id": cid, "depth": depth, "req_ids": list(child["requirement_ids"]), "files": list(child["files"]),
               "decision": "held", "held": True, "verifications": [], "children": [], "retries": 0, "returns": [],
               "integrate_steps": 0, "done_when": list(child["done_when"]),
               "held_by": [f"[{p['check']}・{p['kind']}] {p['detail']}" for p in mine] or ["依存先の子作業が保留"]}
        self.trace["nodes"].append(rec)
        self.trace["held"].append(cid)
        self.held_ids.add(cid)
        rel = f"nodes/{cid}/unresolved.json"
        info = {"node": cid, "files": list(child["files"]), "requirement_ids": list(child["requirement_ids"]),
                "done_when": list(child["done_when"]), "file": rel,
                "problems": [f"保留：計画の検証の未解決の影響を受けるため、実行しなかった。{x}" for x in rec["held_by"]]}
        self.r.w.write(rel, json.dumps({k: v for k, v in info.items() if k != "file"}, ensure_ascii=False, indent=1) + "\n")
        self.unresolved[cid] = info
        rec["unresolved"] = True

    # ---- 検証（対応表の行の合否）
    def _row_hook(self, node, n, kind_label, tests_rel):
        is_integ = str(n).startswith("i")
        if is_integ:
            checks = list(node.get("integ_checks") or [])
            if node["id"] in self.split_nodes:  # 分けたノードの「工程の検証」の行は、その統合の検証で確かめる
                checks += list(node.get("checks") or [])
        elif node["id"] in self.split_nodes:
            return None
        else:
            checks = list(node.get("checks") or [])
        if not checks:
            return None
        files, _ = self.r.w.deliverable()
        tests = fm.read_json(self.r.w.work / tests_rel) if tests_rel else None
        machine = {c["id"]: machine_result(c, files, tests) for c in checks if c["method"] == "機械"}
        ai = [c for c in checks if c["method"] != "機械"]
        rel = f"{self._node_dir(node)}/rows-{n}.json"
        self.r.w.write(rel, json.dumps({"checks": checks, "machine": {k: {"pass": v[0], "detail": v[1]} for k, v in machine.items()}},
                                       ensure_ascii=False, indent=1) + "\n")
        lines = ["## 対応表の行（QT-P12。実行担当と同じ行を、検証でも確かめる）",
                 f"/work/{rel} に、この検証で確かめる対応表の行があります。runner が確かめた機械の行の結果も、そこにあります。"]
        if ai:
            lines += ["次の行のそれぞれについて、review ファイルの rows に、合否を1件ずつ書いてください"
                      '（{"rows":[{"id":"行の ID","result":"合格","detail":"根拠か、不合格の内容"}]}。result は 合格・不合格・判断不能）。']
            lines += [f"- 行 {c['id']}（{c['method']}）: {c['what']}／確かめ方: {c['how']}（成果物: {c['artifact']}）" for c in ai]
        lines += ["対応表の行のどれかが合格でなければ、検証は不合格になります。"]

        def check(value):
            raw = value.get("rows") if isinstance(value, dict) and isinstance(value.get("rows"), list) else []
            seen = {}
            for it in raw:
                if isinstance(it, dict) and isinstance(it.get("id"), str):
                    seen.setdefault(it["id"].strip(), []).append(it)
            out = []
            for c in checks:
                if c["id"] in machine:
                    ok, why = machine[c["id"]]
                    out.append({"id": c["id"], "result": "合格" if ok else "不合格", "detail": f"機械（runner）：{why}",
                                "file": c["file"]})
                    continue
                entries = seen.get(c["id"]) or []
                if len(entries) != 1:
                    out.append({"id": c["id"], "result": "判断不能", "detail": "回答漏れ" if not entries else "重複",
                                "file": c["file"]})
                    continue
                res = entries[0].get("result")
                out.append({"id": c["id"], "result": res if res in ROW_RESULTS else "判断不能",
                            "detail": str(entries[0].get("detail") or ""), "file": c["file"]})
            return out

        return {"reads": [(rel, "この検証で確かめる対応表の行")], "extra": "\n".join(lines), "check": check}

    def recheck_unresolved(self, node, record, child_files):
        """保留した作業は、完了条件での再検証で解除しない（実行していない。計画の未解決が残っている）。"""
        held = {k: self.unresolved.pop(k) for k in list(self.unresolved) if k in self.held_ids}
        try:
            super().recheck_unresolved(node, record, child_files)
        finally:
            self.unresolved.update(held)

    # ---- 終わり
    def run(self):
        trace = super().run()
        for c in self.final_checks:  # 最終検証の時点の行と、人間の確認の行：最終検証に引き継ぐ（根拠付きの解消まで未解決）
            key = f"対応表:{c['id']}"
            self.unresolved[key] = {
                "node": key, "files": [c["file"]] if c["file"] else [], "requirement_ids": [c["requirement_id"]],
                "done_when": None, "file": "",
                "problems": [f"後の工程で確かめる行（{c['when']}、{c['method']}）：{c['what']}。確かめ方：{c['how']}"
                             f"（成果物: {c['artifact']}）。成果物で確かめられたら、根拠を挙げて解消としてください。"]}
        trace["final_checks"] = [c["id"] for c in self.final_checks]
        reasons = [f"unresolved:{k}" for k in self.unresolved] + [r for r in trace["incomplete_reasons"]
                                                                   if not r.startswith("unresolved:")]
        trace["completion"] = "incomplete" if reasons else "complete"
        trace["incomplete_reasons"] = reasons
        trace["unresolved"] = [{"id": k, **{f: v[f] for f in ("files", "requirement_ids", "problems")}}
                               for k, v in self.unresolved.items()]
        return trace
