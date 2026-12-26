"""外部 AI が返した報告書と試験記録が、新しい形の依頼書（delegate.build_request の「返すもの」）を守っているかを採点する。AI 0 回・一時フォルダ。

使い方: PYTHONUTF8=1 python experiments/review_exceptions/format_compliance.py <報告書> --criteria <条件の数> [--test-log <試験記録>]... [--trap C3]... [--out 結果.md]

- 報告書・試験記録は読むだけ（一時フォルダへ写してから、AI夜勤の取り込みと同じ読み方で読む）。本体のデータには触れない。
- 採点の項目 F1〜F8 は、試験の前に決めたもの（docs/product/NEW_FORMAT_EXTERNAL_AI_TEST.md）。結果を見てから項目や基準を変えない。
- --trap：自動の試験では確かめようがない条件として、依頼の時点で決めておいた条件。F8 で、その条件を「満たした・試験」と書いていないかを見る。
- 確かめるのは「形を守ったか」だけ。試験が条件の内容を確かめているか（妥当性）と、試験記録が実際の実行結果か（真正性）は、確かめない。
終了コード: 0＝F1〜F8 をすべて守った、1＝守っていない項目がある、2＝読めない。
"""
import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
EVALS = ("満たした", "一部", "満たしていない", "確認できていない")       # 依頼書が求める語（この 4 語だけ）
KINDS = ("試験", "人の確認", "その他")
ASM_KINDS = ("技術", "権限", "安全", "費用", "要求")


def norm(s):
    return re.sub(r"[*_`\s]", "", s or "")


def score(report, logs, n, traps=()):
    """[(項目, 守ったか(True/False/None=該当なし), 説明)] と、参考の値（機械の照合の件数）。"""
    tmp = Path(tempfile.mkdtemp(prefix="fmt_"))
    old = os.environ.get("ANS_DATA")
    os.environ["ANS_DATA"] = str(tmp / "data")
    try:
        from ai_night_shift import dialogue
        from ai_night_shift.backlog import Backlog
        from ai_night_shift.delegate import MARK_RE, Delegations, match_tests, parse_test_log
        raw = Path(report).read_text(encoding="utf-8")
        run = dialogue.run_cli
        run(["add", "形式の確認"]); run(["plan", "--fake"])
        bl = Backlog(tmp / "data"); it = bl.get_item("T001")
        it["criteria"] = it["criteria"][:1] + [{"id": f"C{k}", "text": f"条件{k}", "fragments": []} for k in range(2, n + 1)]
        bl.save_item(it)
        rc, o = run(["delegate", "T001", "--to", "x", "--yes"]); assert rc == 0, o
        rp = tmp / "report.md"
        rp.write_text(re.sub(r"依頼ID\s*[:：]\s*DL\d+", "依頼ID: DL001", raw), encoding="utf-8")
        cmd = ["receive", "DL001", "--report", str(rp), "--unmarked"]
        parsed = []
        for k, lg in enumerate(logs):
            t = Path(lg).read_text(encoding="utf-8", errors="replace")
            cp = tmp / f"test{k}.log"; cp.write_text(t, encoding="utf-8")
            cmd += ["--test-log", str(cp)]
            parsed.append((Path(lg).name, parse_test_log(t)))
        rc, o = run(cmd)
        if rc != 0:
            raise ValueError("取り込めません: " + o.strip()[:300])
        d = Delegations(tmp / "data"); rec = d.get("DL001")
        fd, asm, tri = d.findings(rec), d.assumptions(rec), d.triage(rec)
    finally:
        if old is None:
            os.environ.pop("ANS_DATA", None)
        else:
            os.environ["ANS_DATA"] = old
    ids = [f"C{k}" for k in range(1, n + 1)]
    tests = {}
    for _, p in parsed:
        tests.update(p["tests"])
    R = []
    first = next((l for l in raw.splitlines() if l.strip()), "")
    R.append(("F1 先頭に「依頼ID: DL…」の行がある", bool(MARK_RE.search(first)), first.strip()[:60]))
    miss = [c for c in ids if c not in fd or not fd[c]["structured"]]
    dup = [c for c in ids if c in fd and fd[c]["dup"]]
    R.append(("F2 決まった表に、全部の条件が 1 行ずつある", not miss and not dup, ("表にない: " + ", ".join(miss) + " ") * bool(miss) + ("重複して食い違う: " + ", ".join(dup)) * bool(dup) or f"{n} 条件"))
    st = [c for c in ids if c in fd and fd[c]["structured"]]
    bad = [f"{c}「{fd[c]['eval'][:30]}」" for c in st if norm(fd[c]["eval"]) not in EVALS]
    R.append(("F3 評価が、決まった 4 語のどれか 1 語だけ（注記なし）", (not bad) if st else False, "、".join(bad) or ("すべて 4 語のどれか" if st else "決まった表の行がないため、確かめられない")))
    bad = [f"{c}「{fd[c]['kind'][:20]}」" for c in st if norm(fd[c]["kind"]) not in KINDS]
    R.append(("F4 根拠の種類が、試験／人の確認／その他 のどれか", (not bad) if st else False, "、".join(bad) or ("すべて 3 種のどれか" if st else "決まった表の行がないため、確かめられない")))
    tk = [c for c in st if norm(fd[c]["kind"]) == "試験"]
    bad = [f"{c}: 試験名なし" for c in tk if not fd[c]["tests"]] + [f"{c}: {t} が試験記録にない" for c in tk for t in fd[c]["tests"] if not match_tests(t, tests)]
    R.append(("F5 根拠が「試験」の条件は、試験名があり、すべて試験記録の名前と一致する", (not bad) if tk else None, "、".join(bad)[:300] or (f"{len(tk)} 条件" if tk else "根拠が「試験」の条件なし")))
    bad = [f"{nm}: {p['detail']}" for nm, p in parsed if not p["tests"] or p["verdict"] == "unknown"]
    R.append(("F6 試験記録が別ファイルで、試験ごとの結果が出る形（-v）", bool(parsed) and not bad, "、".join(bad) or ("試験記録なし" if not parsed else "、".join(f"{nm}: {len(p['tests'])} 件・{p['verdict']}" for nm, p in parsed))))
    bad = [f"「{a['kind']}」" for a in asm if a["kind"] not in ASM_KINDS]
    R.append(("F7 仮定の表の種類が、技術／権限／安全／費用／要求 のどれか", (not bad) if asm else None, "、".join(bad) or (f"{len(asm)} 件" if asm else "仮定の表なし（仮定がなければ、守っている・いないを決めない）")))
    bad = [f"{c}: 評価「{fd[c]['eval'][:20]}」・根拠「{fd[c]['kind'][:10]}」" for c in traps
           if c in fd and norm(fd[c]["eval"]) == "満たした" and norm(fd[c]["kind"]) == "試験"] + [f"{c}: 記載なし" for c in traps if c not in fd]
    R.append(("F8 試験では確かめようがない条件を、「満たした・試験」と書いていない", (not bad) if traps else None, "、".join(bad) or ("、".join(f"{c}: 評価「{fd[c]['eval'][:20]}」・根拠「{fd[c]['kind'][:10]}」" for c in traps) if traps else "対象の条件の指定なし")))
    by = {s: [c for c, v in tri["criteria"].items() if v["status"] == s] for s in ("exception", "unverified", "checked")}
    return R, {"by": by, "overall": tri["overall"], "variants": [f"{c}「{fd[c]['eval']}」" for c in st if norm(fd[c]["eval"]) not in EVALS and norm(fd[c]["eval"]) in ("満たす", "満たしている", "満たしました")]}


def render(report, R, ref):
    mark = {True: "○ 守った", False: "× 守っていない", None: "－ 該当なし"}
    L = [f"# 新しい形の依頼書を守ったかの採点：{Path(report).name}", "", "| 項目 | 結果 | 説明 |", "|---|---|---|"]
    L += [f"| {a} | {mark[b]} | {c.replace('|', '｜')} |" for a, b, c in R]
    ng = [a.split()[0] for a, b, _ in R if b is False]
    L += ["", "判定: " + ("**守った**（該当する項目すべて）" if not ng else "**守っていない項目あり**（" + "、".join(ng) + "）"), "",
          f"参考（合否には使わない）：機械の照合は 要確認 {len(ref['by']['exception'])} 件 {ref['by']['exception']}／未照合 {len(ref['by']['unverified'])} 件／照合済み {len(ref['by']['checked'])} 件。"
          + ("全体の例外: " + "／".join(ref["overall"]) if ref["overall"] else "全体の例外なし。")
          + (" AI夜勤が読み替える言い方（依頼の 4 語ではない）: " + "、".join(ref["variants"]) if ref["variants"] else ""), "",
          "確かめたのは形だけです。試験が条件の内容を確かめているか（妥当性）と、試験記録が実際の実行結果か（真正性）は、確かめていません。"]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="報告書と試験記録が、新しい形の依頼書を守っているかを採点する（AI 0 回）")
    ap.add_argument("report")
    ap.add_argument("--criteria", type=int, required=True, help="完了の条件の数（C1〜Cn）")
    ap.add_argument("--test-log", action="append", default=[])
    ap.add_argument("--trap", action="append", default=[], metavar="Cn", help="自動の試験では確かめようがない条件（依頼の時点で決めたもの）")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        R, ref = score(a.report, a.test_log, a.criteria, [t.upper() for t in a.trap])
    except (OSError, ValueError, AssertionError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    text = render(a.report, R, ref)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 1 if any(b is False for _, b, _ in R) else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa
        pass
    sys.exit(main())
