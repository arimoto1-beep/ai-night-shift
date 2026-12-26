"""機械で確認できる事実を Python で確かめ、その結果を確認 AI に渡す方式の、技術検証（設計の根拠）。Fake・AI 0 回・一時フォルダ。

使い方: PYTHONUTF8=1 python experiments/fact_check/fact_probe.py [結果.md]

- ここにある facts・evaluate・fact_block などは、設計を確かめるための試作で、製品の実装ではない（製品のコードは読むだけ。変更しない）。
- 何も実行しない（no_exec のまま）：ファイルは読むだけ。Python のファイルは ast.parse で構文を見るだけで、動かさない。
- 実 AI は呼ばない。確認 AI の判定の揺れが実際に減るかは、この検証では分からない（実 AI の試験が要る）。
検証の項目 V1〜V8 は、docs/design/MACHINE_FACT_CHECK.md の §3 に対応する。
"""
import ast
import csv
import hashlib
import io
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ai_night_shift import code as product_code        # noqa: E402  読むだけ（本文の組み立てを、いまの製品のとおりに再現する）
from ai_night_shift import workspace as W              # noqa: E402  読むだけ（作業領域の一覧・差分）
from ai_night_shift.run import VERIFY_RULES            # noqa: E402

KINDS = ("exists", "absent", "lines_equal", "line_count", "contains", "not_contains", "parses_as")      # 検査の語彙（小さく固定。正規表現・コマンドは入れない）
CONTENT_KINDS = ("lines_equal", "line_count", "contains", "not_contains", "parses_as")                   # 内容まで見る検査（exists・absent は、置き場所だけ）
PARSERS = ("json", "python", "csv", "utf8")
MAX_CHECKS, MAX_TEXT = 20, 2000


# ---------------------------------------------------------------- 事実（検査の指定なしで、機械が必ず言えること）
def parse_as(kind, raw):
    """形式として読めるか。実行はしない。(読めたか, 説明)"""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return False, f"UTF-8 として読めない（{e.reason}）"
    try:
        if kind == "json":
            json.loads(text)
        elif kind == "python":
            ast.parse(text)                              # 構文を見るだけ（実行しない）
        elif kind == "csv":
            rows = list(csv.reader(io.StringIO(text)))
            if len({len(r) for r in rows if r}) > 1:
                return False, "行によって列の数が違う"
    except (ValueError, SyntaxError) as e:
        return False, f"{kind} として読めない（{type(e).__name__}: {str(e)[:80]}）"
    return True, f"{kind} として読める"


def file_facts(path):
    raw = Path(path).read_bytes()
    f = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return dict(f, utf8=False)
    lines = text.split("\n")
    body = lines[:-1] if text.endswith("\n") else lines
    f.update(utf8=True, lines=len(body) if text else 0, ends_with_newline=text.endswith("\n"), blank_lines=sum(1 for x in body if not x.strip()) if text else 0,
             trailing_blank_lines=len(body) - len(_rstrip_blank(body)) if text else 0, crlf="\r\n" in text)
    ext = Path(path).suffix.lower()
    fmt = {".json": "json", ".py": "python", ".csv": "csv"}.get(ext)
    if fmt:
        ok, why = parse_as(fmt, raw)
        f["format"] = {"kind": fmt, "ok": ok, "detail": why}
    return f


def _rstrip_blank(lines):
    out = list(lines)
    while out and not out[-1].strip():
        out.pop()
    return out


def facts(work, baseline):
    """作業領域の、いまの状態の事実。baseline：実行の前の一覧（製品の W.manifest と同じ形）。"""
    now = W.manifest(work)
    d = W.diff(baseline, now)
    return {"diff": d, "files": {p: file_facts(Path(work) / p) for p in d["added"] + d["modified"]}, "at": time.time()}


# ---------------------------------------------------------------- 検査（完了条件に結び付ける、宣言の形。Python が評価する）
def validate_check(c):
    """検査の指定が、語彙の中の正しい形か。問題があれば説明。評価の前に必ず通す（AI が書いた指定を、そのまま信用しない）。"""
    if not isinstance(c, dict):
        return "検査が、決まった形ではない"
    kind, path = c.get("kind"), c.get("path")
    if kind not in KINDS:
        return f"知らない検査の種類（{str(kind)[:30]}）"
    if not isinstance(path, str) or not path or len(path) > 200:
        return "ファイルの場所がない・長すぎる"
    p = Path(path)
    if p.is_absolute() or path.startswith(("/", "\\")) or ":" in path or ".." in p.parts:
        return f"作業領域の外を指している（{path[:60]}）"
    if kind == "lines_equal" and not (isinstance(c.get("lines"), list) and all(isinstance(x, str) and len(x) <= MAX_TEXT for x in c["lines"]) and len(c["lines"]) <= 200):
        return "lines が、文字列の一覧ではない・大きすぎる"
    if kind == "line_count" and not (isinstance(c.get("count"), int) and not isinstance(c.get("count"), bool) and 0 <= c["count"] <= 100000):
        return "count が、0 以上の整数ではない"
    if kind in ("contains", "not_contains") and not (isinstance(c.get("text"), str) and 0 < len(c["text"]) <= MAX_TEXT):
        return "text がない・長すぎる"
    if kind == "parses_as" and c.get("as") not in PARSERS:
        return f"知らない形式（{str(c.get('as'))[:20]}）"
    return ""


def evaluate(work, c):
    """(結果, 説明)。結果：pass／fail／invalid。読むだけ。"""
    bad = validate_check(c)
    if bad:
        return "invalid", bad
    p = (Path(work) / c["path"]).resolve()
    if Path(work).resolve() not in p.parents:
        return "invalid", "作業領域の外を指している（解決した後）"
    kind = c["kind"]
    if kind == "exists":
        return ("pass", "ある") if p.is_file() else ("fail", "ない")
    if kind == "absent":
        return ("pass", "ない") if not p.exists() else ("fail", "ある")
    if not p.is_file():
        return "fail", "ファイルがない"
    raw = p.read_bytes()
    if kind == "parses_as":
        ok, why = parse_as(c["as"], raw)
        return ("pass" if ok else "fail"), why
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "fail", "UTF-8 として読めない"
    body = text.replace("\r\n", "\n").split("\n")
    body = body[:-1] if text.endswith("\n") else body
    if kind == "lines_equal":
        return ("pass", f"{len(body)} 行が一致") if body == c["lines"] else ("fail", f"一致しない（実際は {len(body)} 行: {body[:5]!r}）")
    if kind == "line_count":
        return ("pass", f"{len(body)} 行") if len(body) == c["count"] else ("fail", f"実際は {len(body)} 行")
    hit = c["text"] in text
    return ("pass" if hit == (kind == "contains") else "fail"), ("含む" if hit else "含まない")


def judge(work, criteria, checks):
    """完了条件ごとの、機械の結果。checks：{条件ID: [検査…]}。
    match＝内容まで見る検査があり、すべて一致／weak＝一致したが、置き場所の検査だけ／mismatch＝一致しない検査がある（例外）／invalid＝検査の指定が不正／none＝検査がない。"""
    out = {}
    for cid in criteria:
        cs = (checks.get(cid) or [])[:MAX_CHECKS]
        res = [(c, *evaluate(work, c)) for c in cs]
        if not res:
            st = "none"
        elif any(r == "invalid" for _, r, _ in res):
            st = "invalid"
        elif any(r == "fail" for _, r, _ in res):
            st = "mismatch"
        else:
            st = "match" if any(c.get("kind") in CONTENT_KINDS for c, _, _ in res) else "weak"
        out[cid] = {"status": st, "results": [{"check": c, "result": r, "detail": d} for c, r, d in res], "dropped": max(0, len(checks.get(cid) or []) - MAX_CHECKS)}
    return out


# ---------------------------------------------------------------- 確認 AI に渡す形（試作）
STATUS_JA = {"match": "一致（内容まで見る検査）", "weak": "一致（置き場所だけ。内容は見ていない）", "mismatch": "不一致", "invalid": "検査の指定が不正（確かめていない）", "none": "検査なし（確かめていない）"}


def check_text(c):
    k = c.get("kind")
    tail = {"lines_equal": f"＝{c.get('lines')!r}", "line_count": f"＝{c.get('count')} 行", "contains": f"「{c.get('text')}」を含む", "not_contains": f"「{c.get('text')}」を含まない",
            "parses_as": f"を {c.get('as')} として読める", "exists": "がある", "absent": "がない"}.get(k, "")
    return f"{c.get('path')} {tail}"


def fact_block(fx, judged=None):
    """成果物の本文に足す、「機械が確認した事実」の節。だれが確かめたかを、はっきり書く。"""
    L = ["## 機械が確認した事実（AI夜勤の Python が、作業領域の実際のファイルを読んで確かめた。AI の申告ではない。何も実行していない）", ""]
    d = fx["diff"]
    L.append("- 追加: " + (", ".join(d["added"]) or "なし") + "／変更: " + (", ".join(d["modified"]) or "なし") + "／削除: " + (", ".join(d["deleted"]) or "なし"))
    for p, f in fx["files"].items():
        if not f.get("utf8"):
            L.append(f"- {p}: {f['bytes']} バイト。UTF-8 の文字として読めない")
            continue
        s = f"- {p}: {f['bytes']} バイト・{f['lines']} 行・末尾の改行{'あり' if f['ends_with_newline'] else 'なし'}・空行 {f['blank_lines']}（末尾の空行 {f['trailing_blank_lines']}）"
        if f.get("format"):
            s += f"・{f['format']['detail']}"
        L.append(s + f"・SHA-256 {f['sha256'][:16]}")
    if judged:
        L += ["", "完了条件に結び付けた検査の結果（検査は AI が提案したもの。検査が条件の内容を確かめている保証ではない）："]
        for cid, j in judged.items():
            L.append(f"- {cid}: {STATUS_JA[j['status']]}")
            L += [f"  - {check_text(r['check'])} → {r['result']}（{r['detail']}）" for r in j["results"]]
    L += ["", "機械が確かめたのは、上の事実だけです。完了条件の意味を満たしているか、動かしたときに正しく動くかは、確かめていません。"]
    return "\n".join(L)


def clear_file_section(files, d):
    """ファイルの内容の見せ方（試作）：行番号つき。末尾の改行で、空行が余分に見えない。"""
    L = []
    for p in d["added"] + d["modified"]:
        body = files[p].split("\n")
        body = body[:-1] if files[p].endswith("\n") else body
        L += ["", f"### {p}（{len(body)} 行）", ""] + [f"{i:>4}| {x}" for i, x in enumerate(body, 1)]
    return "\n".join(L)


# ---------------------------------------------------------------- 検証
def make(files):
    """一時の作業領域。(場所, 実行の前の一覧)"""
    d = Path(tempfile.mkdtemp(prefix="fact_"))
    base = W.manifest(d)
    for p, c in files.items():
        (d / p).parent.mkdir(parents=True, exist_ok=True)
        (d / p).write_bytes(c.encode("utf-8") if isinstance(c, str) else c)
    return d, base


def product_report(work, base, summary, criteria_state):
    now, d = W.snapshot(work), W.diff(base, W.manifest(work))
    return product_code.report(summary, now, d, [], ["Get-Content numbers.txt"], False, criteria_state), now, d


def main():
    out, ok_all = [], []

    def say(s=""):
        out.append(s)

    def expect(name, cond, detail=""):
        ok_all.append(bool(cond))
        say(f"- {'○' if cond else '×'} {name}" + (f"（{detail}）" if detail else ""))

    say("# 機械で確認できる事実：技術検証の結果（Fake・AI 0 回）")
    say()
    # ---- V1 いまの本文に、機械の事実であることが書かれていない（実 AI の試験 T002 の再現）
    say("## V1 いまの成果物の本文（実 AI の試験の T002 と同じ内容を、製品の関数で組み立てる）")
    say()
    w2, b2 = make({"numbers.txt": "1\n2\n3\n"})
    rep, now, d = product_report(w2, b2, "数字の 1 から 3 を 1 行ずつ書いた numbers.txt を作成しました。", {"C1": "implemented_unverified"})
    expect("本文の「変更したファイル」は、Python が作業領域の実ファイルから組み立てている（AI の文章ではない）", "### numbers.txt" in rep and now["numbers.txt"] == "1\n2\n3\n")
    expect("本文に、「Python が実ファイルを読んだ」ことを示す表示がない", "機械が確認" not in rep and "実際のファイルを読んで" not in rep)
    expect("本文は「AI の申告」「実行未確認」「テスト未実施」と書いている（確認 AI は、ファイルの作成も申告だと読みうる）", "AI の申告" in rep and "実行未確認" in rep and "テスト未実施" in rep)
    expect("本文のコードブロックで、末尾の改行のために空行が 1 つ余分に見える（「3」の後に空行）", "1\n2\n3\n\n```" in rep)
    say()
    # ---- V2 事実の取り出し
    say("## V2 検査の指定なしで言える事実（置き場所・大きさ・行数・改行・形式）")
    say()
    t = time.perf_counter()
    fx = facts(w2, b2)
    ms = (time.perf_counter() - t) * 1000
    f = fx["files"]["numbers.txt"]
    expect("追加されたファイルが numbers.txt だけ", fx["diff"] == {"added": ["numbers.txt"], "modified": [], "deleted": []})
    expect("3 行・末尾の改行あり・空行 0（確認 AI が判別できなかった点に、機械が答えられる）", (f["lines"], f["ends_with_newline"], f["blank_lines"], f["trailing_blank_lines"]) == (3, True, 0, 0))
    wj, bj = make({"a.json": '{"a": 1', "ok.json": "{}", "m.py": "def f(:\n", "g.py": "import os\nos.remove('x')\n", "t.csv": "a,b\n1\n", "bin.dat": b"\xff\xfe\x00"})
    fj = facts(wj, bj)["files"]
    expect("壊れた JSON・構文の誤った Python・列の合わない CSV・文字でないファイルを、動かさずに見分ける",
           (fj["a.json"]["format"]["ok"], fj["ok.json"]["format"]["ok"], fj["m.py"]["format"]["ok"], fj["t.csv"]["format"]["ok"], fj["bin.dat"]["utf8"]) == (False, True, False, False, False))
    expect("Python のファイルは構文を見るだけで、実行しない（ファイルを消すコードを読んでも、何も起きない）", fj["g.py"]["format"]["ok"] and not (wj / "x").exists() and sorted(p.name for p in wj.iterdir()) == ["a.json", "bin.dat", "g.py", "m.py", "ok.json", "t.csv"])
    say(f"- 所要時間：{ms:.1f} ミリ秒（ファイル 1 つ。AI の呼び出し 0 回）")
    say()
    # ---- V3 完了条件に結び付けた検査
    say("## V3 完了条件に結び付けた検査（宣言の形。Python が評価する）")
    say()
    w1, b1 = make({"hello.txt": "こんにちは\n"})
    good2 = {"C1": [{"kind": "exists", "path": "numbers.txt"}, {"kind": "lines_equal", "path": "numbers.txt", "lines": ["1", "2", "3"]}]}
    good1 = {"C1": [{"kind": "exists", "path": "hello.txt"}, {"kind": "line_count", "path": "hello.txt", "count": 1}]}
    j2, j1 = judge(w2, ["C1"], good2), judge(w1, ["C1"], good1)
    expect("T002（numbers.txt）：内容まで見る検査が一致", j2["C1"]["status"] == "match")
    expect("T001（hello.txt）：1 行であることが一致（「挨拶である」ことは、機械では見ない）", j1["C1"]["status"] == "match")
    wb, bb = make({"numbers.txt": "1\n2\n"})
    expect("申告と実物が違う（3 が抜けている）：不一致として、AI を呼ばずに分かる", judge(wb, ["C1"], good2)["C1"]["status"] == "mismatch")
    we, be = make({})
    expect("ファイルを作っていない：不一致", judge(we, ["C1"], good2)["C1"]["status"] == "mismatch")
    expect("置き場所だけの検査（exists だけ）は、「一致」と区別して「置き場所だけ」と表示する", judge(w2, ["C1"], {"C1": [{"kind": "exists", "path": "numbers.txt"}]})["C1"]["status"] == "weak")
    expect("検査のない条件は、「確かめていない」のまま（確認済みにしない）", judge(w2, ["C1", "C2"], good2)["C2"]["status"] == "none")
    say()
    # ---- V4 検査の指定そのものの安全
    say("## V4 検査の指定の安全（AI が書いた指定を、そのまま信用しない）")
    say()
    outside = Path(tempfile.mkdtemp(prefix="fact_out_")) / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    bad = [{"kind": "exists", "path": "../" + outside.parent.name + "/secret.txt"}, {"kind": "exists", "path": str(outside)}, {"kind": "contains", "path": "C:\\Windows\\win.ini", "text": "a"},
           {"kind": "run", "path": "numbers.txt", "cmd": "python x.py"}, {"kind": "matches", "path": "numbers.txt", "regex": "(a+)+$"}, {"kind": "lines_equal", "path": "numbers.txt", "lines": "1"},
           {"kind": "contains", "path": "numbers.txt", "text": "x" * 5000}, {"kind": "parses_as", "path": "numbers.txt", "as": "pickle"}, "exists numbers.txt", {"kind": "exists"}]
    res = [evaluate(w2, c)[0] for c in bad]
    expect(f"作業領域の外・絶対パス・知らない種類（コマンド・正規表現）・形の誤り {len(bad)} 通りを、すべて不正として評価しない", res == ["invalid"] * len(bad), str(res))
    expect("不正な検査が 1 つでもある条件は、「一致」にしない", judge(w2, ["C1"], {"C1": good2["C1"] + [bad[0]]})["C1"]["status"] == "invalid")
    many = {"C1": [{"kind": "exists", "path": "numbers.txt"}] * 500}
    expect("検査の数に上限がある（超えた分は評価せず、数を記録する）", judge(w2, ["C1"], many)["C1"]["dropped"] == 500 - MAX_CHECKS)
    say()
    # ---- V5 確認 AI に渡す形
    say("## V5 確認 AI に渡す形（試作）と、増える量")
    say()
    block = fact_block(fx, j2)
    ctx = {"item": {"title": "数字の 1 から 3 を 1 行ずつ書いたテキストファイル", "purpose": "数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る",
                    "criteria": [{"id": "C1", "text": "数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る"}]}}
    head = "\n".join([VERIFY_RULES, "## 仕事", f"{ctx['item']['title']} — {ctx['item']['purpose']}", "完了の条件:", "  C1: " + ctx["item"]["criteria"][0]["text"], "\n## 成果物の本文"])
    before, after = head + "\n" + rep, head + "\n" + rep + "\n\n" + block
    expect("事実の節に、だれが確かめたか（Python・実ファイル・AI の申告ではない・実行していない）が書いてある", all(x in block for x in ("Python", "実際のファイル", "AI の申告ではない", "何も実行していない")))
    expect("事実の節に、機械が確かめていないこと（意味・動作）が書いてある", "確かめていません" in block)
    expect("検査が AI の提案であること・内容の保証でないことが書いてある", "AI が提案" in block and "保証ではない" in block)
    expect("行番号つきの見せ方では、末尾の空行が余分に見えない", clear_file_section(now, d).rstrip().endswith("3| 3"))
    say(f"- 確認 AI への入力：いま {len(before)} 文字 → 事実の節を足すと {len(after)} 文字（＋{len(after) - len(before)} 文字、{(len(after) - len(before)) / len(before):.0%} 増）。呼び出しの回数は変わらない")
    say()
    say("事実の節（T002 の例）：")
    say()
    say("```")
    say(block)
    say("```")
    say()
    # ---- V6 証跡の真正性（確かめた後に変わっていないか）
    say("## V6 確かめた後の変化の検出（証跡の真正性の、機械で言える範囲）")
    say()
    h0 = fx["files"]["numbers.txt"]["sha256"]
    (w2 / "numbers.txt").write_text("1\n2\n3\n4\n", encoding="utf-8")
    fx2 = facts(w2, b2)
    expect("確かめた後にファイルが変わると、指紋（SHA-256）の違いで分かる", fx2["files"]["numbers.txt"]["sha256"] != h0)
    expect("変わった後は、同じ検査が不一致になる（前の「一致」を使い回さない）", judge(w2, ["C1"], good2)["C1"]["status"] == "mismatch")
    (w2 / "numbers.txt").write_text("1\n2\n3\n", encoding="utf-8", newline="\n")
    expect("元の内容に戻すと、指紋も元に戻る（内容で決まる）", facts(w2, b2)["files"]["numbers.txt"]["sha256"] == h0)
    say("- 機械が言えるのは「確かめた時点の内容」と「その後に変わったか」まで。だれが・どうやって作ったか、外部の試験記録が本当に実行の結果かは、言えない")
    say()
    # ---- V7 外部 AI の委託結果への応用
    say("## V7 外部 AI から返ってきた成果物への応用（動かさずに言えること）")
    say()
    wd, bd = make({"spaces.py": "def normalize_spaces(text):\n    return ' '.join(text.split(' ')).strip()\n",
                   "test_spaces.py": "import unittest\nfrom spaces import normalize_spaces\n\n\nclass SpacesTest(unittest.TestCase):\n    def test_collapse(self):\n        self.assertEqual(normalize_spaces('a  b'), 'a b')\n\n    def test_empty(self):\n        self.assertEqual(normalize_spaces(''), '')\n",
                   "README.md": "# spaces\n"})
    tree = ast.parse((wd / "test_spaces.py").read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    claimed = ["test_collapse", "test_empty", "SpacesTest", "test_tabs"]           # 報告書に書かれた試験名（最後の 1 つは、実在しない）
    found = {c: c in names for c in claimed}
    expect("報告書の試験名が、返ってきた試験のファイルに定義されているかを、動かさずに確かめられる（構文の解析）", found == {"test_collapse": True, "test_empty": True, "SpacesTest": True, "test_tabs": False}, str(found))
    jd = judge(wd, ["C1", "C3"], {"C1": [{"kind": "exists", "path": "spaces.py"}, {"kind": "parses_as", "path": "spaces.py", "as": "python"}, {"kind": "contains", "path": "spaces.py", "text": "def normalize_spaces(text)"}],
                                  "C3": [{"kind": "exists", "path": "test_spaces.py"}, {"kind": "parses_as", "path": "test_spaces.py", "as": "python"}]})
    expect("「関数 normalize_spaces を spaces.py に作る」は、定義があることまで機械で言える（正しく動くかは言えない）", jd["C1"]["status"] == "match")
    expect("この例の実装は、連続する空白をまとめない誤りを含むが、機械の事実はすべて一致する（＝事実の一致は、条件を満たした保証ではない）", "' '.join(text.split(' '))" in (wd / "spaces.py").read_text(encoding="utf-8") and jd["C1"]["status"] == "match")
    say()
    # ---- V8 この検証で分からないこと
    say("## V8 この検証で分からないこと")
    say()
    say("- 事実の節を渡すと、実 AI の確認の判定の揺れが実際に減るか（実 AI の試験が要る。今回は行っていない）")
    say("- AI が提案する検査が、どのくらいの割合で条件の内容を確かめているか（妥当性）")
    say("- 語彙 7 種で、実際の仕事の完了条件のどのくらいを覆えるか")
    say()
    say(f"判定: {'すべて期待どおり' if all(ok_all) else '期待と違う項目あり'}（{sum(ok_all)}/{len(ok_all)}）")
    text = "\n".join(out) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0 if all(ok_all) else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa
        pass
    sys.exit(main())
