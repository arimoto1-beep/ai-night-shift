"""試験の証跡（結果のフォルダ）の保全を助ける。証跡のフォルダ（原本）は読むだけ：何も書かない・変えない・消さない。AI は呼ばない。

  python -m systest.evidence manifest <証跡のフォルダ> --out <一覧.json>     # ファイルごとの大きさと SHA-256 の一覧を、フォルダの外に作る
  python -m systest.evidence verify   <証跡のフォルダ> <一覧.json>           # 一覧と照合する（変わった・なくなった・増えたファイル）
  python -m systest.evidence scan     <証跡のフォルダ>                       # 機密・個人の情報の混入を調べる（製品の機密検査＋場所や認証に関わる語）
  python -m systest.evidence copy     <証跡のフォルダ> <保管先> <一覧.json>   # 原本を照合 → 保管先に写しを作る → 写しを照合 → 原本をもう一度照合（原本は消さない）

- 一覧（manifest）は、相対の場所・大きさ・SHA-256 だけを持つ（ファイルの中身は持たない）。Git で管理してよい。
- verify は、保管した写し（別の場所・展開した書庫）にも使える：同じ一覧で、原本と写しが同じ内容かを確かめられる。
- copy は、保管先の下に、証跡のフォルダと同じ名前のフォルダを新しく作る。同じ名前がすでにあれば、何もしない（上書き・削除をしない）。
- scan は、見つけた箇所の種類と数だけを表示する（見つけた文字列そのものは、機密の検出については表示しない）。
終了コード: 0＝問題なし、1＝照合が合わない・機密の疑いがある、2＝使い方の誤り・読めない。
"""
import argparse
import getpass
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

SCHEMA = 1
# 機密ではないが、外へ出す前に人が見るもの（種類: 正規表現）
NOTES = {"利用者の名前": None, "メールアドレス": re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"), "利用者のフォルダ": re.compile(r"[A-Za-z]:\\\\?Users\\|/Users/|/home/|AppData", re.I),
         "絶対の場所": re.compile(r"[A-Za-z]:\\\\?[\w.-]+\\"), "認証の方式・契約のプラン": re.compile(r"プラン=|方式=|api_key_source|apiKeySource")}


def files_of(root):
    root = Path(root)
    return sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.relative_to(root).as_posix())


def digest(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def manifest(root):
    root = Path(root)
    fs = [{"path": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": digest(p)} for p in files_of(root)]
    whole = hashlib.sha256("\n".join(f"{f['sha256']}  {f['path']}" for f in fs).encode("utf-8")).hexdigest()
    return {"schema": SCHEMA, "name": root.name, "files": len(fs), "bytes": sum(f["bytes"] for f in fs), "sha256_of_list": whole, "entries": fs}


def verify(root, man):
    """{"changed": […], "missing": […], "extra": […]}"""
    cur = {f["path"]: f for f in manifest(root)["entries"]}
    old = {f["path"]: f for f in man["entries"]}
    return {"changed": sorted(p for p in old if p in cur and cur[p]["sha256"] != old[p]["sha256"]), "missing": sorted(p for p in old if p not in cur), "extra": sorted(p for p in cur if p not in old)}


def copy(root, dest_parent, man):
    """原本を照合し、保管先に写しを作り、写しと原本を照合する。戻り値：(終了コード, 説明の行)。原本は変えない。失敗しても、何も消さない。"""
    root, dest_parent = Path(root).resolve(), Path(dest_parent).resolve()
    dest = dest_parent / root.name
    if dest_parent == root or root in dest_parent.parents:
        return 2, ["エラー: 保管先は、証跡のフォルダの外にします（証跡のフォルダを変えないため）。何もしていません"]
    if dest.exists():
        return 2, [f"エラー: 保管先に、同じ名前がすでにあります（上書きしません）: {dest}。何もしていません"]
    if any(verify(root, man).values()):
        return 1, ["原本が、一覧と一致しません（python -m systest.evidence verify で確かめてください）。写しは作っていません"]
    L = [f"① 原本の照合: 一致（{man['files']} ファイル）"]
    dest_parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, dest)
    L.append(f"② 写しを作りました: {dest}")
    bad = verify(dest, man)
    L.append("③ 写しの照合: " + (f"一致（{man['files']} ファイル）" if not any(bad.values()) else "一致しません（写しは、そのまま残しています。保管に使わないでください）"))
    src_bad = verify(root, man)
    L.append("④ 原本の照合（写しの後）: " + ("一致（原本は変わっていません）" if not any(src_bad.values()) else "一致しません"))
    return (0 if not any(bad.values()) and not any(src_bad.values()) else 1), L


def scan(root):
    """(機密の疑いのあるファイル, {種類: {ファイル: 数}}, 文字として読めないファイル)"""
    from ai_night_shift.secrets import scan as secret_scan
    root = Path(root)
    notes = dict(NOTES, **{"利用者の名前": re.compile(re.escape(getpass.getuser()), re.I)})
    secrets, found, binary = [], {k: {} for k in notes}, []
    for p in files_of(root):
        rel = p.relative_to(root).as_posix()
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            binary.append(rel)
            continue
        if secret_scan(text):
            secrets.append(rel)
        for k, rx in notes.items():
            n = len(rx.findall(text))
            if n:
                found[k][rel] = n
    return secrets, found, binary


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(prog="python -m systest.evidence", description="試験の証跡の保全を助ける（読むだけ。AI は呼ばない）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("manifest", help="ファイルごとの大きさと SHA-256 の一覧を作る")
    p.add_argument("folder")
    p.add_argument("--out", required=True, help="一覧を書く場所（証跡のフォルダの外）")
    p = sub.add_parser("verify", help="一覧と照合する")
    p.add_argument("folder")
    p.add_argument("manifest")
    p = sub.add_parser("scan", help="機密・個人の情報の混入を調べる")
    p.add_argument("folder")
    p = sub.add_parser("copy", help="保管先に写しを作り、指紋で照合する（原本は消さない）")
    p.add_argument("folder")
    p.add_argument("dest", help="保管先のフォルダ（この下に、証跡のフォルダと同じ名前で写す）")
    p.add_argument("manifest")
    a = ap.parse_args(argv)
    root = Path(a.folder).resolve()
    if not root.is_dir():
        print(f"エラー: フォルダがありません: {root}", file=sys.stderr)
        return 2
    if a.cmd == "manifest":
        out = Path(a.out).resolve()
        if out == root or root in out.parents:
            print("エラー: 一覧は、証跡のフォルダの外に書きます（証跡のフォルダを変えないため）", file=sys.stderr)
            return 2
        if out.exists():
            print(f"エラー: すでにあります（上書きしません）: {out}", file=sys.stderr)
            return 2
        m = manifest(root)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"一覧を作りました: {out}（{m['files']} ファイル・{m['bytes']} バイト・全体の指紋 {m['sha256_of_list'][:16]}）")
        return 0
    if a.cmd == "verify":
        try:
            man = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
            r = verify(root, man)
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"エラー: 一覧を読めません: {e}", file=sys.stderr)
            return 2
        for k, lab in (("changed", "内容が変わった"), ("missing", "なくなった"), ("extra", "一覧にない（増えた）")):
            for x in r[k]:
                print(f"{lab}: {x}")
        ok = not any(r.values())
        print(f"照合: {'一致（' + str(man['files']) + ' ファイル）' if ok else '一致しません'}")
        return 0 if ok else 1
    if a.cmd == "copy":
        try:
            man = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
            rc, lines = copy(root, a.dest, man)
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"エラー: 写しを作れませんでした（原本は変えていません）: {e}", file=sys.stderr)
            return 2
        print("\n".join(lines))
        return rc
    secrets, found, binary = scan(root)
    print(f"機密の疑い（製品の機密検査）: {len(secrets)} ファイル" + ("" if not secrets else "\n  " + "\n  ".join(secrets)))
    for k, v in found.items():
        print(f"{k}: {len(v)} ファイル・{sum(v.values())} 箇所" + (f"（例: {next(iter(v))}）" if v else ""))
    if binary:
        print(f"文字として読めないファイル（調べていません）: {len(binary)} 件\n  " + "\n  ".join(binary[:10]))
    print("機密の検査は、決まった形の検出です。見つからないことは、機密がない保証ではありません。外へ出す前に、人が見てください。")
    return 1 if secrets else 0


if __name__ == "__main__":
    sys.exit(main())
