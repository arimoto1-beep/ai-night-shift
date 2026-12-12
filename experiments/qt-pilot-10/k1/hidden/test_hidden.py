"""K1 の受け入れの隠しテスト。外部仕様の固定部分（D1 contract.md）に書いたことだけを確かめる。各テストの docstring は根拠の条項。"""

import os
import subprocess
import sys

import pytest

from kakeibo.cli import main

A_HEAD = "日付,摘要,お支払金額,お預り金額,残高\n"
B_HEAD = "取引日,内容,金額,メモ\n"
C_HEAD = "利用日,利用店名,利用金額,支払区分,備考\n"

CONFIG = """income_categories = ["収入", "給与"]
transfer_keywords = ["カード引落", "カードヒキオトシ"]

[[rules]]
category = "給与"
contains = ["キユウヨ"]

[[rules]]
category = "食費"
contains = ["スーパー", "abc"]

[[rules]]
category = "交通"
regex = "^市営バス"

[budget]
"食費" = 5000
"交通" = 3000
"""


@pytest.fixture
def cli(capsys):
    def run(*argv):
        capsys.readouterr()
        try:
            code = main([str(a) for a in argv])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
        if code is None:
            code = 0
        out, err = capsys.readouterr()
        return code, out.splitlines(), err
    return run


@pytest.fixture
def d(tmp_path):
    class Files:
        ledger = tmp_path / "ledger.json"

        def file(self, name, text, bom=False):
            path = tmp_path / name
            path.write_bytes(("﻿" if bom else "").encode("utf-8") + text.encode("utf-8"))
            return path

        def config(self, text=CONFIG, name="config.toml"):
            return self.file(name, text)
    return Files()


def name12(text):
    import unicodedata
    w = sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)
    return text + " " * max(0, 12 - w)


def row(label, value):
    return name12(label) + f"{value:,}".rjust(10)


def listed(cli, d, *extra):
    code, out, _ = cli("list", "--ledger", d.ledger, *extra)
    assert code == 0
    assert out[-1] == f"{len(out) - 1}件"
    return [line.split("\t") for line in out[:-1]]


# ---------------------------------------------------------------- R1 形式の判別と読み取り

def test_import_format_a(cli, d):
    """§2 形式A、§3 取り込みの結果"""
    f = d.file("a.csv", A_HEAD + '2026/10/3,ｽｰﾊﾟｰﾐﾄﾞﾘ,"1,200",,"10,000"\n2026/10/25,ｷﾕｳﾖ,,"250,000","260,000"\n')
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 0
    assert out == ["a.csv: 形式A 2件を追加（重複 0件）", "合計 2件を追加"]
    rows = listed(cli, d)
    assert [(r[1], r[2], r[4], r[5]) for r in rows] == [("2026-10-03", "A", "-1200", "ｽｰﾊﾟｰﾐﾄﾞﾘ"),
                                                        ("2026-10-25", "A", "250000", "ｷﾕｳﾖ")]


def test_import_format_a_with_bom(cli, d):
    """§2 先頭の BOM は無視する"""
    f = d.file("a.csv", A_HEAD + "2026/10/3,店,500,,\n", bom=True)
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 0 and out[0] == "a.csv: 形式A 1件を追加（重複 0件）"


def test_import_format_b_comments_and_quotes(cli, d):
    """§2 形式B、説明行と空の行、引用符の中のカンマ"""
    f = d.file("b.csv", "# 入出金明細\n# 期間: 10月\n\n" + B_HEAD
               + '2026-10-05,携帯電話料金,"-4,980","メモ, カンマ"\n2026-10-06,入金,3000,\n')
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 0 and out[0] == "b.csv: 形式B 2件を追加（重複 0件）"
    rows = listed(cli, d)
    assert [(r[1], r[2], r[4], r[5]) for r in rows] == [("2026-10-05", "B", "-4980", "携帯電話料金"),
                                                        ("2026-10-06", "B", "3000", "入金")]


def test_import_format_c_refund_and_total(cli, d):
    """§2 形式C、返品は正の金額、合計の行は無視する"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,ＡＢＣストア,1540,1回,\n2026年10月9日,ＡＢＣストア,-540,1回,返品\n合計,,1000,,\n")
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 0 and out[0] == "c.csv: 形式C 2件を追加（重複 0件）"
    assert [(r[1], r[2], r[4]) for r in listed(cli, d)] == [("2026-10-02", "C", "-1540"), ("2026-10-09", "C", "540")]


def test_header_cells_with_spaces(cli, d):
    """§2 見出しの各列の前後の空白を除いた並びで判別する"""
    f = d.file("a.csv", " 日付 , 摘要,お支払金額 ,お預り金額, 残高\n2026/10/3,店,500,,\n")
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 0 and out[0] == "a.csv: 形式A 1件を追加（重複 0件）"


def test_account_option(cli, d):
    """§2 口座名は --account で指定する"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,店,100,1回,\n")
    assert cli("import", "--ledger", d.ledger, "--account", "家族のカード", f)[0] == 0
    assert listed(cli, d)[0][2] == "家族のカード"


def test_default_account_is_format_letter(cli, d):
    """§2 指定がなければ形式の文字を口座名とする"""
    files = [d.file("a.csv", A_HEAD + "2026/10/3,店A,100,,\n"), d.file("b.csv", B_HEAD + "2026-10-04,店B,-200,\n"),
             d.file("c.csv", C_HEAD + "2026年10月5日,店C,300,1回,\n")]
    assert cli("import", "--ledger", d.ledger, *files)[0] == 0
    assert [r[2] for r in listed(cli, d)] == ["A", "B", "C"]


def test_unknown_header_not_imported(cli, d):
    """§2 見出しで形式を判別できないファイルは取り込まない、§3"""
    f = d.file("x.csv", "date,desc,amount\n2026-10-01,shop,-100\n")
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 1
    assert out == ["x.csv: 取り込みませんでした", "合計 0件を追加"]


def test_c_japanese_date(cli, d):
    """§2 形式C の日付 YYYY年M月D日"""
    f = d.file("c.csv", C_HEAD + "2026年1月5日,店,100,1回,\n2026年12月25日,店,200,1回,\n")
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    assert [r[1] for r in listed(cli, d)] == ["2026-01-05", "2026-12-25"]


def test_a_date_one_or_two_digits(cli, d):
    """§2 形式A の日付 YYYY/M/D（月日は1〜2桁）"""
    f = d.file("a.csv", A_HEAD + "2026/01/05,店1,100,,\n2026/1/6,店2,100,,\n")
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    assert [r[1] for r in listed(cli, d)] == ["2026-01-05", "2026-01-06"]


def test_quoted_description_with_comma(cli, d):
    """§2 引用符で囲まれた値の中のカンマ"""
    f = d.file("b.csv", B_HEAD + '2026-10-05,"店, 本店",-100,\n')
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    assert listed(cli, d)[0][5] == "店, 本店"


def test_values_with_surrounding_spaces(cli, d):
    """§2 値の前後の空白は除く"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日 , 店 , 1,1回,\n")
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    r = listed(cli, d)[0]
    assert (r[1], r[4], r[5]) == ("2026-10-02", "-1", "店")


# ---------------------------------------------------------------- R2 誤りの報告と、ファイル単位の取り込み

def _bad(cli, d, text, name="a.csv"):
    f = d.file(name, text)
    code, out, err = cli("import", "--ledger", d.ledger, f)
    return f, code, out, err


def test_bad_date_reports_path_and_line(cli, d):
    """§2 行の誤りは ファイルのパス:行番号: 理由"""
    f, code, out, err = _bad(cli, d, A_HEAD + "2026/10/3,店,100,,\n2026/13/1,店,100,,\n")
    assert code == 1
    assert f"{f}:3:" in err
    assert out[0] == "a.csv: 取り込みませんでした"


def test_nonexistent_date_is_error(cli, d):
    """§2 存在しない日付"""
    f, code, _, err = _bad(cli, d, A_HEAD + "2026/2/30,店,100,,\n")
    assert code == 1 and f"{f}:2:" in err


def test_bad_amount_is_error(cli, d):
    """§2 金額として読めない"""
    f, code, _, err = _bad(cli, d, C_HEAD + "2026年10月2日,店,12a,1回,\n", "c.csv")
    assert code == 1 and f"{f}:2:" in err


def test_wrong_column_count_is_error(cli, d):
    """§2 列の数が見出しと違う"""
    f, code, _, err = _bad(cli, d, B_HEAD + "2026-10-05,店,-100\n", "b.csv")
    assert code == 1 and f"{f}:2:" in err


def test_a_both_amounts_is_error(cli, d):
    """§2 形式A で金額の列が両方に値がある"""
    f, code, _, err = _bad(cli, d, A_HEAD + "2026/10/3,店,100,200,\n")
    assert code == 1 and f"{f}:2:" in err


def test_a_no_amount_is_error(cli, d):
    """§2 形式A で金額の列がどちらも空"""
    f, code, _, err = _bad(cli, d, A_HEAD + "2026/10/3,店,,,\n")
    assert code == 1 and f"{f}:2:" in err


def test_empty_description_is_error(cli, d):
    """§2 摘要が空"""
    f, code, _, err = _bad(cli, d, B_HEAD + "2026-10-05,,-100,\n", "b.csv")
    assert code == 1 and f"{f}:2:" in err


def test_file_with_error_imports_nothing(cli, d):
    """§2 誤りが1件でもあるファイルは1件も取り込まない"""
    _bad(cli, d, A_HEAD + "2026/10/1,店1,100,,\n2026/10/2,店2,100,,\nbad,店3,100,,\n2026/10/4,店4,100,,\n")
    assert listed(cli, d) == []


def test_other_files_still_imported(cli, d):
    """§2 ほかのファイルは取り込む、§3 取り込まなかったファイルがあれば終了コード 1"""
    good = d.file("good.csv", B_HEAD + "2026-10-05,店,-100,\n")
    bad = d.file("bad.csv", B_HEAD + "2026-10-05,店,-x,\n")
    code, out, _ = cli("import", "--ledger", d.ledger, good, bad)
    assert code == 1
    assert out == ["good.csv: 形式B 1件を追加（重複 0件）", "bad.csv: 取り込みませんでした", "合計 1件を追加"]
    assert len(listed(cli, d)) == 1


def test_line_number_is_physical_line(cli, d):
    """§2 行番号はファイルの1行目を1とする物理的な行の番号（説明行と空の行を含めて数える）"""
    f, code, _, err = _bad(cli, d, "# 説明1\n# 説明2\n\n" + B_HEAD + "2026-10-05,店,-100,\n2026-10-06,店,-1x0,\n", "b.csv")
    assert code == 1 and f"{f}:6:" in err


def test_each_bad_row_reported(cli, d):
    """§2 誤りは行ごとに書く"""
    f, _, _, err = _bad(cli, d, A_HEAD + "2026/10/1,店,x,,\n2026/10/2,店,100,,\n2026/99/3,店,100,,\n")
    assert f"{f}:2:" in err and f"{f}:4:" in err


def test_missing_file_not_imported(cli, d, tmp_path):
    """§2 読めないファイルは取り込まない"""
    code, out, _ = cli("import", "--ledger", d.ledger, tmp_path / "none.csv")
    assert code == 1 and out == ["none.csv: 取り込みませんでした", "合計 0件を追加"]


def test_errors_go_to_stderr_not_stdout(cli, d):
    """§1 誤りの文は標準エラー出力に"""
    f, _, out, err = _bad(cli, d, A_HEAD + "2026/10/1,店,x,,\n")
    assert all(":2:" not in line for line in out) and ":2:" in err


# ---------------------------------------------------------------- R3 重複

def test_reimport_adds_nothing(cli, d):
    """§3 同じ明細を何度取り込んでも二重にならない"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,店,100,1回,\n2026年10月3日,店,200,1回,\n")
    cli("import", "--ledger", d.ledger, f)
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert code == 0 and out == ["c.csv: 形式C 0件を追加（重複 2件）", "合計 0件を追加"]
    assert len(listed(cli, d)) == 2


def test_same_day_same_shop_both_kept(cli, d):
    """§3 同じ日に同じ店で同じ金額の買い物を2回した場合は、2件とも残る"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,スーパー,3280,1回,\n2026年10月2日,スーパー,3280,1回,\n")
    code, out, _ = cli("import", "--ledger", d.ledger, f)
    assert out[0] == "c.csv: 形式C 2件を追加（重複 0件）"
    _, out, _ = cli("import", "--ledger", d.ledger, f)
    assert out[0] == "c.csv: 形式C 0件を追加（重複 2件）"
    assert len(listed(cli, d)) == 2


def test_duplicates_m_minus_n(cli, d):
    """§3 台帳に n 件、ファイルに m 件なら max(0, m − n) 件を追加"""
    one = d.file("one.csv", C_HEAD + "2026年10月2日,店,500,1回,\n")
    three = d.file("three.csv", C_HEAD + "2026年10月2日,店,500,1回,\n" * 3)
    cli("import", "--ledger", d.ledger, one)
    code, out, _ = cli("import", "--ledger", d.ledger, three)
    assert out[0] == "three.csv: 形式C 2件を追加（重複 1件）"
    _, out, _ = cli("import", "--ledger", d.ledger, one)
    assert out[0] == "one.csv: 形式C 0件を追加（重複 1件）"


def test_duplicate_key_includes_account(cli, d):
    """§3 重複の判定のキーは（口座名、日付、金額、摘要の原文）"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,店,500,1回,\n")
    cli("import", "--ledger", d.ledger, "--account", "X", f)
    _, out, _ = cli("import", "--ledger", d.ledger, "--account", "Y", f)
    assert out[0] == "c.csv: 形式C 1件を追加（重複 0件）"


def test_duplicate_key_uses_original_description(cli, d):
    """§3 キーは摘要の原文（正規化しない）"""
    cli("import", "--ledger", d.ledger, d.file("c1.csv", C_HEAD + "2026年10月2日,ABC,500,1回,\n"))
    _, out, _ = cli("import", "--ledger", d.ledger, d.file("c2.csv", C_HEAD + "2026年10月2日,ＡＢＣ,500,1回,\n"))
    assert out[0] == "c2.csv: 形式C 1件を追加（重複 0件）"


def test_ids_in_import_order(cli, d):
    """§3 取り込んだ順に 1 から始まる整数の ID（ファイルの順、行の順）"""
    f1 = d.file("b.csv", B_HEAD + "2026-10-09,b1,-1,\n2026-10-01,b2,-2,\n")
    f2 = d.file("c.csv", C_HEAD + "2026年10月5日,c1,3,1回,\n")
    cli("import", "--ledger", d.ledger, f1, f2)
    rows = {r[5]: r[0] for r in listed(cli, d)}
    assert rows == {"b1": "1", "b2": "2", "c1": "3"}
    cli("import", "--ledger", d.ledger, d.file("c2.csv", C_HEAD + "2026年10月6日,c2,4,1回,\n"))
    assert {r[5]: r[0] for r in listed(cli, d)}["c2"] == "4"


def test_same_file_twice_in_one_import(cli, d):
    """§3 複数のファイルを指定した場合は、前のファイルを取り込んだ後の台帳と比べる"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,店,500,1回,\n")
    code, out, _ = cli("import", "--ledger", d.ledger, f, f)
    assert out == ["c.csv: 形式C 1件を追加（重複 0件）", "c.csv: 形式C 0件を追加（重複 1件）", "合計 1件を追加"]


# ---------------------------------------------------------------- R4 分類

def _import_with(cli, d, rows, config=CONFIG, fmt="B"):
    head = {"A": A_HEAD, "B": B_HEAD, "C": C_HEAD}[fmt]
    f = d.file(f"in{fmt}.csv", head + "".join(rows))
    code, _, err = cli("import", "--ledger", d.ledger, "--config", d.config(config), f)
    assert code == 0, err
    return {r[5]: r[3] for r in listed(cli, d)}


def test_rule_contains(cli, d):
    """§4 contains のいずれかの文字列を摘要が含む"""
    assert _import_with(cli, d, ["2026-10-05,スーパーみどり,-100,\n"])["スーパーみどり"] == "食費"


def test_halfwidth_kana_matches(cli, d):
    """§4 NFKC で正規化して照合する（半角カナ）"""
    assert _import_with(cli, d, ["2026/10/5,ｽｰﾊﾟｰﾐﾄﾞﾘ,100,,\n"], fmt="A")["ｽｰﾊﾟｰﾐﾄﾞﾘ"] == "食費"


def test_fullwidth_and_case_match(cli, d):
    """§4 NFKC と casefold（全角英数字・大文字）"""
    assert _import_with(cli, d, ["2026年10月5日,ＡＢＣストア,100,1回,\n"], fmt="C")["ＡＢＣストア"] == "食費"


def test_first_rule_wins(cli, d):
    """§4 rules を上から順に調べ、最初に当てはまった規則"""
    config = '[[rules]]\ncategory = "日用品"\ncontains = ["ドラッグ"]\n\n[[rules]]\ncategory = "医療"\ncontains = ["薬"]\n'
    assert _import_with(cli, d, ["2026-10-05,ドラッグ薬局,-100,\n"], config)["ドラッグ薬局"] == "日用品"


def test_regex_rule(cli, d):
    """§4 regex が摘要のどこかに当てはまる（re.search）"""
    cats = _import_with(cli, d, ["2026-10-05,市営バス 回数券,-100,\n", "2026-10-06,臨時 市営バス,-100,\n"])
    assert cats == {"市営バス 回数券": "交通", "臨時 市営バス": "未分類"}


def test_regex_uses_nfkc(cli, d):
    """§4 正規表現の照合は NFKC で正規化した摘要に"""
    config = '[[rules]]\ncategory = "店"\nregex = "^ABC"\n'
    assert _import_with(cli, d, ["2026-10-05,ＡＢＣ店,-100,\n"], config)["ＡＢＣ店"] == "店"


def test_regex_is_not_casefolded(cli, d):
    """§4 正規表現の照合は NFKC だけで、casefold はしない"""
    config = '[[rules]]\ncategory = "店"\nregex = "^abc"\n'
    assert _import_with(cli, d, ["2026-10-05,ABC店,-100,\n"], config)["ABC店"] == "未分類"


def test_default_income_and_unclassified(cli, d):
    """§4 どれにも当てはまらない：金額が正なら 収入、それ以外は 未分類"""
    cats = _import_with(cli, d, ["2026-10-05,謎の入金,500,\n", "2026-10-06,謎の支払い,-500,\n"])
    assert cats == {"謎の入金": "収入", "謎の支払い": "未分類"}


def test_import_without_config(cli, d):
    """§1 import の --config は省略できる、§4"""
    f = d.file("b.csv", B_HEAD + "2026-10-05,スーパー,-100,\n2026-10-06,入金,100,\n")
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    assert {r[5]: r[3] for r in listed(cli, d)} == {"スーパー": "未分類", "入金": "収入"}


def test_rule_can_match_income(cli, d):
    """§4 規則は金額の正負にかかわらず当てはまる"""
    assert _import_with(cli, d, ["2026/10/25,ｷﾕｳﾖ ｶ)ﾐﾄﾞﾘ,,252000,\n"], fmt="A")["ｷﾕｳﾖ ｶ)ﾐﾄﾞﾘ"] == "給与"


# ---------------------------------------------------------------- R5 振替

def test_transfer_keyword(cli, d):
    """§4 摘要が transfer_keywords のいずれかを含む：振替"""
    assert _import_with(cli, d, ["2026-10-05,カード引落 ほしぞら,-30000,\n"])["カード引落 ほしぞら"] == "振替"


def test_transfer_keyword_halfwidth(cli, d):
    """§4 振替の語も NFKC と casefold で照合する"""
    assert _import_with(cli, d, ["2026/10/10,ｶｰﾄﾞﾋｷｵﾄｼ,30000,,\n"], fmt="A")["ｶｰﾄﾞﾋｷｵﾄｼ"] == "振替"


def test_transfer_before_rules(cli, d):
    """§4 振替は規則より先に決まる"""
    config = 'transfer_keywords = ["カード引落"]\n\n[[rules]]\ncategory = "買い物"\ncontains = ["カード"]\n'
    assert _import_with(cli, d, ["2026-10-05,カード引落,-100,\n"], config)["カード引落"] == "振替"


def _report_setup(cli, d):
    f = d.file("b.csv", B_HEAD + "".join([
        "2026-10-01,スーパーA,-3000,\n", "2026-10-02,市営バス 定期,-2500,\n", "2026-10-03,カード引落 X,-40000,\n",
        "2026-10-04,ｷﾕｳﾖ,250000,\n", "2026-10-05,雑貨,-1000,\n", "2026-10-06,返金,700,\n", "2026-09-30,スーパーB,-9999,\n"]))
    assert cli("import", "--ledger", d.ledger, "--config", d.config(), f)[0] == 0


def test_transfer_excluded_from_report(cli, d):
    """§7 対象は分類が 振替 でない明細"""
    _report_setup(cli, d)
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert out[2] == row("支出", 6500)
    assert not any(line.startswith("振替") for line in out)


def test_transfer_excluded_from_recurring(cli, d):
    """§9 対象は分類が 振替 でない明細"""
    rows = "".join(f"2026-{m:02d}-10,カード引落,-30000,\n" for m in (8, 9, 10))
    f = d.file("b.csv", B_HEAD + rows)
    cli("import", "--ledger", d.ledger, "--config", d.config(), f)
    _, out, _ = cli("recurring", "--ledger", d.ledger)
    assert out == ["定期的な支払い", "定期的な支払いは見つかりませんでした"]


def test_transfer_included_in_export(cli, d, tmp_path):
    """§10 export は振替を含む全明細"""
    _report_setup(cli, d)
    out_path = tmp_path / "out.csv"
    cli("export", "--ledger", d.ledger, "--month", "2026-10", "--out", out_path)
    assert "振替" in out_path.read_text(encoding="utf-8-sig")


# ---------------------------------------------------------------- R6 手動の分類

def test_set_category(cli, d):
    """§4 set-category の出力と、分類の変更"""
    _import_with(cli, d, ["2026-10-05,謎の支払い,-500,\n"])
    code, out, _ = cli("set-category", "--ledger", d.ledger, "1", "医療")
    assert code == 0 and out == ["明細 1 の分類を「医療」に変更しました"]
    assert listed(cli, d)[0][3] == "医療"


def test_set_category_unknown_id(cli, d):
    """§4 ID がなければ終了コード 1"""
    _import_with(cli, d, ["2026-10-05,店,-500,\n"])
    assert cli("set-category", "--ledger", d.ledger, "99", "医療")[0] == 1


def test_recategorize_keeps_manual(cli, d):
    """§4 手動の分類は recategorize で変えない"""
    _import_with(cli, d, ["2026-10-05,スーパーA,-500,\n", "2026-10-06,スーパーB,-600,\n"])
    cli("set-category", "--ledger", d.ledger, "1", "外食")
    config = '[[rules]]\ncategory = "日用品"\ncontains = ["スーパー"]\n'
    code, out, _ = cli("recategorize", "--ledger", d.ledger, "--config", d.config(config, "c2.toml"))
    assert code == 0 and out == ["再分類 1件（変更 1件）"]
    assert {r[5]: r[3] for r in listed(cli, d)} == {"スーパーA": "外食", "スーパーB": "日用品"}


def test_recategorize_counts(cli, d):
    """§4 再分類 N件（変更 M件）"""
    _import_with(cli, d, ["2026-10-05,スーパーA,-500,\n", "2026-10-06,雑貨,-600,\n", "2026-10-07,入金,600,\n"])
    _, out, _ = cli("recategorize", "--ledger", d.ledger, "--config", d.config())
    assert out == ["再分類 3件（変更 0件）"]


def test_recategorize_applies_new_rules(cli, d):
    """§4 手動でない全明細の分類を、今の設定で決め直す"""
    f = d.file("b.csv", B_HEAD + "2026-10-05,雑貨屋,-500,\n2026-10-06,カード引落,-600,\n")
    cli("import", "--ledger", d.ledger, f)
    config = 'transfer_keywords = ["カード引落"]\n\n[[rules]]\ncategory = "日用品"\ncontains = ["雑貨"]\n'
    _, out, _ = cli("recategorize", "--ledger", d.ledger, "--config", d.config(config, "c2.toml"))
    assert out == ["再分類 2件（変更 2件）"]
    assert {r[5]: r[3] for r in listed(cli, d)} == {"雑貨屋": "日用品", "カード引落": "振替"}


# ---------------------------------------------------------------- R7 集計

def test_report_text_exact(cli, d):
    """§7 text の書式と数え方"""
    _report_setup(cli, d)
    code, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert code == 0
    assert out == ["2026年10月の収支", row("収入", 250700), row("支出", 6500), row("差額", 244200), "", "分類別の支出",
                   row("食費", 3000), row("交通", 2500), row("未分類", 1000)]


def test_report_refund_reduces_expense(cli, d):
    """§7 支出 = 支出の分類の明細の金額の和の符号を変えたもの（返品は支出を減らす）"""
    f = d.file("c.csv", C_HEAD + "2026年10月2日,ＡＢＣストア,1540,1回,\n2026年10月9日,ＡＢＣストア,-540,1回,返品\n")
    cli("import", "--ledger", d.ledger, "--config", d.config(), f)
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert out[1:4] == [row("収入", 0), row("支出", 1000), row("差額", -1000)]
    assert out[6:] == [row("食費", 1000)]


def test_report_income_categories(cli, d):
    """§7 income_categories に含まれる分類を収入とする（未分類の正の金額は 収入 に分類されて収入）"""
    _report_setup(cli, d)
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert out[1] == row("収入", 250700)  # 給与 250000（規則で 給与）＋ 返金 700（どの規則にも当てはまらない正の金額で 収入）


def test_report_order_other_categories(cli, d):
    """§7 rules に現れる順、次にそれ以外を文字の符号の順、最後に 未分類"""
    _import_with(cli, d, ["2026-10-01,雑貨,-100,\n", "2026-10-02,市営バス,-200,\n", "2026-10-03,スーパー,-300,\n",
                          "2026-10-04,店X,-400,\n", "2026-10-05,店Y,-500,\n"])
    cli("set-category", "--ledger", d.ledger, "4", "医療")
    cli("set-category", "--ledger", d.ledger, "5", "わ")
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    names = [line.split(" ")[0] for line in out[6:]]
    assert names == ["食費", "交通"] + sorted(["医療", "わ"]) + ["未分類"]


def test_report_no_expense(cli, d):
    """§7 支出の分類がなければ （なし）"""
    _import_with(cli, d, ["2026-10-05,入金,500,\n"])
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert out == ["2026年10月の収支", row("収入", 500), row("支出", 0), row("差額", 500), "", "分類別の支出", "（なし）"]


def test_report_missing_ledger(cli, d):
    """§1 台帳がなければ明細0件として扱う、§7"""
    code, out, _ = cli("report", "--ledger", d.ledger, "--month", "2026-03")
    assert code == 0
    assert out == ["2026年3月の収支", row("収入", 0), row("支出", 0), row("差額", 0), "", "分類別の支出", "（なし）"]


def test_report_month_filter(cli, d):
    """§7 対象は指定した月の明細"""
    _report_setup(cli, d)
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-09")
    assert out[0] == "2026年9月の収支" and out[2] == row("支出", 9999) and out[6:] == [row("食費", 9999)]


def test_report_csv_exact(cli, d):
    """§7 csv の書式"""
    _report_setup(cli, d)
    code, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10", "--format", "csv")
    assert code == 0
    assert out == ["分類,区分,金額", "収入,収入,700", "給与,収入,250000", "食費,支出,3000", "交通,支出,2500", "未分類,支出,1000"]


def test_report_without_config_defaults(cli, d):
    """§1 report の --config は省略できる（収入の分類は 収入 だけ）"""
    _report_setup(cli, d)
    _, out, _ = cli("report", "--ledger", d.ledger, "--month", "2026-10", "--format", "csv")
    assert out == ["分類,区分,金額", "収入,収入,700", "交通,支出,2500", "給与,支出,-250000", "食費,支出,3000", "未分類,支出,1000"]


def test_report_negative_category_value(cli, d):
    """§6 負の金額は先頭に -、§7"""
    _import_with(cli, d, ["2026-10-01,スーパー,-300,\n", "2026-10-02,スーパー 返品,800,\n"])
    _, out, _ = cli("report", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert out[6:] == [row("食費", -500)]


# ---------------------------------------------------------------- R8 表の書式

def test_width_ascii_category(cli, d):
    """§6 半角の文字は幅 1"""
    _import_with(cli, d, ["2026-10-01,店,-1234567,\n"])
    cli("set-category", "--ledger", d.ledger, "1", "Food")
    _, out, _ = cli("report", "--ledger", d.ledger, "--month", "2026-10")
    assert out[6] == "Food        " + " 1,234,567"


def test_width_halfwidth_kana_category(cli, d):
    """§6 W・F 以外（半角カナ）は幅 1"""
    _import_with(cli, d, ["2026-10-01,店,-50,\n"])
    cli("set-category", "--ledger", d.ledger, "1", "ｼｮｸﾋ")
    _, out, _ = cli("report", "--ledger", d.ledger, "--month", "2026-10")
    assert out[6] == "ｼｮｸﾋ" + " " * 8 + "        50"


def test_width_long_name(cli, d):
    """§6 幅が w 以上ならそのまま"""
    _import_with(cli, d, ["2026-10-01,店,-50,\n"])
    cli("set-category", "--ledger", d.ledger, "1", "とても長い分類の名前")
    _, out, _ = cli("report", "--ledger", d.ledger, "--month", "2026-10")
    assert out[6] == "とても長い分類の名前" + "        50"


def test_width_fullwidth_category(cli, d):
    """§6 全角の文字は幅 2"""
    _import_with(cli, d, ["2026-10-01,店,-1000,\n"])
    _, out, _ = cli("report", "--ledger", d.ledger, "--month", "2026-10")
    assert out[6] == "未分類" + " " * 6 + "     1,000"


# ---------------------------------------------------------------- R9 予算

def _budget_setup(cli, d, spend_food, spend_bus):
    rows = [f"2026-10-01,スーパー,-{spend_food},\n"] if spend_food else []
    rows += [f"2026-10-02,市営バス,-{spend_bus},\n"] if spend_bus else []
    rows += ["2026-10-03,入金,1000,\n"]
    _import_with(cli, d, rows)


def bline(cat, budget, spent):
    state, diff = ("超過", spent - budget) if spent > budget else ("残り", budget - spent)
    return name12(cat) + "予算" + f"{budget:,}".rjust(10) + "  支出" + f"{spent:,}".rjust(10) + "  " + state + f"{diff:,}".rjust(10)


def test_budget_exact(cli, d):
    """§8 予算の書式、超過と残り"""
    _budget_setup(cli, d, 5600, 1200)
    code, out, _ = cli("budget", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert code == 0
    assert out == ["2026年10月の予算", bline("食費", 5000, 5600), bline("交通", 3000, 1200)]
    assert out[1].endswith("超過       600") and out[2].endswith("残り     1,800")


def test_budget_equal_is_remaining(cli, d):
    """§8 支出が予算を超えなければ 残り"""
    _budget_setup(cli, d, 5000, 0)
    _, out, _ = cli("budget", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-10")
    assert out[1].endswith("残り         0") and out[2] == bline("交通", 3000, 0)


def test_budget_not_set(cli, d):
    """§8 budget がない設定"""
    _budget_setup(cli, d, 100, 0)
    code, out, _ = cli("budget", "--ledger", d.ledger, "--config", d.config("[[rules]]\ncategory = \"食費\"\ncontains = [\"スーパー\"]\n", "c2.toml"),
                       "--month", "2026-10")
    assert code == 0 and out == ["予算が設定されていません"]


def test_budget_order_follows_config(cli, d):
    """§8 設定に書かれた順"""
    _budget_setup(cli, d, 100, 100)
    config = CONFIG.replace('"食費" = 5000\n"交通" = 3000', '"交通" = 3000\n"食費" = 5000\n"娯楽" = 1000')
    _, out, _ = cli("budget", "--ledger", d.ledger, "--config", d.config(config, "c2.toml"), "--month", "2026-10")
    assert [line.split(" ")[0] for line in out[1:]] == ["交通", "食費", "娯楽"]
    assert out[3] == bline("娯楽", 1000, 0)


def test_budget_uses_month(cli, d):
    """§8 その月の、その分類の支出"""
    _budget_setup(cli, d, 100, 100)
    _, out, _ = cli("budget", "--ledger", d.ledger, "--config", d.config(), "--month", "2026-11")
    assert out == ["2026年11月の予算", bline("食費", 5000, 0), bline("交通", 3000, 0)]


def test_budget_requires_config(cli, d):
    """§1 budget の --config は必須（引数の誤りは 2）"""
    assert cli("budget", "--ledger", d.ledger, "--month", "2026-10")[0] == 2


# ---------------------------------------------------------------- R10 定期的な支払い

def _recur(cli, d, rows):
    f = d.file("b.csv", B_HEAD + "".join(rows))
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    code, out, _ = cli("recurring", "--ledger", d.ledger)
    assert code == 0
    return out


def rline(name, pay, k, first, last):
    import unicodedata
    w = sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in name)
    return name + " " * max(0, 24 - w) + f"{pay:,}".rjust(10) + f"  {k}か月（{first}〜{last}）"


def test_recurring_three_months(cli, d):
    """§9 3か月以上連続する月があるまとまり、行の書式"""
    out = _recur(cli, d, [f"2026-{m:02d}-06,動画配信サービス,-990,\n" for m in (8, 9, 10)])
    assert out == ["定期的な支払い", rline("動画配信サービス", 990, 3, "2026-08", "2026-10")]


def test_recurring_two_months_not_enough(cli, d):
    """§9 2か月だけでは定期的な支払いではない"""
    out = _recur(cli, d, [f"2026-{m:02d}-06,動画配信,-990,\n" for m in (9, 10)])
    assert out == ["定期的な支払い", "定期的な支払いは見つかりませんでした"]


def test_recurring_needs_consecutive_months(cli, d):
    """§9 連続する3か月が必要。K は明細のある月の数"""
    out = _recur(cli, d, [f"2026-{m:02d}-06,保険,-6200,\n" for m in (1, 2, 4, 5)]
                 + [f"2026-{m:02d}-07,家賃,-85000,\n" for m in (1, 2, 3, 5)])
    assert out == ["定期的な支払い", rline("家賃", 85000, 4, "2026-01", "2026-05")]


def test_recurring_amount_must_match(cli, d):
    """§9 金額が同じ明細をまとめる"""
    out = _recur(cli, d, ["2026-08-06,電気,-9120,\n", "2026-09-06,電気,-8460,\n", "2026-10-06,電気,-6230,\n"])
    assert out[1] == "定期的な支払いは見つかりませんでした"


def test_recurring_normalized_and_latest_name(cli, d):
    """§9 照合用の形でまとめ、名前は日付が最も新しい明細の摘要の原文"""
    out = _recur(cli, d, ["2026-08-06,ABCネット,-500,\n", "2026-09-06,ＡＢＣネット,-500,\n", "2026-10-06,abcネット,-500,\n"])
    assert out == ["定期的な支払い", rline("abcネット", 500, 3, "2026-08", "2026-10")]


def test_recurring_same_day_latest_id(cli, d):
    """§9 同じ日付なら ID の大きいほう"""
    out = _recur(cli, d, ["2026-08-06,ABC,-500,\n", "2026-09-06,ABC,-500,\n", "2026-10-06,ABC,-500,\n",
                          "2026-10-06,ａｂｃ,-500,\n"])
    assert out[1].startswith("ａｂｃ ")
    assert out[1].endswith("  3か月（2026-08〜2026-10）")


def test_recurring_order(cli, d):
    """§9 支払いの額の大きい順、同じ額なら照合用の形の文字の符号の順"""
    rows = []
    for m in (8, 9, 10):
        rows += [f"2026-{m:02d}-01,b店,-500,\n", f"2026-{m:02d}-02,a店,-500,\n", f"2026-{m:02d}-03,c店,-900,\n"]
    out = _recur(cli, d, rows)
    assert [line.split(" ")[0] for line in out[1:]] == ["c店", "a店", "b店"]


def test_recurring_year_boundary(cli, d):
    """§9 年をまたいでも連続する月"""
    out = _recur(cli, d, ["2026-11-06,会費,-1000,\n", "2026-12-06,会費,-1000,\n", "2027-01-06,会費,-1000,\n"])
    assert out == ["定期的な支払い", rline("会費", 1000, 3, "2026-11", "2027-01")]


def test_recurring_ignores_income(cli, d):
    """§9 対象は金額が負の明細"""
    out = _recur(cli, d, [f"2026-{m:02d}-25,給与,250000,\n" for m in (8, 9, 10)])
    assert out[1] == "定期的な支払いは見つかりませんでした"


# ---------------------------------------------------------------- R11 一覧

def _list_setup(cli, d):
    f1 = d.file("b.csv", B_HEAD + "2026-10-09,スーパーA,-300,\n2026-09-01,市営バス,-200,\n2026-10-01,入金,1000,\n")
    f2 = d.file("c.csv", C_HEAD + "2026年10月1日,ＡＢＣストア,450,1回,\n")
    assert cli("import", "--ledger", d.ledger, "--config", d.config(), f1, f2)[0] == 0


def test_list_format_and_order(cli, d):
    """§10 list の書式、日付の順（同じ日付なら ID の順）"""
    _list_setup(cli, d)
    code, out, _ = cli("list", "--ledger", d.ledger)
    assert code == 0
    assert out == ["2\t2026-09-01\tB\t交通\t-200\t市営バス", "3\t2026-10-01\tB\t収入\t1000\t入金",
                   "4\t2026-10-01\tC\t食費\t-450\tＡＢＣストア", "1\t2026-10-09\tB\t食費\t-300\tスーパーA", "4件"]


def test_list_filters(cli, d):
    """§10 --month・--category・--account は完全に一致する明細"""
    _list_setup(cli, d)
    assert [r[0] for r in listed(cli, d, "--month", "2026-10")] == ["3", "4", "1"]
    assert [r[0] for r in listed(cli, d, "--category", "食費")] == ["4", "1"]
    assert [r[0] for r in listed(cli, d, "--account", "C")] == ["4"]
    assert listed(cli, d, "--category", "食") == []


def test_list_search_normalized(cli, d):
    """§10 --search は照合用の形で含むものを選ぶ"""
    _list_setup(cli, d)
    assert [r[0] for r in listed(cli, d, "--search", "abc")] == ["4"]
    assert [r[0] for r in listed(cli, d, "--search", "ｽｰﾊﾟｰ")] == ["1"]


def test_list_combined_filters(cli, d):
    """§10 条件は組み合わせられる"""
    _list_setup(cli, d)
    assert [r[0] for r in listed(cli, d, "--month", "2026-10", "--category", "食費", "--account", "B")] == ["1"]


def test_list_missing_ledger(cli, d):
    """§1 台帳がなければ明細0件、§10 最後に N件"""
    code, out, _ = cli("list", "--ledger", d.ledger)
    assert code == 0 and out == ["0件"]


# ---------------------------------------------------------------- R12 書き出し

def test_export_bytes(cli, d, tmp_path):
    """§10 export の文字コード・改行・見出し・値"""
    f = d.file("b.csv", B_HEAD + '2026-10-09,"店, 本店",-300,\n2026-10-01,入金,1000,\n2026-09-01,前の月,-1,\n')
    cli("import", "--ledger", d.ledger, f)
    out_path = tmp_path / "out.csv"
    code, out, _ = cli("export", "--ledger", d.ledger, "--month", "2026-10", "--out", out_path)
    assert code == 0
    assert out == [f"2件を書き出しました: {out_path}"]
    assert out_path.read_bytes() == ("﻿日付,口座,分類,金額,摘要\r\n2026-10-01,B,収入,1000,入金\r\n"
                                     '2026-10-09,B,未分類,-300,"店, 本店"\r\n').encode("utf-8")


def test_export_empty_month(cli, d, tmp_path):
    """§10 明細がない月でも見出しを書く"""
    out_path = tmp_path / "out.csv"
    code, out, _ = cli("export", "--ledger", d.ledger, "--month", "2026-10", "--out", out_path)
    assert code == 0 and out == [f"0件を書き出しました: {out_path}"]
    assert out_path.read_bytes() == "﻿日付,口座,分類,金額,摘要\r\n".encode("utf-8")


# ---------------------------------------------------------------- R13 設定の検査

def _config_error(cli, d, text):
    code, out, err = cli("check-config", "--config", d.config(text, "bad.toml"))
    lines = [line for line in err.splitlines() if line.startswith("設定の誤り: ")]
    return code, lines


def test_check_config_ok(cli, d):
    """§5 誤りがなければ 設定に誤りはありません"""
    code, out, _ = cli("check-config", "--config", d.config())
    assert code == 0 and out == ["設定に誤りはありません"]


def test_config_toml_error(cli, d):
    """§5 TOML として読めない：場所は TOML"""
    code, lines = _config_error(cli, d, "rules = [\n")
    assert code == 2 and any(line.startswith("設定の誤り: TOML") for line in lines)


def test_config_unknown_top_key(cli, d):
    """§5 知らないキー：場所は最上位のキーの名前"""
    code, lines = _config_error(cli, d, 'colour = "blue"\n')
    assert code == 2 and any(line.startswith("設定の誤り: colour") for line in lines)


def test_config_rule_without_category(cli, d):
    """§5 規則に category がない：場所は rules[番号]（1から数える）"""
    code, lines = _config_error(cli, d, '[[rules]]\ncategory = "a"\ncontains = ["x"]\n\n[[rules]]\ncontains = ["y"]\n')
    assert code == 2 and any(line.startswith("設定の誤り: rules[2]") for line in lines)


def test_config_rule_empty_category(cli, d):
    """§5 category は空でない文字列"""
    code, lines = _config_error(cli, d, '[[rules]]\ncategory = ""\ncontains = ["x"]\n')
    assert code == 2 and any(line.startswith("設定の誤り: rules[1]") for line in lines)


def test_config_rule_without_pattern(cli, d):
    """§5 規則に contains と regex のどちらもない"""
    code, lines = _config_error(cli, d, '[[rules]]\ncategory = "a"\n')
    assert code == 2 and any(line.startswith("設定の誤り: rules[1]") for line in lines)


def test_config_bad_regex(cli, d):
    """§5 regex が正規表現として正しくない：場所は rules[番号].regex"""
    code, lines = _config_error(cli, d, '[[rules]]\ncategory = "a"\nregex = "(abc"\n')
    assert code == 2 and any(line.startswith("設定の誤り: rules[1].regex") for line in lines)


def test_config_contains_not_list(cli, d):
    """§5 contains が空でない文字列の配列でない"""
    code, lines = _config_error(cli, d, '[[rules]]\ncategory = "a"\ncontains = "x"\n')
    assert code == 2 and any(line.startswith("設定の誤り: rules[1]") for line in lines)


def test_config_unknown_rule_key(cli, d):
    """§5 規則の知らないキー：場所は rules[番号] か rules[番号].キー"""
    code, lines = _config_error(cli, d, '[[rules]]\ncategory = "a"\ncontains = ["x"]\ncolour = "red"\n')
    assert code == 2 and any(line.startswith("設定の誤り: rules[1]") for line in lines)


def test_config_budget_not_positive(cli, d):
    """§5 budget の値が正の整数でない：場所は budget.分類"""
    code, lines = _config_error(cli, d, '[budget]\n"食費" = 0\n"交通" = 1.5\n"娯楽" = true\n"医療" = 100\n')
    assert code == 2
    for cat in ("食費", "交通", "娯楽"):
        assert any(line.startswith(f"設定の誤り: budget.{cat}") for line in lines), cat
    assert not any(line.startswith("設定の誤り: budget.医療") for line in lines)


def test_config_income_categories_bad(cli, d):
    """§5 income_categories が空でない文字列の配列でない"""
    code, lines = _config_error(cli, d, 'income_categories = "収入"\n')
    assert code == 2 and any(line.startswith("設定の誤り: income_categories") for line in lines)


def test_config_transfer_keywords_bad(cli, d):
    """§5 transfer_keywords が空でない文字列の配列でない"""
    code, lines = _config_error(cli, d, 'transfer_keywords = ["", "振替"]\n')
    assert code == 2 and any(line.startswith("設定の誤り: transfer_keywords") for line in lines)


def test_import_with_bad_config_does_nothing(cli, d):
    """§5 --config を受け取るほかのサブコマンドも、誤りがあれば何もせずに終了コード 2"""
    f = d.file("b.csv", B_HEAD + "2026-10-05,店,-100,\n")
    code, _, err = cli("import", "--ledger", d.ledger, "--config", d.config('colour = "x"\n', "bad.toml"), f)
    assert code == 2 and "設定の誤り: colour" in err
    assert listed(cli, d) == []


def test_report_with_bad_config(cli, d):
    """§5 report も設定を確かめる"""
    code, _, err = cli("report", "--ledger", d.ledger, "--config", d.config('[[rules]]\ncategory = "a"\n', "bad.toml"),
                       "--month", "2026-10")
    assert code == 2 and "設定の誤り: rules[1]" in err


# ---------------------------------------------------------------- R14 呼び出し方と終了コード

def test_python_m_kakeibo(d):
    """§1 python -m kakeibo サブコマンド ... でも同じように動く"""
    import kakeibo
    root = os.path.dirname(os.path.dirname(os.path.abspath(kakeibo.__file__)))
    proc = subprocess.run([sys.executable, "-m", "kakeibo", "check-config", "--config", str(d.config())],
                          cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=4)
    assert proc.returncode == 0 and proc.stdout.strip() == "設定に誤りはありません"


def test_missing_required_argument(cli, d):
    """§1 必須の引数がない：終了コード 2"""
    assert cli("report", "--ledger", d.ledger)[0] == 2
    assert cli("list")[0] == 2


def test_bad_month_argument(cli, d):
    """§1 --month の形が違う：終了コード 2"""
    for month in ("2026-13", "2026-1", "202610"):
        assert cli("report", "--ledger", d.ledger, "--month", month)[0] == 2, month


def test_broken_ledger(cli, d):
    """§1 台帳を読めない（壊れている）場合は終了コード 1"""
    d.ledger.write_text("not a ledger", encoding="utf-8")
    assert cli("list", "--ledger", d.ledger)[0] == 1
    assert cli("report", "--ledger", d.ledger, "--month", "2026-10")[0] == 1


def test_success_exit_code(cli, d):
    """§1 成功は終了コード 0"""
    f = d.file("b.csv", B_HEAD + "2026-10-05,店,-100,\n")
    assert cli("import", "--ledger", d.ledger, f)[0] == 0
    assert cli("recurring", "--ledger", d.ledger)[0] == 0


REQUIREMENTS = {
 "R1": ["test_import_format_a", "test_import_format_a_with_bom", "test_import_format_b_comments_and_quotes",
        "test_import_format_c_refund_and_total", "test_header_cells_with_spaces", "test_account_option",
        "test_default_account_is_format_letter", "test_unknown_header_not_imported", "test_c_japanese_date",
        "test_a_date_one_or_two_digits", "test_quoted_description_with_comma", "test_values_with_surrounding_spaces"],
 "R2": ["test_bad_date_reports_path_and_line", "test_nonexistent_date_is_error", "test_bad_amount_is_error",
        "test_wrong_column_count_is_error", "test_a_both_amounts_is_error", "test_a_no_amount_is_error",
        "test_empty_description_is_error", "test_file_with_error_imports_nothing", "test_other_files_still_imported",
        "test_line_number_is_physical_line", "test_each_bad_row_reported", "test_missing_file_not_imported",
        "test_errors_go_to_stderr_not_stdout"],
 "R3": ["test_reimport_adds_nothing", "test_same_day_same_shop_both_kept", "test_duplicates_m_minus_n",
        "test_duplicate_key_includes_account", "test_duplicate_key_uses_original_description", "test_ids_in_import_order",
        "test_same_file_twice_in_one_import"],
 "R4": ["test_rule_contains", "test_halfwidth_kana_matches", "test_fullwidth_and_case_match", "test_first_rule_wins",
        "test_regex_rule", "test_regex_uses_nfkc", "test_regex_is_not_casefolded", "test_default_income_and_unclassified",
        "test_import_without_config", "test_rule_can_match_income"],
 "R5": ["test_transfer_keyword", "test_transfer_keyword_halfwidth", "test_transfer_before_rules",
        "test_transfer_excluded_from_report", "test_transfer_excluded_from_recurring", "test_transfer_included_in_export"],
 "R6": ["test_set_category", "test_set_category_unknown_id", "test_recategorize_keeps_manual", "test_recategorize_counts",
        "test_recategorize_applies_new_rules"],
 "R7": ["test_report_text_exact", "test_report_refund_reduces_expense", "test_report_income_categories",
        "test_report_order_other_categories", "test_report_no_expense", "test_report_missing_ledger",
        "test_report_month_filter", "test_report_csv_exact", "test_report_without_config_defaults",
        "test_report_negative_category_value"],
 "R8": ["test_width_ascii_category", "test_width_halfwidth_kana_category", "test_width_long_name",
        "test_width_fullwidth_category"],
 "R9": ["test_budget_exact", "test_budget_equal_is_remaining", "test_budget_not_set", "test_budget_order_follows_config",
        "test_budget_uses_month", "test_budget_requires_config"],
 "R10": ["test_recurring_three_months", "test_recurring_two_months_not_enough", "test_recurring_needs_consecutive_months",
         "test_recurring_amount_must_match", "test_recurring_normalized_and_latest_name", "test_recurring_same_day_latest_id",
         "test_recurring_order", "test_recurring_year_boundary", "test_recurring_ignores_income"],
 "R11": ["test_list_format_and_order", "test_list_filters", "test_list_search_normalized", "test_list_combined_filters",
         "test_list_missing_ledger"],
 "R12": ["test_export_bytes", "test_export_empty_month"],
 "R13": ["test_check_config_ok", "test_config_toml_error", "test_config_unknown_top_key", "test_config_rule_without_category",
         "test_config_rule_empty_category", "test_config_rule_without_pattern", "test_config_bad_regex",
         "test_config_contains_not_list", "test_config_unknown_rule_key", "test_config_budget_not_positive",
         "test_config_income_categories_bad", "test_config_transfer_keywords_bad", "test_import_with_bad_config_does_nothing",
         "test_report_with_bad_config"],
 "R14": ["test_python_m_kakeibo", "test_missing_required_argument", "test_bad_month_argument", "test_broken_ledger",
         "test_success_exit_code"]
}
