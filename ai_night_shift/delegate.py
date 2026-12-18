"""外部AIへの委託と、成果物の取り込み（人間が依頼書と結果を受け渡す方式。AI は使わない・外部 AI は起動しない）。

三つの事実を、別々の欄に記録する（混ぜない）：
  ・外部AIの報告（external_claim）… 報告書・試験記録・成果物の参照と指紋。自己申告であり、検証済みではない。
  ・機械の検証（machine）…… Python が確かめたこと（指紋・機密検査・依頼との対応）と、確かめていないこと。
  ・人間の確認（checks）…… 完了条件ごとに、人間が記録した合否。採用はすべての条件の合格が前提。
委託の承認は、AI夜勤自身の実行の許可（permits）とは別のもの。取り込みはコードの実行・マージを行わない。
"""
import hashlib
import json
import re
from pathlib import Path

from .backlog import Backlog
from .fsutil import StoreError, append_event, claim_number, crash_point, iso, read_json, utc_now, write_bytes_atomic, write_json_atomic
from .permits import Permits, active_criteria, content_hash
from .secrets import scan

CAP = 5_000_000          # 取り込む 1 ファイルの上限（全体を機密検査するため、検査できない大きさは取り込まない）
MAX_FILES = 20
EXCERPT = 1500
ACTIVE = ("requested", "received")
DL_RE = re.compile(r"(?i)DL\d+")
MARK_RE = re.compile(r"依頼ID\s*[:：]\s*(DL\d+)")
ROLE_JA = {"report": "報告書", "test": "試験記録", "artifact": "成果物"}
EVAL_OK = ("満たした", "満たす", "満たしている", "満たしました")      # 評価の欄が、この語だけのとき「満たした」と読む（注記つき・別の語は、要確認）
KIND_TEST = ("試験", "テスト", "自動試験", "自動テスト")           # 根拠の種類が、この語だけのとき「試験」と読む（挙げた試験名は、どの場合も試験記録と照らす）
TRIAGE_JA = {"checked": "機械で照合済み", "unverified": "機械では未照合", "exception": "要確認"}
EVAL_RX = re.compile(r"満たしていない|満たさない|満たせていない|未達|確認できていない|未確認|未実施|一部|満たした|満たす|満たしている|達成")
NOT_VERIFIED = ["報告書の主張の正しさ", "試験が実際に実行されたこと・その結果", "コミットの実在と内容（人間が確認する）", "完了条件の達成"]


_UT_ID = re.compile(r"^(\w+) \(([\w.]+)\)")
_UT_RES = re.compile(r"\.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success)\b")
_PT = re.compile(r"^(\S+?::\S+)\s+(PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b")
_RES = {"ok": "ok", "PASSED": "ok", "FAIL": "失敗", "FAILED": "失敗", "ERROR": "エラー", "skipped": "スキップ", "SKIPPED": "スキップ",
        "expected failure": "失敗（想定内）", "XFAIL": "失敗（想定内）", "unexpected success": "想定外の成功", "XPASS": "想定外の成功"}


def parse_test_log(text):
    """試験記録（unittest・pytest の出力）から、全体の結果と、試験ごとの結果を読む。読めない形は unknown（成功とは扱わない）。
    {"verdict": "pass"|"fail"|"unknown", "detail": 説明, "tests": {試験のID（点区切り）: "ok"|失敗の種類}}"""
    tests, pend, ok_sum, bad = {}, None, 0, []
    for ln in text.splitlines():
        s = ln.strip()
        m = _PT.match(s)
        if m:
            tests[".".join(re.sub(r"\.py$", "", x) for x in re.split(r"::|/|\\\\", m.group(1)) if x)] = _RES[m.group(2)]
            continue
        m = _UT_ID.match(s)
        if m:
            q = m.group(2) if m.group(2).split(".")[-1] == m.group(1) else m.group(2) + "." + m.group(1)
            r = _UT_RES.search(s)
            if r:
                tests[q], pend = _RES[r.group(1)], None
            else:
                pend = q                                # 結果は次の行（説明文つきの形）
            continue
        if pend:
            r = _UT_RES.search(s)
            if r:
                tests[pend] = _RES[r.group(1)]
            pend = None
        if re.fullmatch(r"OK(?: \(.*\))?", s) or re.search(r"\b\d+ passed\b", s) and not re.search(r"\b[1-9]\d* (?:failed|errors?)\b", s):
            ok_sum += 1
        if re.match(r"FAILED\b", s) or re.search(r"\b[1-9]\d* (?:failed|errors?)\b", s):
            bad.append(s[:80])
    bad += [f"{k.split('.')[-1]}: {v}" for k, v in tests.items() if v in ("失敗", "エラー", "想定外の成功")][:3]
    if bad:
        return {"verdict": "fail", "detail": bad[0], "tests": tests}
    ran = [int(n) for n in re.findall(r"(?m)^Ran (\d+) tests? in ", text)]
    if ran and tests and sum(ran) != len(tests):          # 記録の中の食い違い（行が欠けている・足されている）。成功とは扱わない
        return {"verdict": "unknown", "detail": f"試験の件数（Ran {sum(ran)}）と、試験ごとの結果の件数（{len(tests)}）が合いません", "tests": tests}
    if ok_sum:
        return {"verdict": "pass", "detail": f"成功の表示あり・試験ごとの結果 {len(tests)} 件", "tests": tests}
    return {"verdict": "unknown", "detail": "全体の結果（OK・passed など）を読み取れません", "tests": tests}


def match_tests(name, tests):
    """報告書の試験名に当たる、試験記録の試験。名前の区切り（. と ::）ごとの完全一致で照らす（部分的な文字の一致では当てない）。{試験のID: 結果}"""
    want = [x for x in re.split(r"::|\.|/", name.strip()) if x and x != "py"]
    if not want:
        return {}
    out = {}
    for tid, res in tests.items():
        comp = [x for x in tid.split(".") if x != "py"]
        if any(comp[i:i + len(want)] == want for i in range(len(comp) - len(want) + 1)):
            out[tid] = res
    return out


def is_delegation_id(s):
    return bool(re.fullmatch(r"(?i)DL\d+", str(s)))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _pat():
    from .inbox import extra_patterns
    return extra_patterns()


def _safe_text(label, s, limit):
    s = str(s or "").strip()
    if len(s) > limit or re.search(r"[\x00-\x1f]", s):
        raise StoreError(f"{label}が長すぎるか、制御文字を含んでいます（{limit} 文字まで）")
    if scan(s, _pat()):
        raise StoreError(f"{label}に機密の疑いがある内容が含まれるため、記録できません")
    return s


class Delegations:
    def __init__(self, data):
        self.data = Path(data)
        self.dir = self.data / "delegations"
        self.bl = Backlog(self.data)
        self.pm = Permits(self.data)

    # ---------------------------------------------------------------- 記録の読み書き
    def all(self):
        if not self.dir.exists():
            return []
        return [read_json(p) for p in sorted(self.dir.glob("DL*.json"))]

    def get(self, did):
        did = str(did).upper()
        p = self.dir / f"{did}.json"
        if not is_delegation_id(did) or not p.exists():
            raise StoreError(f"該当する委託がありません: {did}")
        return read_json(p)

    def save(self, rec):
        write_json_atomic(self.dir / f"{rec['id']}.json", rec)

    def _next_id(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        nums = [int(m.group(1)) for p in self.dir.glob("DL*.json") if (m := re.fullmatch(r"DL(\d+)\.json", p.name))]
        return f"DL{claim_number(self.data, 'DL', nums):03d}"

    @staticmethod
    def _hist(rec, event, **f):
        rec["history"].append({"ts": iso(utc_now()), "event": event, **f})

    def active(self, item_id):
        """その仕事の、進行中の委託（依頼済み・取り込み済み、または採用の途中で仕事の状態の更新が済んでいないもの）。"""
        for r in self.all():
            if r["item"] != item_id:
                continue
            if r["status"] in ACTIVE or (r["status"] == "adopted" and not (r.get("decision") or {}).get("item_marked")):
                return r
        return None

    # ---------------------------------------------------------------- ファイルの参照（全体を検査してから、参照と指紋だけを記録）
    def _forbidden(self):
        return [self.data.resolve()]

    def read_ref(self, path, role):
        p = Path(path)
        if not p.is_file():
            raise StoreError(f"ファイルが見つかりません: {path}")
        rp = p.resolve()
        for f in self._forbidden():
            if rp == f or f in rp.parents:
                raise StoreError(f"AI夜勤のデータの場所のファイルは取り込めません: {p.name}")
        with open(rp, "rb") as fh:
            raw = fh.read(CAP + 1)
        if len(raw) > CAP:
            raise StoreError(f"ファイルが大きすぎて、全体を機密検査できません（{CAP} バイトまで）: {p.name}。内容を絞って渡してください")
        text = raw.decode("utf-8", errors="replace")
        kinds = scan(text, _pat())
        if kinds:
            raise StoreError(f"機密の疑いがある内容が含まれるため、取り込みません（何も記録していません）: {p.name}（{', '.join(kinds)}）")
        return {"role": role, "path": str(rp), "name": p.name, "sha256": sha(raw), "bytes": len(raw), "excerpt": text[:EXCERPT]}

    @staticmethod
    def _recheck(ref):
        """記録した参照が、今も同じか（失われた・変更された）。"""
        p = Path(ref["path"])
        if not p.is_file():
            return f"{ref['name']}（失われています）"
        with open(p, "rb") as fh:
            raw = fh.read(CAP + 1)
        return None if sha(raw) == ref["sha256"] else f"{ref['name']}（内容が変わっています）"

    def request_ref(self, rec):
        return dict(rec["request"], role="request", name=Path(rec["request"]["path"]).name)

    def report_text(self, rec):
        """最新の取り込みの報告書の本文（指紋が記録と一致するときだけ）。なければ None。"""
        sub = rec["submissions"][-1] if rec["submissions"] else None
        ref = next((f for f in (sub or {}).get("files", []) if f["role"] == "report"), None)
        if not ref or self._recheck(ref):
            return None
        with open(ref["path"], "rb") as fh:
            return fh.read(CAP + 1).decode("utf-8", errors="replace")

    def findings(self, rec):
        """報告書の、完了条件ごとの評価と根拠の記載を抜き出す（外部AIの自己申告をそのまま示すだけ。AI は使わない・検証しない）。
        {条件ID: {"eval": 評価, "basis": 根拠, "structured": 決まった表の行か, "kind": 根拠の種類, "tests": [試験名…], "dup": 同じ条件の行が複数で内容が違う}}。
        記載が見つからない条件は含めない。決まった表（見出しに「根拠の種類」「試験名」がある表）の行だけ structured=True。"""
        text = self.report_text(rec)
        if not text:
            return {}
        ids = {c["id"] for c in rec["criteria"]}
        out, lines, cols = {}, text.splitlines(), None
        for ln in lines:                                   # 1. 表の行（先頭の欄が条件ID）
            if not ln.lstrip().startswith("|"):
                cols = None                                # 表が終わったら、見出しの対応も終わり
                continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            names = [re.sub(r"[*_`\s]", "", c) for c in cells]
            if "根拠の種類" in names and "試験名" in names and "評価" in names:
                cols = {k: names.index(k) for k in ("評価", "根拠の種類", "試験名")}
                cols["説明"] = names.index("説明") if "説明" in names else None
                continue
            m = re.match(r"[*_\s]*(C\d{1,2})(?!\d)", cells[0], re.I)
            cid = m.group(1).upper() if m else None
            if cid not in ids or len(cells) < 2:
                continue
            if cols and len(cells) > max(v for v in cols.values() if v is not None):
                f = {"eval": cells[cols["評価"]], "kind": cells[cols["根拠の種類"]], "structured": True,
                     "tests": [t for t in (re.sub(r"\(\)$", "", x) for x in re.split(r"[、,，\s・]+", re.sub(r"（[^（）]*）|\([^()]+\)", "", cells[cols["試験名"]].replace("`", ""))))
                               if t and t not in ("-", "－", "なし", "―")],      # 括弧の注記（件数など）と末尾の () は、名前に含めない。残った名前は、試験記録と完全一致で照らす
                     "basis": cells[cols["説明"]] if cols["説明"] is not None else ""}
            else:
                ev = cells[1] if len(cells) > 2 else ((EVAL_RX.search(cells[1]) or [""])[0] or "（評価の語なし）")
                f = {"eval": ev, "basis": " | ".join(cells[2:]) if len(cells) > 2 else cells[1], "structured": False, "kind": "", "tests": []}
            if cid in out:
                if (out[cid]["eval"], out[cid]["basis"]) != (f["eval"], f["basis"]):
                    out[cid]["dup"] = True
                continue
            out[cid] = dict(f, dup=False)
        head = re.compile(r"^\s*(?:[-*+]\s+|#{1,6}\s+|\d+[.)]\s+)?[*_]*\s*(C\d{1,2})(?!\d)[*_]*\s*(?:[.:：、)）]|\s)", re.I)
        for k, ln in enumerate(lines):                     # 2. 条件IDで始まる行と、続く行（空行・見出し・次の条件まで）
            m = head.match(ln)
            cid = m.group(1).upper() if m else None
            if cid not in ids or cid in out:
                continue
            block = [ln[m.end():].strip()]
            for nx in lines[k + 1:k + 12]:
                if not nx.strip() or nx.lstrip().startswith(("#", "|")) or head.match(nx):
                    break
                block.append(nx.strip())
            body = " ".join(b for b in block if b)
            out[cid] = {"eval": (EVAL_RX.search(body) or [""])[0] or "（評価の語なし）", "basis": body, "structured": False, "kind": "", "tests": [], "dup": False}
        for v in out.values():
            for k in ("eval", "basis", "kind"):
                v[k] = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f]", " ", v[k])).strip()[:1200]
        return out

    def assumptions(self, rec):
        """報告書の「仮定」の表（見出しに「仮定」「種類」がある表）。[{"text": 内容, "kind": 種類, "technical": 種類が「技術」か}]。なければ空。"""
        text = self.report_text(rec)
        out, cols = [], None
        for ln in (text or "").splitlines():
            if not ln.lstrip().startswith("|"):
                cols = None
                continue
            cells = [re.sub(r"[\x00-\x1f]", " ", c).strip() for c in ln.strip().strip("|").split("|")]
            names = [re.sub(r"[*_`\s]", "", c) for c in cells]
            if "仮定" in names and "種類" in names:
                cols = (names.index("仮定"), names.index("種類"))
            elif cols and len(cells) > max(cols) and not set("".join(cells)) <= set("-: ") and cells[cols[0]]:
                kind = re.sub(r"[*_`\s]", "", cells[cols[1]])
                out.append({"text": cells[cols[0]][:300], "kind": kind[:40], "technical": kind == "技術"})
        return out[:20]

    def test_logs(self, rec):
        """最新の取り込みの試験記録を読んで、結果を解析する（指紋が記録と一致するものだけ）。[{"name", "verdict", "detail", "tests"}]"""
        sub = rec["submissions"][-1] if rec["submissions"] else None
        out = []
        for f in (sub or {}).get("files", []):
            if f["role"] != "test":
                continue
            if self._recheck(f):
                out.append({"name": f["name"], "verdict": "unknown", "detail": "ファイルが変わっている・失われている", "tests": {}, "changed": True})
                continue
            with open(f["path"], "rb") as fh:
                out.append(dict(parse_test_log(fh.read(CAP + 1).decode("utf-8", errors="replace")), name=f["name"]))
        return out

    def triage(self, rec):
        """完了条件ごとに、機械の照合の結果を 3 つに分ける（AI は使わない。語の有無ではなく、決まった形の記載と試験記録の突き合わせで決める）。
          checked    … 評価が「満たした」、根拠の種類が「試験」、挙げた試験名がすべて試験記録にあって成功、試験記録の全体も成功。
                        （試験が条件の内容を確かめていることの保証ではない）
          unverified … 機械では照合できない（決まった表ではない／試験記録がない・試験ごとの結果がない／全体の結果を判定できない）。確認済みとは扱わない。
          exception  … 人間が個別に判断する：評価が「満たした」ではない・決まった語ではない／根拠が試験ではない／試験名がない・試験記録に見つからない・
                        成功していない／同じ条件の記載が食い違う／決まった表なのに記載がない／全体の例外がある。
        全体の例外（試験記録に失敗がある／人間の判断が要る仮定がある）があるときは、すべての条件を exception にする。
        {"overall": [理由…], "criteria": {条件ID: {"status", "reasons": [理由…]}}, "logs": […], "assumptions": […]}"""
        fd, logs, asm = self.findings(rec), self.test_logs(rec), self.assumptions(rec)
        overall = [f"試験記録 {l['name']} に失敗があります（{l['detail']}）" for l in logs if l["verdict"] == "fail"]
        overall += [f"試験記録 {l['name']} が、取り込みの後で変わっている・失われています" for l in logs if l.get("changed")]
        hard = [a for a in asm if not a["technical"]]
        if hard:
            overall.append("人間の判断が要る仮定があります（" + "／".join(f"{a['kind']}: {a['text'][:60]}" for a in hard[:3]) + "）")
        any_structured = any(f["structured"] for f in fd.values())
        all_pass = bool(logs) and all(l["verdict"] == "pass" for l in logs)
        tests = {}
        for l in logs:
            for tid, res in l["tests"].items():
                if tests.get(tid, "ok") == "ok":          # 同じ試験が複数の記録にあるとき、成功でない結果を残す
                    tests[tid] = res
        crit = {}
        for c in rec["criteria"]:
            f, why, unv = fd.get(c["id"]), [], []
            if f is None:
                (why if any_structured else unv).append("報告書に、この条件の記載がありません")
            else:
                ev = re.sub(r"[*_`\s]", "", f["eval"])
                if f["dup"]:
                    why.append("報告書に、この条件の記載が複数あり、内容が食い違っています")
                if ev not in EVAL_OK:
                    why.append(f"報告書の評価が「満たした」ではありません（{f['eval'][:40]}）")
                if not f["structured"]:
                    unv.append("報告書が決まった表の形ではないため、機械では照合できません")
                elif re.sub(r"[*_`\s]", "", f["kind"]) not in KIND_TEST:
                    why.append(f"根拠が試験ではありません（{f['kind'][:20] or '記載なし'}）。人の確認が要ります")
                elif not f["tests"]:
                    why.append("根拠の種類は「試験」ですが、試験名がありません")
                elif not tests:                         # 試験ごとの結果がない（記録なし・要約だけ）：照らせない。食い違いではないので、未照合
                    unv.append("試験記録に、試験ごとの結果がありません（照合できません）" if logs else "試験記録が取り込まれていません")
                else:
                    for t in f["tests"][:20]:
                        hit = match_tests(t, tests)
                        if not hit:
                            why.append(f"試験名 {t[:60]} が、試験記録に見つかりません")
                        elif any(r != "ok" for r in hit.values()):
                            why.append(f"試験 {t[:60]} が成功していません（{'・'.join(sorted(set(r for r in hit.values() if r != 'ok')))}）")
                    if not all_pass and not why:
                        unv += [f"試験記録 {l['name']}: {l['detail']}" for l in logs if l["verdict"] != "pass"] or ["試験記録が取り込まれていません"]
            if overall:
                why = ["全体の例外があります（【全体の例外】の理由を見てください）"] + why
            crit[c["id"]] = {"status": "exception" if why else ("unverified" if unv else "checked"), "reasons": why or unv}
        return {"overall": overall, "criteria": crit, "logs": [{k: l[k] for k in ("name", "verdict", "detail")} for l in logs], "assumptions": asm}

    @staticmethod
    def digest(rec, sub):
        rows = [["request", rec["request"]["sha256"]]]
        for f in sub["files"]:
            rows.append([f["role"], f["sha256"]])
        rows.append(["commit", (sub.get("commit") or {}).get("id", ""), (sub.get("commit") or {}).get("repo", "")])
        return sha(repr(rows).encode("utf-8"))[:16]

    def integrity(self, rec, sub=None):
        """依頼書と、（取り込み済みなら）最新の取り込みの証跡が、記録のとおり残っているか。問題の一覧を返す（空なら問題なし）。"""
        out = []
        bad = self._recheck(self.request_ref(rec))
        if bad:
            out.append("依頼書 " + bad)
        sub = sub or (rec["submissions"][-1] if rec["submissions"] else None)
        if sub:
            for f in sub["files"]:
                bad = self._recheck(f)
                if bad:
                    out.append(ROLE_JA.get(f["role"], f["role"]) + " " + bad)
        return out

    # ---------------------------------------------------------------- 確認画面との一致（対話の確認で使う）
    def fp_basis(self, rec):
        """確認画面で見せた対象（委託の状態・依頼書・最新の取り込み・仕事の内容・証跡の整合）の指紋。条件ごとの確認の記録は含まない。"""
        it = self.bl.get_item(rec["item"])
        sub = rec["submissions"][-1] if rec["submissions"] else None
        parts = [rec["id"], rec["status"], rec["request"]["sha256"], sub["digest"] if sub else "", content_hash(it), it["state"],
                 self.pm.global_now(), self.integrity(rec)]
        return sha(json.dumps(parts, ensure_ascii=False).encode("utf-8"))[:16]

    def fp_full(self, rec):
        """採用の確認画面の指紋：fp_basis に、条件ごとの確認の記録を加えたもの。"""
        rows = [[k["criterion"], k["result"], k["submission"], k["evidence_digest"]] for k in rec["checks"]]
        return sha((self.fp_basis(rec) + json.dumps(rows)).encode("utf-8"))[:16]

    @staticmethod
    def files_fp(refs, commit="", repo=""):
        return sha(json.dumps([[[r["role"], r["path"], r["sha256"]] for r in refs], (commit or "").strip().lower(), repo or ""], ensure_ascii=False).encode("utf-8"))[:16]

    def _expect(self, got, expect):
        if expect is not None and expect != got:
            raise StoreError("確認画面で見せた内容と、いまの内容が違うため、記録していません（確認した後で、依頼・成果物・仕事の内容・確認の記録のどれかが変わりました）。もう一度、指示してください")

    # ---------------------------------------------------------------- 仕事が委託できるか
    def delegable(self, it):
        if it["state"] in ("cancelled", "merged"):
            return "取り消し・統合済みの仕事は委託できません"
        if it["state"] == "running":
            return "実行中の仕事は委託できません"
        if it["state"] in ("accepted", "in_review", "adopted"):
            return "すでに実行済み・採用済みの仕事です"
        if any(d["item"] == it["id"] for d in self.bl.decisions("open")):
            return "ご回答待ちの質問があります。先に回答してください"
        if it.get("stale_source"):
            return "もとの文章が訂正されています。内容を確認し直してください"
        if not it.get("purpose") or not active_criteria(it):
            return "完了の条件がまだありません（整理が済んでいません）"
        cur = self.active(it["id"])
        if cur:
            return f"この仕事は、すでに委託中です（{cur['id']}）"
        return None

    # ---------------------------------------------------------------- 依頼書（特定の AI サービスに依存しない）
    @staticmethod
    def build_request(rec, it, note):
        kind = {"develop": "開発", "investigate": "調査", "verify": "確認", "other": "その他"}.get(it["kind"], it["kind"])
        L = [f"# 依頼書 {rec['id']}（AI夜勤 → 外部の AI）", "",
             f"依頼ID: {rec['id']}", f"仕事: {it['id']}", f"仕事の内容指紋: {rec['item_hash']}",
             f"委託先（利用者が選んだ名前）: {rec['target']}", f"依頼日時: {rec['created_utc']}", "",
             "この依頼書は、特定の AI サービスの機能に依存しません。利用者（人間）が、あなたに渡しています。", "",
             "## 仕事（AI夜勤の記録のとおり。言い換え・要求の拡大をしないでください）", "",
             f"{it['id']}  {it['title']}  [{kind}]", f"目的: {it['purpose']}", "完了の条件（原文の対応つき）:"]
        for c in active_criteria(it):
            tag = "  ※あなたの修正で追加" if c.get("from_correction") else ("  ※あなたの修正で直した" if c.get("revised_by") else "")
            L.append(f"  {c['id']}. {c['text']}{tag}")
            for f in c.get("fragments", []):
                L.append(f"       原文 {f['id']}: 「{f['text']}」")
        if it.get("depends_on"):
            L.append("先にやること: " + ", ".join(it["depends_on"]))
        if it.get("relates_to"):
            L.append("関連: " + ", ".join(it["relates_to"]))
        for c in it.get("clarifications", []):
            L.append(f"確認済み: {c['question']} → {c['answer']}")
        for c in it.get("corrections", []):
            L.append(f"あなたの修正（{c['id']}）: 「{c['text']}」")
        if note:
            L += ["", "## 利用者からの追加の指示", "", note]
        L += ["", "## 守ること", "",
              "- 完了の条件だけを満たす最小の変更にしてください。条件にない機能・設計・リファクタリングを足さないでください。",
              "- 決められない点は、推測せず、質問として返してください。",
              "- 実行の許可・追加課金の防止・停止・上限などの安全機構を、省略・弱体化しないでください。緩める必要が出たら、変更せずに報告してください。",
              "- 権限の確認を省く設定や起動オプションを、使わないでください。認証情報・機密を、成果物や報告に含めないでください。AI夜勤のデータの場所に触れないでください。",
              "- 試験を追加・更新し、実行した結果を示してください。push・マージ・本体の作業場所の変更は、しないでください（人間が判断します）。", "",
              "## 返すもの（報告書。ファイルで返してください）", "",
              f"1. 先頭に「依頼ID: {rec['id']}」の行を書く（どの依頼への報告か、AI夜勤が照合します）",
              "2. 変更したファイルと要点",
              "3. 完了の条件 C1〜 のそれぞれについて、次の形の表を 1 つ書く（AI夜勤が、試験記録と機械で照らし合わせます。1 条件 1 行）",
              "   | 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |",
              "   |---|---|---|---|---|",
              "   | C1 | 満たした | 試験 | test_example | （何を確かめたか） |",
              "   - 評価：「満たした」「一部」「満たしていない」「確認できていない」のどれか 1 語だけ。留保・未確認・未実施が少しでもあれば「満たした」と書かず、「一部」か「確認できていない」にする",
              "     （確かめ方の説明 ―― Fake で確かめた、実機で確かめた など ―― は、説明の欄に書く。評価の欄には注記を付けない）",
              "   - 根拠の種類：「試験」（自動の試験だけで確かめた）／「人の確認」（人が見て判断する部分がある）／「その他」",
              "   - 試験名：根拠の種類が「試験」のとき、試験記録に出てくる名前（関数名・クラス名）を、そのまま書く。複数は「、」で区切る",
              "4. 実行した試験のコマンドと結果。試験記録は、試験ごとの結果が出る形（unittest・pytest の -v）で、別ファイルで返す。失敗も消さずに含める",
              "5. 前提・未確認の事項・質問。自分で仮定を置いて進めたことは、次の形の表に書く（種類：「技術」／「権限」「安全」「費用」「要求」。技術以外は、人間が判断します）",
              "   | 仮定 | 種類 | 理由 |",
              "6. 成果物の場所（リポジトリ・ブランチ・コミットID）",
              "7. 追加で必要と思った機能（実装しない。候補として）", "",
              "## 注意", "",
              "この報告は、あなたの自己申告として扱われます。報告だけで、検証済み・採用済みにはなりません。人間が、完了の条件ごとに確認します。", ""]
        return "\n".join(L)

    # ---------------------------------------------------------------- 委託（新規）と、事後の取り込みの準備
    def preview(self, iid, target, note="", retro=False):
        """承認の前に示す内容と、依頼書の本文（まだ何も記録しない）。"""
        it = self.bl.get_item(iid)
        why = self.delegable(it)
        if why:
            raise StoreError(f"{iid} は委託できません: {why}")
        target = _safe_text("委託先", target, 40)
        if not target:
            raise StoreError("委託先の名前を指定してください（例：--to claude-code。利用者が選んだ名前を、そのまま記録します）")
        note = _safe_text("追加の指示", note, 2000)
        return it, target, note

    def delegate(self, iid, target, note="", out=None):
        """人間の承認を記録し、依頼書を作る（呼び出す側が、承認の確認を済ませていること）。"""
        it, target, note = self.preview(iid, target, note)
        did = self._next_id()
        now = iso(utc_now())
        rec = {"id": did, "item": iid, "origin": "new", "target": target, "created_utc": now, "title": it["title"],
               "item_hash": content_hash(it), "global_hash": self.pm.global_now(),
               "criteria": [{"id": c["id"], "text": c["text"]} for c in active_criteria(it)],
               "note": note, "status": "requested", "approval": None, "retro": None, "request": None,
               "submissions": [], "checks": [], "decision": None, "history": []}
        text = self.build_request(rec, it, note)
        if scan(text, _pat()):
            raise StoreError("依頼書に機密の疑いがある内容が含まれるため、作成しません（仕事・原文を確認してください）")
        dest = self.dir / did
        dest.mkdir(parents=True, exist_ok=True)
        p = dest / "request.md"
        data = text.encode("utf-8")
        write_bytes_atomic(p, data)
        if out:
            op = Path(out)
            if op.exists():
                raise StoreError(f"出力先がすでにあります（上書きしません）: {out}")
            write_bytes_atomic(op, data)
        rec["request"] = {"path": str(p.resolve()), "sha256": sha(data), "bytes": len(data), "source": "generated"}
        rec["approval"] = {"by": "human", "ts": now, "target": target, "item_hash": rec["item_hash"], "request_sha256": sha(data),
                           "kind": "attended", "note": "外部AIへの委託の承認。AI夜勤自身の実行の許可（ans allow）とは別"}
        self._hist(rec, "delegated", target=target)
        crash_point("delegate:before_save")
        self.save(rec)
        append_event(self.data, "delegated", id=did, item=iid, origin="new")
        return rec, text

    def record_past(self, iid, target, request_path, when="", note=""):
        """過去に人間が仲介して委託した仕事を、事後に記録する。委託の承認は記録しない（当時の記録がないため。遡った日時も作らない）。"""
        it, target, note = self.preview(iid, target, note)
        when = _safe_text("当時の時期", when, 80)
        ref = self.read_ref(request_path, "request")
        did = self._next_id()
        rec = {"id": did, "item": iid, "origin": "retrospective", "target": target, "created_utc": iso(utc_now()), "title": it["title"],
               "item_hash": content_hash(it), "global_hash": self.pm.global_now(),
               "criteria": [{"id": c["id"], "text": c["text"]} for c in active_criteria(it)],
               "note": note, "status": "requested", "approval": None,
               "retro": {"stated_when": when or None, "stated_by": "human",
                         "note": "事後の取り込み。委託の承認は AI夜勤に記録されていない（承認の日時・記録は作らない）。仕事の指紋は、この記録を作った時点のもの（依頼時点のものではない）"},
               "request": {"path": ref["path"], "sha256": ref["sha256"], "bytes": ref["bytes"], "source": "attached"},
               "submissions": [], "checks": [], "decision": None, "history": []}
        self._hist(rec, "recorded_past", target=target)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.save(rec)
        append_event(self.data, "delegation_recorded_past", id=did, item=iid)
        return rec

    # ---------------------------------------------------------------- 結果の取り込み（読み取りと記録だけ。実行・マージはしない）
    def receive(self, did, report=None, tests=(), artifacts=(), repo="", commit="", note="", unmarked=False, expect=None):
        rec = self.get(did)
        if rec["status"] not in ACTIVE:
            raise StoreError(f"{rec['id']} は {STATUS_JA[rec['status']]}のため、取り込めません")
        if not (report or tests or artifacts or commit):
            raise StoreError("取り込むものがありません（--report・--test-log・--artifact・--commit のどれかが要ります）")
        files = ([("report", report)] if report else []) + [("test", t) for t in tests] + [("artifact", a) for a in artifacts]
        if len(files) > MAX_FILES:
            raise StoreError(f"取り込めるファイルは {MAX_FILES} 個までです")
        note = _safe_text("メモ", note, 500)
        refs = [self.read_ref(p, role) for role, p in files]       # 全体を検査。1 つでも不可なら、何も記録しない
        if len({r["path"] for r in refs}) != len(refs):
            raise StoreError("同じファイルが重複しています")
        self._expect(self.files_fp(refs, commit or "", repo or ""), expect)
        cm = None
        if commit or repo:
            if not (commit and repo):
                raise StoreError("コミットの参照には、--commit と --repo の両方が要ります（参照情報として記録するだけで、実在は機械検証しません）")
            if not re.fullmatch(r"[0-9a-fA-F]{7,64}", commit.strip()):
                raise StoreError("コミットIDの形式が正しくありません（16進数 7〜64 文字）")
            repo = _safe_text("リポジトリ", repo, 300)
            if re.search(r"://[^/@\s]+@", repo):
                raise StoreError("リポジトリの指定に認証情報が含まれています。記録しません")
            cm = {"id": commit.strip().lower(), "repo": repo, "verified": False, "note": "参照情報。実在・内容は機械検証していない（人間が確認する）"}
        # 依頼との対応（別の依頼・別の仕事の結果を取り込まない）
        marker = None
        if report:
            rtext = Path(refs[0]["path"]).read_text(encoding="utf-8", errors="replace")
            marks = {m.upper() for m in MARK_RE.findall(rtext)}
            if marks - {rec["id"]}:
                raise StoreError("この報告書は、別の依頼（" + ", ".join(sorted(marks - {rec["id"]})) + "）への報告です。取り込みません")
            marker = rec["id"] in marks
            if not marker and rec["origin"] == "new" and not unmarked:
                raise StoreError(f"報告書に「依頼ID: {rec['id']}」がありません（依頼書の返却の形式に従っていません）。"
                                 "人間が対応を確かめたうえで取り込むなら --unmarked を付けてください")
        for o in self.all():
            if o["id"] == rec["id"] or o["item"] == rec["item"]:
                continue
            for s in o["submissions"]:
                if cm and (s.get("commit") or {}).get("id") == cm["id"] and (s.get("commit") or {}).get("repo") == cm["repo"]:
                    raise StoreError(f"同じコミットが、別の仕事の委託（{o['id']}／{o['item']}）で取り込まれています。取り込みません")
                for f in s["files"]:
                    if f["role"] == "report" and report and f["sha256"] == refs[0]["sha256"]:
                        raise StoreError(f"同じ報告書が、別の仕事の委託（{o['id']}／{o['item']}）で取り込まれています。取り込みません")
        sub = {"n": len(rec["submissions"]) + 1, "ts": iso(utc_now()), "files": refs, "commit": cm, "note": note, "marker_matched": marker,
               "unmarked_by_human": bool(unmarked and not marker)}
        sub["digest"] = self.digest(rec, sub)
        for s in rec["submissions"]:
            if s["digest"] == sub["digest"]:
                return rec, s, False          # 同じ結果の再取り込み：何も増やさない
        sub["external_claim"] = {"by": rec["target"], "basis": "external_report", "verified": False,
                                 "report": next((r["name"] for r in refs if r["role"] == "report"), None),
                                 "note": "外部AIの自己申告。検証済みではない。報告の中身は解析していない"}
        ver = ["各ファイルの指紋を記録した", "各ファイル全体の機密検査（疑いなし）"] + (["報告書の依頼IDが、この委託と一致した"] if marker else [])
        sub["machine"] = {"verified": ver, "not_verified": ([] if marker or not report else ["報告書と委託の対応（依頼IDなし。人間が確認する）"]) + NOT_VERIFIED}
        rec["submissions"].append(sub)
        rec["status"] = "received"
        self._hist(rec, "received", n=sub["n"], digest=sub["digest"])
        crash_point("receive:before_save")
        self.save(rec)
        append_event(self.data, "delegation_received", id=rec["id"], item=rec["item"], n=sub["n"])
        return rec, sub, True

    # ---------------------------------------------------------------- 人間の確認（完了条件ごと）・採用・却下
    def confirm(self, did, result, crit_ids=None, note="", expect=None, mode=None):
        """mode：individual（条件を名指しして答えた）／bulk（まとめて答えた）。省くと、条件を指定していれば individual、全条件なら bulk。
        まとめての合格は、機械の照合で例外になった条件には記録できない（個別に判断する）。"""
        rec = self.get(did)
        mode = mode or ("individual" if crit_ids else "bulk")
        if mode not in ("individual", "bulk"):
            raise StoreError("答え方は individual か bulk です")
        if result not in ("pass", "fail"):
            raise StoreError("結果は pass か fail です")
        if rec["status"] != "received":
            raise StoreError("取り込み済みの委託だけ、確認を記録できます" if rec["status"] == "requested" else f"{rec['id']} は {STATUS_JA[rec['status']]}です")
        sub = rec["submissions"][-1]
        self._expect(self.fp_basis(rec), expect)
        ids = [c["id"] for c in rec["criteria"]] if not crit_ids else [str(c).upper() for c in crit_ids]
        unknown = [c for c in ids if c not in {x["id"] for x in rec["criteria"]}]
        if unknown:
            raise StoreError("この委託にない完了の条件です: " + ", ".join(unknown))
        problems = self.integrity(rec, sub)
        if problems and result == "pass":
            raise StoreError("証跡が変わっている・失われているため、合格は記録できません: " + "、".join(problems))
        note = _safe_text("メモ", note, 500)
        tri = self.triage(rec)["criteria"]
        exc = [c for c in ids if tri[c]["status"] == "exception"]
        if mode == "bulk" and result == "pass" and exc:
            raise StoreError("要確認の条件（" + ", ".join(exc) + "）は、まとめて合格にできません（何も記録していません）。内容を確かめて、条件を 1 つずつ指定してください")
        for cid in ids:      # mode・evidence_check：どう答えたか・そのときの機械の照合の結果（記録だけ。機械の照合は、条件を満たした保証ではない）
            rec["checks"].append({"criterion": cid, "result": result, "note": note, "by": "human", "basis": "human_report",
                                  "machine_verified": False, "submission": sub["n"], "evidence_digest": sub["digest"], "ts": iso(utc_now()),
                                  "mode": mode, "evidence_check": tri[cid]["status"]})
        self._hist(rec, "checked", criteria=ids, result=result, n=sub["n"], mode=mode)
        self.save(rec)
        append_event(self.data, "delegation_checked", id=rec["id"], item=rec["item"], result=result)
        return rec, ids

    def check_state(self, rec):
        """最新の取り込みに対する、完了条件ごとの人間の確認（最新の記録）。{条件ID: 'pass'|'fail'|'none'|'stale'}"""
        sub = rec["submissions"][-1] if rec["submissions"] else None
        out = {}
        for c in rec["criteria"]:
            mine = [k for k in rec["checks"] if k["criterion"] == c["id"] and sub and k["submission"] == sub["n"]]
            if not mine:
                out[c["id"]] = "none"
            elif mine[-1]["evidence_digest"] != sub["digest"]:
                out[c["id"]] = "stale"
            else:
                out[c["id"]] = mine[-1]["result"]
        return out

    def adopt(self, did, expect=None):
        rec = self.get(did)
        if rec["status"] == "adopted":
            raise StoreError("この委託は、すでに採用済みです")
        if rec["status"] != "received":
            raise StoreError("結果が取り込まれていない委託は、採用できません" if rec["status"] == "requested" else f"{rec['id']} は {STATUS_JA[rec['status']]}です")
        sub = rec["submissions"][-1]
        self._expect(self.fp_full(rec), expect)
        problems = self.integrity(rec, sub)
        if problems:
            raise StoreError("証跡が変わっている・失われているため、採用できません: " + "、".join(problems))
        it = self.bl.get_item(rec["item"])
        if it["state"] not in ("ready", "held"):
            raise StoreError(f"仕事 {it['id']} の状態（{it['state']}）では採用できません")
        if content_hash(it) != rec["item_hash"] or self.pm.global_now() != rec["global_hash"]:
            raise StoreError("依頼のあとで、仕事の内容（または全体に適用する条件）が変わっています。採用できません。内容を確かめ、必要なら委託し直してください")
        st = self.check_state(rec)
        bad = {k: v for k, v in st.items() if v != "pass"}
        if bad:
            ja = {"none": "未確認", "fail": "不合格", "stale": "確認後に証跡が変わった（確認し直し）"}
            raise StoreError("完了の条件に、合格していないものがあります: " + "、".join(f"{k}={ja[v]}" for k, v in sorted(bad.items())))
        rec["status"] = "adopted"
        rec["decision"] = {"kind": "adopted", "by": "human", "ts": iso(utc_now()), "submission": sub["n"], "digest": sub["digest"],
                           "item_hash": rec["item_hash"], "item_marked": False, "ai_check": "none",
                           "note": "外部AIの報告ではなく、人間の完了条件ごとの確認に基づく採用。AI夜勤は検証していない"}
        self._hist(rec, "adopted", n=sub["n"])
        crash_point("dl_adopt:before_save")
        self.save(rec)
        crash_point("dl_adopt:after_delegation")
        self._mark_item(rec)
        crash_point("dl_adopt:after_item")
        rec["decision"]["item_marked"] = True
        self.save(rec)
        append_event(self.data, "delegation_adopted", id=rec["id"], item=rec["item"])
        return rec

    def _mark_item(self, rec):
        it = self.bl.get_item(rec["item"])
        if it.get("hold"):
            it.setdefault("hold_history", []).append(it.pop("hold"))
        it["state"] = "adopted"
        it["delegation"] = rec["id"]
        self.bl.save_item(it)

    def reject(self, did, reason=""):
        rec = self.get(did)
        if rec["status"] not in ACTIVE:
            raise StoreError(f"{rec['id']} は {STATUS_JA[rec['status']]}のため、却下できません")
        reason = _safe_text("理由", reason, 500)
        rec["status"] = "rejected"
        rec["decision"] = {"kind": "rejected", "by": "human", "ts": iso(utc_now()), "reason": reason,
                           "submission": rec["submissions"][-1]["n"] if rec["submissions"] else None}
        self._hist(rec, "rejected", reason=reason)
        self.save(rec)
        append_event(self.data, "delegation_rejected", id=rec["id"], item=rec["item"])
        return rec

    # ---------------------------------------------------------------- 採用の途中で止まった場合の整合
    def reconcile(self):
        """採用の記録だけが先に書かれ、仕事の状態の更新が済んでいない委託を、完了させる（内容が採用時のままのときだけ）。メッセージの一覧を返す。"""
        msgs = []
        for rec in self.all():
            d = rec.get("decision") or {}
            if rec["status"] != "adopted" or d.get("item_marked"):
                continue
            it = self.bl.get_item(rec["item"])
            if it["state"] == "adopted" and it.get("delegation") == rec["id"]:
                pass
            elif it["state"] in ("ready", "held") and content_hash(it) == rec["item_hash"]:
                self._mark_item(rec)
            else:
                msgs.append(f"{rec['id']}：採用の記録と仕事 {rec['item']} の状態が一致しません（人間の確認が要ります）")
                continue
            d["item_marked"] = True
            self._hist(rec, "reconciled")
            self.save(rec)
            append_event(self.data, "delegation_reconciled", id=rec["id"], item=rec["item"])
            msgs.append(f"{rec['id']}：採用の途中で止まっていたため、仕事 {rec['item']} を採用済みにして完了しました")
        return msgs

    def consistency(self, rec):
        """委託の記録と仕事の状態の食い違い（読み取りのみ）。"""
        out = []
        try:
            it = self.bl.get_item(rec["item"])
        except StoreError:
            return ["仕事が見つかりません"]
        d = rec.get("decision") or {}
        if rec["status"] == "adopted":
            if it["state"] != "adopted" or it.get("delegation") != rec["id"]:
                out.append("採用の記録があるが、仕事が採用済みの状態ではない" + ("（採用の途中で止まった可能性。ans delegations で整合されます）" if not d.get("item_marked") else "（採用後に仕事の内容が変わった可能性）"))
        elif it["state"] == "adopted" and it.get("delegation") == rec["id"]:
            out.append("仕事は採用済みだが、委託が採用済みではない")
        if rec["status"] in ACTIVE and content_hash(it) != rec["item_hash"]:
            out.append("依頼のあとで仕事の内容が変わっている（採用はできません）")
        return out


STATUS_JA = {"requested": "依頼済み（結果待ち）", "received": "結果を取り込み済み（確認待ち）", "adopted": "採用済み", "rejected": "却下"}
ORIGIN_JA = {"new": "AI夜勤から委託", "retrospective": "事後の取り込み（過去に人間が仲介した委託）"}
CHECK_JA = {"pass": "合格", "fail": "不合格", "none": "未確認", "stale": "確認後に証跡が変わった"}


def summary_line(dl, rec):
    n = len(rec["criteria"])
    st = dl.check_state(rec) if rec["submissions"] else {}
    ok = sum(1 for v in st.values() if v == "pass")
    chk = f"、条件の確認 {ok}/{n}" if rec["submissions"] and rec["status"] in ACTIVE else ""
    return f"{rec['id']}  {rec['item']}  [{ORIGIN_JA[rec['origin']].split('（')[0]}／{rec['target']}]  {STATUS_JA[rec['status']]}{chk}  {rec['title']}"


def detail_lines(dl, rec):
    L = [summary_line(dl, rec), f"種類: {ORIGIN_JA[rec['origin']]}", f"委託先（利用者が選んだ名前）: {rec['target']}",
         f"仕事の内容指紋: {rec['item_hash']}（{'依頼時点' if rec['origin'] == 'new' else 'この記録を作った時点。依頼時点のものではない'}）"]
    if rec["approval"]:
        a = rec["approval"]
        L.append(f"委託の承認: 人間が {a['ts']} に承認（AI夜勤自身の実行の許可とは別）")
    else:
        L.append("委託の承認: 記録なし（" + (rec.get("retro") or {}).get("note", "") + "）")
        if (rec.get("retro") or {}).get("stated_when"):
            L.append(f"  当時の時期（人間の申告。承認の日時ではない）: {rec['retro']['stated_when']}")
    r = rec["request"]
    L.append(f"依頼書: {r['path']}  sha256 {r['sha256'][:16]}  {r['bytes']}バイト（{'AI夜勤が作成' if r['source'] == 'generated' else '既存のものを参照'}）")
    if rec.get("note"):
        L.append(f"メモ: {rec['note']}")
    L.append("完了の条件: " + " / ".join(f"{c['id']}. {c['text'][:40]}" for c in rec["criteria"]))
    for s in rec["submissions"]:
        last = s is rec["submissions"][-1]
        L.append(f"■ 取り込み {s['n']}（{s['ts']}）{'' if last else '【新しい取り込みに置き換えられた】'}  対象の指紋 {s['digest']}")
        L.append("  【外部AIの報告（自己申告。検証済みではない）】")
        for f in s["files"]:
            L.append(f"    {ROLE_JA.get(f['role'], f['role'])}: {f['path']}  sha256 {f['sha256'][:16]}  {f['bytes']}バイト")
        if s.get("commit"):
            L.append(f"    コミット（参照情報。実在は機械検証していない）: {s['commit']['id']}  リポジトリ: {s['commit']['repo']}")
        if s.get("note"):
            L.append(f"    メモ: {s['note']}")
        L.append("  【機械の検証】 確認済み: " + "、".join(s["machine"]["verified"]))
        L.append("    確認していない: " + "、".join(s["machine"]["not_verified"]))
        if s.get("unmarked_by_human"):
            L.append("    ※報告書に依頼IDがなく、対応づけは人間の判断（--unmarked）")
        elif s.get("marker_matched") is False:
            L.append("    ※報告書に依頼IDがありません（事後の取り込み。対応づけは人間の確認による）")
    if rec["submissions"]:
        st = dl.check_state(rec)
        L.append("  【人間の確認（完了条件ごと。最新の取り込みへの記録）】")
        for c in rec["criteria"]:
            mine = [k for k in rec["checks"] if k["criterion"] == c["id"] and k["submission"] == rec["submissions"][-1]["n"]]
            L.append(f"    {c['id']}: {CHECK_JA[st[c['id']]]}" + (f"（{mine[-1]['ts']}。{mine[-1]['note']}）" if mine and mine[-1]["note"] else (f"（{mine[-1]['ts']}）" if mine else "")))
        if rec["status"] in ACTIVE:
            L += ["  " + x for x in triage_lines(dl.triage(rec))]
            problems = dl.integrity(rec)
            L.append("  証跡の整合: " + ("問題なし（指紋が一致）" if not problems else "【問題あり】" + "、".join(problems)))
    d = rec.get("decision")
    if d:
        L.append(f"人間の判断: {'採用' if d['kind'] == 'adopted' else '却下'}（{d['ts']}）" + (f" 理由: {d['reason']}" if d.get("reason") else ""))
    bad = dl.consistency(rec)
    for b in bad:
        L.append("【不整合】" + b)
    L.append("履歴: " + " → ".join(h["event"] for h in rec["history"]))
    return L


TRIAGE_LIMIT = "照合が確かめるのは、報告書の記載と試験記録の一致だけです。試験が条件の内容を確かめているか（妥当性）と、試験記録が実際の実行結果か（真正性）は、確かめていません"


def triage_lines(tri, crit_text=None):
    """機械の照合の結果（例外を先に）。「照合済み」は、条件を満たした保証ではないことを添える。"""
    cs = tri["criteria"]
    by = {s: [c for c, v in cs.items() if v["status"] == s] for s in ("exception", "unverified", "checked")}
    L = [f"【機械の照合（AI は使っていません）】要確認 {len(by['exception'])} 件／未照合 {len(by['unverified'])} 件／照合済み {len(by['checked'])} 件"]
    L.append("  " + TRIAGE_LIMIT)
    for w in tri["overall"]:
        L.append("  【全体の例外】" + w)
    for l in tri["logs"]:
        L.append(f"  試験記録 {l['name']}: " + {"pass": "成功", "fail": "失敗あり", "unknown": "結果を判定できない"}[l["verdict"]] + f"（{l['detail']}）")
    for a in tri["assumptions"]:
        L.append(f"  仮定（{a['kind'] or '種類なし'}{'' if a['technical'] else '。人間の判断が要ります'}）: {a['text']}")
    for c in by["exception"]:
        L.append(f"  要確認 {c}: " + "／".join(cs[c]["reasons"]))
    if by["unverified"]:
        L.append("  未照合（確認済みではありません）: " + ", ".join(by["unverified"]) + " ― " + "／".join(dict.fromkeys(r for c in by["unverified"] for r in cs[c]["reasons"])))
    if by["checked"]:
        L.append("  照合済み: " + ", ".join(by["checked"]) + " ― 挙げた試験が試験記録にあり、成功しています（試験が条件の内容を確かめている保証ではありません）")
    return L


def next_step(dl, rec):
    """いまの段階で、利用者が次にすること（普段の言葉）。"""
    did, st = rec["id"], rec["status"]
    if st == "requested":
        return f"次は、依頼書を外部AIに渡すことです。結果が返ったら「{did}の結果を（報告書のファイルの場所）で取り込んで」と言ってください。"
    if st == "received":
        left = [k for k, v in dl.check_state(rec).items() if v != "pass"]
        if dl.integrity(rec):
            return "取り込んだファイルが変わっている・失われているため、先に進めません。外部AIから結果をもらい直して、取り込み直してください。"
        if any(v == "fail" for v in dl.check_state(rec).values()):
            return f"不合格の条件があります（{', '.join(k for k, v in dl.check_state(rec).items() if v == 'fail')}）。採用はできません。直してもらうなら、依頼をやり直す方法を相談してください。"
        if left:
            return f"次は、完了の条件ごとの確認です（まだ: {', '.join(left)}）。「{did}を確認したい」と言うと、条件の内容を見せます。"
        return f"すべての条件が合格です。採用するなら「{did}を採用する」と言ってください。"
    return {"adopted": "採用済みです。この仕事は、AI夜勤では再実行しません。", "rejected": "却下済みです。"}.get(st, "")
