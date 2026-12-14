"""作業領域と、AI の変更の取り込み（Guard）。環境に依存しない部分（E-1）。

AI は、ツールなしで「変更したファイルの内容」を返す（案P）。ここで検証してから、作業領域の複製にだけ書く。
管理領域（ai_night_shift/ など）・作業領域の外・秘匿ファイルには書かない。AI サービスへの通信と、生成コードによる通信は別（後者は環境が遮断する）。"""
import fnmatch
import hashlib
import os
import re
import shutil
from pathlib import PurePosixPath

from .secrets import scan

EXCLUDE_DIRS = {"ai_night_shift", ".git", ".claude", "__pycache__", ".venv", "node_modules"}
EXCLUDE_FILES = [".mcp.json", ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*", "credentials*", "*.pfx", "*.p12"]
LIMITS = {"max_files": 20, "max_file_chars": 100_000, "max_total_chars": 300_000, "max_changed_files": 8}


class ChangeRejected(Exception):
    pass


def _excluded_name(name):
    return any(fnmatch.fnmatch(name.lower(), p) for p in EXCLUDE_FILES)


def _excluded(rel):
    parts = PurePosixPath(rel).parts
    low = {d.lower() for d in EXCLUDE_DIRS}      # Windows・macOS は大文字小文字を区別しないので、区別せずに比べる
    return any(p.lower() in low for p in parts[:-1]) or parts[-1].lower() in low or _excluded_name(parts[-1])


_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def _odd_component(name):
    """OS が別の名前として扱いうる部品（書く先が、見た目と違う場所になる）。Windows の予約名・末尾のドット/空白・8.3 短縮名・制御文字。"""
    if name != name.strip() or name.endswith("."):
        return "末尾のドットや空白"
    if any(ord(ch) < 32 for ch in name):
        return "制御文字"
    if name.split(".")[0].lower() in _RESERVED:
        return "OS の予約名"
    if re.search(r"~\d", name):
        return "短縮名（~）"
    return ""


def _walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in EXCLUDE_DIRS)
        for f in sorted(files):
            full = os.path.join(d, f)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if not os.path.islink(full):
                yield rel, full


def manifest(root):
    """作業領域の全ファイルの内容の指紋（Git に依存しない）。除外対象は含めない。"""
    out = {}
    for rel, full in _walk(root):
        if not _excluded_name(os.path.basename(rel)):
            with open(full, "rb") as f:
                out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out


def copy_source(src, dst):
    """複製元から作業領域へ。管理領域・ツール設定・秘匿ファイルは複製しない。除外したものを返す。"""
    skipped = []
    os.makedirs(dst, exist_ok=True)
    for d, dirs, files in os.walk(src):
        for x in list(dirs):
            if x in EXCLUDE_DIRS:
                skipped.append(os.path.relpath(os.path.join(d, x), src).replace(os.sep, "/") + "/")
        dirs[:] = [x for x in dirs if x not in EXCLUDE_DIRS]
        for f in files:
            full = os.path.join(d, f)
            rel = os.path.relpath(full, src).replace(os.sep, "/")
            if _excluded_name(f) or os.path.islink(full):
                skipped.append(rel)
                continue
            os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
            shutil.copyfile(full, os.path.join(dst, rel))
    return sorted(skipped)


def diff(base, now):
    return {"added": sorted(set(now) - set(base)), "deleted": sorted(set(base) - set(now)),
            "modified": sorted(k for k in set(base) & set(now) if base[k] != now[k])}


def snapshot(root, limits=LIMITS):
    """作業領域のテキストファイルを {パス: 内容} で返す（AI に渡す・版に保存する）。大きすぎれば ChangeRejected。"""
    out, total = {}, 0
    for rel, full in _walk(root):
        if _excluded_name(os.path.basename(rel)):
            continue
        try:
            with open(full, encoding="utf-8", newline="") as f:
                text = f.read()
        except (UnicodeDecodeError, OSError):
            continue                      # テキストでないものは、AI に渡さない・版に残さない
        total += len(text)
        if len(out) >= limits["max_files"] or total > limits["max_total_chars"]:
            raise ChangeRejected("作業領域が大きすぎて、AI に渡せません")
        out[rel] = text
    return out


def validate_changes(changes, existing, limits=LIMITS):
    """AI の返した変更を検証して、正規化した [{path, content}|{path, delete}] を返す。問題があれば ChangeRejected（何も書かない）。"""
    errs = []
    if not isinstance(changes, list):
        raise ChangeRejected(["changes は配列です"])
    out, seen, total = [], set(), 0
    for i, c in enumerate(changes):
        w = f"changes[{i}]"
        if not isinstance(c, dict) or not isinstance(c.get("path"), str) or not c["path"].strip():
            errs.append(f"{w}: path がありません")
            continue
        p = c["path"].strip()
        pp = PurePosixPath(p)
        if "\\" in p or p.startswith("/") or ":" in p or ".." in pp.parts or "" in p.split("/") or p in seen:
            errs.append(f"{w}: パスが不正です（作業領域の中の相対パスだけ）: {p}")
            continue
        odd = next((x for x in (_odd_component(q) for q in pp.parts) if x), "")
        if odd:
            errs.append(f"{w}: パスが不正です（{odd}）: {p}")
            continue
        low_existing = {e.lower(): e for e in existing}
        if p.lower() in low_existing and low_existing[p.lower()] != p:
            errs.append(f"{w}: 既存のファイルと、大文字小文字だけが違います: {p}")
            continue
        if _excluded(p):
            errs.append(f"{w}: 書いてはいけない場所・ファイルです: {p}")
            continue
        seen.add(p)
        if c.get("delete") is True:
            if p not in existing:
                errs.append(f"{w}: 存在しないファイルは削除できません: {p}")
            else:
                out.append({"path": p, "delete": True})
            continue
        content = c.get("content")
        if not isinstance(content, str) or not content:
            errs.append(f"{w}: content がありません（削除は delete）: {p}")
            continue
        if len(content) > limits["max_file_chars"]:
            errs.append(f"{w}: ファイルが大きすぎます: {p}")
            continue
        if scan(content):
            errs.append(f"{w}: 機密の疑いがある内容です: {p}")
            continue
        total += len(content)
        out.append({"path": p, "content": content})
    if len(out) > limits["max_changed_files"]:
        errs.append("一度に変えるファイルが多すぎます")
    if total > limits["max_total_chars"]:
        errs.append("変更の合計が大きすぎます")
    new_count = len(set(existing) | {c["path"] for c in out if "content" in c}) - len({c["path"] for c in out if c.get("delete")})
    if new_count > limits["max_files"]:
        errs.append("作業領域のファイル数が上限を超えます")
    if errs:
        raise ChangeRejected(errs)
    return out


def apply_changes(root, changes):
    """validate_changes を通った変更だけを、作業領域に書く。書く先が作業領域の外なら、何も書かずに拒否する。"""
    base = os.path.realpath(root)
    targets = []
    for c in changes:
        full = os.path.realpath(os.path.join(root, *c["path"].split("/")))
        if os.path.commonpath([base, full]) != base or full == base:
            raise ChangeRejected([f"作業領域の外です: {c['path']}"])
        real_rel = os.path.relpath(full, base).replace(os.sep, "/")      # 実体の場所（リンク先）でも、除外の場所に当たらないこと
        if _excluded(real_rel):
            raise ChangeRejected([f"書いてはいけない場所です: {c['path']}"])
        targets.append(full)
    for c, full in zip(changes, targets):
        if c.get("delete"):
            if os.path.isfile(full):
                os.remove(full)
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="") as f:
            f.write(c["content"])


def apply_changes_new(root, files):
    """保存した版（{パス: 内容}）から、作業領域を作り直す。"""
    import os
    os.makedirs(root, exist_ok=True)
    apply_changes(root, [{"path": p, "content": c} for p, c in files.items()])


def manifest_of(files):
    """{パス: 内容} から、manifest と同じ形の指紋を作る。"""
    return {p: hashlib.sha256(c.encode("utf-8")).hexdigest() for p, c in files.items()}
