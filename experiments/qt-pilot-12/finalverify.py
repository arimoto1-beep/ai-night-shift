"""QT-P11 の最終検証（人間の承認 2026-12-13、docs/research/QUICK_THINKING_PILOT_11_PLAN.md §2）。

仕事の終了の共通処理として、工程の結果とは独立に runner（Python）が必ず起動する。AI の工程の生成で省略されない。
  1. 要望の原文が受け付けの時点と同じことを確かめる（sha256）。最終検証の前の成果物を runner/pre_fv/ に写す。
  2. 機械検査（題材が宣言した M1〜M4）を先に行う。機械で決まる項目は、AI に判定させない（二重に評価しない）。
  3. 残りの必須の要望を、まとまりごとに新しいセッションで AI に判定させる（達成・未達・判断不能、根拠、理由）。
     基準は要望の原文。AI が作った要求仕様は成果物の1つで、判定の基準ではない。改善提案は別の欄に分ける。
  4. Python が形式と根拠を検査する。引用がそのファイルにない判定は「判断不能（根拠を確かめられない）」に置き換える。
     Python が確かめるのは形式と根拠の存在までで、判定の意味の正しさは保証しない（研究の対象として測る）。
  5. 判断不能は、Python が用意した追加の証拠で1回だけ判定し直す。なお判断不能なら、人間の確認が必要な項目として残す。
  6. 合否は Python が要望ごとの状態から決める。必須の要望がすべて達成のときだけ完了。改善提案は合否に使わない。
  7. 未達があれば、方式ごとの差し戻し（fixer）で直し、機械検査をすべてやり直し、影響する項目だけ AI で判定し直す。
     最初の検証と、修正の後の検証2回まで（計3回）。上限に達して未達・判断不能が残れば、未完了として報告する。
     差し戻しは、要望の原文と完了の条件を変えない（指摘のファイルに明記する）。
"""

import json
import re
import shutil

import filemethod as fm

STATUSES = ("達成", "未達", "判断不能")
AI_METHODS = ("ai", "hybrid")  # hybrid：機械検査（存在・網羅）に通ったときに、AI が内容を判定する（2026-12-13、4回目の指示）
FV_ROUNDS = 3            # 最初の最終検証と、修正の後の最終検証2回まで（計画 §2.7）
FV_TURNS = 40            # 判定の1回の起動の最大ターン数（成果物の全体を読むため、工程の 20 より多くした）
FV_CALL_RESERVE = 40     # 最終検証のために、工程の起動の上限とは別に取っておく起動の回数
MIN_QUOTE = 4            # 根拠の引用の最小の長さ（空白を除いた文字数）
SPACE = re.compile(r"\s+")

RULES = """# 最終検証の担当の規則

あなたは、仕事の最後に行う最終検証の担当です。成果物（/work/deliverable/）が、人間の要望の原文にある必須の要望を満たしているかを、作業指示に挙げた要望ごとに判定してください。

## 判定の基準
- 基準は、人間の要望の原文です。原文は /work/request/request.md、/work/request/requirements.md と、そこから引かれる資料（/work/request/inputs/）です。
- 人間が確定した仕様の補足（/work/request/supplement.md）がある場合は、それも基準に含めます。補足が認めた実現方法を未達にしないでください。
- 成果物の中の要求仕様（docs/requirements.md）・設計・試験の設計は、AI が作った成果物の一部です。判定の基準ではありません。そこに書いてあっても、原文の要望を満たしていなければ未達です。
- 成果物が自分の範囲や対象を宣言していても、原文の要求は減りません。成果物の自己申告だけを根拠に、要望を達成や対象外と判定しないでください。
- 1つの成果物の責任範囲と、仕事全体の要求の範囲を区別してください。原文がある成果物に求めていることは、その成果物で確かめてください。要望が他の成果物で実現されている可能性があるときは、そちらも読んで確かめてください。
- 達成とするのは、要望の実現を示す具体的な根拠（該当する記述やコード）を成果物の中で確かめたときだけです。
- 要望が一覧の網羅（「すべての〜」「〜との対応」など）を求めている場合は、原文と原文が引く資料から期待する項目を数え、成果物と1つずつ照合してください。1つでも欠けていれば未達です。作業指示に「照合する項目」がある場合は、そのすべてを checked に書いてください。
- 項目が存在することと、その内容が正しいことを区別してください。runner の機械検査が項目の存在を確かめた要望では、内容（説明や対応が正しいか）を判定してください。
- 原文が実現の方法を指定していない点は、原文が禁止しておらず、要望の求める動作を満たしていれば、どの実現方法でも達成です（例: 設定の規則を、決まった文字列で書くか、正規表現で書くか）。原文にない方法の制約を加えて未達にしないでください。
- 原文に書かれていないことを、要望として加えないでください。より良くするための提案は suggestions に書いてください。suggestions は合否に使いません。
- コードは実行できません。成果物のファイルを読んで判定してください。runner が実行した機械検査と試験の結果のファイルは、参考にしてかまいません。
- 作業指示に挙げた要望だけを判定してください。

## 状態
- 達成: 原文の要望を満たしていることを、成果物の中で確かめた。
- 未達: 原文の要望のうち、成果物が満たしていない部分がある（ファイルがない場合を含む）。
- 判断不能: 成果物を読んでも、満たしているかを決められない。決めるのに必要な証拠を needed に書く。

## 根拠
- evidence には、根拠とした成果物のファイル（deliverable からの相対パス。例: kakeibo/cli.py）と、そのファイルから改変せずに写した引用（1〜3行程度）を挙げてください。
- runner（Python）が、引用がそのファイルに実際にあるかを確かめます。確かめられない判定は「判断不能」に置き換えられます。
- 達成には、根拠を1つ以上挙げてください。
- 未達には、reason（原文のどの部分を、成果物のどこが満たしていないか）と、targets（直すべき成果物のファイル。ファイルがない場合は、作るべきファイルのパス）を書いてください。
"""

CARRIED_STATUSES = ("解消", "未解消", "判断不能")
CARRIED_FORMAT = ('{"items":[{"id":"U1-1","status":"解消","evidence":[{"file":"README.md","quote":"ファイルから写した引用"}],'
                  '"reason":"判定の理由"}]}')
FINDING_ID = re.compile(r"^(U\d+)-(\d+)$")
CARRIED_RULES = """## 引き継いだ未解決の指摘（工程の検証で不合格のまま残った指摘）
次の指摘は、仕事の工程の検証で不合格のまま残ったものです。今の成果物で、指摘が解消されたかを1つずつ確かめてください。
指摘には runner が ID（U1-1、U1-2 のように、未解決の番号と指摘の番号）を付けています。答えは、指摘の ID ごとに1件ずつ書いてください。
未解決（U1 など）の単位でまとめて答えたり、ID を変えたり、新しい ID を作ったりしないでください。
- 解消: 指摘された問題が、今の成果物で直っていることを確かめた。直っていることを示す根拠（ファイルと、そのファイルから改変せずに写した引用）を挙げてください。
- 未解消: 指摘された問題が残っている。
- 判断不能: 成果物を読んでも、決められない。
指摘が誤りだった（もともと問題がなかった）と考える場合も、その根拠を挙げて「解消」とし、reason にその旨を書いてください。
runner（Python）が引用を確かめます。確かめられない「解消」は「判断不能」に置き換えられ、指摘は未解決のまま残ります。"""


def check_carried(value, findings, files):
    """引き継いだ未解決の指摘の判定の検査（人間の指示 2026-12-13、5回目と、QT-P11 の終了の指示）。

    findings は {親の ID（U1）: [指摘の ID（U1-1）, ...]}。ID は runner（Python）が付けて管理する。
    - 指摘ごとに、答えがちょうど1件あり、状態が3つのどれかで、「解消」なら引用を確かめられた根拠があること。
      回答漏れ・重複・矛盾（同じ ID に違う状態）・根拠不足は、その指摘を「判断不能」とする。
    - 不明な ID（作業指示にない ID。親の ID だけの答えを含む）は、親が分かればその親を、分からなければすべての親を解除しない。
    - 親を「解消」とするのは、親のすべての指摘が、同じ回の判定で根拠付きの「解消」の場合だけ。一部だけ解消した場合は、
      残る指摘を記録して「未解消」のまま維持する。解除の条件は緩めない。
    返り値：{"findings": {指摘の ID: 判定}, "parents": {親の ID: 判定}, "anomalies": [...]}。"""
    raw = value.get("items") if isinstance(value, dict) and isinstance(value.get("items"), list) else None
    known = {f: u for u, fs in findings.items() for f in fs}
    seen, anomalies = {}, []
    if raw is None:
        anomalies.append({"kind": "形式", "id": None, "detail": "items の一覧がない"})
    for it in raw or []:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str):
            anomalies.append({"kind": "形式", "id": None, "detail": "ID のない答え"})
            continue
        fid = it["id"].strip()
        if fid in known:
            seen.setdefault(fid, []).append(it)
            continue
        m = FINDING_ID.match(fid)
        parent = m.group(1) if m else (fid if fid in findings else None)
        anomalies.append({"kind": "不明な ID", "id": fid, "parent": parent if parent in findings else None})
    blocked_all = any(a["kind"] == "形式" or (a["kind"] == "不明な ID" and not a.get("parent")) for a in anomalies)
    blocked = {a["parent"] for a in anomalies if a.get("parent")}
    out = {}
    for fid, u in known.items():
        entries = seen.get(fid) or []
        if not entries:
            out[fid] = {"status": "判断不能", "ai_status": None, "evidence": [], "reason": "", "replaced": "回答漏れ"}
            continue
        if len(entries) > 1:
            states = {e.get("status") for e in entries}
            out[fid] = {"status": "判断不能", "ai_status": sorted(str(s) for s in states), "evidence": [], "reason": "",
                        "replaced": "矛盾（同じ ID に違う状態）" if len(states) > 1 else "重複"}
            continue
        it = entries[0]
        judged, _, _ = check_judgement({"items": [{**it, "status": "達成" if it.get("status") == "解消" else "未達",
                                                   "targets": ["-"], "reason": it.get("reason") or "-"}]},
                                       [fid], files)
        status = it.get("status") if it.get("status") in CARRIED_STATUSES else None
        entry = {"status": status, "ai_status": it.get("status"), "evidence": judged[fid]["evidence"],
                 "evidence_rejected": judged[fid].get("evidence_rejected") or [], "reason": str(it.get("reason") or ""),
                 "replaced": None}
        if status is None:
            entry.update(status="判断不能", replaced="状態が3つのどれでもない")
        elif status == "解消" and judged[fid]["status"] != "達成":
            entry.update(status="判断不能", replaced="解消の根拠を確かめられない")
        out[fid] = entry
    parents = {}
    for u, fs in findings.items():
        open_fs = [f for f in fs if out[f]["status"] != "解消"]
        why = []
        if blocked_all:
            why.append("どの未解決にも当てられない答えがある")
        if u in blocked:
            why.append("不明な ID の答えがある")
        resolved = bool(fs) and not open_fs and not why
        parents[u] = {"status": "解消" if resolved else (
            "判断不能" if fs and all(out[f]["status"] == "判断不能" for f in fs) or why else "未解消"),
            "open_findings": open_fs, "blocked": why}
    return {"findings": out, "parents": parents, "anomalies": anomalies}


OUTPUT_FORMAT = ('{"items":[{"id":"要望のID","status":"達成","evidence":[{"file":"kakeibo/cli.py","quote":"ファイルから写した引用"}],'
                 '"reason":"判定の理由","targets":[],"needed":""}],"suggestions":[{"id":"要望のID（なければ空）","detail":"改善の提案"}]}')


def normalize(text):
    return SPACE.sub(" ", text or "").strip()


def clean_path(path):
    p = str(path or "").strip().replace("\\", "/")
    for head in ("/work/deliverable/", "work/deliverable/", "deliverable/", "./"):
        if p.startswith(head):
            p = p[len(head):]
    return p


CHECKED_RESULTS = ("あり", "なし")


def check_checked(it, keys):
    """照合する項目（keys）の照合の結果を検査する。返り値：(照合の記録, 置き換えの理由または None)。
    すべてのキーをちょうど1回ずつ照合しているか。達成なのに「なし」の項目がないか（2026-12-13、4回目の指示：案B）。"""
    raw = it.get("checked") if isinstance(it.get("checked"), list) else []
    seen = {}
    for c in raw:
        if isinstance(c, dict) and isinstance(c.get("item"), str):
            seen.setdefault(c["item"].strip(), []).append(c)
    rows = {k: (seen[k][0].get("result") if len(seen.get(k) or []) == 1 else None) for k in keys}
    missing = [k for k, v in rows.items() if v not in CHECKED_RESULTS]
    absent = [k for k, v in rows.items() if v == "なし"]
    record = {"keys": len(keys), "missing": missing, "absent": absent}
    if missing:
        return record, "照合する項目を覆っていない"
    if it.get("status") == "達成" and absent:
        return record, "照合で欠けた項目があるのに達成"
    return record, None


def check_judgement(value, ids, files, checklists=None):
    """AI の判定の形式と根拠を検査する。返り値：(要望 → 検査後の判定, 改善提案, 形式の問題の一覧)。
    files は成果物（deliverable からの相対パス → 内容）。checklists は要望 → 照合する項目のキーの一覧。"""
    checklists = checklists or {}
    norm = {}
    problems = []
    out = {}
    raw_items = value.get("items") if isinstance(value, dict) else None
    if not isinstance(raw_items, list):
        problems.append("items が配列ではありません。")
        raw_items = []
    seen = {}
    for it in raw_items:
        if isinstance(it, dict) and isinstance(it.get("id"), str):
            seen.setdefault(it["id"].strip(), []).append(it)
    extra = sorted(set(seen) - set(ids))
    if extra:
        problems.append(f"判定の対象でない ID {extra} があります（無視した）。")
    for rid in ids:
        entries = seen.get(rid) or []
        if len(entries) != 1:
            out[rid] = {"status": "判断不能", "ai_status": None, "evidence": [], "reason": "", "targets": [], "needed": "",
                        "replaced": "判定がない" if not entries else "判定が複数ある"}
            continue
        it = entries[0]
        status = it.get("status")
        reason = str(it.get("reason") or "").strip()
        needed = str(it.get("needed") or "").strip()
        targets = [clean_path(t) for t in it.get("targets") or [] if isinstance(t, str) and t.strip()] \
            if isinstance(it.get("targets"), list) else []
        evidence, bad = [], []
        for e in it.get("evidence") or [] if isinstance(it.get("evidence"), list) else []:
            if not isinstance(e, dict):
                bad.append({"evidence": str(e)[:200], "why": "形式"})
                continue
            f, quote = clean_path(e.get("file")), str(e.get("quote") or "")
            q = normalize(quote)
            if f not in files:
                bad.append({"file": f, "quote": quote[:200], "why": "ファイルがない"})
            elif len(q.replace(" ", "")) < MIN_QUOTE:
                bad.append({"file": f, "quote": quote[:200], "why": "引用が短すぎる"})
            else:
                if f not in norm:
                    norm[f] = normalize(files[f])
                if q in norm[f]:
                    evidence.append({"file": f, "quote": quote[:500]})
                else:
                    bad.append({"file": f, "quote": quote[:200], "why": "引用がファイルにない"})
        entry = {"status": status, "ai_status": status, "evidence": evidence, "evidence_rejected": bad, "reason": reason,
                 "targets": targets, "needed": needed, "replaced": None}
        checked_problem = None
        if rid in checklists:
            entry["checked"], checked_problem = check_checked(it, checklists[rid])
        if status not in STATUSES:
            entry.update(status="判断不能", replaced="状態が3つのどれでもない")
        elif bad:
            entry.update(status="判断不能", replaced="根拠を確かめられない")
        elif status == "達成" and not evidence:
            entry.update(status="判断不能", replaced="達成の根拠がない")
        elif status == "未達" and (not reason or not targets):
            entry.update(status="判断不能", replaced="未達の理由か対象のファイルがない")
        elif checked_problem:
            entry.update(status="判断不能", replaced=checked_problem)
        out[rid] = entry
    suggestions = []
    for s in value.get("suggestions") or [] if isinstance(value, dict) and isinstance(value.get("suggestions"), list) else []:
        if isinstance(s, dict) and str(s.get("detail") or "").strip():
            suggestions.append({"id": str(s.get("id") or ""), "detail": str(s["detail"])[:1000]})
    return out, suggestions, problems


class FinalVerification:
    """最終検証の制御。method_fixer(round, items, findings_rel) が、方式ごとの差し戻し（直し）を行う（None なら直さない）。"""

    def __init__(self, task, runner, spec, fixer=None, rounds=FV_ROUNDS, label="QT-P11", carried=None, unresolved_source=None):
        self.task, self.r, self.spec, self.fixer, self.rounds, self.label = task, runner, spec, fixer, rounds, label
        # 工程から引き継いだ未解決の指摘（人間の指示 2026-12-13、5回目）。U1, U2, ... の番号を付ける
        # unresolved_source() は、今の工程の未解決（{ノード: 記録}）を返す。差し戻しの中で新しく生じた未解決や、
        # 引き継いだノードの新しい指摘を、次の回の判定に加える（QT-P11 の終了の指示、2026-12-13）
        self.unresolved_source = unresolved_source
        self.carried = {f"U{n}": c for n, c in enumerate(carried or [], 1)}
        self.items = spec.items(task)
        self.by_id = {i["id"]: i for i in self.items}
        # 一覧の網羅を求める要望の、照合する項目（題材が宣言する。2026-12-13、4回目の指示）
        self.checklists = spec.checklists(task, {}) if hasattr(spec, "checklists") else {}
        self.record = {"rounds": [], "items": [i["id"] for i in self.items],
                       "machine_items": {i["id"]: i["checks"] for i in self.items if i["method"] == "machine"},
                       "hybrid_items": {i["id"]: i["checks"] for i in self.items if i["method"] == "hybrid"},
                       "checklists": {k: list(v["items"]) for k, v in self.checklists.items()},
                       "carried": {u: self._new_carried(c) for u, c in self.carried.items()},
                       "groups": {g: list(rs) for g, rs in spec.GROUPS.items()}, "keys": []}

    # ---- 開始
    def _request_unchanged(self):
        prepared = fm.read_json(self.r.w.runner / "prepared.json") or {}
        def raw(rel):  # バイト列のまま比べる（BOM を落とさない。改行だけ LF に揃える）
            path = self.r.w.work / rel
            return path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() and not path.is_symlink() else b""
        changed = sorted(rel for rel, digest in prepared.items() if rel.startswith("request/") and fm.sha(raw(rel)) != digest)
        return {"ok": bool(prepared) and not changed, "checked": sum(r.startswith("request/") for r in prepared),
                "changed": changed}

    def _keep_pre_fv(self):
        target = self.r.w.runner / "pre_fv" / "deliverable"
        if not target.exists():
            shutil.copytree(self.r.w.work / "deliverable", target, symlinks=True)
        return str(target.relative_to(self.r.w.run_dir)).replace("\\", "/")

    # ---- 1回の最終検証
    def _machine(self, n):
        files, irregular = self.r.w.deliverable()
        tests = self.spec.test_files(files)
        result = self.r.run_tests(f"FV/tests/{n}", tests, f"final/tests-{n}.json") if tests else None
        checks, status = self.spec.machine_checks(files, irregular, result)
        fm.dump(self.r.w.work / f"final/machine-{n}.json", {"checks": checks, "items": status})
        return checks, status

    def _instruction(self, n, tag, ids, out_rel, extra_reads=(), extra=None):
        files = self.r.listing()
        lines = [f"# 作業指示（最終検証、{n}回目、{tag}）", "",
                 "## 判定する要望（原文。必須の要望）"]
        lines += [f"- {i}: {self.by_id[i]['text']}" for i in ids]
        lines += ["", "## 成果物のファイル（/work/deliverable/ からの相対パス）", ", ".join(files) or "（なし）", ""]
        listed = [i for i in ids if i in self.checklists]
        if listed:
            lines += ["## 照合する項目（一覧の網羅を求める要望）",
                      "次の要望は、一覧の網羅を求めています。runner の機械検査は、項目の名前が成果物にあることを確かめました。"
                      "原文と原文が引く資料から数えた、期待する項目を挙げます。成果物で1つずつ照合し、その要望の checked に、"
                      "すべての項目を {\"item\": \"項目のキー\", \"result\": \"あり\" または \"なし\", \"where\": \"ファイルと箇所\"} の形で"
                      "書いてください。内容（説明や対応）が要望を満たしていない項目は「なし」とします。1つでも「なし」があれば、その要望は未達です。"]
            for i in listed:
                cl = self.checklists[i]
                lines += [f"- {i}：{cl['what']}"] + [f"  - {k}：{v}" for k, v in cl["items"].items()]
            lines += [""]
        if extra:
            lines += [extra, ""]
        reads = [("request/request.md", "依頼の原文（目的・成果物の配置）"), ("request/requirements.md", "要望の原文 R1〜R20")]
        reads += [(f"request/inputs/{d['file']}", f"{d['id']} {d['name']}") for d in self.task["data"]
                  if not d["file"].startswith("samples/")]
        if "request/supplement.md" in self.task.get("request_files", {}):
            reads.append(("request/supplement.md", "人間が確定した仕様の補足（基準に含める）"))
        reads += [(f"final/machine-{n}.json", "runner の機械検査の結果（参考）")]
        if (self.r.w.work / f"final/tests-{n}.json").exists():
            reads.append((f"final/tests-{n}.json", "runner が隔離環境で実行した成果物の試験の結果（参考）"))
        reads += list(extra_reads)
        lines += ["## 読むファイル"] + [f"- /work/{p}（{why}）" for p, why in reads]
        lines += ["- 成果物のファイルは、判定に必要なものを読んでください。", "",
                  "## 書き出し先（これ以外のファイルは書かない）", f"- /work/{out_rel}", "",
                  "## 書き出し方", "次の形式の JSON オブジェクトだけを書いてください。items には、判定する要望のすべてを1回ずつ入れてください。",
                  OUTPUT_FORMAT, "", "## 終わり方", "書き出し先のファイルを書き終えたら、短く報告して終えてください。"]
        return "\n".join(lines) + "\n", reads

    def _judge(self, n, tag, ids, extra_reads=(), extra=None):
        base = f"final/judge-{n}-{tag}"
        out_rel, rel = f"{base}.json", f"{base}.instruction.md"
        text, reads = self._instruction(n, tag, ids, out_rel, extra_reads, extra)
        prompt = (f"{self.label} の最終検証の担当です。次のファイルを読み、その規則と作業指示に従って判定してください。\n"
                  f"- /work/rules/final_verify.md（最終検証の規則）\n- /work/{rel}（この判定の作業指示）")

        def validate():
            files, _ = self.r.w.deliverable()
            value = fm.read_json(self.r.w.work / out_rel)
            judged, suggestions, problems = check_judgement(
                value, ids, files, {i: list(self.checklists[i]["items"]) for i in ids if i in self.checklists})
            if value is None:
                problems = ["JSON オブジェクトとして読めません。"] + problems
            return {"items": judged, "suggestions": suggestions, "format_problems": problems,
                    "evidence_files": {i: sorted({e["file"] for e in j["evidence"]}) for i, j in judged.items()}}

        key = f"FV/judge-{n}/{tag}"
        self.record["keys"].append(key)
        return self.r.run_step(key, "final_verify", "FV", rel, text, fm.Allowed(files=[out_rel]), reads, validate,
                               turns=FV_TURNS, prompt=prompt, limit_class="fv")

    def _verify_once(self, n, to_judge, previous):
        checks, machine = self._machine(n)
        state = {}
        for item_id, status in machine.items():
            state[item_id] = {"status": status, "method": "machine", "checks": {c: checks[c]["ok"] for c in self.by_id[item_id]["checks"]},
                              "targets": self.spec.targets_for(item_id, checks) if status == "未達" else [], "round": n}
            if self.by_id[item_id]["method"] == "hybrid":  # 一覧の網羅の機械の部分で未達：AI には判定させない
                state[item_id]["part"] = "machine_existence"
        suggestions, judged_now, format_problems = [], [], {}
        for group, ids in self.spec.GROUPS.items():
            ids = [i for i in ids if i in to_judge and i not in machine]
            if not ids:
                continue
            out = self._judge(n, group, ids)
            judged_now += ids
            format_problems[group] = out["format_problems"]
            suggestions += out["suggestions"]
            for i in ids:
                state[i] = {**out["items"][i], "method": "ai", "group": group, "round": n}
                if self.by_id[i]["method"] == "hybrid":  # 機械の部分（存在・網羅）は通った。内容を AI が判定した
                    state[i]["part"] = "ai_content"
                    state[i]["checks"] = {c: checks[c]["ok"] for c in self.by_id[i]["checks"]}
        undecided = [i for i in judged_now if state[i]["status"] == "判断不能"]
        if undecided:  # 判断不能は、追加の証拠で1回だけ判定し直す（計画 §2.5）
            evidence_rel = f"final/evidence-{n}.json"
            files, _ = self.r.w.deliverable()
            fm.dump(self.r.w.work / evidence_rel, {
                "files": {p: len(t) for p, t in sorted(files.items())},
                "machine": checks,
                "previous": {i: {k: state[i].get(k) for k in ("ai_status", "replaced", "needed", "reason", "evidence_rejected")}
                             for i in undecided}})
            extra = ("## 判定し直し\n次の要望は、前の判定で「判断不能」でした（AI の判断、または根拠の引用を確かめられなかったため）。"
                     f"/work/{evidence_rel} に、runner が用意した追加の証拠（成果物のファイルの一覧と大きさ、機械検査の詳細、前の判定）があります。"
                     "引用は、ファイルから改変せずに写してください。")
            out = self._judge(n, "retry", undecided, [(evidence_rel, "runner が用意した追加の証拠")], extra)
            format_problems["retry"] = out["format_problems"]
            suggestions += out["suggestions"]
            for i in undecided:
                state[i] = {**out["items"][i], "method": "ai", "group": "retry", "round": n,
                            **({k: state[i][k] for k in ("part", "checks") if k in state[i]}),
                            "first": {k: state[i].get(k) for k in ("status", "ai_status", "replaced")}}
        for i, prev in previous.items():  # 判定し直さなかった項目は、前の回の判定を引き継ぐ
            state.setdefault(i, {**prev, "carried_over": True})
        return state, checks, suggestions, format_problems

    @staticmethod
    def _new_carried(c, round_=0):
        """親の未解決の記録。指摘ごとに runner が ID（U1-1 など）を付ける。"""
        return {**c, "status": "未解消", "history": [], "added_round": round_,
                "findings": [{"text": str(p), "status": "未解消"} for p in c.get("problems") or []] or
                            [{"text": "（指摘の記録がない未解決。工程の検証に不合格のまま残った）", "status": "未解消"}]}

    def _refresh_carried(self, n):
        """差し戻しの中で新しく生じた未解決を親として加え、引き継いだノードの新しい指摘を加える（指摘は消さない）。"""
        if not self.unresolved_source:
            return
        rec = self.record["carried"]
        by_node = {c["node"]: u for u, c in rec.items()}
        for node, v in sorted((self.unresolved_source() or {}).items()):
            info = {"node": node, "requirement_ids": list(v.get("requirement_ids") or []), "files": list(v.get("files") or []),
                    "problems": [str(x) for x in v.get("problems") or []]}
            u = by_node.get(node)
            if u is None:
                u = f"U{len(rec) + 1}"
                self.carried[u] = info
                rec[u] = self._new_carried(info, n)
                continue
            texts = {f["text"] for f in rec[u]["findings"]}
            new = [p for p in info["problems"] if p not in texts]
            if new:
                rec[u]["findings"] += [{"text": p, "status": "未解消", "added_round": n} for p in new]
                if rec[u]["status"] == "解消":  # 解消の後に同じノードが不合格になった：未解決に戻す
                    rec[u]["status"] = "未解消"
                    rec[u]["reopened_round"] = n

    def _judge_carried(self, n):
        """解消していない未解決の、すべての指摘を、新しいセッションで1回判定する（毎回すべての指摘を判定し直す）。"""
        self._refresh_carried(n)
        rec = self.record["carried"]
        open_ids = [u for u, c in rec.items() if c["status"] != "解消"]
        if not open_ids:
            return
        findings = {u: [f"{u}-{k}" for k in range(1, len(rec[u]["findings"]) + 1)] for u in open_ids}
        base = f"final/carried-{n}"
        out_rel, rel = f"{base}.json", f"{base}.instruction.md"
        files_list = self.r.listing()
        lines = [f"# 作業指示（最終検証、{n}回目、引き継いだ未解決の指摘）", "", CARRIED_RULES, ""]
        for u in open_ids:
            c = rec[u]
            lines += [f"- {u}（工程 {c['node']}、関係する要望: {', '.join(c.get('requirement_ids') or []) or 'なし'}、"
                      f"ファイル: {', '.join(c.get('files') or []) or 'なし'}）"]
            lines += [f"  - {fid}: {str(f['text'])[:600]}" for fid, f in zip(findings[u], c["findings"])]
        all_ids = [f for u in open_ids for f in findings[u]]
        lines += ["", "## 成果物のファイル（/work/deliverable/ からの相対パス）", ", ".join(files_list) or "（なし）", "",
                  "## 読むファイル", "- /work/request/request.md（依頼の原文）", "- /work/request/requirements.md（要望の原文）",
                  "- 成果物のファイルは、判定に必要なものを読んでください。", "",
                  "## 書き出し先（これ以外のファイルは書かない）", f"- /work/{out_rel}", "",
                  "## 書き出し方",
                  f"次の形式の JSON オブジェクトだけを書いてください。items には、指摘の ID（{', '.join(all_ids)}）の"
                  f"それぞれを1回ずつ、合わせて {len(all_ids)} 件入れてください。",
                  CARRIED_FORMAT, "", "## 終わり方", "書き出し先のファイルを書き終えたら、短く報告して終えてください。"]
        text = "\n".join(lines) + "\n"
        prompt = (f"{self.label} の最終検証の担当です。次のファイルを読み、その規則と作業指示に従って判定してください。\n"
                  f"- /work/rules/final_verify.md（最終検証の規則）\n- /work/{rel}（この判定の作業指示）")
        reads = [("request/request.md", "依頼の原文"), ("request/requirements.md", "要望の原文")]

        def validate():
            files, _ = self.r.w.deliverable()
            return check_carried(fm.read_json(self.r.w.work / out_rel), findings, files)

        key = f"FV/judge-{n}/U"
        self.record["keys"].append(key)
        out = self.r.run_step(key, "final_verify", "FV", rel, text, fm.Allowed(files=[out_rel]), reads, validate,
                              turns=FV_TURNS, prompt=prompt, limit_class="fv")
        for u in open_ids:
            p = out["parents"][u]
            for fid, f in zip(findings[u], rec[u]["findings"]):
                f["status"] = out["findings"][fid]["status"]
            rec[u]["history"].append({"round": n, "status": p["status"], "open_findings": p["open_findings"],
                                      "blocked": p["blocked"],
                                      "findings": {fid: {k: out["findings"][fid].get(k) for k in (
                                          "status", "ai_status", "replaced", "reason", "evidence")} for fid in findings[u]},
                                      "anomalies": [a for a in out["anomalies"] if a.get("parent") in (u, None)]})
            rec[u]["status"] = p["status"]

    # ---- 全体
    def run(self):
        rec = self.record
        rec["request"] = self._request_unchanged()
        rec["pre_fv"] = self._keep_pre_fv()
        rec["calls_before"] = self.r.state["calls"]
        self.r.w.write("rules/final_verify.md", RULES)
        previous = {}
        to_judge = [i["id"] for i in self.items if i["method"] in AI_METHODS]
        completion, reasons = "incomplete", []
        for n in range(1, self.rounds + 1):
            before, _ = self.r.w.scan()
            state, checks, suggestions, problems = self._verify_once(n, to_judge, previous)
            self._judge_carried(n)
            unmet = [i for i in rec["items"] if state[i]["status"] == "未達"]
            undecided = [i for i in rec["items"] if state[i]["status"] == "判断不能"]
            round_rec = {"n": n, "judged": list(to_judge), "items": state, "suggestions": suggestions,
                         "format_problems": problems, "machine": {k: v["ok"] for k, v in checks.items()},
                         "unmet": unmet, "undecided": undecided}
            rec["rounds"].append(round_rec)
            fm.dump(self.r.w.work / f"final/result-{n}.json", {"items": {i: {k: state[i].get(k) for k in (
                "status", "method", "reason", "targets", "evidence", "needed")} for i in rec["items"]},
                "unmet": unmet, "undecided": undecided})
            if not rec["request"]["ok"]:
                reasons = ["request_changed"]
                break
            if not unmet and not undecided:
                completion, reasons = "complete", []
                break
            reasons = [f"unmet:{i}" for i in unmet] + [f"undecided:{i}" for i in undecided]
            if not unmet:  # 判断不能だけが残った：直す対象がない。人間の確認が必要な項目として報告する
                reasons.append("needs_human_check")
                break
            if n == self.rounds or self.fixer is None:
                reasons.append("round_limit" if self.fixer else "no_fixer")
                break
            findings_rel = f"final/findings-{n}.json"
            findings = [{"id": i, "original_text": self.by_id[i]["text"], "status": "未達", "method": state[i]["method"],
                         "reason": state[i].get("reason") or self._machine_reason(i, checks),
                         "targets": state[i].get("targets") or [],
                         "evidence": state[i].get("evidence") or []} for i in unmet]
            fm.dump(self.r.w.work / findings_rel, {
                "note": "最終検証で未達とされた必須の要望。要望の原文と、成果物の配置の指定は変わらない。"
                        "指摘が要望の原文と両立しない場合は、直さずに理由を報告する。",
                "unmet": findings})
            round_rec["fix"] = self.fixer(n, findings, findings_rel)
            after, _ = self.r.w.scan()
            changed = sorted(p[len("deliverable/"):] for p in set(before) | set(after)
                             if p.startswith("deliverable/") and before.get(p) != after.get(p))
            round_rec["changed_files"] = changed
            # 判定し直す項目：未達・判断不能だった AI の項目と、根拠のファイルが修正で変わった達成の AI の項目
            to_judge = [i for i in rec["items"] if self.by_id[i]["method"] in AI_METHODS and (
                state[i]["status"] != "達成" or set(f for f in (e["file"] for e in state[i].get("evidence") or [])) & set(changed))]
            previous = {i: state[i] for i in rec["items"] if self.by_id[i]["method"] in AI_METHODS and i not in to_judge}
        rec["completion"], rec["reasons"] = completion, reasons
        rec["final_status"] = {i: rec["rounds"][-1]["items"][i]["status"] for i in rec["items"]}
        rec["calls_after"] = self.r.state["calls"]
        fm.dump(self.r.w.run_dir / "final.json", rec)
        return rec

    def _machine_reason(self, item_id, checks):
        bad = {k: checks[k] for k in self.by_id[item_id]["checks"] if not checks[k]["ok"]}
        return "機械検査で不合格: " + json.dumps(bad, ensure_ascii=False)[:1500]
