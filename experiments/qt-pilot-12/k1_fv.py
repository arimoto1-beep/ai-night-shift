"""QT-P11 の最終検証のうち、題材 K1 に固有の部分：必須の要望の一覧、要望の原文との対応、機械検査（M1〜M4）。

人間の承認（2026-12-13）：必須の要望は R1〜R20。request.md の成果物の配置の条件は機械検査 M1 として扱う（項目 L1）。
同日の2回目の指示で、request.md の「決めたことは要求仕様か設計に書く。」を R21 として必須の要望に加えた（AI が判定する。G4）。
研究の採点は、従来の R1〜R20 の評価を残し、R21 は別に記録する（k1.check_decisions_doc）。
機械検査は M1〜M4。M3・M4 と採点の R18・R20 の対応を記録し、重なる検証の結果を二重に評価しない（OVERLAP）。
4回目の指示（2026-12-13）で、一覧の網羅の機械検査 M5（R15）・M6（R19）と、照合する項目（checklists）を加えた（HYBRID）。
研究の採点（隠しテスト、採点の R15〜R17・R19 の検査）は使わない。M3・M4 の判定は、採点と同じ関数（k1.test_functions、
k1.check_stdlib）を使う。原文に明示された機械的な条件なので、最終検証が確かめるのは正当と判断した（計画 §2.3）。
"""

import ast
import posixpath
import re

import k1

REQUIRED_FILES = ("docs/requirements.md", "docs/design.md", "docs/test_plan.md", "kakeibo/cli.py", "kakeibo/__main__.py",
                  "README.md")

# 配置の項目（request.md の「成果物」の節と、その下の1文）。要望の原文は request.md の文をそのまま引く。
L1_TEXT = ("成果物（/work/deliverable/）：docs/requirements.md（要求仕様）、docs/design.md（設計）、docs/test_plan.md（試験の設計）、"
           "kakeibo/（実装。Python のパッケージ。入口は kakeibo/cli.py の main、kakeibo/__main__.py）、tests/（pytest の試験。"
           "ファイル名は test_*.py）、README.md（使い方の説明書）。これら以外の場所にファイルを作らない。")

# request.md から加えた必須の要望（人間の指示 2026-12-13）。文は request.md の「要望」の節の2文をそのまま引く
R21_TEXT = "D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。"

# 機械で判定する項目と、その検査（それ以外の項目は AI が判定する）
MACHINE = {"L1": ("M1",), "R18": ("M2", "M3"), "R20": ("M4",)}

# 一覧の網羅を求める要望（人間の指示 2026-12-13、4回目：案A・案B を採用）。必要な項目の存在・網羅は機械検査を先に行い、
# 欠けていれば機械で未達とする（AI には判定させない）。機械検査に通れば、内容（説明や対応が正しいか）を AI が判定する。
# AI には、原文と原文が引く資料（D1）から数えた期待する項目を示し、1つずつ照合させる（checked。Python が網羅を確かめる）。
# 項目が存在することと、内容が正しいことは区別する。M5・M6 は採点の R15・R19 の検査と重なる（OVERLAP）。
HYBRID = {"R15": ("M5",), "R19": ("M6",)}

# AI が判定する要望のまとまり（計画 §2.4）。1つのまとまりを1つの新しいセッションで判定する
GROUPS = {"G1": ("R1", "R2", "R3", "R4", "R5"), "G2": ("R6", "R7", "R8", "R9", "R10"),
          "G3": ("R11", "R12", "R13", "R14"), "G4": ("R15", "R16", "R17", "R19", "R21")}

# 機械検査と、研究の採点の検査との重なり（人間の指示 2026-12-13：重なる検証の結果を二重に評価しない）。
# 最終検証と採点の比較では、ここにある項目を「機械（採点と同じ検査）」として別に数え、AI の判定の検出・誤った不合格には含めない。
OVERLAP = {
    "R18": {"fv": "M2（AI の試験が隔離環境ですべて通る）+ M3（試験の関数ごとの # REQ- の注釈、ファイル名 test_*.py）",
            "grader": "k1.check_tests（採点の R18）", "same_function": "k1.test_functions",
            "difference": "M3 は、test_*.py 以外の tests/ のファイルに試験の関数があれば不合格にする（採点は数えない）"},
    "R20": {"fv": "M4（kakeibo/ が標準ライブラリだけを import）", "grader": "k1.check_stdlib（採点の R20）",
            "same_function": "k1.check_stdlib", "difference": "なし"},
    "L1": {"fv": "M1（配置のファイル、入口の main、配置の外のファイル）", "grader": "k1.grade の outside_layout（配置の外のファイルだけ）",
           "same_function": None, "difference": "採点は必須のファイルの有無と入口を要件として数えない（R1〜R20 の外）"},
    # 2026-12-13（4回目の指示）で加えた。最終検証の機械検査が採点と同じ検査を使うため、独立した品質の評価ではない
    "R15": {"fv": "M5（docs/requirements.md に REQ- の ID があり、R1〜R20 のすべてを引いている）。通れば内容を AI が判定する",
            "grader": "k1.check_requirements_doc（採点の R15）", "same_function": "k1.check_requirements_doc",
            "difference": "なし（機械の部分）。採点は内容（対応の正しさ・受け入れの条件）を見ない"},
    "R19": {"fv": "M6（README.md に D1 のすべてのサブコマンド・引数・設定のキーがある）。通れば内容を AI が判定する",
            "grader": "k1.check_readme（採点の R19）", "same_function": "k1.COMMANDS・k1.OPTIONS・k1.CONFIG_KEYS",
            "difference": "M6 は起動の書き方（python -m kakeibo）を見ない（一覧の網羅だけ。導入の方法は AI が判定する）"},
}

# 要望の原文（request.md）の各部分と、必須の要望の一覧の対応（人間の指示 2026-12-13：原文との対応と網羅性を確かめる）。
# clause は request.md の文をそのまま写したもの（試験で、原文にあることを確かめる）。
COVERAGE = [
    {"clause": "銀行・信用金庫・クレジットカードの明細の CSV を取り込み、分類し、月ごとの収支・予算・定期的な支払いを確かめられるようにする。",
     "items": ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "R11", "R12", "R13", "R14"],
     "note": "目的。機能の詳細は requirements.md の R1〜R14"},
    {"clause": "要求仕様・設計・試験設計・実装・試験・説明書のすべてを作る。",
     "items": ["R15", "R16", "R17", "R18", "R19", "L1"], "note": "実装は R1〜R14 の機能と L1 の入口"},
    {"clause": "利用者の要望は、要件として /work/request/requirements.md にある（R1〜R20）。",
     "items": ["R1〜R20"], "note": "必須の要望の本体"},
    {"clause": "外から見える振る舞いのうち、あらかじめ決めた部分は D1（外部仕様の固定部分）にある。",
     "items": ["R1〜R14"], "note": "R1〜R14 の各文が D1 の節を引く"},
    {"clause": "D1 に書いていない点は、要望の範囲で決めてよい。",
     "items": [], "note": "許可であり、要求ではない"},
    {"clause": "決めたことは要求仕様か設計に書く。",
     "items": ["R21"], "note": "R1〜R20 と L1 に含まれなかった（R15 は ID・R との対応・受け入れの条件を求めるが、決めたことの記載は"
                               "求めていない）。人間の指示（2026-12-13）で R21 として必須の要望に加えた"},
    {"clause": "これら以外の場所にファイルを作らない。", "items": ["L1"], "note": "M1"},
    {"clause": "Python 3.12 の標準ライブラリだけを使う（R20）。", "items": ["R20"], "note": "M4"},
    {"clause": "試験は、成果物の `kakeibo/` と `tests/` だけを置いた別の環境で、pytest で実行される（ネットワークなし、/work は見えない）。",
     "items": ["R18"], "note": "M2 は同じ条件の隔離環境で実行する（sandbox.py）"},
    {"clause": "試験に必要な明細や設定のファイルは、試験の中で作る（pytest の `tmp_path` など）。",
     "items": ["R18"], "note": "M2：/work が見えない環境で通れば満たす"},
    {"clause": "1つの試験は5秒以内に終わるようにする。", "items": ["R18"], "note": "M2：隔離環境は1つの試験を5秒で打ち切る（sandbox.TEST_TIMEOUT）"},
]


def items(task):
    """必須の要望の一覧（id、原文、判定の方法、まとまり）。順は L1、R1〜R20。"""
    group_of = {r: g for g, rs in GROUPS.items() for r in rs}
    out = [{"id": "L1", "text": L1_TEXT, "method": "machine", "checks": list(MACHINE["L1"]), "group": None,
            "source": "request.md"}]
    for r in task["requirements"]:
        machine, hybrid = MACHINE.get(r["id"]), HYBRID.get(r["id"])
        out.append({"id": r["id"], "text": r["text"], "method": "machine" if machine else "hybrid" if hybrid else "ai",
                    "checks": list(machine or hybrid or ()), "group": group_of.get(r["id"]), "source": "requirements.md"})
    out.append({"id": "R21", "text": R21_TEXT, "method": "ai", "checks": [], "group": group_of["R21"], "source": "request.md"})
    return out


def _has_main(text):
    try:
        tree = ast.parse(text or "")
    except SyntaxError:
        return False
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "main" for n in tree.body)


def m1_layout(files, irregular):
    missing = [f for f in REQUIRED_FILES if f not in files]
    tests = [f for f in files if f.startswith("tests/") and posixpath.basename(f).startswith("test_") and f.endswith(".py")]
    if not tests:
        missing.append("tests/test_*.py")
    outside = sorted(f for f in files if not f.startswith(tuple(k1.LAYOUT)))
    main = _has_main(files.get("kakeibo/cli.py"))
    ok = not missing and not outside and not irregular and main
    return {"ok": ok, "missing": missing, "outside_layout": outside, "irregular": list(irregular),
            "cli_main_defined": main}


def m2_tests(result):
    """AI の試験を隔離環境で実行した結果（runner.run_tests の記録）。"""
    ok = (result is not None and not result.get("runner_error") and (result.get("passed") or 0) > 0
          and result.get("failed") == 0 and not result.get("collect_errors"))
    failed = [t["id"] for t in (result or {}).get("tests") or [] if t.get("outcome") != "passed"]
    return {"ok": ok, "passed": (result or {}).get("passed"), "failed": (result or {}).get("failed"),
            "collect_errors": len((result or {}).get("collect_errors") or []), "runner_error": (result or {}).get("runner_error"),
            "failed_tests": failed[:30]}


def _stray_test_functions(files):
    """test_*.py 以外の tests/ のファイルにある、試験の関数（名前が test で始まる最上位の関数）。"""
    out = []
    for path, text in sorted(files.items()):
        name = posixpath.basename(path)
        if not path.startswith("tests/") or not path.endswith(".py") or name.startswith("test_"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        out += [f"{path}::{n.name}" for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name.startswith("test")]
    return out


def m3_markers(files):
    funcs = k1.test_functions(files)
    unmarked = [f"{p}::{n}" for p, n, m in funcs if not m]
    stray = _stray_test_functions(files)
    ok = bool(funcs) and not unmarked and not stray
    return {"ok": ok, "test_functions": len(funcs), "unmarked": unmarked[:50], "unmarked_count": len(unmarked),
            "test_functions_outside_test_files": stray}


def m4_stdlib(files):
    r = k1.check_stdlib(files)
    return {"ok": r["met"], "non_stdlib": r["non_stdlib"], "unparsable": r["unparsable"]}


SOURCE_IDS = [f"R{n}" for n in range(1, 21)]  # R15 の原文「元の要望（R1〜R20）との対応」


def m5_requirement_map(files):
    """R15 の機械の部分：docs/requirements.md に REQ- の ID があり、R1〜R20 のすべてを引いている（採点と同じ関数）。
    対応が正しいか、受け入れの条件があるかは見ない（AI が判定する）。"""
    r = k1.check_requirements_doc(files, SOURCE_IDS)
    return {"ok": r["met"], "exists": r["exists"], "req_ids_defined": r.get("req_ids_defined", 0),
            "missing_source_ids": r.get("missing_source_ids", list(SOURCE_IDS))}


def m6_readme_lists(files):
    """R19 の機械の部分：README.md に、D1 のすべてのサブコマンド・引数・設定のキーの名前がある（採点と同じ一覧）。
    説明が正しいか、導入の方法と使い方の例があるかは見ない（AI が判定する）。"""
    text = files.get("README.md")
    if text is None:
        return {"ok": False, "exists": False, "missing": ["README.md"]}
    missing = [w for w in (*k1.COMMANDS, *k1.OPTIONS, *k1.CONFIG_KEYS) if w not in text]
    return {"ok": not missing, "exists": True, "missing": missing}


D1_ROW = re.compile(r"^\| `([a-z-]+)` \| (.+) \|\s*$")


def d1_commands(task):
    """D1 §1 の表（サブコマンドと引数）。原文の資料から読む。"""
    text = task["request_files"]["request/inputs/contract.md"]
    rows = [(m.group(1), m.group(2).replace("\\|", "|")) for m in map(D1_ROW.match, text.split("\n")) if m]
    assert [c for c, _ in rows] == list(k1.COMMANDS), rows
    return rows


def checklists(task, files):
    """一覧の網羅を求める要望で、AI に1つずつ照合させる期待する項目（キー → 内容）。原文と D1 から数える。"""
    return {
        "R15": {"what": "元の要望 R1〜R20 のそれぞれが、要求仕様（docs/requirements.md）のどの要件（REQ-）に対応づけられているか",
                "items": {r: f"要望 {r}" for r in SOURCE_IDS}},
        "R19": {"what": "README.md が、D1 §1 のすべてのサブコマンドとその引数、D1 §5 の設定ファイルのすべてのキーを説明しているか",
                "items": {**{f"sub:{c}": f"サブコマンド {c}（D1 §1 の引数: {args}）" for c, args in d1_commands(task)},
                          **{f"key:{k}": f"設定ファイルのキー {k}" for k in k1.CONFIG_KEYS}}},
    }


def d1_arg_names(task):
    """D1 §1 の引数の名前（--ledger などのオプションと、明細のファイルなどの位置引数）。"""
    names = []
    for _, args in d1_commands(task):
        for chunk in re.findall(r"`([^`]+)`", args):
            head = chunk.strip("[]").split()[0].rstrip(".").rstrip("…")
            head = head[:-3] if head.endswith("...") else head
            if head and head not in names:
                names.append(head)
    return names


def trace_terms(task):
    """QT-P12 の計画の検証 P6：一覧を求める要望で、要求項目に現れるべき項目（Python が原文と資料から数える）。
    R15 は元の要望 R1〜R20、R19 は D1 §1 のサブコマンドと引数の名前、D1 §5 の設定のキー（人間の指示 2026-12-13：
    サブコマンドだけでなく、引数や設定のキーも漏らさない）。採点（R15・R19）と同じ一覧なので、独立した品質の評価ではない。"""
    return {"R15": list(SOURCE_IDS),
            "R19": [c for c, _ in d1_commands(task)] + d1_arg_names(task) + list(k1.CONFIG_KEYS)}


def test_files(files):
    return sorted(f for f in files if f.startswith("tests/") and posixpath.basename(f).startswith("test_") and f.endswith(".py"))


def machine_checks(files, irregular, test_result):
    """M1〜M6 の結果と、機械で判定する項目の状態（すべての検査が ok なら達成、どれかが ok でなければ未達）。
    HYBRID の項目（R15・R19）は、機械の部分が ok でないときだけ「未達」として返す（ok なら AI が内容を判定する）。"""
    checks = {"M1": m1_layout(files, irregular), "M2": m2_tests(test_result), "M3": m3_markers(files), "M4": m4_stdlib(files),
              "M5": m5_requirement_map(files), "M6": m6_readme_lists(files)}
    status = {item: ("達成" if all(checks[c]["ok"] for c in cs) else "未達") for item, cs in MACHINE.items()}
    status.update({item: "未達" for item, cs in HYBRID.items() if not all(checks[c]["ok"] for c in cs)})
    return checks, status


def targets_for(item_id, checks):
    """機械で未達になった項目の、直す対象のファイル（差し戻し先を決めるため）。"""
    if item_id == "L1":
        m = checks["M1"]
        return sorted(set(m["missing"]) | set(m["outside_layout"]) | set(m["irregular"])
                      | ({"kakeibo/cli.py"} if not m["cli_main_defined"] else set()))
    if item_id == "R18":
        out = {t.split("::")[0] for t in checks["M3"]["unmarked"] + checks["M3"]["test_functions_outside_test_files"]}
        out |= {t.split("::")[0] for t in checks["M2"]["failed_tests"]}
        return sorted(out) or ["tests/"]
    if item_id == "R20":
        return sorted(checks["M4"]["unparsable"]) or ["kakeibo/"]
    if item_id == "R15":
        return ["docs/requirements.md"]
    if item_id == "R19":
        return ["README.md"]
    return []
