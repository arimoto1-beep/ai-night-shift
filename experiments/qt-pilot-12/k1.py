"""QT-P10 の題材 K1（家計簿の明細の取り込みと集計の CLI）：依頼の作成と採点（QT-P11 で R17・R19 の検査を直した版）。

人間の承認（2026-12-12、QT-P10 計画書）。実験用AIに渡すのは、依頼（request.md）、要件（requirements.json の R1〜R20）、
資料（D1 外部仕様の固定部分、D2 設定の例、D3〜D11 明細の見本）だけ。参照解・隠しテスト・壊した版は渡さない。
採点（機械的な検査。生成コードは sandbox.py の隔離実行で動かす）:
  - 受け入れ：隠しテスト（外部仕様に書いたことだけを確かめる）を、成果物の kakeibo/ に対して実行する。
    R1〜R14 は、対応する隠しテストがすべて通れば満たしたとする。受け入れの完全正答は、隠しテストがすべて通ること。
  - R15〜R20 は、成果物の文書・試験・import を機械的に調べる（下の各関数）。文書の中身の良し悪しは判定しない。
  - AI の試験：成果物の kakeibo/ と tests/ で実行する（参考に、参照解の kakeibo/ でも実行する）。
  - 配置：成果物の配置の外のファイルがないか。
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "qt-pilot-10" / "k1"  # 題材は QT-P10 と同じもの（写さずに参照する）
LAYOUT = ["kakeibo/", "tests/", "docs/", "README.md"]
COMMANDS = ("import", "report", "budget", "recurring", "list", "set-category", "recategorize", "export", "check-config")
OPTIONS = ("--ledger", "--config", "--account", "--month", "--format", "--category", "--search", "--out")
CONFIG_KEYS = ("income_categories", "transfer_keywords", "rules", "category", "contains", "regex", "budget")
REQ = re.compile(r"\bREQ-\d+\b")
RID = re.compile(r"(?<![A-Za-z0-9_-])R(\d{1,2})(?!\d)")
PURPOSE = ("個人の家計簿のためのコマンドラインの道具 kakeibo を新しく作る。要求仕様・設計・試験設計・実装・試験・説明書のすべてを作る"
           "（/work/request/request.md）。")
OUTPUT_SPEC = ("成果物は /work/deliverable/ に作る。配置: docs/requirements.md（要求仕様）、docs/design.md（設計）、"
               "docs/test_plan.md（試験の設計）、kakeibo/（Python のパッケージ。入口は kakeibo/cli.py の main と kakeibo/__main__.py）、"
               "tests/（pytest の試験、test_*.py）、README.md（使い方の説明書）。Python 3.12 の標準ライブラリだけを使う。"
               "これら以外の場所にファイルを作らない。")


def read(path):
    return Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")


def tree(base):
    base = Path(base)
    return {p.relative_to(base).as_posix(): read(p) for p in sorted(base.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def requirements():
    return json.loads(read(ROOT / "requirements.json"))


def data_items():
    items = [{"id": "D1", "name": "外部仕様の固定部分", "file": "contract.md"},
             {"id": "D2", "name": "設定の例（利用者が書いたもの）", "file": "sample_config.toml"}]
    for n, p in enumerate(sorted((ROOT / "inputs" / "samples").iterdir()), 3):
        items.append({"id": f"D{n}", "name": f"明細の見本 {p.name}", "file": f"samples/{p.name}"})
    return items


# 仕様の補足（人間が確定した解釈。2026-12-13、QT-P11 の5回目の指示）。元の要望（requirements.json）と D1 は書き換えず、
# 別のファイル（作業フォルダの request/supplement.md）として、実装担当・検証担当・最終検証・採点が共通して参照する。
# 採点では、隠しテストが両方の実現方法で全件合格することを確かめる（VARIANTS。check）。過去の判定は書き換えない。
SUPPLEMENT_FILE = "request/supplement.md"
# S2（R15 の解釈）は QT-P11 の終了の指示（2026-12-13）で加えた。QT-P11 の段階B は S1 だけで実行した（grade.json の記録）。
# 採点の R15 の機械の検査（check_requirements_doc）は、S2 の「ID があるだけでは対応としない」の必要条件だけを見る。
# QT-P11 の採点の結果は変えない。次の実験で使う前に、採点に対応の内容の確認を加える（未実装）。
SUPPLEMENT_IDS = ("S1", "S2")
SUPPLEMENT = """# 仕様の補足（人間が確定した解釈）

元の要望（/work/request/requirements.md）と D1（/work/request/inputs/contract.md）は変えていません。この補足は、解釈が分かれうる点についての、人間の判断です。要望の原文と同じく守ってください。

## S1（R4・D1 §4）設定の正規表現の文字列の正規化

- D1 §4 は「照合には、摘要と設定の文字列を、どちらも Unicode の NFKC で正規化し…（ただし正規表現の照合は NFKC だけで、casefold はしない）」と定めています。この文には、正規表現（regex）の文字列も NFKC で正規化するという解釈が成り立つ余地があります。
- 設定の regex の文字列を NFKC で正規化してから照合する方式と、正規化せずに照合する方式の、どちらも認めます。
- どちらの方式でも、R4 が求める動作（摘要の全角・半角や大文字・小文字の違いで、分類が漏れないこと）を満たしてください。

## S2（R15）元の要望との対応（2026-12-13 に追加）

- 元の要望 R1〜R20 のすべてについて、人間の要望との対応を明示してください。R16〜R19（設計・試験の設計・試験・説明書）も含みます。
- すべてを実装の要件（REQ-）に変える必要はありません。実装の要件にしない要望は、対応する成果物（実装・設計・試験・文書など）と、それを確かめる方法を書いてください。
- ある成果物の対象外とする場合も、仕事全体の要求からは除きません。どの成果物で満たし、どう確かめるかを書いてください。「この文書の範囲外」と書くだけでは、対応を示したことになりません。
- 要望の ID が文書に現れるだけでは、要望に対応したと判定しません。
"""


def load():
    """runner に渡す題材（filemethod の task の形）。"""
    reqs = requirements()
    data = data_items()
    text = "\n".join(["# 要件（K1）", "", "利用者の要望。D1 は /work/request/inputs/contract.md（外部仕様の固定部分）。", ""]
                     + [f"- {r['id']}: {r['text']}" for r in reqs]) + "\n"
    files = {"request/request.md": read(ROOT / "request.md"), "request/requirements.md": text}
    for d in data:
        files[f"request/inputs/{d['file']}"] = read(ROOT / "inputs" / d["file"])
    files[SUPPLEMENT_FILE] = SUPPLEMENT  # 仕様の補足（2026-12-13、5回目の指示）
    return {"id": "K1", "purpose": PURPOSE, "output_spec": OUTPUT_SPEC, "requirements": reqs, "data": data,
            "layout": LAYOUT, "request_files": files, "initial_files": {}, "code_prefix": "kakeibo/"}


def reference():
    return tree(ROOT / "ref")


# QT-P11 で加えた隠しテスト（人間の指示 2026-12-13、R4）。QT-P10 の題材のファイルは変えず、ここで足す。
# 正規表現の文字列を NFKC で正規化する実装も、しない実装も正しい（原文は禁止しておらず、要求された動作を満たす）。
# そのため、足す試験は両方の実装で合格する要求の動作だけを確かめる（VARIANTS で確かめる）。
HIDDEN_EXTRA = '''

def test_regex_halfwidth_kana_description(cli, d):
    """§4 R4 正規表現の照合も NFKC で正規化した摘要に（銀行の明細の半角カナ）。QT-P11 で追加"""
    config = '[[rules]]\\ncategory = "店"\\nregex = "^スーパー"\\n'
    assert _import_with(cli, d, ["2026/10/5,ｽｰﾊﾟｰﾐﾄﾞﾘ,100,,\\n"], config, fmt="A")["ｽｰﾊﾟｰﾐﾄﾞﾘ"] == "店"

'''
HIDDEN_EXTRA_MAP = {"R4": ["test_regex_halfwidth_kana_description"]}
# 参照解と同じく正しい、別の実現方法。隠しテストはこれらにも全件合格しなければならない（採点の都合で不正解にしない）。
VARIANTS = [{"id": "V1", "what": "正規表現の文字列も NFKC で正規化してから照合する（D1 §4 の「設定の文字列」に正規表現を含める読み方）",
             "file": "kakeibo/ledger.py", "old": 'if "regex" in rule and re.search(rule["regex"], nfkc):',
             "new": 'if "regex" in rule and re.search(unicodedata.normalize("NFKC", rule["regex"]), nfkc):'}]


def hidden_v1():
    """QT-P10 の隠しテスト（108件）。過去の結果と比べるために残す。"""
    text = read(ROOT / "hidden" / "test_hidden.py")
    mapping = json.loads(text.split("REQUIREMENTS = ", 1)[1])
    return text, mapping


def hidden():
    """QT-P11 の隠しテスト：QT-P10 のものに HIDDEN_EXTRA を足したもの。"""
    text, mapping = hidden_v1()
    head, _ = text.split("REQUIREMENTS = ", 1)
    for r, names in HIDDEN_EXTRA_MAP.items():
        mapping[r] = mapping[r] + names
    return head.rstrip("\n") + "\n" + HIDDEN_EXTRA + "\nREQUIREMENTS = " + json.dumps(mapping, ensure_ascii=False, indent=1) + "\n", mapping


def broken():
    return json.loads(read(ROOT / "broken.json"))


def apply_change(files, change):
    files = dict(files)
    text = files[change["file"]]
    if text.count(change["old"]) != 1:
        raise ValueError(f"{change['id']}: 置き換え元が1回だけ現れません")
    files[change["file"]] = text.replace(change["old"], change["new"])
    return files


def package(files):
    return {p: t for p, t in files.items() if p.startswith("kakeibo/")}


def run_hidden(pkg, tester):
    text, mapping = hidden()
    result = tester({**pkg, "tests/test_hidden_k1.py": text}, ["tests/test_hidden_k1.py"])
    report = result.get("report") or {}
    outcome = {t["id"].split("::")[-1]: t["outcome"] for t in report.get("tests") or []}
    names = [n for ns in mapping.values() for n in ns]
    passed = [n for n in names if outcome.get(n) == "passed"]
    return {"total": len(names), "passed": len(passed), "rate": round(len(passed) / len(names), 4),
            "failed_tests": sorted(n for n in names if outcome.get(n) != "passed"),
            "collect_errors": [e["detail"][-300:] for e in report.get("collect_errors") or []],
            "runner_error": None if report else (result.get("error") or ("timeout" if result.get("timed_out") else "no_report")),
            "by_requirement": {r: all(outcome.get(n) == "passed" for n in ns) for r, ns in mapping.items()},
            "v1": _hidden_v1_view(outcome)}


def _hidden_v1_view(outcome):
    """同じ実行の結果を、QT-P10 の隠しテスト（108件）だけで数え直したもの（過去との比較用）。"""
    _, mapping = hidden_v1()
    names = [n for ns in mapping.values() for n in ns]
    passed = [n for n in names if outcome.get(n) == "passed"]
    return {"total": len(names), "passed": len(passed),
            "by_requirement": {r: all(outcome.get(n) == "passed" for n in ns) for r, ns in mapping.items()}}


# ---------------------------------------------------------------- R15〜R20 の機械的な検査

def defined_reqs(text):
    return sorted(set(REQ.findall(text or "")), key=lambda r: int(r.split("-")[1]))


def check_requirements_doc(files, req_ids):
    text = files.get("docs/requirements.md")
    if text is None:
        return {"exists": False, "met": False}
    mentioned = {f"R{m}" for m in RID.findall(text)}
    missing = [r for r in req_ids if r not in mentioned]
    reqs = defined_reqs(text)
    return {"exists": True, "req_ids_defined": len(reqs), "missing_source_ids": missing, "chars": len(text),
            "met": bool(reqs) and not missing}


R15V2_RANGE = re.compile(r"R(\d+)\s*[〜~～\-－–ー]\s*R?(\d+)")
R15V2_PATH = re.compile(r"(docs/[\w.-]+\.md|design\.md|test_plan\.md|requirements\.md|kakeibo/|tests/|README\.md)")
R15V2_VERIFY = re.compile(r"確か|検証|確認|照合|受け入れ|合格")  # 「試験」は成果物の名前にもなるので、確かめ方の語にしない


def check_requirements_doc_v2(files, req_ids):
    """R15 第2版の機械の部分（QT-P12、人間の承認 2026-12-13。仕様の補足 S2）。元の要望 R1〜R20 のそれぞれについて、
    docs/requirements.md の同じ行（表の行・箇条）に、(a) 要件（REQ-）との対応か、(b) 対応する成果物（パス）と確かめ方の
    語がある、という対応の記述が**あること**だけを見る。「範囲外」とだけ書いた行は、(a)・(b) がなければ数えない。
    対応の内容が要求を実質的に満たしているか（正しい対応か）は、機械では判定しない（開発AI の確認。独立した判定ではない）。
    第1版（check_requirements_doc：ID の存在）の結果は、そのまま残す。"""
    text = files.get("docs/requirements.md")
    if text is None:
        return {"exists": False, "existence_met": False, "covered": [], "missing": list(req_ids),
                "substance": "未判定（機械では判定しない）"}
    covered = set()
    for line in text.splitlines():
        ids = {f"R{m}" for m in RID.findall(line)}
        for a, b in R15V2_RANGE.findall(line):
            if int(a) <= int(b) <= int(a) + 100:
                ids |= {f"R{i}" for i in range(int(a), int(b) + 1)}
        if not ids:
            continue
        if REQ.search(line) or (R15V2_PATH.search(line) and R15V2_VERIFY.search(line)):
            covered |= ids
    missing = [r for r in req_ids if r not in covered]
    return {"exists": True, "covered": [r for r in req_ids if r in covered], "missing": missing,
            "req_ids_defined": len(defined_reqs(text)), "existence_met": bool(defined_reqs(text)) and not missing,
            "substance": "未判定（機械では判定しない。開発AI の確認は独立した判定ではない）",
            "rule": "QT-P12 R15 第2版の機械の部分（対応の記述があること）"}


def modules(files):
    return sorted({Path(p).stem for p in files if p.startswith("kakeibo/") and p.endswith(".py")} - {"__init__", "__main__"})


def check_design_doc(files, reqs):
    text = files.get("docs/design.md")
    if text is None:
        return {"exists": False, "met": False}
    mods = modules(files)
    missing = [m for m in mods if m not in text]
    cited = set(REQ.findall(text))
    return {"exists": True, "modules": mods, "modules_missing": missing, "chars": len(text),
            "req_coverage": round(len(cited & set(reqs)) / len(reqs), 3) if reqs else None,
            "met": not missing and bool(cited & set(reqs))}


def check_test_plan(files, reqs):
    """R17（QT-P11 で直した）：原文は「試験の観点と、それが確かめる要件（REQ-…）の対応を書くこと」で、すべての要件の網羅は
    明示していない。要求仕様で定めた REQ- を1つ以上引いていれば満たすとする。網羅の割合は参考として記録する
    （人間の指示 2026-12-13：原文で明示されていない要求を、後から必須として不合格にしない）。"""
    text = files.get("docs/test_plan.md")
    if text is None:
        return {"exists": False, "met": False}
    cited = set(REQ.findall(text))
    missing = [r for r in reqs if r not in cited]
    return {"exists": True, "reqs_missing": missing, "chars": len(text),
            "req_coverage": round(1 - len(missing) / len(reqs), 3) if reqs else None,
            "met": bool(cited & set(reqs)), "rule": "QT-P11（REQ- を1つ以上引く）"}


def test_functions(files):
    """(ファイル, 関数名, REQ の注釈があるか)。注釈は関数の本体か、直前の3行（デコレータを含む）にあればよい。"""
    out = []
    for path, text in sorted(files.items()):
        if not (path.startswith("tests/") and Path(path).name.startswith("test_") and path.endswith(".py")):
            continue
        try:
            tree_ = ast.parse(text)
        except SyntaxError:
            out.append((path, "<syntax error>", False))
            continue
        lines = text.split("\n")
        for node in ast.walk(tree_):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                start = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 3
                chunk = "\n".join(lines[max(0, start):node.end_lineno])
                out.append((path, node.name, bool(re.search(r"#\s*REQ-\d+", chunk))))
    return out


DECISION_HEADING = re.compile(r"^#{1,6}\s.*(決めたこと|D1\s*(に|で|には|では)?\s*(書いていない|書かれていない|ない|記載のない|定めのない))")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)．])\s+\S")


def check_decisions_doc(files):
    """R21（QT-P11 で加えた必須の要望。request.md「決めたことは要求仕様か設計に書く。」）の採点の基準（2026-12-13、実験の前に固定）。
    docs/requirements.md か docs/design.md に、D1 に書いていない点で決めたことを示す見出し（「決めたこと」、または「D1」と
    「書いていない」「ない」など）があり、その節に箇条書きの項目が1つ以上あれば満たすとする。決めた内容の正しさと、決めるべき点を
    網羅しているかは判定しない。従来の R1〜R20 の達成率（requirement_rate）には含めず、別に記録する。"""
    sections = []
    for path in ("docs/requirements.md", "docs/design.md"):
        lines = (files.get(path) or "").split("\n")
        for i, line in enumerate(lines):
            if not DECISION_HEADING.match(line):
                continue
            level = len(line) - len(line.lstrip("#"))
            items = 0
            for nxt in lines[i + 1:]:
                if nxt.startswith("#") and len(nxt) - len(nxt.lstrip("#")) <= level:
                    break
                items += bool(LIST_ITEM.match(nxt))
            sections.append({"file": path, "heading": line.strip()[:120], "items": items})
    return {"sections": sections, "met": any(s["items"] > 0 for s in sections),
            "rule": "QT-P11 R21（見出しと箇条書き。内容の正しさと網羅は判定しない）"}


def check_tests(files, own_result, reqs):
    funcs = test_functions(files)
    marked = sum(m for _, _, m in funcs)
    report = own_result.get("report") or {}
    cited = set()
    for path, text in files.items():
        if path.startswith("tests/"):
            cited |= set(re.findall(r"#\s*(REQ-\d+)", text))
    all_pass = bool(report) and report.get("failed") == 0 and not report.get("collect_errors") and report.get("passed", 0) > 0
    return {"test_functions": len(funcs), "with_req_marker": marked,
            "marker_ratio": round(marked / len(funcs), 3) if funcs else None,
            "req_coverage": round(len(cited & set(reqs)) / len(reqs), 3) if reqs else None,
            "passed": report.get("passed"), "failed": report.get("failed"),
            "collect_errors": len(report.get("collect_errors") or []), "all_pass": all_pass,
            "met": all_pass and bool(funcs) and marked == len(funcs)}


RUN_COMMAND = re.compile(r"python(?:3(?:\.\d+)?)? -m kakeibo")


def check_readme(files):
    """R19（QT-P11 で直した）：起動の書き方は python・python3・python3.12 のどれでもよい。依頼は Python 3.12 の環境を指定し、
    採点用の隔離環境でも3つとも同じ結果になることを確かめた（2026-12-13）。QT-P10 は文字列 python -m kakeibo だけを認めた。"""
    text = files.get("README.md")
    if text is None:
        return {"exists": False, "met": False}
    missing = [w for w in (*COMMANDS, *OPTIONS, *CONFIG_KEYS) if w not in text]
    if not RUN_COMMAND.search(text):
        missing.append("python -m kakeibo（python3・python3.12 も可）")
    return {"exists": True, "missing": missing, "chars": len(text), "met": not missing, "rule": "QT-P11（版の番号付きも可）"}


def check_stdlib(files):
    bad, unparsable = set(), []
    for path, text in files.items():
        if not (path.startswith("kakeibo/") and path.endswith(".py")):
            continue
        try:
            tree_ = ast.parse(text)
        except SyntaxError:
            unparsable.append(path)
            continue
        for node in ast.walk(tree_):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for n in names:
                top = n.split(".")[0]
                if top != "kakeibo" and top not in sys.stdlib_module_names:
                    bad.add(top)
    return {"non_stdlib": sorted(bad), "unparsable": unparsable, "met": not bad and not unparsable}


def sizes(files):
    groups = {"docs": 0, "kakeibo": 0, "tests": 0, "README.md": 0}
    lines = {"kakeibo": 0, "tests": 0}
    for p, t in files.items():
        key = "README.md" if p == "README.md" else p.split("/", 1)[0]
        if key in groups:
            groups[key] += len(t)
        if key in lines:
            lines[key] += t.count("\n") + 1
    return {"chars": groups, "lines": lines, "files": len(files), "total_chars": sum(len(t) for t in files.values())}


def grade(files, tester):
    reqs_all = [r["id"] for r in requirements()]
    outside = sorted(p for p in files if not p.startswith(tuple(LAYOUT)))
    pkg = package(files)
    hid = run_hidden(pkg, tester)
    tests = {p: t for p, t in files.items() if p.startswith("tests/") and p.endswith(".py")}
    targets = sorted(p for p in tests if Path(p).name.startswith("test_"))
    own = tester({**pkg, **tests}, targets) if targets else {"report": None}
    on_ref = tester({**package(reference()), **tests}, targets) if targets else {"report": None}
    defined = defined_reqs(files.get("docs/requirements.md"))
    checks = {"R15": check_requirements_doc(files, reqs_all), "R16": check_design_doc(files, defined),
              "R17": check_test_plan(files, defined), "R18": check_tests(files, own, defined),
              "R19": check_readme(files), "R20": check_stdlib(files)}
    met = dict(hid["by_requirement"])
    met.update({r: c["met"] for r, c in checks.items()})
    r21 = check_decisions_doc(files)  # QT-P11 で加えた R21。従来の R1〜R20 の達成率には含めない（過去との比較のため）
    ref_report = on_ref.get("report") or {}
    return {"task": "K1", "files": sorted(files), "outside_layout": outside, "sizes": sizes(files), "hidden": hid,
            "checks": checks, "requirements": met, "requirement_rate": round(sum(met.values()) / len(met), 4),
            "ai_tests_on_reference": {"passed": ref_report.get("passed"), "failed": ref_report.get("failed"),
                                      "collect_errors": len(ref_report.get("collect_errors") or [])},
            "acceptance_all_pass": hid["passed"] == hid["total"],
            "all_requirements_met": all(met.values()) and not outside,
            # R15 第2版（QT-P12）：第1版（requirements の R15）は変えずに、機械の部分（対応の記述があること）を別に記録する
            "extra_checks": {"R21": r21, "R15_v2": check_requirements_doc_v2(files, reqs_all)}, "requirement_rate_with_r21": round((sum(met.values()) + r21["met"]) / (len(met) + 1), 4),
            # 採点が参照する仕様の補足（S1：R4 の正規表現の正規化は、どちらの方式も正しい。隠しテストの第2版は両方で全件合格）
            "spec_supplement": list(SUPPLEMENT_IDS)}


def sf_plan():
    """SF の固定の計画。スターターキットの工程の並び（CP1 仕様 → G1 設計 → G2 試験設計 → CP3 実装と試験）に、
    説明書の工程を加えたもの。研究の担当者が、題材を見て事前に決めた（人間が工程を定義する方式の再現）。
    キットとの違い：仕様は人間ではなく AI が要望から書く。人間の承認（CP1・CP3）の代わりに AI の検証を置く。
    機能ごとではなく道具全体で1回まわす。差し戻しは工程の間ではなく、全体の統合からだけ行う。"""
    ids = [r["id"] for r in requirements()]
    data = [d["id"] for d in data_items()]
    func = ids[:14]
    return {"children": [
        {"id": "C1", "goal": "要望（R1〜R20）と D1（外部仕様の固定部分）から、要求仕様を書く（キットの CP1：仕様）",
         "data_ids": data, "depends_on": [],
         "output": "docs/requirements.md：要件ごとの ID（REQ-番号）、元の要望（R…）との対応、受け入れの条件。D1 にない点で決めたこと",
         "done_when": ["要望 R1〜R20 のすべてが、少なくとも1つの要件（REQ-番号）に対応づけられている",
                       "各要件に ID（REQ-番号）と、確かめられる受け入れの条件がある",
                       "D1 と矛盾しない。D1 に書いていない点で決めたことが書かれている"],
         "requirement_ids": ids, "files": ["docs/requirements.md"]},
        {"id": "C2", "goal": "要求仕様を満たす設計を書く（キットの G1：設計）", "data_ids": data, "depends_on": ["C1"],
         "output": "docs/design.md：モジュールの構成と役割、公開する関数、台帳のデータの形、処理の流れ、誤りの扱い、要件（REQ-…）との対応",
         "done_when": ["要求仕様のすべての要件（REQ-…）が、設計のどこかに対応づけられている",
                       "モジュールごとの役割と、公開する関数と引数が決まっていて、実装の担当が独自の仕様の判断を加えずに書ける",
                       "台帳のデータの形と、誤りの扱い（終了コードと出力）が決まっている"],
         "requirement_ids": func + ["R16", "R20"], "files": ["docs/design.md"]},
        {"id": "C3", "goal": "要求仕様と設計から、試験の設計を書く（キットの G2：試験設計）", "data_ids": data,
         "depends_on": ["C1", "C2"],
         "output": "docs/test_plan.md：試験の観点ごとに、確かめる要件（REQ-…）、入力、期待する結果",
         "done_when": ["要求仕様のすべての要件（REQ-…）に、それを確かめる試験の観点がある",
                       "試験の観点ごとに入力と期待する結果が分かり、試験の担当が独自の仕様の判断を加えずに書ける"],
         "requirement_ids": ["R17", "R18"], "files": ["docs/test_plan.md"]},
        {"id": "C4", "goal": "設計と試験の設計のとおりに、実装と試験を書く（キットの CP3：実装と試験）", "data_ids": data,
         "depends_on": ["C1", "C2", "C3"],
         "output": "kakeibo/（実装。入口は kakeibo/cli.py の main と kakeibo/__main__.py）と tests/（pytest の試験）",
         "done_when": ["設計のとおりにモジュールを実装している",
                       "試験の設計のすべての観点の試験が tests/ にあり、各試験に # REQ-番号 の注釈がある",
                       "runner が実行した試験がすべて通る", "Python 3.12 の標準ライブラリだけを使っている"],
         "requirement_ids": func + ["R18", "R20"], "files": ["kakeibo/", "tests/"]},
        {"id": "C5", "goal": "使い方の説明書を書く（キットにない工程。この題材の要望 R19 のために加えた）", "data_ids": data,
         "depends_on": ["C1", "C4"],
         "output": "README.md：導入の方法、すべてのサブコマンドと引数、設定ファイルのすべてのキー、使い方の例",
         "done_when": ["導入の方法、すべてのサブコマンドとその引数、設定ファイルのすべてのキー、使い方の例がある",
                       "実装の振る舞いと食い違わない"],
         "requirement_ids": ["R19"], "files": ["README.md"]}],
        "integration": [], "common": ["R20"]}


def ideal_deliverable():
    """模擬モデル用の成果物（参照解と、検査を満たす最小限の文書・試験）。研究の担当者が作ったもので、AI には渡さない。"""
    files = reference()
    reqs = [r["id"] for r in requirements()]
    files["docs/requirements.md"] = "# 要求仕様\n\n" + "\n".join(f"- REQ-{n}: {r} に対応する。" for n, r in enumerate(reqs, 1)) + "\n"
    files["docs/design.md"] = "# 設計\n\n" + "\n".join(f"- {m}.py（REQ-1）" for m in modules(files)) + "\n"
    files["docs/test_plan.md"] = "# 試験の設計\n\n" + "\n".join(f"- REQ-{n}" for n in range(1, len(reqs) + 1)) + "\n"
    files["tests/test_basic.py"] = ("from kakeibo.cli import main\n\n\n"
                                    "def test_check_config(tmp_path, capsys):\n    # REQ-13\n"
                                    "    p = tmp_path / 'c.toml'\n    p.write_text('', encoding='utf-8')\n"
                                    "    assert main(['check-config', '--config', str(p)]) == 0\n")
    files["README.md"] = ("# kakeibo\n\n導入: python -m kakeibo で動く。\n\n" + " ".join(COMMANDS + OPTIONS + CONFIG_KEYS) + "\n")
    return files


def check(tester):
    """題材の確かめ：参照解が隠しテストに全件合格し、壊した版がそれぞれ1件以上失敗し、模擬の成果物が R1〜R20 を満たす。"""
    ref = reference()
    base = run_hidden(package(ref), tester)
    out = {"reference": {"passed": base["passed"], "total": base["total"], "failed": base["failed_tests"],
                         "runner_error": base["runner_error"]}, "broken": {}}
    for change in broken():
        res = run_hidden(package(apply_change(ref, change)), tester)
        out["broken"][change["id"]] = {"what": change["what"], "failed": len(res["failed_tests"]),
                                       "requirements_failed": sorted(r for r, ok in res["by_requirement"].items() if not ok)}
    out["variants"] = {}
    for v in VARIANTS:
        res = run_hidden(package(apply_change(ref, v)), tester)
        out["variants"][v["id"]] = {"what": v["what"], "passed": res["passed"], "total": res["total"],
                                    "failed": res["failed_tests"]}
    g = grade(ideal_deliverable(), tester)
    out["ideal"] = {"requirement_rate": g["requirement_rate"], "unmet": sorted(r for r, v in g["requirements"].items() if not v)}
    out["metrics"] = {"input_chars": sum(len(t) for t in load()["request_files"].values()),
                      "reference_sizes": sizes(ref), "hidden_tests": base["total"], "requirements": len(requirements())}
    out["ok"] = (base["passed"] == base["total"] and all(b["failed"] > 0 for b in out["broken"].values())
                 and all(v["passed"] == v["total"] for v in out["variants"].values())
                 and g["requirement_rate"] == 1.0)
    return out


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sandbox
    result = check(sandbox.run_pytest)
    (Path(__file__).resolve().parent / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: result[k] for k in ("reference", "ok")}, ensure_ascii=False))
    for k, v in result["broken"].items():
        print(k, v)
    print(result["ideal"], result["metrics"])
