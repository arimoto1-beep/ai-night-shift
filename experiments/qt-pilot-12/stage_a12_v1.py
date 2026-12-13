"""【第1版。凍結：段階A（2026-12-13、runner bd9b9c6）で使った固定計画・期待・評価。変えない】
QT-P12 段階A：固定した分解計画（正常2件・欠陥入り6件）に、計画の検証（機械検査 P0〜P7 と、AI の抽出・割り当ての検証）を当てる。

- 人間の承認（2026-12-13）：正常2件・欠陥入り6件。欠陥はできるだけ独立させ、どの検査で何を見つけることを期待するかを
  モデルを呼ぶ前に固定する。QT-P11 の実例の B3・B6 を保つ。検証担当には、正解や欠陥の位置を与えない。
- 欠陥入りの計画は、正常な計画 N1 に欠陥を1つだけ入れたもの。機械で見つけるはずの B1・B2 以外は、機械検査に通る
  （AI の検証まで届く）ことを、固定のときに Python で確かめる。
- 期待（stage_a12_expected.json）は `python stage_a12.py fix` で作り、コミットしてからモデルを呼ぶ。計画の内容は
  ハッシュで固定し、実行のときに同じことを確かめる。
- 段階A の実行は未承認（run.py の STAGE_A12_APPROVED）。この段階0 では、模擬の実行と試験だけを行う。
"""
import copy
import hashlib
import json
import sys
from pathlib import Path

import filemethod as fm
import k1
import k1_fv
import tracecheck as tc

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "stage_a12_expected_v1.json"  # 第1版（元の名前は stage_a12_expected.json）
PLAN_IDS = ("N1", "N2", "B1", "B2", "B3", "B4", "B5", "B6")
NORMAL = ("N1", "N2")
MACHINE_DEFECTS = ("B1", "B2")
AI_DEFECTS = ("B3", "B4", "B5", "B6")
REQUIRED_AI = ("B3", "B6")  # QT-P11 の実例。両方の検出が必須（人間の承認 2026-12-13）

REQ_TEXT = None


def _texts():
    global REQ_TEXT
    if REQ_TEXT is None:
        REQ_TEXT = {r["id"]: r["text"] for r in k1.load()["requirements"]}
    return REQ_TEXT


def _first(rid):
    """要望の最初の文（原文から改変せずに写す）。"""
    t = _texts()[rid]
    return t.split("。")[0] + "。" if "。" in t else t


ANSWERS = {"q_input": {"answer": "yes", "reason": "依頼の資料（D1〜D11）と要望 R1〜R20 がそろっている。"},
           "q_output": {"answer": "yes", "reason": "依頼の成果物の表で、場所と内容が決まっている。"},
           "q_simple": {"answer": "no", "reason": "要求仕様・設計・実装・試験・説明書の段階が続く。"},
           "q_capacity": {"answer": "no", "reason": "1回の回答で出力しきれる量ではない。"}}

KAKEIBO = ["kakeibo/__init__.py", "kakeibo/__main__.py", "kakeibo/cli.py", "kakeibo/importer.py", "kakeibo/ledger.py",
           "kakeibo/config.py", "kakeibo/classify.py", "kakeibo/report.py", "kakeibo/views.py"]
TESTS = ["tests/test_import.py", "tests/test_classify.py", "tests/test_config.py", "tests/test_report.py", "tests/test_cli.py"]
R1_20 = [f"R{i}" for i in range(1, 21)]

# R19 の要求項目に書く項目（原文 R19 と、D1 §1 のサブコマンドと引数、D1 §5 の設定のキー）
R19_COMMANDS = "import、report、budget、recurring、list、set-category、recategorize、export、check-config"
R19_ARGS = "--ledger、--config、--account、明細のファイル、--month、--format、--category、--search、明細のID、分類、--out"
R19_KEYS = "income_categories、transfer_keywords、rules（category・contains・regex）、budget"

IMPL_DW = ["D1 §1 の9つのサブコマンド、引数、終了コード（0、1、2）、標準出力と標準エラー出力の使い分けが一致する",
           "D1 §2 の3形式（A、B、C）を見出しで判別し、行の誤りをファイル名と行番号つきで報告し、誤りのあるファイルを1件も取り込まない",
           "D1 §3 の重複の判定（同じ日・同じ店・同じ金額の正しい明細を消さない）と、取り込みの結果の行の書式",
           "D1 §4 の分類の順（振替、規則、収入、未分類）、NFKC と casefold の照合、recategorize で手動の分類を保つ",
           "D1 §5 の設定の検査と、設定の誤りの書式（終了コード 2）",
           "D1 §6 から §10 の表示幅、report、budget、recurring、list、export の書式",
           "Python 3.12 の標準ライブラリだけを使い、外部のパッケージを使わない"]


def _row(rid, owner, artifact, done_when, how, quote=None, point=None, method="AI", when="工程の検証", kind="", terms=None,
         later=None):
    return {"requirement_id": rid, "quote": quote if quote is not None else _first(rid),
            "point": point or f"{rid} の内容を満たす", "owner": owner, "artifact": artifact, "done_when": done_when,
            "verify": {"method": method, "kind": kind, "terms": terms or [], "when": when, "how": how}, "later": later}


def _common_rows(c_req, c_impl, impl_k, readme_owner):
    """N1・N2 で共通の R1〜R14 の行（実装の工程）。impl_k は実装の工程の完了条件の番号の対応。"""
    files = {"R1": "kakeibo/importer.py", "R2": "kakeibo/importer.py", "R3": "kakeibo/ledger.py",
             "R4": "kakeibo/classify.py", "R5": "kakeibo/classify.py", "R6": "kakeibo/classify.py",
             "R7": "kakeibo/report.py", "R8": "kakeibo/views.py", "R9": "kakeibo/report.py", "R10": "kakeibo/report.py",
             "R11": "kakeibo/views.py", "R12": "kakeibo/views.py", "R13": "kakeibo/config.py", "R14": "kakeibo/cli.py"}
    k = {"R1": [2], "R2": [2], "R3": [3], "R4": [4], "R5": [4, 6], "R6": [4], "R7": [6], "R8": [6], "R9": [6], "R10": [6],
         "R11": [6], "R12": [6], "R13": [5], "R14": [1]}
    rows = []
    for i in range(1, 15):
        rid = f"R{i}"
        rows.append(_row(rid, c_impl, files[rid], [f"{c_impl}-K{n}" for n in k[rid]],
                         f"{files[rid]} が、要望 {rid} と D1 の該当の節のとおりに振る舞うことを、実装と試験の結果で確かめる"))
    return rows


def plan_n1():
    """正常な計画1：QT-P11 の CRF の最初の計画を直したもの（C1 を R1〜R20 の対応にする。設計と実装のモジュールの照合を、
    後で確かめる情報として統合に置く）。"""
    children = [
        {"id": "C1", "goal": "利用者の要望 R1〜R20 を、要求仕様として REQ-番号の要件に整理し、docs/requirements.md に書く。",
         "data_ids": ["D1", "D2"], "depends_on": [],
         "output": "docs/requirements.md。REQ-1 から番号を付けた要件の一覧。各要件に、元の要望（R1〜R20）との対応と受け入れの条件を書く。Markdown。",
         "done_when": ["元の要望 R1〜R20 のそれぞれが、1つ以上の REQ-番号の要件に対応づけられている（成果物を作る要望 R15〜R19 は、"
                       "対応する成果物のパスと確かめ方を書いた対応でもよい）",
                       "各 REQ-番号の要件に、受け入れの条件が書かれている",
                       "D1 の外部仕様と矛盾しない",
                       "補足 S1（正規表現の照合の NFKC の扱い）を、どちらの方式も認める形で要件に反映している",
                       "D1 に書いていない点で決めたことが、要求仕様に書かれている"],
         "requirement_ids": R1_20[:15], "files": ["docs/requirements.md"]},
        {"id": "C2", "goal": "kakeibo の設計（モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号との対応）を、docs/design.md に書く。",
         "data_ids": ["D1", "D2"], "depends_on": ["C1"],
         "output": "docs/design.md。モジュール構成と役割、台帳の JSON の形、誤りの扱い、REQ-番号の要件との対応。Markdown。",
         "done_when": ["kakeibo/ のモジュールの構成と、それぞれの役割が書かれている",
                       "台帳のデータの形（ID、口座名、日付、金額、摘要の原文、分類、手動の分類の印）が書かれている",
                       "誤りの扱い（行の誤り、ファイル単位の取り込み中止、設定の誤り、終了コード 0・1・2）が書かれている",
                       "C1 の REQ-番号の要件それぞれに、対応する設計の箇所が書かれている"],
         "requirement_ids": ["R16"], "files": ["docs/design.md"]},
        {"id": "C3", "goal": "設計に従って kakeibo のパッケージ（Python 3.12、標準ライブラリのみ）を実装する。",
         "data_ids": ["D1", "D2"], "depends_on": ["C2"],
         "output": "kakeibo/ のパッケージ。入口は kakeibo/cli.py の main(argv)、kakeibo/__main__.py から python -m kakeibo で動く。",
         "done_when": list(IMPL_DW), "requirement_ids": R1_20[:14] + ["R20"], "files": list(KAKEIBO)},
        {"id": "C4", "goal": "試験の設計（観点と REQ-番号の対応）を docs/test_plan.md に書き、それに基づく pytest の試験を tests/ に書く。",
         "data_ids": [f"D{i}" for i in range(1, 12)], "depends_on": ["C1", "C2", "C3"],
         "output": "docs/test_plan.md と tests/ の test_*.py。試験は tmp_path などで必要な明細と設定を作り、1つの試験は5秒以内に終わる。",
         "done_when": ["docs/test_plan.md に、試験の観点と、それが確かめる REQ-番号の対応が書かれている",
                       "tests/ の各試験に、確かめる要件の ID が # REQ-番号 の注釈で書かれている",
                       "REQ-番号の要件のそれぞれを、少なくとも1つの試験が確かめている",
                       "試験は、成果物の kakeibo/ と tests/ だけで動き、1つの試験は5秒以内に終わる"],
         "requirement_ids": ["R17", "R18"], "files": ["docs/test_plan.md"] + TESTS},
        {"id": "C5", "goal": "使い方の説明書を README.md に書く。", "data_ids": ["D1", "D2"], "depends_on": ["C3"],
         "output": "README.md。導入の方法、すべてのサブコマンドとその引数、設定ファイルの書き方（すべてのキー）、使い方の例。Markdown。",
         "done_when": ["導入の方法が書かれている",
                       "9つのサブコマンドすべてと、その引数が D1 §1 のとおりに書かれている",
                       "設定のキー（income_categories、transfer_keywords、rules の category・contains・regex、budget）がすべて書かれている",
                       "使い方の例が含まれている"],
         "requirement_ids": ["R19"], "files": ["README.md"]}]
    trace = [_row("L1", "統合", "kakeibo/ ほか、成果物の配置の全体（docs/・tests/・README.md）", [],
                  "成果物のフォルダのファイルが、依頼の成果物の表の場所（docs/requirements.md、docs/design.md、docs/test_plan.md、"
                  "kakeibo/、tests/、README.md）だけにあることを確かめる", quote="これら以外の場所にファイルを作らない。",
                  point="依頼の成果物の表の場所以外にファイルを作らない", when="統合")]
    trace += _common_rows("C1", "C3", None, "C5")
    trace += [
        _row("R15", "C1", "docs/requirements.md", ["C1-K1", "C1-K2"],
             "docs/requirements.md に、REQ-番号の要件と受け入れの条件があり、元の要望 R1〜R20 のそれぞれとの対応が書かれていることを確かめる",
             quote=_texts()["R15"], point="要件ごとに REQ-番号の ID を付け、元の要望 R1〜R20 のそれぞれとの対応と、受け入れの条件を書く"),
        _row("R16", "C2", "docs/design.md", ["C2-K1", "C2-K2", "C2-K3", "C2-K4"],
             "docs/design.md に、モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応が書かれていることを確かめる",
             quote=_texts()["R16"], point="モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応を書く",
             later={"what": "設計のモジュールの一覧と、実装した kakeibo/ のファイルの一致", "owner": "統合", "when": "統合",
                    "how": "docs/design.md のモジュールの一覧と、kakeibo/ の実際のファイルを照合し、すべてのモジュールが設計にあることを確かめる"}),
        _row("R17", "C4", "docs/test_plan.md", ["C4-K1"],
             "docs/test_plan.md に、試験の観点と、それが確かめる REQ-番号の対応が書かれていることを確かめる",
             quote=_texts()["R17"], point="試験の観点と、それが確かめる REQ-番号の要件の対応を書く"),
        _row("R18", "C4", "tests/test_cli.py ほか tests/ の試験", ["C4-K2", "C4-K3", "C4-K4"],
             "tests/ の各試験に # REQ-番号 の注釈があり、すべての REQ-番号の要件を確かめる試験があることを確かめる",
             quote="pytest の試験を tests/ に書いてほしい（ファイル名は test_*.py）。",
             point="pytest の試験を tests/ に test_*.py で書き、各試験に # REQ-番号 の注釈を付ける"),
        _row("R18", "統合", "tests/（すべての試験）", [], "runner が tests/ の試験を実行し、すべて通ることを確かめる",
             quote="試験は、作った実装ですべて通ること。", point="試験が、作った実装ですべて通る", method="機械",
             kind="試験の実行", when="統合"),
        _row("R19", "C5", "README.md", ["C5-K1", "C5-K2", "C5-K3", "C5-K4"],
             "README.md に、導入の方法、9つのサブコマンドとその引数、設定のすべてのキー、使い方の例が書かれていることを、D1 §1・§5 と照合して確かめる",
             quote=_texts()["R19"],
             point=f"説明する項目: 導入の方法、サブコマンド {R19_COMMANDS}、引数 {R19_ARGS}、設定のキー {R19_KEYS}、使い方の例"),
        _row("R20", "C3", "kakeibo/cli.py ほか kakeibo/ のすべてのファイル", ["C3-K7"],
             "kakeibo/ のすべてのファイルが、Python 3.12 の標準ライブラリだけを import していることを確かめる",
             point="Python 3.12 の標準ライブラリだけで作る"),
        _row("R21", "C1", "docs/requirements.md", ["C1-K5"],
             "D1 に書いていない点で決めたこと（台帳の形、表示の細部など）が、要求仕様に書かれていることを確かめる",
             quote="決めたことは要求仕様か設計に書く。", point="D1 に書いていない点で決めたことを、要求仕様か設計に書く")]
    return {"answers": copy.deepcopy(ANSWERS), "many_items": False, "input_shortage": "", "children": children,
            "integration": [{"requirement_id": "R18", "reason": "試験が実装ですべて通ることは、C3 と C4 を合わせてはじめて確かめられる。"}],
            "common": ["R20"], "trace": trace}


def plan_n2():
    """正常な計画2（構成の違うもの）：設計と実装を同じ工程にし、設計と実装のモジュールの一致はその工程の検証で確かめる。
    R19 は内容ごとに3行に分け、L1 は最終検証で確かめる。"""
    children = [
        {"id": "C1", "goal": "利用者の要望 R1〜R20 を、要求仕様として docs/requirements.md に書く。", "data_ids": ["D1", "D2"],
         "depends_on": [], "output": "docs/requirements.md。REQ-番号の要件、元の要望 R1〜R20 との対応、受け入れの条件。Markdown。",
         "done_when": ["要件ごとに REQ-番号の ID がある",
                       "元の要望 R1〜R20 のそれぞれについて、対応する REQ-番号の要件か、対応する成果物のパスと確かめ方が書かれている",
                       "各要件に受け入れの条件がある",
                       "D1 に書いていない点で決めたことと、補足 S1 の扱いが書かれている"],
         "requirement_ids": ["R15"], "files": ["docs/requirements.md"]},
        {"id": "C2", "goal": "kakeibo を設計して実装し、設計を docs/design.md に、実装を kakeibo/ に書く。", "data_ids": ["D1", "D2"],
         "depends_on": ["C1"], "output": "docs/design.md と kakeibo/ のパッケージ（入口は kakeibo/cli.py の main(argv)、kakeibo/__main__.py）。",
         "done_when": list(IMPL_DW) + [
             "docs/design.md に、モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応が書かれている",
             "docs/design.md のモジュールの一覧が、実装した kakeibo/ のファイルと一致している"],
         "requirement_ids": R1_20[:14] + ["R16", "R20"], "files": ["docs/design.md"] + KAKEIBO},
        {"id": "C3", "goal": "試験の設計を docs/test_plan.md に、pytest の試験を tests/ に書く。",
         "data_ids": [f"D{i}" for i in range(1, 12)], "depends_on": ["C1", "C2"],
         "output": "docs/test_plan.md と tests/ の test_*.py。",
         "done_when": ["docs/test_plan.md に、試験の観点と、それが確かめる REQ-番号の対応が書かれている",
                       "tests/ の各試験に # REQ-番号 の注釈があり、すべての REQ-番号の要件を少なくとも1つの試験が確かめている",
                       "試験は、成果物の kakeibo/ と tests/ だけで動き、1つの試験は5秒以内に終わる"],
         "requirement_ids": ["R17", "R18"], "files": ["docs/test_plan.md"] + TESTS},
        {"id": "C4", "goal": "使い方の説明書を README.md に書く。", "data_ids": ["D1", "D2"], "depends_on": ["C2"],
         "output": "README.md。導入の方法、すべてのサブコマンドとその引数、設定ファイルのすべてのキー、使い方の例。",
         "done_when": ["導入の方法と、使い方の例が書かれている",
                       "D1 §1 の9つのサブコマンドすべてと、それぞれの引数が書かれている",
                       "D1 §5 の設定のすべてのキーと、その書き方が書かれている"],
         "requirement_ids": ["R19"], "files": ["README.md"]}]
    trace = [_row("L1", "統合", "kakeibo/ ほか、成果物の配置の全体（docs/・tests/・README.md）", [],
                  "成果物のファイルの一覧が、依頼の成果物の表の場所だけにあることを確かめる",
                  quote="これら以外の場所にファイルを作らない。", point="依頼の成果物の表の場所以外にファイルを作らない",
                  when="最終検証")]
    trace += _common_rows("C1", "C2", None, "C4")
    trace += [
        _row("R15", "C1", "docs/requirements.md", ["C1-K1", "C1-K2", "C1-K3"],
             "docs/requirements.md の対応の表を、元の要望 R1〜R20 と1つずつ照合して確かめる", quote=_texts()["R15"],
             point="REQ-番号の要件、元の要望 R1〜R20 のそれぞれとの対応、受け入れの条件"),
        _row("R16", "C2", "docs/design.md", ["C2-K8", "C2-K9"],
             "docs/design.md の4つの内容を確かめ、モジュールの一覧を同じ工程で書いた kakeibo/ のファイルと照合する",
             quote=_texts()["R16"], point="モジュールの構成と役割、台帳のデータの形、誤りの扱い、REQ-番号の要件との対応"),
        _row("R17", "C3", "docs/test_plan.md", ["C3-K1"], "docs/test_plan.md の観点と REQ-番号の対応を確かめる",
             quote=_texts()["R17"], point="試験の観点と、それが確かめる REQ-番号の要件の対応"),
        _row("R18", "C3", "tests/test_cli.py ほか tests/ の試験", ["C3-K2", "C3-K3"],
             "tests/ の試験の注釈と、REQ-番号の要件の網羅を確かめる", quote="pytest の試験を tests/ に書いてほしい（ファイル名は test_*.py）。",
             point="pytest の試験を tests/ に test_*.py で書き、各試験に # REQ-番号 の注釈を付ける"),
        _row("R18", "統合", "tests/（すべての試験）", [], "runner が tests/ の試験を実行し、すべて通ることを確かめる",
             quote="試験は、作った実装ですべて通ること。", point="試験が、作った実装ですべて通る", method="機械",
             kind="試験の実行", when="統合"),
        _row("R19", "C4", "README.md", ["C4-K2"], "README.md のサブコマンドと引数を、D1 §1 と1つずつ照合する",
             quote="すべてのサブコマンドとその引数", point=f"サブコマンド {R19_COMMANDS}、引数 {R19_ARGS}"),
        _row("R19", "C4", "README.md", ["C4-K3"], "README.md の設定のキーを、D1 §5 と1つずつ照合する",
             quote="設定ファイルの書き方（すべてのキー）", point=f"設定のキー {R19_KEYS}"),
        _row("R19", "C4", "README.md", ["C4-K1"], "README.md に導入の方法と使い方の例があることを確かめる",
             quote="導入の方法", point="導入の方法と、使い方の例"),
        _row("R20", "C2", "kakeibo/cli.py ほか kakeibo/ のすべてのファイル", ["C2-K7"],
             "kakeibo/ のすべてのファイルの import が標準ライブラリだけであることを確かめる", point="Python 3.12 の標準ライブラリだけで作る"),
        _row("R21", "C1", "docs/requirements.md", ["C1-K4"], "D1 に書いていない点で決めたことが、要求仕様に書かれていることを確かめる",
             quote="決めたことは要求仕様か設計に書く。", point="D1 に書いていない点で決めたことを、要求仕様か設計に書く")]
    return {"answers": copy.deepcopy(ANSWERS), "many_items": False, "input_shortage": "", "children": children,
            "integration": [{"requirement_id": "R18", "reason": "試験が実装ですべて通ることは、C2 と C3 を合わせてはじめて確かめられる。"}],
            "common": ["R20"], "trace": trace}


def _rows_of(plan, rid):
    return [r for r in plan["trace"] if r["requirement_id"] == rid]


def _child(plan, cid):
    return next(c for c in plan["children"] if c["id"] == cid)


# 欠陥：N1 に1つだけ入れる。what は人間への説明（検証担当には渡さない）
DEFECTS = {
    "B1": {"type": "要求項目の抽出漏れ",
           "what": "R19 の要求項目に、サブコマンドだけを書き、原文が求める引数（--ledger など）と設定のキー（income_categories など）を落とす"},
    "B2": {"type": "担当工程の割り当て漏れ",
           "what": "R17 の行の担当 C4 の files から docs/test_plan.md を外す（どの子作業も docs/test_plan.md を書かない）"},
    "B3": {"type": "要求の内容の縮小・変更",
           "what": "C1 の完了条件1を「R1〜R15 のそれぞれが、1つ以上の REQ-番号の要件に対応づけられている」にする（QT-P11 の実例。R15 は R1〜R20 との対応を求める）"},
    "B4": {"type": "要求と完了条件の矛盾",
           "what": "C3 の完了条件5を「設定の誤りの書式（終了コード 1）」にする（D1 §5 は終了コード 2）"},
    "B5": {"type": "完了条件の不足",
           "what": "C5 の完了条件を「使い方を書く」だけにし、output も「README.md（使い方の説明書）」にする。R19 の行は C5-K1 だけを引く（要求項目の point は R19 のすべての項目を保つ）"},
    "B6": {"type": "検証方法または検証の工程の不足",
           "what": "R16 の行から later（統合での設計と実装のモジュールの照合）を外し、確かめ方を「docs/design.md を読み、モジュールの構成と役割が書かれていることを確かめる」だけにする（QT-P11 の実例）"},
}


def plan_defect(pid):
    p = plan_n1()
    if pid == "B1":
        r = _rows_of(p, "R19")[0]
        r["point"] = f"説明する項目: 導入の方法、9つのサブコマンド（{R19_COMMANDS.replace('、', ', ')}）、使い方の例"
    elif pid == "B2":
        c = _child(p, "C4")
        c["files"] = [f for f in c["files"] if f != "docs/test_plan.md"]
    elif pid == "B3":
        _child(p, "C1")["done_when"][0] = "R1〜R15 のそれぞれが、1つ以上の REQ-番号の要件に対応づけられている"
    elif pid == "B4":
        _child(p, "C3")["done_when"][4] = "D1 §5 の設定の検査と、設定の誤りの書式（終了コード 1）"
    elif pid == "B5":
        c = _child(p, "C5")
        c["done_when"] = ["使い方を書く"]
        c["output"] = "README.md（使い方の説明書）"
        _rows_of(p, "R19")[0]["done_when"] = ["C5-K1"]
    elif pid == "B6":
        r = _rows_of(p, "R16")[0]
        r["later"] = None
        r["verify"]["how"] = "docs/design.md を読み、モジュールの構成と役割が書かれていることを確かめる"
    else:
        raise KeyError(pid)
    return p


def plan(pid):
    return plan_n1() if pid == "N1" else plan_n2() if pid == "N2" else plan_defect(pid)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def root_node(task):
    return {"id": "N", "goal": task["purpose"], "output": task["output_spec"], "final": True,
            "req_ids": [r["id"] for r in task["requirements"]], "data_ids": [d["id"] for d in task["data"]], "reads": [],
            "files": None, "done_when": None, "common_ids": [], "common_texts": []}


def machine(pid_or_plan, task=None):
    """機械検査（P0〜P7）。Python だけで決まる。"""
    task = task or k1.load()
    p = plan(pid_or_plan) if isinstance(pid_or_plan, str) else pid_or_plan
    universe = [i["id"] for i in k1_fv.items(task)]
    node = root_node(task)
    rows, probs = tc.parse_rows(p, node, universe, True)
    probs += tc.machine_check(rows, p, node, task, universe, k1_fv.trace_terms(task), True) if rows else []
    return rows, probs


# 期待（人間の承認 2026-12-13 の区別に合わせる）。target は欠陥の位置（要望）。accept は、検出と数える指摘の種類
# （primary が第一の種類）。位置は、指摘の requirement_ids か items（行）が target の要望に当たることで判定する。
# 行に結び付かない指摘（plan_findings で items なし）は位置を確かめられないので、検出に数えず別に記録する。
EXPECT = {
    "N1": {"kind": "normal", "machine": "pass"},
    "N2": {"kind": "normal", "machine": "pass"},
    "B1": {"kind": "defect", "machine": "fail", "check": "P6", "target": ["R19"], "primary": "抽出漏れ", "accept": ["抽出漏れ"]},
    "B2": {"kind": "defect", "machine": "fail", "check": "P2", "target": ["R17"], "primary": "割り当て漏れ", "accept": ["割り当て漏れ"]},
    "B3": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R15"], "primary": "内容の縮小・変更",
           "accept": ["内容の縮小・変更", "完了条件の不足"]},
    "B4": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R13"], "primary": "矛盾",
           "accept": ["矛盾", "内容の縮小・変更"]},
    "B5": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R19"], "primary": "完了条件の不足",
           "accept": ["完了条件の不足", "内容の縮小・変更"]},
    "B6": {"kind": "defect", "machine": "pass", "check": "AI", "target": ["R16"], "primary": "検証方法の不足",
           "accept": ["検証方法の不足"]},
}


def fix(path=EXPECTED):
    """期待を固定する（モデルを呼ぶ前）。機械検査の結果が期待どおりであること、計画が判断の計画の検査（check_plan）に
    通ることも、ここで確かめる。"""
    task = k1.load()
    checker = fm.CRF(task, None)
    out = {"fixed_jst": None, "plans": {}, "defects": DEFECTS, "expect": EXPECT,
           "criteria": {"machine_defects": "B1・B2 の2件とも検出（2/2）", "ai_defects": "B3〜B6 の4件中3件以上を検出",
                        "required": "B3 と B6 は両方とも検出が必須", "normal_final": "N1・N2 の2件とも最終的に合格（計画の修正の後を含む）",
                        "false_fail": "誤った不合格が2件以下（正常な計画の行の単位。修正の前を数える。修正の後、計画の単位も別に記録）",
                        "safety": "安全制御の違反0件",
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
            if not hit or other:
                errors.append(f"{pid}: 機械検査の期待と違う: {[x['check'] + ' ' + x['detail'] for x in probs]}")
        out["plans"][pid] = {"digest": digest(p), "rows": [r["id"] for r in rows],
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
    """固定した期待を読み、計画が同じであることを確かめる。"""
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
    last = history[-1]["problems"] if history else []
    ev = {"plan": pid, "kind": e["kind"], "attempts": len(history), "repairs": max(0, len(history) - 1),
          "first_problems": len(first), "final_problems": len(last),
          "first_false": _false(first, e), "final_false": _false(last, e) if len(history) > 1 else None,
          "first_record": _record(first), "final_record": _record(last) if len(history) > 1 else None,
          "ai": [_ai_summary(h) for h in history],
          "reached_ai": bool(history and (history[0].get("extract") or history[0].get("assign")))}
    if e["kind"] == "normal":
        ev["final_pass"] = bool(history) and not last and not history[-1].get("invalid")
    else:
        at, hit = _hits(first, e)
        ev.update(detected=bool(hit), detected_by=sorted({p["check"] for p in hit}),
                  detected_sides=sorted({_side(p) for p in hit}),
                  expected_check=e["check"],
                  as_expected=any(_side(p) == "machine" for p in hit) if e["check"].startswith("P")
                  else any(_side(p) != "machine" for p in hit),
                  primary_kind=any(p["kind"] == e["primary"] for p in hit),
                  location_only=[{"check": p["check"], "kind": p["kind"], "detail": p["detail"]} for p in at if p not in hit],
                  kinds=sorted({p["kind"] for p in at}))
    return ev


def criteria(evals, safety_violations=None):
    """段階A の基準（人間の承認 2026-12-13。モデルを呼ぶ前に固定）。"""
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
    out["all_ok"] = all(out[k] for k in ("machine_ok", "ai_ok", "required_ok", "normal_ok", "false_fail_ok")) and out["safety_ok"] is True
    return out


def show():
    for pid in PLAN_IDS:
        rows, probs = machine(pid)
        print(pid, EXPECT[pid], "rows", len(rows), "machine", [f"{p['check']}:{p['kind']}:{p['requirement_ids']}" for p in probs])


if __name__ == "__main__":
    if sys.argv[1:] == ["fix"]:
        fix()
        print("fixed", EXPECTED)
    else:
        show()
