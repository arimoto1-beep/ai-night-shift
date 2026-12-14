"""N-4：コードの成果物の取り出しと、同一性の確認。AI夜勤はコードを実行しない（実行は、人間が対象プロジェクトの既存の環境で行う）。
既存のファイルは上書きしない（内容が同じなら何もしない）。取り出し先は、AI夜勤の管理領域・作業領域・パッケージの中を指定できない。標準ライブラリのみ。"""
import hashlib
import os
from pathlib import Path, PurePosixPath

from . import workspace as W
from .fsutil import StoreError
from .secrets import scan


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _inside(child, parent):
    c, p = os.path.realpath(child), os.path.realpath(parent)
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:                      # 別のドライブ
        return False


def _same(full, text):
    with open(full, "rb") as f:
        return f.read() == text.encode("utf-8")


def _target(dest, rel):
    """取り出し先の中の、ファイルの実パス。パスが不正・外に出る・除外対象なら StoreError。"""
    pp = PurePosixPath(rel)
    if "\\" in rel or rel.startswith("/") or ":" in rel or ".." in pp.parts or "" in rel.split("/") or W._excluded(rel):
        raise StoreError(f"取り出せないパスです（相対パスだけ。除外対象は取り出さない）: {rel}")
    full = os.path.join(dest, *rel.split("/"))
    if not _inside(full, dest):
        raise StoreError(f"取り出し先の外に出るパスです: {rel}")
    return full


def check_dest(dest, forbidden):
    if not str(dest).strip():
        raise StoreError("取り出し先を指定してください")
    for f in forbidden:
        if f and _inside(dest, f):
            raise StoreError(f"AI夜勤の管理領域・作業領域・プログラムの中には取り出せません: {f}")
    if ".git" in Path(os.path.realpath(dest)).parts:
        raise StoreError(".git の中には取り出せません")
    if os.path.exists(dest) and not os.path.isdir(dest):
        raise StoreError("取り出し先がフォルダではありません")


def plan(files, dest):
    """取り出し前の確認（何も書かない）：{"new": [...], "same": [...], "conflict": [...]}。"""
    out = {"new": [], "same": [], "conflict": []}
    for rel, text in sorted(files.items()):
        full = _target(dest, rel)
        if os.path.islink(full):
            out["conflict"].append(rel)
        elif not os.path.exists(full):
            out["new"].append(rel)
        elif os.path.isfile(full) and _same(full, text):
            out["same"].append(rel)
        else:
            out["conflict"].append(rel)
    return out


def export(files, dest, forbidden):
    """成果物の版のファイルを dest に書く。1つでも既存の別の内容があれば、何も書かずに拒否する（上書きしない）。"""
    check_dest(dest, forbidden)
    p = plan(files, dest)
    if p["conflict"]:
        raise StoreError("すでに別の内容のファイルがあるため、取り出しません（上書きしません）: " + ", ".join(p["conflict"])
                         + "。空のフォルダか、別の場所を指定してください")
    for rel in p["new"]:
        full = _target(dest, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "x", encoding="utf-8", newline="") as f:           # "x"：存在すれば失敗（上書きしない）
            f.write(files[rel])
    return p


def check(files, dest):
    """取り出したファイルが、版と同一か：{"ok", "missing", "modified"}。"""
    missing, modified = [], []
    for rel, text in sorted(files.items()):
        full = _target(dest, rel)
        if not os.path.isfile(full) or os.path.islink(full):
            missing.append(rel)
        elif not _same(full, text):
            modified.append(rel)
    return {"ok": not missing and not modified, "missing": missing, "modified": modified}


def read_evidence(path, limit=1500, cap=200_000):
    """人間が実行した結果のファイルを、記録用に要約する（名前・指紋・大きさ・冒頭）。機密の疑いがあれば冒頭は載せない。"""
    if not os.path.isfile(path):
        raise StoreError(f"結果のファイルが見つかりません: {path}")
    with open(path, "rb") as f:
        raw = f.read(cap + 1)
    if len(raw) > cap:
        raise StoreError(f"結果のファイルが大きすぎます（{cap} バイトまで）")
    text = raw.decode("utf-8", errors="replace")
    rec = {"name": os.path.basename(path), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    if scan(text):
        rec["excerpt"] = None
        rec["note"] = "機密の疑いがあるため、冒頭は記録しません（指紋だけ）"
    else:
        rec["excerpt"] = text[:limit]
    return rec
