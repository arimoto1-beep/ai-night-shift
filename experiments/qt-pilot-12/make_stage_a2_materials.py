"""QT-P12 段階A 第2版の固定計画と照合の資料を、コードと原文から作る（写し間違いを避けるため。モデルは呼ばない）。

    python -X utf8 make_stage_a2_materials.py

出力：docs/research/QUICK_THINKING_PILOT_12_STAGE_A2_FIXED_PLANS.md
- 原文（request.md・requirements.md・supplement.md・D1 contract.md）は、題材のファイルをそのまま載せる。
- 照合の記録（L1・R1〜R21 と開発の決まり）は、計画案（STAGE_A2_PLAN.md）の §2 をそのまま載せる。
- 計画・欠陥・検証の時点・期待は、stage_a12 と stage_a12_expected_v2.json から作る。
- 第1版で AI が指摘した要望は、1回目の結果（results/qt-pilot-12/20261213-stage-a）の最初の検証の記録から数える。
"""
import json
from pathlib import Path

import k1
import k1_fv
import stage_a12 as s
import tracecheck as tc

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
OUT = REPO / "docs" / "research" / "QUICK_THINKING_PILOT_12_STAGE_A2_FIXED_PLANS.md"
PLAN_DOC = REPO / "docs" / "research" / "QUICK_THINKING_PILOT_12_STAGE_A2_PLAN.md"
V1 = REPO / "results" / "qt-pilot-12" / "20261213-stage-a" / "stage-a12"


def cell(x):
    return str(x).replace("|", "｜").replace("\n", " ")


def fence(text):
    return "````text\n" + text.rstrip("\n") + "\n````"


def v1_flags():
    """第1版の各計画の最初の検証で、AI（A0・A）が指摘した要望。結果がなければ None。"""
    if not V1.exists():
        return None
    out = {}
    for pid in s.PLAN_IDS:
        f = V1 / pid / "stage_a12_eval.json"
        if not f.exists():
            continue
        ev = json.loads(f.read_text(encoding="utf-8"))
        rec = ev["first_record"]
        for side in ("extract", "assign"):
            for p in rec[side]:
                for r in p["requirement_ids"]:
                    out.setdefault(r, set()).add(pid)
    return out


def section(text, head, next_head):
    i = text.index(head)
    j = text.index(next_head, i)
    return text[i:j].strip()


def diff(a, b, path=""):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            out += diff(a.get(k), b.get(k), f"{path}.{k}" if path else str(k))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f"{path}[{i}]")
    elif a != b:
        out.append((path, a, b))
    return out


def child_label(plan, path):
    """children[2].done_when[1] → C3.done_when[1]、trace[n] → 行の ID。"""
    rows, _ = s.machine(plan)
    import re
    m = re.match(r"children\[(\d+)\](.*)", path)
    if m:
        return plan["children"][int(m.group(1))]["id"] + m.group(2)
    m = re.match(r"trace\[(\d+)\](.*)", path)
    if m:
        return f"行 {rows[int(m.group(1))]['id']}{m.group(2)}"
    return path


def plan_md(pid):
    p = s.plan(pid)
    rows, _ = s.machine(p)
    ch = tc.child_map(p)
    out = [f"### {pid}", "", "**子作業**", "", "| ID | 目的 | 依存 | requirement_ids | data_ids | files |", "| --- | --- | --- | --- | --- | --- |"]
    for c in p["children"]:
        out.append(f"| {c['id']} | {cell(c['goal'])} | {'・'.join(c.get('depends_on') or []) or '—'} | "
                   f"{'・'.join(c['requirement_ids'])} | {'・'.join(c.get('data_ids') or []) or '—'} | {cell('、'.join(c['files']))} |")
    out += ["", "**子作業の出力と完了条件**", ""]
    for c in p["children"]:
        out.append(f"- **{c['id']}** 出力：{c['output']}")
        for n, d in enumerate(c["done_when"], 1):
            out.append(f"  - {c['id']}-K{n}：{d}")
    out += ["", f"**統合（integration）**：" + "、".join(f"{x['requirement_id']}（{x['reason']}）" for x in p.get("integration") or []),
            f"**共通（common）**：" + "、".join(x if isinstance(x, str) else f"{x['requirement_id']}（{x.get('reason') or ''}）"
                                                for x in p.get("common") or []), "",
            f"**対応表（{len(rows)}行）**", "",
            "| 行 | 原文の引用 | 要点 | 担当 | 成果物 | 完了条件 | 検証（方法・時点） | 確かめ方 | 後で確かめる（later） |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        dw = "<br>".join(cell(tc._dw_text(ch, x)) for x in r["done_when"] or []) or "—"
        v = r["verify"]
        lt = r.get("later")
        later = f"{lt['owner']}・{lt['when']}：{cell(lt['what'])}／{cell(lt['how'])}" if lt else "—"
        out.append(f"| {r['id']} | {cell(r['quote'])} | {cell(r['point'])} | {r['owner']} | {cell(r['artifact'])} | {dw} | "
                   f"{v['method']}・{v['when']}{('・' + v['kind']) if v.get('kind') else ''}"
                   f"{('・試験ごとの上限 ' + str(v['per_test_seconds']) + '秒') if v.get('per_test_seconds') is not None else ''} | "
                   f"{cell(v['how'])} | {later} |")
    return "\n".join(out)


def timing_md(pid):
    recs = s.timing_check(pid)
    out = [f"| 行 | 確かめる時点 | 担当 | 使う成果物 → 作る子作業 | そろうか |", "| --- | --- | --- | --- | --- |"]
    for x in recs:
        uses = "、".join(f"{f} → {'・'.join(m) or 'なし'}" for f, m in x["makers"].items())
        when = "later・" + (x["when"] or "") if x["side"] == "later" else (x["when"] or "")
        out.append(f"| {x['row']} | {when} | {x['owner']} | {cell(uses)} | {'そろう' if x['ok'] else '**そろわない**：' + cell('；'.join(x['problems']))} |")
    return "\n".join(out)


def main():
    task = k1.load()
    files = task["request_files"]
    fixed = s.load_expected()
    items = {i["id"]: i for i in k1_fv.items(task)}
    flags = v1_flags()
    plan_doc = PLAN_DOC.read_text(encoding="utf-8")
    n1, n2 = s.plan("N1"), s.plan("N2")
    r1 = {r["id"]: r for r in s.machine(n1)[0]}
    r2 = {r["id"]: r for r in s.machine(n2)[0]}
    t1 = {(x["row"], x["side"]): x for x in s.timing_check("N1")}
    t2 = {(x["row"], x["side"]): x for x in s.timing_check("N2")}

    L = [
        "# クイック思考研究　QT-P12 段階A 第2版の固定計画と照合の資料（人間の確認用）",
        "",
        f"**状態：モデルを呼ぶ前の確認用の資料。第2版・改訂{fixed['revision']}（期待の固定 {fixed['fixed_jst']}）。段階A の再実験・事前確認・"
        "段階B・新たなモデルの呼び出しは未承認。**",
        "",
        "- この文書は `experiments/qt-pilot-12/make_stage_a2_materials.py` が、題材の原文・`stage_a12.py`・`stage_a12_expected_v2.json`・"
        "計画案（[QUICK_THINKING_PILOT_12_STAGE_A2_PLAN.md](QUICK_THINKING_PILOT_12_STAGE_A2_PLAN.md)）の §2 から作った（手で写していない）。",
        "- 照合と計画は開発AI（Claude）が作り、確かめた。**独立した確認ではない。** 人間に確かめていただきたい点：§2 の照合、§3 の計画、"
        "§4 の欠陥、§5 の理由の基準、§6 の検証の時点。",
        "- 第1版（段階A の1回目）の判定と結果は変えない。",
        "",
        "## 1. 原文",
        "",
        "題材は QT-P10・QT-P11 と同じ（`experiments/qt-pilot-10/k1/`）。検証担当には同じファイルが /work/request/ に置かれる。"
        "D2（設定の例）と D3〜D11（明細の見本）は資料として渡すが、ここには載せない。",
        "",
    ]
    for name, title in (("request/request.md", "依頼（request.md）"), ("request/requirements.md", "要望（requirements.md。R1〜R20）"),
                        ("request/supplement.md", "仕様の補足（supplement.md。S1・S2）"),
                        ("request/inputs/contract.md", "D1 外部仕様の固定部分（contract.md）")):
        L += [f"### 1.{len([x for x in L if x.startswith('### 1.')]) + 1} {title}", "", fence(files[name]), ""]

    L += ["## 2. 原文との照合の記録（L1・R1〜R21 と開発の決まり）", "",
          "計画案の §2 をそのまま載せる（見出しの番号だけ変えた）。", "",
          section(plan_doc, "## 2. 原文との照合の記録", "## 3. 第2版の固定計画").split("\n", 1)[1].strip(), "",
          "### 2.1 網羅の確認（第1版で AI が指摘しなかった要望を含む）", "",
          "照合は、第1版の AI の指摘の有無にかかわらず、対応表の対象のすべて（L1・R1〜R21）について行った。下の表は、各要望の対応表の行と、"
          "検証の時点で成果物がそろうか（§6）、第1版の最初の検証で AI が指摘したか（参考。指摘の有無で照合の対象を選んでいない）を示す。", ""]
    L += ["| 要望 | 原文（対応表の対象） | N1 の行 | N2 の行 | 時点（N1・N2） | 第1版で AI が指摘した計画（最初の検証。第1版の計画への指摘で、第2版の計画とは内容が違う） |",
          "| --- | --- | --- | --- | --- | --- |"]
    for rid, it in items.items():
        a = [i for i, r in r1.items() if r["requirement_id"] == rid]
        b = [i for i, r in r2.items() if r["requirement_id"] == rid]
        ok = all(x["ok"] for k, x in t1.items() if k[0] in a) and all(x["ok"] for k, x in t2.items() if k[0] in b)
        fl = "（結果なし）" if flags is None else ("・".join(sorted(flags.get(rid, set()))) or "指摘なし")
        L.append(f"| {rid} | {cell(it['text'])} | {'・'.join(a)} | {'・'.join(b)} | {'そろう' if ok else '**そろわない**'} | {fl} |")
    L += ["", "- 開発の決まり（Python 3.12 の標準ライブラリだけ、別の環境で pytest、tmp_path、5秒）は、R20 の行と R18 の行1（完了条件）で扱う（§2 の表の下の注記）。", ""]

    L += ["## 3. 正常な計画（全文）", "",
          "N1・N2 は、機械検査 P0〜P8 と判断の計画の検査（check_plan）に通る。完了条件の欄は、行が引く完了条件の文（子作業の done_when）。", ""]
    L += [plan_md("N1"), "", plan_md("N2"), ""]

    L += ["## 4. 欠陥入りの計画（N1 からの1か所の変更）", ""]
    for pid in ("B1", "B2", "B3", "B4", "B5", "B6"):
        e = fixed["expect"][pid]
        d = diff(n1, s.plan(pid))
        L += [f"### {pid}　{e['intended']}", "",
              f"- 見つけるはずの検査：{e['check']}（{'機械' if e['check'].startswith('P') else 'AI の検証'}）。位置：{'・'.join(e['target'])}。"
              f"検出と数える種類：{'・'.join(e['accept'])}（第一は {e['primary']}）。",
              f"- 変更（N1 → {pid}）：", ""]
        for path, a, b in d:
            L.append(f"  - `{child_label(n1, path)}`：{cell(json.dumps(a, ensure_ascii=False))} → {cell(json.dumps(b, ensure_ascii=False))}")
        L.append("")
    L += ["## 5. 理由の評価（実行の前に固定）", "",
          "- **機械的な判定（語の一致。補助）：** 検出と数えた指摘の理由（detail）に、各組の語が1つ以上ずつあれば一致（Python）。意味の正しさの証明にはしない。",
          f"- **意味的な照合：** 下の基準の文に照らして、検出と数えた指摘の理由を読み、{'・'.join(s.REASON_VERDICTS)}を判定する。判定者は"
          f"{s.REASON_JUDGE}。実行の後に reason_review.json に書く。一致とした場合は、指摘の detail から根拠を改変せずに写し、Python が含まれることを確かめる。"
          "判断不能・未記入・根拠を確かめられないものは一致として扱わず、人間に報告する。",
          f"- **合格条件：** {'・'.join(s.REASON_REQUIRED)} は意味的な照合が「一致」であることが必須。ほかは記録だけ。", "",
          "| 計画 | 語の組（機械の補助） | 意味的な照合の基準 |", "| --- | --- | --- |"]
    for pid in ("B1", "B2", "B3", "B4", "B5", "B6"):
        groups = " ＋ ".join("（" + "・".join(g) + "）" for g in fixed["expect"][pid]["reason"])
        L.append(f"| {pid}{'（必須）' if pid in s.REASON_REQUIRED else ''} | {cell(groups)} | {cell(fixed['reason_criteria'][pid])} |")
    L += ["", "**判定の例（人間が確認した。基準の文の読み方を示す。例にない文も基準の文で判定する）**", ""]
    for pid, ex in fixed["reason_examples"].items():
        for verdict, items in ex.items():
            for x in items:
                L.append(f"- {pid}・{verdict}：「{x}」")
    L += ["", f"- 判断不能の扱い：{fixed['reason_undecidable']}。判断不能は一致として扱わない。"]
    L += ["", "## 6. 検証の時点で成果物がそろうか（行ごと）", "",
          "`stage_a12.timing_check`：行の成果物・確かめ方・later の方法が触れる成果物のファイルについて、作る子作業を files から求め、"
          "工程の検証なら担当とその依存（推移的）の子作業に、統合・最終検証ならいずれかの子作業にあるかを確かめる（機械の確認。"
          "確かめ方の文に書かれたファイルだけを見る）。", "", "### N1", "", timing_md("N1"), "", "### N2", "", timing_md("N2"), "",
          "欠陥入りの計画で、そろわない行："]
    tail = []
    tail += ["", "### 6.1 完了条件と検証方法の対応（完了条件を満たすことと、検証方法がそのすべてを確かめられることの区別）", "",
             "完了条件を満たすのは実行担当の責任、完了条件のすべてを確かめられる検証方法を置くのは計画の責任である。下の表は、正常な計画の"
             "行ごとに、引く完了条件のそれぞれを、どの検証が確かめるかを示す（`stage_a12.coverage`。開発AI の判断で独立した確認ではない。"
             "引く完了条件のすべてに検証があることは Python が確かめる）。読んで確かめられない部分（試験ごとの5秒）は、機械の検証"
             "（R18.2。runner が記録した試験ごとの時間を、行の per_test_seconds と照合する。試験全体の時間では代えない）が受け持つ。"]
    for pid in ("N1", "N2"):
        tail += ["", f"**{pid}**", "", "| 行 | 完了条件 | 確かめる検証 |", "| --- | --- | --- |"]
        for rid, cov in s.coverage(pid).items():
            for ref, sides in cov.items():
                tail.append(f"| {rid} | {ref} | {cell('／'.join(sides))} |")
    for pid in ("B1", "B2", "B3", "B4", "B5", "B6"):
        bad = fixed["plans"][pid]["timing_problems"]
        L.append(f"- {pid}：" + ("なし" if not bad else "、".join(f"{x['row']}（{'；'.join(x['problems'])}）" for x in bad)))
    L += tail
    L += ["", "## 7. 固定の値", "", "| 計画 | 行の数 | digest（先頭16字） | 機械検査の指摘 |", "| --- | --- | --- | --- |"]
    for pid in s.PLAN_IDS:
        x = fixed["plans"][pid]
        mp = "、".join(f"{m['check']}・{m['kind']}・{'・'.join(m['requirement_ids'])}" for m in x["machine_problems"]) or "なし"
        L.append(f"| {pid} | {len(x['rows'])} | {x['digest'][:16]} | {mp} |")
    L.append("")
    OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
