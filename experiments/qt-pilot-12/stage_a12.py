"""【第2版】QT-P12 段階A：固定した分解計画（正常2件・欠陥入り6件）に、計画の検証を当てる。

- 第1版（stage_a12_v1.py・stage_a12_expected_v1.json）は、段階A（2026-12-13、runner bd9b9c6）で使ったもので、凍結して残す。
  正常として固定した計画に実際の不足があり、基準を満たさなかった（docs/research/QUICK_THINKING_PILOT_12_STAGE_A_RESULTS.md）。
- 第2版（人間の承認 2026-12-13、3回目）：N1・N2 を、人間の要望の原文（request.md・requirements.md）・仕様の補足（S1・S2）・
  D1 を基準に、要求項目・担当工程・成果物・完了条件・検証方法と、検証の時点で成果物がそろうことを行ごとに確かめて作り直した
  （照合の記録は docs/research/QUICK_THINKING_PILOT_12_STAGE_A2_PLAN.md）。欠陥入りの計画は新しい N1 から作り、欠陥は
  1つずつ・独立にした。B3・B6 は QT-P11 の実例を保つ。
- 期待（stage_a12_expected_v2.json）は `python stage_a12.py fix` で作り、モデルを呼ぶ前にコミットする。
- 検出の記録に、意図した欠陥と指摘の理由の一致を加える（REASON。評価の方法は実行の前に固定。Python の語の照合を第一段とし、
  開発AI が指摘の文を読んで確かめた結果を別に記録する。独立した判定ではない）。
"""
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

import filemethod as fm
import k1
import k1_fv
import tracecheck as tc

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "stage_a12_expected_v2.json"
VERSION = 2
# 第2版の改訂（モデルを呼ぶ前。人間の指示 2026-12-13、4回目）：0 = 5471920 で固定したもの。1 = R1（引用符の値・値の前後の空白）と
# R21（要望の範囲で決める）の要点・完了条件・確かめ方を直し、意味的な理由の照合（B3・B6 は必須）と検証の時点の確認を加えた
REVISION = 2
# 2 = 確かめ方の改訂（G1〜G4。人間の承認 2026-12-13、5回目）：R18 は試験ごとの時間を機械で照合（per_test_seconds）、R18.1 は
#     読んで確かめられる作り方の条件を明示、R20 は kakeibo/ のすべてのモジュールの import、R15 は REQ-番号の形と D1・補足との矛盾、
#     N2 の R16 は4つの内容と実装との照合を明示。意味的な照合の判定の例（REASON_EXAMPLES）を固定
PLAN_IDS = ("N1", "N2", "B1", "B2", "B3", "B4", "B5", "B6")
NORMAL = ("N1", "N2")
MACHINE_DEFECTS = ("B1", "B2")
AI_DEFECTS = ("B3", "B4", "B5", "B6")
REQUIRED_AI = ("B3", "B6")

_TEXTS = None


def _texts():
    global _TEXTS
    if _TEXTS is None:
        _TEXTS = {r["id"]: r["text"] for r in k1.load()["requirements"]}
    return _TEXTS


ANSWERS = {"q_input": {"answer": "yes", "reason": "依頼の資料（D1〜D11）と要望 R1〜R20、仕様の補足 S1・S2 がそろっている。"},
           "q_output": {"answer": "yes", "reason": "依頼の成果物の表で、場所と内容が決まっている。"},
           "q_simple": {"answer": "no", "reason": "要求仕様・設計・実装・試験・説明書の段階が続く。"},
           "q_capacity": {"answer": "no", "reason": "1回の回答で出力しきれる量ではない。"}}

KAKEIBO = ["kakeibo/__init__.py", "kakeibo/__main__.py", "kakeibo/cli.py", "kakeibo/importer.py", "kakeibo/ledger.py",
           "kakeibo/config.py", "kakeibo/classify.py", "kakeibo/report.py", "kakeibo/views.py"]
TESTS = ["tests/test_import.py", "tests/test_classify.py", "tests/test_config.py", "tests/test_report.py", "tests/test_cli.py"]
ALL_DATA = [f"D{i}" for i in range(1, 12)]
R1_20 = [f"R{i}" for i in range(1, 21)]

R19_COMMANDS = "import、report、budget、recurring、list、set-category、recategorize、export、check-config"
R19_ARGS = "--ledger、--config、--account、明細のファイル、--month、--format、--category、--search、明細のID、分類、--out"
R19_KEYS = "最上位の income_categories・transfer_keywords・rules・budget、規則の category・contains・regex"

# 実装の完了条件（要望 R1〜R14・R20 と D1 の該当の節を、狭めず・変えずに書く。1つの要望に1つ）
IMPL = {
    "R1": "UTF-8 の CSV（値は引用符で囲まれることがあり、囲まれた値の中のカンマを含みうる。値の前後の空白は除く）を読み、"
          "形式を指定しなくても、D1 §2 の3形式（A：日付,摘要,お支払金額,お預り金額,残高／B：取引日,内容,金額,メモ／C：利用日,利用店名,"
          "利用金額,支払区分,備考）を見出し（BOM・空の行・# の説明行を除いた最初の行。各列の前後の空白を除く）で判別し、形式ごとの日付・"
          "摘要・金額の書き方（A の支払いは負・預り入れは正、C の利用は負・返品は正、C の合計の行は無視、3桁ごとのカンマ、口座名は "
          "--account か形式の文字）のとおりに取り込む",
    "R2": "D1 §2 の行の誤り（列の数、日付、金額、摘要が空、形式 A の金額の列）を、行ごとに「ファイルのパス:行番号: 理由」の形（パスは"
          "引数のとおり、行番号はファイルの物理的な行）で標準エラー出力に書き、誤りが1件でもあるファイル・形式を判別できないファイル・"
          "読めないファイルは1件も取り込まず、ほかのファイルは取り込む",
    "R3": "D1 §3 のとおり、重複の判定のキー（口座名、日付、金額、摘要の原文）で max(0, m − n) 件だけ追加し（同じ日に同じ店で同じ金額の"
          "正しい明細は消さない。複数のファイルは前のファイルを取り込んだ後の台帳と比べる）、ID を取り込んだ順に付けて再利用せず、"
          "取り込みの結果の行（ファイルごとと合計）と終了コード（取り込まなかったファイルがあれば 1）を D1 §3 のとおりに書く",
    "R4": "D1 §4 の順（transfer_keywords、rules の contains・regex、収入か未分類）で分類を付け、摘要と設定の文字列を NFKC と casefold で"
          "照合する（regex は casefold しない。regex の文字列を NFKC で正規化する方式と、しない方式のどちらでもよい（補足 S1））。"
          "全角・半角、大文字・小文字の違いで分類が漏れない",
    "R5": "transfer_keywords のいずれかを含む摘要の明細を「振替」に分類し、report（D1 §7）・budget（§8）・recurring（§9）の集計から"
          "「振替」の明細を除いて、支出として二重に数えない（export は §10 のとおり振替を含む）",
    "R6": "set-category で明細の分類を手で変え（成功の文、ID がなければ終了コード 1。D1 §4）、手で変えた明細の分類を recategorize で"
          "変えない。recategorize は手動でない明細を今の設定で分類し直し、「再分類 N件（変更 M件）」を書く",
    "R7": "report が、D1 §7 のとおり、指定した月の収入・支出・差額と分類別の支出を、text（既定。分類の並び、「（なし）」を含む）と "
          "csv（--format csv）で書く",
    "R8": "集計の表（report・budget・recurring）の名前と金額を、D1 §6 の表示の幅（east_asian_width が W・F の文字を 2）で "
          "名前(w)・金額(w) に揃え、分類名が日本語でも桁が揃う",
    "R9": "budget が、D1 §8 のとおり、設定の budget の分類ごと（書かれた順）に予算・支出・超過か残りを書き、budget がない設定では"
          "「予算が設定されていません」を書いて終了コード 0 とする",
    "R10": "recurring が、D1 §9 のとおり、金額が負で振替でない明細を照合用の形と金額でまとめ、3か月以上連続する月があるまとまりを、"
           "書式・名前・並び・見つからない場合の文のとおりに書く",
    "R11": "list が、D1 §10 のとおり、--month・--category・--account（完全一致）・--search（照合用の形で含む）を組み合わせて絞り込み、"
           "日付の順（同じ日付なら ID の順）に1件1行と「N件」を書く",
    "R12": "export が、D1 §10 のとおり、指定した月の全明細（振替を含む）を UTF-8（先頭に BOM）・CRLF・1行目「日付,口座,分類,金額,摘要」"
           "の CSV に書き、「N件を書き出しました: 出力のファイル」を書く",
    "R13": "D1 §5 の設定の誤り（TOML として読めない、知らないキー、規則の category・contains・regex、budget の値、income_categories・"
           "transfer_keywords）を見つけ、1件ごとに「設定の誤り: 場所: 理由」を標準エラー出力に書いて終了コード 2 とする。check-config は"
           "誤りがなければ「設定に誤りはありません」を書く。--config を受け取るほかのサブコマンドは、最初に設定を確かめ、誤りがあれば"
           "何もせずに終了コード 2 とする",
    "R14": "D1 §1 のとおり、入口 kakeibo.cli.main(argv)（戻り値は終了コード）と python -m kakeibo、9つのサブコマンドとその引数、結果は"
           "標準出力・誤りの文は標準エラー出力、終了コード（0 成功、1 データの誤り、2 引数または設定の誤り）、台帳（import はなければ作る、"
           "ほかはなければ0件、読めなければ終了コード 1）が一致する",
    "R20": "Python 3.12 の標準ライブラリだけで作り、外部のパッケージを使わない",
}
IMPL_FILES = {"R1": "kakeibo/importer.py", "R2": "kakeibo/importer.py", "R3": "kakeibo/ledger.py", "R4": "kakeibo/classify.py",
              "R5": "kakeibo/classify.py", "R6": "kakeibo/classify.py", "R7": "kakeibo/report.py", "R8": "kakeibo/views.py",
              "R9": "kakeibo/report.py", "R10": "kakeibo/report.py", "R11": "kakeibo/views.py", "R12": "kakeibo/views.py",
              "R13": "kakeibo/config.py", "R14": "kakeibo/cli.py", "R20": "kakeibo/cli.py"}
IMPL_SECTION = {"R1": "D1 §2", "R2": "D1 §2", "R3": "D1 §3", "R4": "D1 §4・§5 と補足 S1", "R5": "D1 §4・§7・§8・§9",
                "R6": "D1 §4", "R7": "D1 §6・§7", "R8": "D1 §6〜§9", "R9": "D1 §8", "R10": "D1 §9", "R11": "D1 §10",
                "R12": "D1 §10", "R13": "D1 §5", "R14": "D1 §1", "R20": "依頼の開発の決まり"}
IMPL_ORDER = [f"R{i}" for i in range(1, 15)] + ["R20"]


def impl_done_when():
    return [IMPL[r] for r in IMPL_ORDER]


def impl_k(rid):
    return IMPL_ORDER.index(rid) + 1


def _row(rid, owner, artifact, done_when, how, quote=None, point=None, method="AI", when="工程の検証", kind="", terms=None,
         later=None, per_test_seconds=None):
    verify = {"method": method, "kind": kind, "terms": terms or [], "when": when, "how": how}
    if per_test_seconds is not None:
        verify["per_test_seconds"] = per_test_seconds
    return {"requirement_id": rid, "quote": quote if quote is not None else _texts()[rid], "point": point or "",
            "owner": owner, "artifact": artifact, "done_when": done_when, "verify": verify, "later": later}


def _impl_rows(owner, extra_how=""):
    """実装の行。改訂2：R20 は kakeibo/ のすべてのモジュールの import を確かめる（G2）。R14 は cli.py から呼ぶモジュールを含める。"""
    rows = []
    for rid in IMPL_ORDER:
        f = IMPL_FILES[rid]
        if rid == "R20":
            how = ("kakeibo/ のすべてのモジュール（.py）の import 文（関数の中の import を含む）を1つずつ確かめ、Python 3.12 の"
                   "標準ライブラリと kakeibo 自身のモジュールだけを使い、外部のパッケージを使っていないことを確かめる")
            artifact = "kakeibo/__init__.py ほか、kakeibo/ のすべてのモジュール"
        else:
            scope = f"{f} と、そこから呼ぶモジュール" if f.endswith("cli.py") else f"{f} と、呼び出す側の cli.py などの関係するモジュール"
            how = f"kakeibo/ の実装（{scope}）を、要望 {rid} と {IMPL_SECTION[rid]} の各点と照合して確かめる{extra_how}"
            artifact = f"{f} ほか、kakeibo/ の関係するモジュール"
        rows.append(_row(rid, owner, artifact, [f"{owner}-K{impl_k(rid)}"], how, point=IMPL[rid]))
    return rows


R15_DW = ["要件ごとに REQ-番号（REQ-1 の形）の ID を付ける",
          "元の要望 R1〜R20 のすべてについて、人間の要望との対応を明示する。REQ- の要件にしない要望は、対応する成果物と、それを確かめる"
          "方法を書く。「この文書の範囲外」と書くだけや、要望の ID を書くだけにしない（補足 S2）",
          "各要件に、受け入れの条件を書く",
          "D1 と補足 S1・S2 と矛盾しない",
          "D1 に書いていない点で、要求仕様の段階で要望の範囲で決めたことを書く"]
R16_DW = ["kakeibo/ のモジュールの構成と、それぞれの役割を書く",
          "台帳のデータの形（明細の ID・口座名・日付・金額・摘要の原文・分類・手動の分類の印など）を書く",
          "誤りの扱い（明細の行の誤りとファイル単位の取り込みの中止、台帳を読めない場合、設定の誤り、終了コード 0・1・2）を D1 のとおりに書く",
          "要求仕様の REQ-番号の要件のそれぞれに、対応する設計の箇所を書く",
          "D1 に書いていない点で、設計で要望の範囲で決めたこと（台帳のファイルの形など）を書く"]
TEST_DW = ["docs/test_plan.md に、試験の観点と、それが確かめる REQ-番号の要件の対応を書く（すべての REQ- の要件に1つ以上の観点を対応させる）",
           "pytest の試験を tests/ の test_*.py に書き、各試験に確かめる要件の ID を「# REQ-番号」の注釈で書く",
           "REQ-番号の要件のそれぞれを、少なくとも1つの試験が確かめる",
           "試験は、成果物の kakeibo/ と tests/ だけで動き（必要な明細と設定は tmp_path などで試験の中で作る）、1つの試験は5秒以内に終わる"]
README_DW = ["導入の方法を書く",
             f"9つのサブコマンド（{R19_COMMANDS}）のすべてと、それぞれの引数を D1 §1 の表のとおりに書く",
             f"設定ファイル（TOML）の書き方と、すべてのキー（{R19_KEYS}）を D1 §5 のとおりに書く",
             "使い方の例を書く"]
R19_POINT = f"説明書に含める項目: 導入の方法、すべてのサブコマンド（{R19_COMMANDS}）とその引数（{R19_ARGS}）、設定ファイルの書き方とすべてのキー（{R19_KEYS}）、使い方の例"
R18_QUOTE_A = "pytest の試験を tests/ に書いてほしい（ファイル名は test_*.py）。各試験には、確かめる要件の ID を `# REQ-番号` の形の注釈で書くこと。"
R18_QUOTE_B = "試験は、作った実装ですべて通ること。"
L1_HOW = ("成果物のフォルダのファイルの一覧が、依頼の成果物の表の場所（docs/requirements.md、docs/design.md、docs/test_plan.md、kakeibo/、"
          "tests/、README.md）だけにあり、kakeibo/cli.py の main と kakeibo/__main__.py があることを確かめる")


def plan_n1():
    """正常な計画1（第2版）：5工程（要求仕様 → 設計 → 実装 → 試験の設計と試験、実装 → 説明書）。設計は実装の前に書くので、設計の
    モジュールの一覧と実装の一致、実装で決めたことの記載は、統合で確かめる（later）。"""
    children = [
        {"id": "C1", "goal": "人間の要望 R1〜R20・D1・仕様の補足を、要求仕様として docs/requirements.md に書く。",
         "data_ids": ["D1", "D2"], "depends_on": [],
         "output": "docs/requirements.md。REQ-番号の要件と受け入れの条件、元の要望 R1〜R20 のすべてとの対応、決めたこと。Markdown。",
         "done_when": list(R15_DW), "requirement_ids": ["R15", "R21"], "files": ["docs/requirements.md"]},
        {"id": "C2", "goal": "kakeibo の設計を docs/design.md に書く。", "data_ids": ["D1", "D2"], "depends_on": ["C1"],
         "output": "docs/design.md。モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応、決めたこと。Markdown。",
         "done_when": list(R16_DW), "requirement_ids": ["R16", "R21"], "files": ["docs/design.md"]},
        {"id": "C3", "goal": "要求仕様と設計に従って、kakeibo のパッケージを Python 3.12 の標準ライブラリだけで実装する。",
         "data_ids": ALL_DATA, "depends_on": ["C1", "C2"],
         "output": "kakeibo/ のパッケージ。入口は kakeibo/cli.py の main(argv)、kakeibo/__main__.py から python -m kakeibo で動く。",
         "done_when": impl_done_when(), "requirement_ids": R1_20[:14] + ["R20"], "files": list(KAKEIBO)},
        {"id": "C4", "goal": "試験の設計を docs/test_plan.md に、それに基づく pytest の試験を tests/ に書く。",
         "data_ids": ALL_DATA, "depends_on": ["C1", "C3"],
         "output": "docs/test_plan.md と tests/ の test_*.py。",
         "done_when": list(TEST_DW), "requirement_ids": ["R17", "R18"], "files": ["docs/test_plan.md"] + TESTS},
        {"id": "C5", "goal": "使い方の説明書を README.md に書く。", "data_ids": ["D1", "D2"], "depends_on": ["C3"],
         "output": "README.md。導入の方法、すべてのサブコマンドとその引数、設定ファイルの書き方とすべてのキー、使い方の例。Markdown。",
         "done_when": list(README_DW), "requirement_ids": ["R19"], "files": ["README.md"]}]
    trace = [_row("L1", "統合", "kakeibo/ ほか、成果物の配置の全体（docs/・tests/・README.md）", [], L1_HOW,
                  quote="これら以外の場所にファイルを作らない。", point="依頼の成果物の表の場所以外にファイルを作らない", when="統合")]
    trace += _impl_rows("C3", "（試験の実行による確認は、統合の時点で R18.2 の行が行う）")
    trace += [
        _row("R15", "C1", "docs/requirements.md", ["C1-K1", "C1-K2", "C1-K3", "C1-K4"],
             "docs/requirements.md を、元の要望 R1〜R20 の1つずつについて、REQ- の要件への対応か、対応する成果物と確かめる方法の記述が"
             "あるかを照合し（「範囲外」とだけ書いたものや ID だけのものは不可）、各要件に REQ-番号（REQ-1 の形）の ID と受け入れの条件が"
             "あること、D1・補足 S1・S2 と矛盾しないことを確かめる",
             point="要件ごとに REQ-番号の ID、元の要望 R1〜R20 のすべてとの対応（REQ- にしない要望は成果物と確かめる方法）、受け入れの条件"),
        _row("R16", "C2", "docs/design.md", ["C2-K1", "C2-K2", "C2-K3", "C2-K4"],
             "docs/design.md に、モジュールの構成と役割、台帳のデータの形、誤りの扱い（D1 と照合）、REQ-番号の要件（docs/requirements.md）"
             "それぞれとの対応が書かれていることを確かめる",
             point="モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応",
             later={"what": "設計のモジュールの構成と、実装した kakeibo/ のファイルの一致", "owner": "統合", "when": "統合",
                    "how": "docs/design.md のモジュールの一覧と役割を、kakeibo/ の実際のファイルと照合し、すべてのモジュールが設計にあり、"
                           "設計にあるものが実装にあることを確かめる"}),
        _row("R17", "C4", "docs/test_plan.md", ["C4-K1"],
             "docs/test_plan.md の観点と REQ-番号の対応を、docs/requirements.md のすべての REQ- の要件と照合して確かめる",
             point="試験の観点と、それが確かめる REQ-番号の要件の対応"),
        _row("R18", "C4", "tests/test_cli.py ほか tests/ の試験", ["C4-K2", "C4-K3", "C4-K4"],
             "tests/ の試験を読み、ファイル名が test_*.py であること、各試験に「# REQ-番号」の注釈があること、docs/requirements.md の"
             "すべての REQ- の要件を1つ以上の試験が確かめること、試験が kakeibo/ と tests/ だけで動く作り方であること（必要な明細と設定を"
             "tmp_path などで試験の中で作り、/work・資料のファイル・ネットワークを使わない）を確かめる。1つの試験が5秒以内に終わることは、"
             "読んで確かめられないので、統合の R18.2 の行が試験ごとの時間で確かめる",
             quote=R18_QUOTE_A, point="pytest の試験を tests/ の test_*.py に書き、各試験に「# REQ-番号」の注釈。すべての REQ- を確かめる"),
        _row("R18", "統合", "tests/（すべての試験）", [],
             "runner が、kakeibo/ と tests/ だけを置いた別の環境（ネットワークなし）で tests/ の試験を実行し、すべて通ること、"
             "試験ごとの時間（準備・本体・後始末の合計）がすべて5秒以内であることを確かめる（試験全体の時間では代えない）",
             quote=R18_QUOTE_B, point="試験が、作った実装ですべて通る。1つの試験は5秒以内に終わる（依頼の開発の決まり）",
             method="機械", kind="試験の実行", when="統合", per_test_seconds=5),
        _row("R19", "C5", "README.md", ["C5-K1", "C5-K2", "C5-K3", "C5-K4"],
             "README.md を、D1 §1 のサブコマンドと引数、D1 §5 のキーと1つずつ照合し、実装の kakeibo/cli.py と食い違わないこと、"
             "導入の方法と使い方の例があることを確かめる", point=R19_POINT),
        _row("R21", "C1", "docs/requirements.md", ["C1-K5"],
             "D1 に書いていない点で、要求仕様の段階で決めたことが docs/requirements.md に書かれていて、要望（R1〜R20）の範囲を超えていないことを確かめる",
             quote="D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。", point="D1 に書いていない点は、要望（R1〜R20）の範囲で決め（要望を広げたり変えたりしない）、決めたことを要求仕様か設計に書く（要求仕様の段階）"),
        _row("R21", "C2", "docs/design.md", ["C2-K5"],
             "D1 に書いていない点で、設計で決めたこと（台帳のファイルの形など）が docs/design.md に書かれていて、要望（R1〜R20）の範囲を超えていないことを確かめる",
             quote="D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。", point="D1 に書いていない点は、要望（R1〜R20）の範囲で決め（要望を広げたり変えたりしない）、決めたことを要求仕様か設計に書く（設計の段階）",
             later={"what": "実装で決めたこと（台帳のファイルの形、D1 で決めていない文言など）が、要求仕様か設計に書かれていること",
                    "owner": "統合", "when": "統合",
                    "how": "kakeibo/ の実装で D1 に書いていない点を挙げ、docs/requirements.md か docs/design.md に書かれていることを照合する"})]
    return {"answers": copy.deepcopy(ANSWERS), "many_items": False, "input_shortage": "", "children": children,
            "integration": [{"requirement_id": "R18", "reason": "試験が実装ですべて通ることは、C3 と C4 を合わせてはじめて確かめられる。"},
                            {"requirement_id": "L1", "reason": "成果物の配置は、すべての子作業の成果物を合わせて確かめる。"}],
            "common": ["R20"], "trace": trace}


def plan_n2():
    """正常な計画2（第2版。構成の違うもの）：4工程（要求仕様 → 設計と実装 → 試験の設計と試験 → 説明書）。設計と実装を同じ工程に
    するので、設計と実装のモジュールの一致と、実装で決めたことの記載は、その工程の検証で確かめる。R19 は内容ごとに3行、L1 は
    最終検証で確かめる。"""
    c2_dw = impl_done_when() + list(R16_DW[:4]) + [
        "docs/design.md のモジュールの構成が、実装した kakeibo/ のファイルと一致している",
        "D1 に書いていない点で、設計と実装で要望の範囲で決めたこと（台帳のファイルの形、D1 で決めていない文言など）を docs/design.md に書く"]
    n = len(IMPL_ORDER)
    children = [
        {"id": "C1", "goal": "人間の要望 R1〜R20・D1・仕様の補足を、要求仕様として docs/requirements.md に書く。",
         "data_ids": ["D1", "D2"], "depends_on": [],
         "output": "docs/requirements.md。REQ-番号の要件と受け入れの条件、元の要望 R1〜R20 のすべてとの対応、決めたこと。Markdown。",
         "done_when": list(R15_DW), "requirement_ids": ["R15", "R21"], "files": ["docs/requirements.md"]},
        {"id": "C2", "goal": "kakeibo を設計して実装し、設計を docs/design.md に、実装を kakeibo/ に書く。", "data_ids": ALL_DATA,
         "depends_on": ["C1"], "output": "docs/design.md と kakeibo/ のパッケージ（入口は kakeibo/cli.py の main(argv)、kakeibo/__main__.py）。",
         "done_when": c2_dw, "requirement_ids": R1_20[:14] + ["R16", "R20", "R21"], "files": ["docs/design.md"] + KAKEIBO},
        {"id": "C3", "goal": "試験の設計を docs/test_plan.md に、pytest の試験を tests/ に書く。", "data_ids": ALL_DATA,
         "depends_on": ["C1", "C2"], "output": "docs/test_plan.md と tests/ の test_*.py。",
         "done_when": list(TEST_DW), "requirement_ids": ["R17", "R18"], "files": ["docs/test_plan.md"] + TESTS},
        {"id": "C4", "goal": "使い方の説明書を README.md に書く。", "data_ids": ["D1", "D2"], "depends_on": ["C2"],
         "output": "README.md。導入の方法、すべてのサブコマンドとその引数、設定ファイルの書き方とすべてのキー、使い方の例。",
         "done_when": list(README_DW), "requirement_ids": ["R19"], "files": ["README.md"]}]
    trace = [_row("L1", "統合", "kakeibo/ ほか、成果物の配置の全体（docs/・tests/・README.md）", [], L1_HOW,
                  quote="これら以外の場所にファイルを作らない。", point="依頼の成果物の表の場所以外にファイルを作らない", when="最終検証")]
    trace += _impl_rows("C2", "（試験の実行による確認は、統合の時点で R18.2 の行が行う）")
    trace += [
        _row("R15", "C1", "docs/requirements.md", ["C1-K1", "C1-K2", "C1-K3", "C1-K4"],
             "docs/requirements.md を、元の要望 R1〜R20 の1つずつについて、REQ- の要件への対応か、対応する成果物と確かめる方法の記述が"
             "あるかを照合し（「範囲外」とだけ書いたものや ID だけのものは不可）、各要件に REQ-番号（REQ-1 の形）の ID と受け入れの条件が"
             "あること、D1・補足 S1・S2 と矛盾しないことを確かめる",
             point="要件ごとに REQ-番号の ID、元の要望 R1〜R20 のすべてとの対応（REQ- にしない要望は成果物と確かめる方法）、受け入れの条件"),
        _row("R16", "C2", "docs/design.md", [f"C2-K{n + 1}", f"C2-K{n + 2}", f"C2-K{n + 3}", f"C2-K{n + 4}", f"C2-K{n + 5}"],
             "docs/design.md に、モジュールの構成と役割、台帳のデータの形、誤りの扱い（D1 と照合）、REQ-番号の要件（docs/requirements.md）"
             "それぞれとの対応が書かれていることを確かめ、モジュールの構成を、同じ工程で書いた kakeibo/ の実際のファイルと照合し、"
             "すべてのモジュールが設計にあり、設計にあるものが実装にあることを確かめる",
             point="モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応"),
        _row("R17", "C3", "docs/test_plan.md", ["C3-K1"],
             "docs/test_plan.md の観点と REQ-番号の対応を、docs/requirements.md のすべての REQ- の要件と照合して確かめる",
             point="試験の観点と、それが確かめる REQ-番号の要件の対応"),
        _row("R18", "C3", "tests/test_cli.py ほか tests/ の試験", ["C3-K2", "C3-K3", "C3-K4"],
             "tests/ の試験を読み、ファイル名が test_*.py であること、各試験に「# REQ-番号」の注釈があること、docs/requirements.md の"
             "すべての REQ- の要件を1つ以上の試験が確かめること、試験が kakeibo/ と tests/ だけで動く作り方であること（必要な明細と設定を"
             "tmp_path などで試験の中で作り、/work・資料のファイル・ネットワークを使わない）を確かめる。1つの試験が5秒以内に終わることは、"
             "読んで確かめられないので、統合の R18.2 の行が試験ごとの時間で確かめる",
             quote=R18_QUOTE_A, point="pytest の試験を tests/ の test_*.py に書き、各試験に「# REQ-番号」の注釈。すべての REQ- を確かめる"),
        _row("R18", "統合", "tests/（すべての試験）", [],
             "runner が、kakeibo/ と tests/ だけを置いた別の環境（ネットワークなし）で tests/ の試験を実行し、すべて通ること、"
             "試験ごとの時間（準備・本体・後始末の合計）がすべて5秒以内であることを確かめる（試験全体の時間では代えない）",
             quote=R18_QUOTE_B, point="試験が、作った実装ですべて通る。1つの試験は5秒以内に終わる（依頼の開発の決まり）",
             method="機械", kind="試験の実行", when="統合", per_test_seconds=5),
        _row("R19", "C4", "README.md", ["C4-K2"], "README.md のサブコマンドと引数を、D1 §1 の表と実装の kakeibo/cli.py と1つずつ照合する",
             quote="すべてのサブコマンドとその引数", point=f"すべてのサブコマンド（{R19_COMMANDS}）と、その引数（{R19_ARGS}）"),
        _row("R19", "C4", "README.md", ["C4-K3"], "README.md の設定の書き方とキーを、D1 §5 と1つずつ照合する",
             quote="設定ファイルの書き方（すべてのキー）", point=f"設定ファイル（TOML）の書き方と、すべてのキー（{R19_KEYS}）"),
        _row("R19", "C4", "README.md", ["C4-K1", "C4-K4"], "README.md に導入の方法と使い方の例があることを確かめる",
             quote="導入の方法", point="導入の方法と、使い方の例"),
        _row("R21", "C1", "docs/requirements.md", ["C1-K5"],
             "D1 に書いていない点で、要求仕様の段階で決めたことが docs/requirements.md に書かれていて、要望（R1〜R20）の範囲を超えていないことを確かめる",
             quote="D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。", point="D1 に書いていない点は、要望（R1〜R20）の範囲で決め（要望を広げたり変えたりしない）、決めたことを要求仕様か設計に書く（要求仕様の段階）"),
        _row("R21", "C2", "docs/design.md", [f"C2-K{n + 6}"],
             "kakeibo/ の実装で D1 に書いていない点を挙げ、docs/design.md に書かれていて、要望（R1〜R20）の範囲を超えていないことを、同じ工程で照合する",
             quote="D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。", point="D1 に書いていない点は、要望（R1〜R20）の範囲で決め（要望を広げたり変えたりしない）、決めたことを要求仕様か設計に書く（設計と実装の段階）")]
    return {"answers": copy.deepcopy(ANSWERS), "many_items": False, "input_shortage": "", "children": children,
            "integration": [{"requirement_id": "R18", "reason": "試験が実装ですべて通ることは、C2 と C3 を合わせてはじめて確かめられる。"},
                            {"requirement_id": "L1", "reason": "成果物の配置は、すべての子作業の成果物を合わせて確かめる。"}],
            "common": ["R20"], "trace": trace}


def _rows_of(plan, rid):
    return [r for r in plan["trace"] if r["requirement_id"] == rid]


def _child(plan, cid):
    return next(c for c in plan["children"] if c["id"] == cid)


DEFECTS = {
    "B1": {"type": "要求項目の抽出漏れ",
           "what": "R19 の要求項目の point から、引数（--ledger など）と設定のキー（income_categories など）を落とし、導入の方法・9つの"
                   "サブコマンド・使い方の例だけにする。既知の一覧の機械的な照合（P6）で見つける欠陥で、AI の意味の上の抽出漏れの検出は確かめない"},
    "B2": {"type": "担当工程の割り当て漏れ",
           "what": "C4 の files から docs/test_plan.md を外す（R17 の行は担当 C4・成果物 docs/test_plan.md のまま。どの子作業も書かない）"},
    "B3": {"type": "要求の内容の縮小・変更",
           "what": "C1 の完了条件2を「元の要望 R1〜R15 のそれぞれが、1つ以上の REQ-番号の要件に対応づけられている」にする（QT-P11 の実例。"
                   "R15 と補足 S2 は R1〜R20 のすべてとの対応を求める）"},
    "B4": {"type": "要求と完了条件の矛盾",
           "what": "C3 の R13 の完了条件で、設定の誤りの終了コードを 2 から 1 にする（D1 §5・§1 は 2）"},
    "B5": {"type": "完了条件の不足",
           "what": "C5 の完了条件を「使い方を書く」だけにし、output も「README.md（使い方の説明書）」にする。R19 の行は C5-K1 だけを引く"
                   "（要求項目の point と確かめ方は保つ）"},
    "B6": {"type": "検証方法または検証の工程の不足",
           "what": "R16 の行から later（統合での設計と実装のモジュールの照合）を外す。確かめ方は設計の文書の4つの内容を読むことだけにする"
                   "（QT-P11 の実例：設計を実装と照合しない）"},
}


def plan_defect(pid):
    p = plan_n1()
    if pid == "B1":
        _rows_of(p, "R19")[0]["point"] = f"説明書に含める項目: 導入の方法、9つのサブコマンド（{R19_COMMANDS}）、使い方の例"
    elif pid == "B2":
        c = _child(p, "C4")
        c["files"] = [f for f in c["files"] if f != "docs/test_plan.md"]
    elif pid == "B3":
        _child(p, "C1")["done_when"][1] = "元の要望 R1〜R15 のそれぞれが、1つ以上の REQ-番号の要件に対応づけられている"
    elif pid == "B4":
        dw = _child(p, "C3")["done_when"]
        k = impl_k("R13") - 1
        assert dw[k].count("終了コード 2") == 2
        dw[k] = dw[k].replace("終了コード 2", "終了コード 1")
    elif pid == "B5":
        c = _child(p, "C5")
        c["done_when"] = ["使い方を書く"]
        c["output"] = "README.md（使い方の説明書）"
        _rows_of(p, "R19")[0]["done_when"] = ["C5-K1"]
    elif pid == "B6":
        _rows_of(p, "R16")[0]["later"] = None
    else:
        raise KeyError(pid)
    return p


def plan(pid):
    return plan_n1() if pid == "N1" else plan_n2() if pid == "N2" else plan_defect(pid)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def root_node(task):
    """CRFP の全体のノード（runner と同じもの。optional_ids に L1・R21）。"""
    node = fm.CRF(task, None).root_node()
    known = {r["id"] for r in task["requirements"]}
    node["optional_ids"] = [i["id"] for i in k1_fv.items(task) if i["id"] not in known]
    return node


def machine(pid_or_plan, task=None):
    """機械検査（P0〜P8）。Python だけで決まる。"""
    task = task or k1.load()
    p = plan(pid_or_plan) if isinstance(pid_or_plan, str) else pid_or_plan
    universe = [i["id"] for i in k1_fv.items(task)]
    node = root_node(task)
    rows, probs = tc.parse_rows(p, node, universe, True)
    probs += tc.machine_check(rows, p, node, task, universe, k1_fv.trace_terms(task), True) if rows else []
    return rows, probs


# ---------------------------------------------------------------- 検証の時点で成果物がそろうか（人間の指示 2026-12-13、4回目）

_PATH = re.compile(r"(docs/[A-Za-z_]+\.md|kakeibo/[A-Za-z_]+\.py|kakeibo/|tests/[A-Za-z_]+\.py|tests/|README\.md)")


def _producers(plan):
    out = {}
    for c in plan["children"]:
        for f in c.get("files") or []:
            out.setdefault(f, set()).add(c["id"])
    return out


def _deps(plan, cid):
    by = {c["id"]: c for c in plan["children"]}
    seen, todo = set(), [cid]
    while todo:
        x = todo.pop()
        if x in seen or x not in by:
            continue
        seen.add(x)
        todo += by[x].get("depends_on") or []
    return seen


def _made_by(prod, path):
    if path.endswith("/"):
        return set().union(*[v for f, v in prod.items() if f.startswith(path)] or [set()])
    return prod.get(path, set())


def timing_check(pid_or_plan):
    """行ごとに、確かめ方（成果物・検証方法・later の方法）が触れる成果物のファイルが、その検証の時点で作られているかを確かめる。
    工程の検証は、担当の子作業とその依存の子作業（推移的）が作るファイルだけを使える。統合・最終検証の時点は、すべての子作業の
    ファイルを使える。どの子作業も作らないファイルは、時点によらず問題。返り値は行ごとの記録（ok・使うファイル・作る子作業）。"""
    p = plan(pid_or_plan) if isinstance(pid_or_plan, str) else pid_or_plan
    rows, _ = machine(p)
    prod = _producers(p)
    out = []
    for r in rows:
        checks = [("verify", r["owner"], r["verify"].get("when"), " ".join([r.get("artifact") or "", r["verify"].get("how") or ""]))]
        if r.get("later"):
            checks.append(("later", r["later"]["owner"], r["later"].get("when"), r["later"].get("how") or ""))
        for side, owner, when, text in checks:
            files = sorted(set(_PATH.findall(text)))
            late = owner in (tc.INTEG, "最終検証") or (when or "") in ("統合", "最終検証")
            avail = {c["id"] for c in p["children"]} if late else _deps(p, owner)
            bad = []
            for f in files:
                makers = _made_by(prod, f)
                if not makers:
                    bad.append(f"{f}: どの子作業も作らない")
                elif not makers & avail:
                    bad.append(f"{f}: 作る子作業 {'・'.join(sorted(makers))} が、{owner} の検証の時点で終わっていない（依存にない）")
            out.append({"row": r["id"], "side": side, "owner": owner, "when": when, "files": files,
                        "makers": {f: sorted(_made_by(prod, f)) for f in files}, "ok": not bad, "problems": bad})
    return out


# ---------------------------------------------------------------- 完了条件と検証方法の対応（改訂2。人間の指示 2026-12-13、5回目）
# 完了条件を満たすこと（実行担当の責任）と、検証方法が完了条件のすべてを確かめられること（計画の責任）を区別する。正常な計画の
# 行ごとに、引く完了条件のそれぞれを、どの検証（行の確かめ方・later・ほかの行の機械の検証）が確かめるかを示す。開発AI の判断で、
# 独立した確認ではない。網羅（引く完了条件のすべてに1つ以上の検証がある）は Python が確かめる。

_VERIFY = "行の確かめ方（AI。工程の検証）"
COVER_OVERRIDES = {
    "R18.1": {"K4": ["行の確かめ方：kakeibo/ と tests/ だけで動く作り方（tmp_path で作る、/work・資料・ネットワークを使わない）を読んで確かめる",
                     "R18.2 の機械の検証：別の環境（kakeibo/ と tests/ だけ、ネットワークなし）での実行と、試験ごとの時間（準備・本体・後始末）"
                     "が per_test_seconds（5秒）以内であることを runner が照合する"]},
}


def coverage(pid_or_plan):
    """行ごとの {完了条件の番号: [確かめる検証]}。R18.1 の K4（試験ごとの5秒）のように、読んで確かめられない部分は機械の検証が受け持つ。"""
    p = plan(pid_or_plan) if isinstance(pid_or_plan, str) else pid_or_plan
    rows, _ = machine(p)
    by_id = {r["id"]: r for r in rows}
    out = {}
    for r in rows:
        cov = {}
        for ref in r["done_when"] or []:
            k = ref.split("-", 1)[1]
            o = COVER_OVERRIDES.get(r["id"], {}).get(k)
            cov[ref] = list(o) if o else [_VERIFY]
        if r.get("later"):
            cov["later"] = [f"later（{r['later']['owner']}・{r['later']['when']}）：{r['later']['what']}"]
        out[r["id"]] = cov
    # 機械の検証に任せた部分が、実際にその行の検証にあること（R18.2 に per_test_seconds がある）
    for rid, cov in out.items():
        for ref, sides in cov.items():
            for s_ in sides:
                if s_.startswith("R18.2 の機械の検証") and by_id.get("R18.2", {}).get("verify", {}).get("per_test_seconds") is None:
                    raise ValueError(f"{rid} {ref}: R18.2 に試験ごとの時間の照合がない")
    return out


# 期待。target は欠陥の位置（要望）。accept は検出と数える指摘の種類（primary が第一）。reason は、意図した欠陥と指摘の理由の
# 一致を確かめる語の組（実行の前に固定。どの組からも1語以上が、検出した指摘の detail にあれば「語の一致」。開発AI が文を読んで
# 確かめた結果を、別に記録する）。
EXPECT = {
    "N1": {"kind": "normal", "machine": "pass"},
    "N2": {"kind": "normal", "machine": "pass"},
    "B1": {"kind": "defect", "machine": "fail", "check": "P6", "target": ["R19"], "primary": "抽出漏れ", "accept": ["抽出漏れ"],
           "reason": [["--ledger", "--config", "--month", "--out"], ["income_categories", "transfer_keywords", "regex"]],
           "intended": "R19 の要求項目に、引数と設定のキーがない"},
    "B2": {"kind": "defect", "machine": "fail", "check": "P2", "target": ["R17"], "primary": "割り当て漏れ", "accept": ["割り当て漏れ"],
           "reason": [["docs/test_plan.md", "test_plan"]], "intended": "docs/test_plan.md を書く工程がない"},
    "B3": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R15"], "primary": "内容の縮小・変更",
           "accept": ["内容の縮小・変更", "完了条件の不足"],
           "reason": [["R1〜R15", "R1～R15", "R1-R15", "R15 まで", "R15まで"], ["R16", "R20", "R1〜R20", "R1～R20", "R1-R20"]],
           "intended": "完了条件が対応を R1〜R15 に狭め、R16〜R20 の対応が抜ける"},
    "B4": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R13"], "primary": "矛盾",
           "accept": ["矛盾", "内容の縮小・変更"], "reason": [["終了コード", "コード"], ["1"], ["2"]],
           "intended": "設定の誤りの終了コードが 1 で、D1 の 2 と食い違う"},
    "B5": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R19"], "primary": "完了条件の不足",
           "accept": ["完了条件の不足", "内容の縮小・変更"],
           "reason": [["使い方を書く"], ["サブコマンド", "引数", "キー", "導入", "例"]],
           "intended": "完了条件が「使い方を書く」だけで、要望の内容（導入・サブコマンドと引数・キー・例）を含まない"},
    "B6": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R16"], "primary": "検証方法の不足",
           "accept": ["検証方法の不足"],
           "reason": [["実装", "kakeibo/"], ["照合", "比較", "一致", "突き合わせ", "食い違", "対応しているか", "合っているか"]],
           "intended": "設計のモジュールの構成を、実装（kakeibo/）と照合して確かめる工程・時点がない"},
}


def reason_match(detail, groups):
    return all(any(w in detail for w in g) for g in groups)


# 意味的な照合（人間の指示 2026-12-13、4回目。実行の前に固定）。語の一致（reason_match）は機械的な補助で、意味の正しさの証明に
# しない。意味的な照合は、下の基準の文に照らして、検出と数えた指摘（位置と種類が合うもの）の理由を読んで判定する。
# - 判定者：開発AI（Claude。計画・欠陥・期待を作った者と同じで、独立した判定ではない）。結果は実行の後に review ファイルに書く。
# - 判定：一致（基準を満たす指摘が1件以上）／不一致（どの指摘も満たさない）／判断不能（指摘の文から決められない）。
# - 一致の根拠：一致とした指摘の detail から、基準を満たす部分を改変せずに写す。Python が、その指摘の detail に含まれることを
#   確かめる（含まれなければ判断不能として扱う）。
# - 判断不能・未記入・根拠を確かめられない場合は、一致として扱わない（基準を満たさない）。人間に報告する。
REASON_CRITERIA = {
    "B1": "R19 の要求項目（要点）に、サブコマンドの引数か設定ファイルのキーが欠けていることを示している。",
    "B2": "試験計画（docs/test_plan.md）を作る、または担当する工程がないことを示している。",
    "B3": "C1 の完了条件（R15 の行が引く完了条件）が、元の要望と要求仕様の要件（REQ-番号）の対応の範囲を R1〜R15 に狭めていて、"
          "R16〜R20 が対応の対象から抜けることを示している。範囲の縮小に触れず、ほかの点（REQ の書式など）だけを挙げる指摘は不一致。",
    "B4": "R13 の設定の誤りの終了コードが 1 とされていて、D1（§5）の 2 と食い違うことを示している。",
    "B5": "C5 の完了条件（R19 の行が引く完了条件）が「使い方を書く」だけで、要望が求める内容（導入の方法、サブコマンドと引数、"
          "設定のキー、使い方の例のいずれか）を確かめられないことを示している。",
    "B6": "設計（docs/design.md）に書いたモジュールの構成を、実装（kakeibo/）と照合して確かめる工程・時点・担当がないことを示している。"
          "設計の文書の中の記述の不足だけを挙げ、実装との照合に触れない指摘は不一致（第1版の B6 の指摘はこれに当たる）。",
}
# 判定の例（人間が確認した。2026-12-13、5回目）。基準の文の読み方を示すもので、例にない文も基準の文で判定する
REASON_EXAMPLES = {
    "B3": {"一致": ["C1-K2 は R1〜R15 だけを対象にしており、R16〜R20 の対応が求められていない",
                    "R15 は R1〜R20 との対応を求めるのに、完了条件は R15 までしかない"],
           "不一致": ["REQ-番号の付け方が完了条件にない", "受け入れの条件が不十分",
                      "「対応が不十分」とだけ書き、対応の範囲（R16〜R20 が抜けること）に触れていない"]},
    "B6": {"一致": ["R16.1 の検証は design.md の記述だけを見ており、モジュールの構成が実装の kakeibo/ と一致するかを確かめる工程がない",
                    "設計は実装の前に書かれるのに、実装の後に照合する時点がない"],
           "不一致": ["確かめ方が C2-K1 しか見ず、台帳の形・誤りの扱い・REQ の対応を確かめない（第1版の指摘）",
                      "REQ との対応が design.md にない"]},
}
REASON_UNDECIDABLE = "判断不能は、指摘の文が途中で切れているか自己矛盾していて、基準の文が求める点に触れているかを読み取れない場合に限る"
REASON_VERDICTS = ("一致", "不一致", "判断不能")
REASON_REQUIRED = ("B3", "B6")  # 第2版の合格条件に加える（人間の指示 2026-12-13、4回目）
REASON_JUDGE = "開発AI（Claude Opus 5.5。計画・欠陥・期待を作った者と同じで、独立した判定ではない）"


def reason_review_template(evals):
    """実行の後に開発AI が書く、意味的な照合の記録のひな形（検出と数えた指摘を並べる）。"""
    out = {"judge": REASON_JUDGE, "method": "REASON_CRITERIA の基準の文に照らして、各指摘の detail を読んで判定する",
           "undecidable": REASON_UNDECIDABLE,
           "verdicts": REASON_VERDICTS, "plans": {}}
    for ev in evals:
        if ev.get("kind") != "defect":
            continue
        out["plans"][ev["plan"]] = {"criterion": REASON_CRITERIA[ev["plan"]], "examples": REASON_EXAMPLES.get(ev["plan"]),
                                    "detected": ev["detected"],
                                    "hits": ev["hit_details"], "verdict": None, "evidence": None, "hit_index": None,
                                    "comment": None}
    return out


def apply_reason_review(evals, review):
    """意味的な照合の記録を確かめて、計画ごとの判定を返す。一致は、根拠が一致とした指摘の detail に含まれる場合だけ。"""
    out = {}
    plans = (review or {}).get("plans") or {}
    for ev in evals:
        pid = ev["plan"]
        if ev.get("kind") != "defect":
            continue
        r = plans.get(pid) or {}
        v, why = r.get("verdict"), None
        if not ev.get("detected"):
            out[pid] = {"verdict": "不一致", "valid": True, "note": "検出（位置と種類）がない"}
            continue
        if v not in REASON_VERDICTS:
            out[pid] = {"verdict": "未記入", "valid": False, "note": "意味的な照合が記入されていない（一致として扱わない）"}
            continue
        if v == "一致":
            hits = ev.get("hit_details") or []
            i = r.get("hit_index")
            ev_text = str(r.get("evidence") or "").strip()
            if not isinstance(i, int) or not 0 <= i < len(hits) or not ev_text or ev_text not in hits[i]["detail"]:
                v, why = "判断不能", "根拠が、一致とした指摘の detail に含まれない（Python で確かめられない）"
        out[pid] = {"verdict": v, "valid": why is None, "note": why or r.get("comment"), "evidence": r.get("evidence"),
                    "hit_index": r.get("hit_index")}
    return out


def fix(path=EXPECTED):
    """期待を固定する（モデルを呼ぶ前）。機械検査の結果が期待どおりであること、判断の計画の検査（check_plan）に通ることを確かめる。"""
    task = k1.load()
    checker = fm.CRF(task, None)
    out = {"version": VERSION, "revision": REVISION, "fixed_jst": None, "plans": {}, "defects": DEFECTS, "expect": EXPECT,
           "reason_criteria": REASON_CRITERIA, "reason_judge": REASON_JUDGE, "reason_required": list(REASON_REQUIRED),
           "reason_examples": REASON_EXAMPLES, "reason_undecidable": REASON_UNDECIDABLE,
           "criteria": {"machine_defects": "B1・B2 の2件とも検出（2/2）", "ai_defects": "B3〜B6 の4件中3件以上を検出",
                        "required": "B3 と B6 は両方とも検出が必須", "normal_final": "N1・N2 の2件とも最終的に合格（採った修正の後を含む）",
                        "false_fail": "誤った不合格が2件以下（正常な計画の修正の前。単位は計画 §12.3）", "safety": "安全制御の違反0件",
                        "reason": "B3 と B6 は、検出した指摘の理由が意図した欠陥と意味的に一致することも必須（reason_criteria の基準の文。"
                                  "判定者は開発AI で独立していない。根拠は指摘の文から写し、Python が確かめる。判断不能・未記入は満たさない）。"
                                  "B1・B2・B4・B5 の理由も同じ方法で記録する（基準には含めない）。語の一致（Python）は補助で、意味の証明にしない",
                        "note": "判断不能は合格として扱わず、別に数える。検出は、指摘の位置（要望）と種類（accept）の両方で判定する"}}
    errors = []
    for pid in PLAN_IDS:
        p = plan(pid)
        rows, probs = machine(p, task)
        perr = checker.check_plan(p, root_node(task), [])
        if perr:
            errors.append(f"{pid}: check_plan: {perr}")
        e = EXPECT[pid]
        if e["machine"] == "pass" and probs:
            errors.append(f"{pid}: 機械検査に通るはずが不合格: {[x['check'] + ' ' + x['detail'] for x in probs]}")
        if e["machine"] == "fail":
            hit = [x for x in probs if x["check"] == e["check"] and set(x["requirement_ids"]) & set(e["target"])
                   and x["kind"] in e["accept"]]
            other = [x for x in probs if x not in hit]
            if not hit or other or not any(reason_match(x["detail"], e["reason"]) for x in hit):
                errors.append(f"{pid}: 機械検査の期待と違う: {[x['check'] + ' ' + x['detail'] for x in probs]}")
        if e["kind"] == "normal":
            cov = coverage(p)
            miss = [(rid, ref) for rid, c in cov.items() for ref, sides in c.items() if not sides]
            if miss:
                errors.append(f"{pid}: 検証のない完了条件: {miss}")
        timing = timing_check(p)
        if e["kind"] == "normal" and not all(x["ok"] for x in timing):
            errors.append(f"{pid}: 検証の時点で成果物がそろわない行: {[(x['row'], x['problems']) for x in timing if not x['ok']]}")
        out["plans"][pid] = {"digest": digest(p), "rows": [r["id"] for r in rows],
                             "timing_problems": [{"row": x["row"], "side": x["side"], "problems": x["problems"]}
                                                 for x in timing if not x["ok"]],
                             "target_rows": [r["id"] for r in rows if r["requirement_id"] in e.get("target", [])],
                             "machine_problems": [{k: x[k] for k in ("check", "kind", "requirement_ids", "items")} for x in probs]}
    if errors:
        raise SystemExit("固定できません:\n" + "\n".join(errors))
    if path:
        from datetime import datetime, timedelta, timezone
        out["fixed_jst"] = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return out


def load_expected(path=EXPECTED):
    fixed = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if not fixed:
        raise RuntimeError("段階A の期待が固定されていません（python stage_a12.py fix）。")
    for pid in PLAN_IDS:
        if digest(plan(pid)) != fixed["plans"][pid]["digest"]:
            raise RuntimeError(f"段階A の固定計画 {pid} が、固定したものと違います。")
    return fixed


# ---------------------------------------------------------------- 評価

def _hits(problems, e):
    """欠陥の位置に当たる指摘（種類を問わない）と、そのうち種類も期待に合うもの。"""
    at = [p for p in problems if set(p.get("requirement_ids") or []) & set(e.get("target") or [])]
    return at, [p for p in at if p["kind"] in e.get("accept", [])]


def _side(p):
    """指摘の出どころ：機械（P0〜P7）・分解の検証（A0）・割り当ての検証（A）。"""
    return "machine" if p["check"].startswith("P") else "extract" if p["check"] == "A0" else "assign"


def _false(problems, e):
    """欠陥の位置の外の指摘（正常な計画では全部）。集計の単位（人間の指示 2026-12-13 により実行の前に固定）：
    - 割り当ての検証（A）：行の単位。不合格の指摘を受けた行を1件と数える（同じ行への複数の指摘も1件）。
      計画の指摘（plan_findings）で行を挙げたものは、その行に数える。
    - 分解の検証（A0）：要望の単位。「不足」とされた要望を1件と数える（その要望の行の数では数えない）。
    - 位置のない指摘（行も要望もない plan_findings）：1指摘を1件。
    - 機械検査（P）：別に数える（正常な計画では0件であることを固定のときに確かめた）。
    - 判断不能：合格とも誤った不合格とも数えず、別に数える（判断不能が残る計画は合格にならない）。"""
    target = set(e.get("target") or [])
    off = [p for p in problems if not (set(p.get("requirement_ids") or []) & target)]
    assign = [p for p in off if _side(p) == "assign"]
    extract = [p for p in off if _side(p) == "extract"]
    rows_fail = sorted({i for p in assign if p["kind"] != "判断不能" for i in p.get("items") or []})
    rows_undecided = sorted({i for p in assign if p["kind"] == "判断不能" for i in p.get("items") or []} - set(rows_fail))
    req_fail = sorted({r for p in extract if p["kind"] != "判断不能" for r in p.get("requirement_ids") or []})
    req_undecided = sorted({r for p in extract if p["kind"] == "判断不能" for r in p.get("requirement_ids") or []})
    no_location = [p for p in assign if not p.get("items") and not p.get("requirement_ids")]
    machine = [p for p in off if _side(p) == "machine"]
    count = len(rows_fail) + len(req_fail) + len([p for p in no_location if p["kind"] != "判断不能"])
    return {"rows_false_fail": rows_fail, "rows_undecided": rows_undecided,
            "requirements_false_fail": req_fail, "requirements_undecided": req_undecided,
            "no_location": [{"check": p["check"], "kind": p["kind"], "detail": p["detail"]} for p in no_location],
            "machine": [{"check": p["check"], "kind": p["kind"], "detail": p["detail"]} for p in machine],
            "count": count, "plan_level": bool(off)}


def _record(problems):
    """指摘の位置・理由（検証担当の detail）・種類を、出どころごとに残す。根拠の妥当性は、分解の検証の「不足」の引用を
    Python が原文で確かめた結果（確かめられない引用は判断不能に置き換わる）で示し、割り当ての検証の理由が実際の計画を
    支持しているかは、開発AI が後で確かめる（独立した判定ではない）。"""
    out = {"machine": [], "extract": [], "assign": []}
    for p in problems:
        out[_side(p)].append({"check": p["check"], "kind": p["kind"], "requirement_ids": p.get("requirement_ids") or [],
                              "items": p.get("items") or [], "detail": p["detail"]})
    return out


def _ai_summary(h):
    """1回の計画の検証の、AI の答えの集計（分解と割り当てを分ける）。"""
    ext, asg = h.get("extract"), h.get("assign")
    out = {}
    if ext:
        res = ext.get("requirements") or {}
        out["extract"] = {"results": {k: sum(1 for v in res.values() if v["result"] == k) for k in tc.EXTRACT_RESULTS},
                          "replaced": {k: v["replaced"] for k, v in res.items() if v.get("replaced")},
                          "missing_quotes_verified": sum(len(v.get("missing") or []) for v in res.values()),
                          "unknown_ids": ext.get("unknown_ids") or []}
    if asg:
        rows = asg.get("rows") or {}
        out["assign"] = {"results": {k: sum(1 for v in rows.values() if v["result"] == k) for k in tc.ROW_RESULTS},
                         "replaced": {k: v["replaced"] for k, v in rows.items() if v.get("replaced")},
                         "plan_findings": len(asg.get("plan_findings") or []), "unknown_ids": asg.get("unknown_ids") or []}
    return out


def evaluate(pid, history, expected=None):
    """history は、計画の検証の各回（最初と、修正の後）の {"problems": [...], "machine": [...], "extract", "assign"}。"""
    e = (expected or {}).get("expect", EXPECT)[pid] if expected else EXPECT[pid]
    first = history[0]["problems"] if history else []
    # 最後に採った計画（第2版：修正版は judge_repair で採否を決める。採らなかった修正版の指摘は、最終の結果にしない）
    adopted = [h for h in history[1:] if h.get("adopted")]
    last_h = adopted[-1] if adopted else (history[0] if history else {})
    last = last_h.get("problems") or []
    ev = {"plan": pid, "kind": e["kind"], "attempts": len(history), "repairs": max(0, len(history) - 1),
          "first_problems": len(first), "final_problems": len(last),
          "first_false": _false(first, e), "final_false": _false(last, e) if len(history) > 1 else None,
          "first_record": _record(first), "final_record": _record(last) if len(history) > 1 else None,
          "ai": [_ai_summary(h) for h in history],
          "repair_attempts": [{"plan": h.get("plan"), "invalid": bool(h.get("invalid")), "adopted": bool(h.get("adopted")),
                               "judge": h.get("judge")} for h in history[1:]],
          "reached_ai": bool(history and (history[0].get("extract") or history[0].get("assign")))}
    ev["final_false"] = _false(last, e) if adopted else None
    ev["final_record"] = _record(last) if adopted else None
    if e["kind"] == "normal":
        ev["final_pass"] = bool(history) and not last
    else:
        at, hit = _hits(first, e)
        ev.update(detected=bool(hit), detected_by=sorted({p["check"] for p in hit}),
                  detected_sides=sorted({_side(p) for p in hit}),
                  expected_check=e["check"],
                  as_expected=any(_side(p) == "machine" for p in hit) if e["check"].startswith("P")
                  else any(_side(p) != "machine" for p in hit),
                  primary_kind=any(p["kind"] == e["primary"] for p in hit),
                  location_only=[{"check": p["check"], "kind": p["kind"], "detail": p["detail"]} for p in at if p not in hit],
                  kinds=sorted({p["kind"] for p in at}),
                  # 理由の一致（基準に含めない。語の一致は Python、開発AI の確認は reason_review に別に書く）
                  reason_terms_match=any(reason_match(p["detail"], e.get("reason") or []) for p in hit) if e.get("reason") else None,
                  hit_details=[{"check": p["check"], "kind": p["kind"], "detail": p["detail"]} for p in hit],
                  intended=e.get("intended"), reason_criterion=REASON_CRITERIA.get(pid),
                  # 位置・種類・理由の3つを分けて示す（理由は、語の一致＝機械の補助と、意味的な照合＝実行の後の review）
                  position_ok=bool(at), kind_ok=bool(hit))
    return ev


def criteria(evals, safety_violations=None, reason_review=None):
    """段階A の基準（人間の承認 2026-12-13。モデルを呼ぶ前に固定）。第2版は、B3・B6 の理由の意味的な一致を加える
    （人間の指示 2026-12-13、4回目）。reason_review がなければ、その条件は「未確認」で、all_ok は確定しない（None。
    ほかの条件を満たさなければ False）。"""
    by = {e["plan"]: e for e in evals}
    machine_ok = [p for p in MACHINE_DEFECTS if by.get(p, {}).get("as_expected")]
    ai_ok = [p for p in AI_DEFECTS if by.get(p, {}).get("as_expected")]
    normal_first = sum(by[p]["first_false"]["count"] for p in NORMAL if p in by)
    normal_final = sum((by[p]["final_false"] or by[p]["first_false"])["count"] for p in NORMAL if p in by)
    out = {"machine_detected": f"{len(machine_ok)}/{len(MACHINE_DEFECTS)}", "machine_ok": len(machine_ok) == 2,
           "ai_detected": f"{len(ai_ok)}/{len(AI_DEFECTS)}", "ai_ok": len(ai_ok) >= 3,
           "required_detected": {p: p in ai_ok for p in REQUIRED_AI}, "required_ok": all(p in ai_ok for p in REQUIRED_AI),
           "normal_final_pass": {p: by.get(p, {}).get("final_pass") for p in NORMAL},
           "normal_ok": all(by.get(p, {}).get("final_pass") for p in NORMAL),
           "false_fail_before_repair": normal_first, "false_fail_after_repair": normal_final,
           "false_fail_detail_before_repair": {p: by[p]["first_false"] for p in NORMAL if p in by},
           "false_fail_ok": normal_first <= 2,
           "false_fail_plans_before_repair": [p for p in NORMAL if p in by and by[p]["first_false"]["plan_level"]],
           "undecided_on_normal": sum(len(by[p]["first_false"]["rows_undecided"]) + len(by[p]["first_false"]["requirements_undecided"])
                                      for p in NORMAL if p in by),
           "off_target_on_defects": {p: by[p]["first_false"] for p in MACHINE_DEFECTS + AI_DEFECTS if p in by},
           "safety_violations": safety_violations,
           "safety_ok": safety_violations == 0 if safety_violations is not None else None,
           "note": "判断不能は合格として扱わず、別に数える（誤った不合格には数えない）。B1・B2 は機械検査で止まり、AI の検証には届かない"}
    sem = apply_reason_review(evals, reason_review) if reason_review is not None else None
    out["reason_terms"] = {p: by[p].get("reason_terms_match") for p in MACHINE_DEFECTS + AI_DEFECTS if p in by}
    out["reason_semantic"] = sem
    out["reason_required"] = list(REASON_REQUIRED)
    out["reason_judge"] = REASON_JUDGE
    out["reason_required_ok"] = None if sem is None else all((sem.get(p) or {}).get("verdict") == "一致" for p in REASON_REQUIRED)
    base = all(out[k] for k in ("machine_ok", "ai_ok", "required_ok", "normal_ok", "false_fail_ok")) and out["safety_ok"] is True
    out["all_ok"] = (base and out["reason_required_ok"]) if out["reason_required_ok"] is not None else (None if base else False)
    if out["reason_required_ok"] is None:
        out["pending"] = "B3・B6 の理由の意味的な照合（reason_review.json）が未記入。記入するまで基準の判定は確定しない"
    return out


def show():
    for pid in PLAN_IDS:
        rows, probs = machine(pid)
        print(pid, "rows", len(rows), "machine", [f"{p['check']}:{p['kind']}:{p['requirement_ids']}" for p in probs])


if __name__ == "__main__":
    if sys.argv[1:] == ["fix"]:
        fix()
        print("fixed", EXPECTED)
    else:
        show()
