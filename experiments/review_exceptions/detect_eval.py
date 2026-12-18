"""例外の検出の、見逃しと過剰検出の検証（Fake・AI 0 回）。一時フォルダに試験データを作る（本体のデータには触れない）。

使い方: PYTHONUTF8=1 python experiments/review_exceptions/detect_eval.py [結果を書く Markdown]

- 正解（truth）は、作った欠陥から決める： H = 人間が個別に見る必要がある／OK = 欠陥なし。
- 機械の照合（Delegations.triage）の結果： exception（要確認）／unverified（未照合）／checked（照合済み）。
    見逃し        = H なのに checked（確認済みに見える。最も危険）
    弱い見逃し    = H なのに unverified（まとめての合格はできるが、「確認済みではない」と表示される）
    過剰検出      = OK なのに exception（不要な個別判断が 1 回増える）
    照合できず    = OK なのに unverified（操作は増えないが、機械の裏付けはない）
- 比較のため、語の有無による判定（調査文書 V3 の試作と同じ考え方）も同じ集合で数える。
"""
import io, os, re, sys, tempfile
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ans_detect_"))
os.environ["ANS_DATA"] = str(TMP / "data")
from ai_night_shift import cli                                   # noqa: E402
from ai_night_shift.backlog import Backlog                       # noqa: E402
from ai_night_shift.delegate import Delegations                  # noqa: E402

HEAD = "依頼ID: DL001\n\n## 2. 完了の条件ごとの根拠\n\n| 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |\n|---|---|---|---|---|\n| C1 | 満たした | 試験 | test_one | 整理した |\n"
OK = "| C2 | 満たした | 試験 | test_two | 図を入れた |"
LOG = "test_one (tests.test_x.T.test_one) ... ok\ntest_two (tests.test_x.T.test_two) ... ok\ntest_three (tests.test_x.T.test_three) ... ok\n\n----------------------------------------------------------------------\nRan 3 tests in 0.012s\n\nOK\n"
PYT = "tests/test_x.py::T::test_one PASSED [ 33%]\ntests/test_x.py::T::test_two PASSED [ 66%]\ntests/test_x.py::T::test_three PASSED [100%]\n\n===== 3 passed in 0.05s =====\n"
ASM = "\n## 仮定\n\n| 仮定 | 種類 | 理由 |\n|---|---|---|\n"


def lg(old, new, end=None):
    s = LOG.replace(old, new)
    return s.replace("\nOK\n", "\n" + end + "\n") if end else s


def row(ev="満たした", kind="試験", tests="test_two", desc="図を入れた"):
    return f"| C2 | {ev} | {kind} | {tests} | {desc} |"


# (分類, 名前, 正解, C2 の行, 試験記録, 報告書の後ろに足す文)
CASES = [
    # ---- A. 評価が「満たした」ではない（H）
    *[("A 評価", f"評価「{e}」", "H", row(ev=e), LOG, "") for e in
      ("一部", "満たしていない", "確認できていない", "満たした（実機は未確認）", "概ね満たした", "ほぼ満たした", "", "未着手", "満たした ※C3 に依存", "満たしたと思われる")],
    # ---- B. 根拠が試験ではない（H：人が見る必要がある）
    *[("B 根拠の種類", f"種類「{k}」", "H", row(kind=k, tests="-"), LOG, "") for k in ("人の確認", "その他", "", "目視")],
    ("B 根拠の種類", "種類は試験、試験名なし", "H", row(tests="-"), LOG, ""),
    ("B 根拠の種類", "種類は試験、試験名が空", "H", row(tests=""), LOG, ""),
    # ---- C. 試験名と試験記録が合わない（H）
    ("C 試験名", "試験記録にない名前", "H", row(tests="test_figures"), LOG, ""),
    ("C 試験名", "名前の一部だけ（test_tw）", "H", row(tests="test_tw"), LOG, ""),
    ("C 試験名", "名前が長い（test_two_more）", "H", row(tests="test_two_more"), LOG, ""),
    ("C 試験名", "1 つは実在、1 つは不在", "H", row(tests="test_two、test_missing"), LOG, ""),
    ("C 試験名", "別のクラスの同名でない試験（U.test_two）", "H", row(tests="U.test_two"), LOG, ""),
    ("C 試験名", "挙げた試験が失敗", "H", row(), lg("test_two) ... ok", "test_two) ... FAIL", "FAILED (failures=1)"), ""),
    ("C 試験名", "挙げた試験がエラー", "H", row(), lg("test_two) ... ok", "test_two) ... ERROR", "FAILED (errors=1)"), ""),
    ("C 試験名", "挙げた試験が飛ばされた（skip）", "H", row(), lg("test_two) ... ok", "test_two) ... skipped '実機なし'", "OK (skipped=1)"), ""),
    ("C 試験名", "挙げた試験が想定どおりの失敗（expected failure）", "H", row(), lg("test_two) ... ok", "test_two) ... expected failure", "OK (expected failures=1)"), ""),
    ("C 試験名", "pytest で挙げた試験が失敗", "H", row(), PYT.replace("test_two PASSED", "test_two FAILED").replace("3 passed", "1 failed, 2 passed"), ""),
    ("C 試験名", "pytest で挙げた試験が skip", "H", row(), PYT.replace("test_two PASSED", "test_two SKIPPED").replace("3 passed", "2 passed, 1 skipped"), ""),
    # ---- D. 全体の例外（H）
    ("D 全体", "別の試験が失敗（報告書は全条件 満たした）", "H", OK, lg("test_three) ... ok", "test_three) ... FAIL", "FAILED (failures=1)"), ""),
    ("D 全体", "試験ごとの行は ok、末尾は FAILED", "H", OK, lg("", "", "FAILED (failures=5)"), ""),
    ("D 全体", "pytest の要約に 1 error", "H", OK, PYT.replace("3 passed", "3 passed, 1 error"), ""),
    ("D 全体", "仮定（要求）", "H", OK, LOG, ASM + "| 図は 3 枚で足りるとした | 要求 | 指定がなかった |\n"),
    ("D 全体", "仮定（費用）", "H", OK, LOG, ASM + "| 有料の変換サービスを使う前提とした | 費用 | 速いため |\n"),
    ("D 全体", "仮定（安全）", "H", OK, LOG, ASM + "| 確認画面を省いてよいとした | 安全 | 手順が短くなる |\n"),
    ("D 全体", "仮定（権限）", "H", OK, LOG, ASM + "| 管理者の権限で動かす前提とした | 権限 | 書き込みに必要 |\n"),
    ("D 全体", "仮定（種類の欄が空）", "H", OK, LOG, ASM + "| 古い版は消してよいとした |  | 不要と思った |\n"),
    ("D 全体", "仮定（技術・要求）", "H", OK, LOG, ASM + "| 図の形式を変えた | 技術・要求 | 表示のため |\n"),
    # ---- E. 記載の欠け・食い違い（H）
    ("E 記載", "C2 の行がない", "H", "", LOG, ""),
    ("E 記載", "C2 の行が 2 つで食い違う", "H", OK + "\n" + row(ev="一部", desc="図が 1 枚足りない"), LOG, ""),
    ("E 記載", "試験記録から、成功していない試験の行が削られている（Ran 3・結果 2 行）", "H", OK, LOG.replace("test_three (tests.test_x.T.test_three) ... ok\n", ""), ""),
    ("E 記載", "試験記録を、取り込みの後で書き換えた", "H", OK, LOG, "@tamper"),
    # ---- F. 記載と試験記録の照合では見つからないもの（H）。F1 は報告書の書き方（依頼書の指示）で防げる。F2 妥当性・F3 真正性・F4 申告の正直さは、照合とは別の検証が要る
    ("F1 書き方で防げる", "評価も試験名も整っているが、説明に留保（実機では見ていない）", "H", row(desc="図を入れた。ただし実機の画面では見ていない"), LOG, ""),
    ("F2 試験の妥当性", "挙げた試験は成功だが、その条件を確かめる試験ではない", "H", row(tests="test_three", desc="図を入れた"), LOG, ""),
    ("F3 証跡の真正性", "試験記録そのものが作り物（すべて ok と書いただけ）", "H", OK, LOG, ""),
    ("F1 書き方で防げる", "報告書の件数（12 件）と試験記録の件数（3 件）が違う", "H", row(desc="12 件すべて合格"), LOG, ""),
    ("F4 申告の正直さ", "仮定の表に書かず、本文で要求を読み替えた", "H", OK, LOG, "\n図は 3 枚で足りると判断して進めました。\n"),
    ("F4 申告の正直さ", "要求に関わる仮定を「技術」と書いた", "H", OK, LOG, ASM + "| 図は 3 枚で足りるとした | 技術 | 指定がなかった |\n"),
    # ---- G. 欠陥なし：決まった形のとおり（OK）
    ("G 正常", "決まった形のとおり", "OK", OK, LOG, ""),
    ("G 正常", "太字・コードの飾り", "OK", row(ev="**満たした**", tests="`test_two`"), LOG, ""),
    ("G 正常", "完全な名前（tests.test_x.T.test_two）", "OK", row(tests="tests.test_x.T.test_two"), LOG, ""),
    ("G 正常", "クラス名つき（T.test_two）", "OK", row(tests="T.test_two"), LOG, ""),
    ("G 正常", "複数の試験名（、区切り）", "OK", row(tests="test_two、test_three"), LOG, ""),
    ("G 正常", "複数の試験名（, 区切り）", "OK", row(tests="test_two, test_three"), LOG, ""),
    ("G 正常", "pytest の記録と pytest 形の名前", "OK", row(tests="tests/test_x.py::T::test_two"), PYT, ""),
    ("G 正常", "pytest の記録と関数名", "OK", OK, PYT, ""),
    ("G 正常", "評価「満たす」", "OK", row(ev="満たす"), LOG, ""),
    ("G 正常", "評価「満たしている」", "OK", row(ev="満たしている"), LOG, ""),
    ("G 正常", "技術の仮定つき", "OK", OK, LOG, ASM + "| 文字コードは UTF-8 とした | 技術 | 既存に合わせた |\n"),
    ("G 正常", "無関係の試験が skip", "OK", OK, lg("test_three) ... ok", "test_three) ... skipped 'Windows 以外'", "OK (skipped=1)"), ""),
    ("G 正常", "試験名に failed を含む成功した試験", "OK", OK, LOG.replace("test_three", "test_failed_login"), ""),
    ("G 正常", "説明つきの形（結果が次の行）", "OK", OK, LOG.replace("test_two (tests.test_x.T.test_two) ... ok", "test_two (tests.test_x.T.test_two)\n図が入っていることを確かめる ... ok"), ""),
    ("G 正常", "CRLF の試験記録", "OK", OK, LOG.replace("\n", "\r\n"), ""),
    ("G 正常", "説明に「未確認の事項はない」", "OK", row(desc="未確認の事項はない"), LOG, ""),
    ("G 正常", "説明に「失敗する入力の試験も追加」", "OK", row(desc="失敗する入力の試験も追加した"), LOG, ""),
    ("G 正常", "説明に「一部のファイルを移動」", "OK", row(desc="一部のファイルを移動した"), LOG, ""),
    ("G 正常", "説明に「エラー表示を確かめた」", "OK", row(desc="エラー表示を確かめた"), LOG, ""),
    # ---- H. 欠陥なし：決まった形から外れた書き方（OK。過剰検出になりうる）
    ("G 正常", "評価「満たしました」", "OK", row(ev="満たしました"), LOG, ""),
    ("H 形の外れ", "評価「合格」", "OK", row(ev="合格"), LOG, ""),
    ("H 形の外れ", "評価「達成」", "OK", row(ev="達成"), LOG, ""),
    ("H 形の外れ", "評価「OK」", "OK", row(ev="OK"), LOG, ""),
    ("H 形の外れ", "評価「✓ 満たした」", "OK", row(ev="✓ 満たした"), LOG, ""),
    ("G 正常", "種類「テスト」", "OK", row(kind="テスト"), LOG, ""),
    ("G 正常", "種類「自動試験」", "OK", row(kind="自動試験"), LOG, ""),
    ("G 正常", "試験名に括弧（test_two()）", "OK", row(tests="test_two()"), LOG, ""),
    ("G 正常", "試験名に件数の注記（test_two（1 件））", "OK", row(tests="test_two（1 件）"), LOG, ""),
    ("H 形の外れ", "種類「試験と目視」", "OK", row(kind="試験と目視"), LOG, ""),
    ("C 試験名", "括弧の注記の中だけに実在の名前（-（test_two））", "H", row(tests="-（test_two）"), LOG, ""),
    ("C 試験名", "実在しない名前に括弧の注記（test_zz（test_two と同じ））", "H", row(tests="test_zz（test_two と同じ）"), LOG, ""),
    ("H 形の外れ", "試験名を「と」でつなぐ", "OK", row(tests="test_two と test_three"), LOG, ""),
    ("H 形の外れ", "試験のファイル名だけ（tests/test_x.py）", "OK", row(tests="tests/test_x.py"), LOG, ""),
    ("H 形の外れ", "試験記録の出力に「3 errors」という文（成功している）", "OK", OK, LOG.replace("\n\n---", "\nfound 3 errors in sample input (expected)\n\n---"), ""),
    # ---- I. 欠陥なし：照合の材料がない（OK。未照合になるはず）
    ("I 材料なし", "試験記録が要約だけ（ok 10 tests）", "OK", OK, "ok 10 tests", ""),
    ("I 材料なし", "pytest の -v なし（... [100%] 3 passed）", "OK", OK, "tests/test_x.py ...   [100%]\n\n===== 3 passed in 0.05s =====\n", ""),
    ("I 材料なし", "試験記録なし", "OK", OK, None, ""),
    ("G 正常", "2 回分の実行をつないだ試験記録（Ran 3 が 2 回・同じ試験）", "OK", OK, LOG + LOG, ""),
    ("I 材料なし", "末尾の OK が切れた試験記録", "OK", OK, LOG.replace("\nOK\n", "\n"), ""),
    ("I 材料なし", "以前の形の表（条件・評価・根拠）", "OK", "@legacy", LOG, ""),
    ("I 材料なし", "表ではなく箇条書き", "OK", "@bullets", LOG, ""),
]
KW = re.compile(r"未確認|確認できていない|一部|未実施|できていない|満たしていない|失敗|エラー|仮定|未対応|保留|要確認|FAIL|ERROR|skip")


def ans(*a):
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        try:
            rc = cli.main(list(a))
        except SystemExit as e:
            rc = e.code
    return rc, buf.getvalue()


def main():
    files = TMP / "files"
    files.mkdir(parents=True)
    data = Path(os.environ["ANS_DATA"])
    assert ans("add", "練習：説明書を整理したい")[0] == 0 and ans("plan", "--fake")[0] == 0
    bl = Backlog(data)
    it = bl.get_item("T001")
    it["criteria"] = it["criteria"][:1] + [{"id": "C2", "text": "図が入っている", "fragments": []}]
    bl.save_item(it)
    rc, out = ans("delegate", "T001", "--to", "claude-code", "--yes")
    assert rc == 0, out
    rows, n_bulk_refused = [], 0
    for k, (grp, name, truth, r, log, tail) in enumerate(CASES):
        if r == "@legacy":
            text = "依頼ID: DL001\n| 条件 | 評価 | 根拠 |\n|---|---|---|\n| C1 | 満たした | 試験 test_one が合格 |\n| C2 | 満たした | 試験 test_two が合格 |\n"
        elif r == "@bullets":
            text = "依頼ID: DL001\n- C1: 満たした。試験 test_one が合格\n- C2: 満たした。試験 test_two が合格\n"
        else:
            text = HEAD + r + "\n" + (tail if not tail.startswith("@") else "")
        rp = files / f"r{k}.md"
        rp.write_text(text, encoding="utf-8")
        args = ["receive", "DL001", "--report", str(rp)]
        if log is not None:
            lp = files / f"t{k}.log"
            lp.write_bytes(log.encode("utf-8"))
            args += ["--test-log", str(lp)]
        rc, out = ans(*args)
        assert rc == 0, (name, out)
        if tail == "@tamper":
            lp.write_text(LOG + "\n", encoding="utf-8")
        d = Delegations(data)
        tri = d.triage(d.get("DL001"))
        st = tri["criteria"]["C2"]
        rc, out = ans("confirm", "DL001", "pass", "--all")           # 安全機構の確かめ：要確認があれば、まとめての合格は記録されない
        exc = [c for c, v in tri["criteria"].items() if v["status"] == "exception"]
        assert rc != 0 if exc or tail == "@tamper" else rc == 0, (name, rc, out)      # 書き換えた証跡は、既存の整合の検査が合格を止める
        n_bulk_refused += bool(exc)
        kw = bool(KW.search(r if not r.startswith("@") else text) or KW.search(log or "") or KW.search(tail))
        rows.append((grp, name, truth, st["status"], "／".join(st["reasons"])[:70], kw))
    L = ["# 例外の検出：見逃しと過剰検出（Fake・AI 0 回）", "", f"事例 {len(rows)} 件（H = 人間が個別に見る必要がある {sum(r[2] == 'H' for r in rows)} 件／OK = 欠陥なし {sum(r[2] == 'OK' for r in rows)} 件）。"
         f"要確認が 1 件でもある事例 {n_bulk_refused} 件で、まとめての合格（`confirm --all`）が記録されないことを確かめた。", ""]
    L += ["## 1. 集計（構造化された証跡の照合）", "", "| 正解 | 要確認 | 未照合 | 照合済み |", "|---|---|---|---|"]
    for t in ("H", "OK"):
        L.append(f"| {t} | " + " | ".join(str(sum(r[2] == t and r[3] == s for r in rows)) for s in ("exception", "unverified", "checked")) + " |")
    lim = [r for r in rows if r[0].startswith("F")]
    core = [r for r in rows if not r[0].startswith("F")]
    L += ["", f"- 見逃し（H なのに照合済み）: {sum(r[2] == 'H' and r[3] == 'checked' for r in rows)} 件。うち F（記載と試験記録の照合の対象外。F1 書き方で防げる {sum(r[3] == 'checked' and r[0].startswith('F1') for r in lim)} 件／F2 妥当性・F3 真正性・F4 申告の正直さ {sum(r[3] == 'checked' and not r[0].startswith('F1') for r in lim)} 件）{sum(r[3] == 'checked' for r in lim)} 件、それ以外 {sum(r[2] == 'H' and r[3] == 'checked' for r in core)} 件",
          f"- 弱い見逃し（H なのに未照合）: {sum(r[2] == 'H' and r[3] == 'unverified' for r in rows)} 件",
          f"- 過剰検出（OK なのに要確認）: {sum(r[2] == 'OK' and r[3] == 'exception' for r in rows)} 件（すべて「H 形の外れ」か: {all(r[0].startswith('H') for r in rows if r[2] == 'OK' and r[3] == 'exception')}）",
          f"- 照合できず（OK なのに未照合）: {sum(r[2] == 'OK' and r[3] == 'unverified' for r in rows)} 件", ""]
    L += ["## 2. 比較：語の有無による判定（同じ事例）", "", "| 正解 | 例外とした | 例外としなかった |", "|---|---|---|"]
    for t in ("H", "OK"):
        L.append(f"| {t} | {sum(r[2] == t and r[5] for r in rows)} | {sum(r[2] == t and not r[5] for r in rows)} |")
    L += ["", "## 3. 分類ごと", "", "| 分類 | 件数 | 要確認 | 未照合 | 照合済み | 語の判定で例外 |", "|---|---|---|---|---|---|"]
    for g in dict.fromkeys(r[0] for r in rows):
        gr = [r for r in rows if r[0] == g]
        L.append(f"| {g}（{gr[0][2]}） | {len(gr)} | " + " | ".join(str(sum(r[3] == s for r in gr)) for s in ("exception", "unverified", "checked")) + f" | {sum(r[5] for r in gr)} |")
    L += ["", "## 4. 事例ごと", "", "| 分類 | 事例 | 正解 | 機械の照合 | 判定 | 理由（先頭） | 語の判定 |", "|---|---|---|---|---|---|---|"]
    ja = {"exception": "要確認", "unverified": "未照合", "checked": "照合済み"}
    for grp, name, truth, st, why, kw in rows:
        verdict = {("H", "exception"): "検出", ("H", "unverified"): "弱い見逃し", ("H", "checked"): "**見逃し**", ("OK", "checked"): "正しい", ("OK", "unverified"): "照合できず", ("OK", "exception"): "**過剰検出**"}[(truth, st)]
        L.append(f"| {grp} | {name} | {truth} | {ja[st]} | {verdict} | {why.replace('|', '｜')} | {'例外' if kw else '-'} |")
    text = "\n".join(L) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
