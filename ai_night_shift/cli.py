"""ans コマンド。S1：add / list / show / import / amend / redact / delete / doctor / init。"""
import argparse
import sys
from pathlib import Path

from . import __version__, fsutil, gitx
from .fsutil import StoreError
from .inbox import Inbox, data_dir

COMMANDS = ["add", "list", "show", "import", "amend", "redact", "delete", "doctor", "init", "version"]


def _out(s=""):
    print(s)


def _read_input(args):
    if getattr(args, "file", None):
        return Path(args.file).read_bytes()
    text = getattr(args, "text", None)
    if text:
        return " ".join(text).encode("utf-8")
    if sys.stdin.isatty():
        print("内容を入力してください（終わりは Ctrl-Z→Enter（Windows）／Ctrl-D（その他））:", file=sys.stderr)
    return sys.stdin.buffer.read()


def _first_line(b, n=60):
    s = b.decode("utf-8", errors="replace").strip().splitlines()
    s = s[0] if s else ""
    return s if len(s) <= n else s[: n - 1] + "…"


def cmd_add(args, box):
    data = _read_input(args)
    meta = box.add(data, source="cli", tags=args.tag or [])
    _out(f"登録しました: {meta['id']}")
    if meta.get("dup_of"):
        _out(f"  （同じ内容がすでにあります: {meta['dup_of']}。重複の印だけ付けました）")
    if meta["secret_suspect"]:
        _out("  【注意】機密の疑い: " + ", ".join(meta["secret_suspect"])
             + "。保存はローカルのみで、外部の AI へは送られません。誤登録なら ans redact／ans delete で直せます")
    return 0


def cmd_list(args, box):
    imported = box.import_drop()
    if imported:
        _out(f"drop/ から {len(imported)} 件を取り込みました")
    rows = box.all_meta()
    if not args.all:
        rows = [m for m in rows if not m.get("deleted")]
    if args.limit:
        rows = rows[-args.limit:]
    if not rows:
        _out("（登録はありません）")
        return 0
    for m in rows:
        if m.get("deleted"):
            _out(f"{m['id']}  [削除済み]")
            continue
        _, text = box.get(m["id"])
        flags = []
        if m.get("dup_of"):
            flags.append("重複")
        if m.get("secret_suspect"):
            flags.append("機密の疑い")
        if m.get("revision", 1) > 1:
            flags.append(f"訂正{m['revision'] - 1}")
        if m.get("possibly_incomplete"):
            flags.append("途中で途切れた可能性")
        f = f" [{' / '.join(flags)}]" if flags else ""
        _out(f"{m['id']}  {_first_line(text or b'')}{f}")
    return 0


def cmd_show(args, box):
    eid = box.resolve(args.id)
    meta, text = box.get(eid)
    if meta.get("deleted"):
        _out(f"{eid}: 削除済み（{meta.get('deleted_utc')}）理由: {meta.get('reason') or '—'}")
        return 0
    if args.raw:
        sys.stdout.flush()
        sys.stdout.buffer.write(text)
        sys.stdout.buffer.flush()
        return 0
    _out(f"ID: {eid}")
    _out(f"登録: {meta['created_utc']}  サイズ: {meta['bytes']} バイト  版: {meta.get('revision', 1)}  出所: {meta.get('source')}")
    if meta.get("dup_of"):
        _out(f"重複: {meta['dup_of']}")
    if meta.get("secret_suspect"):
        _out("機密の疑い: " + ", ".join(meta["secret_suspect"]))
    if not box.verify(eid):
        _out("【警告】本文のハッシュがメタと一致しません。ans doctor を実行してください")
    _out("-" * 40)
    _out(text.decode("utf-8", errors="replace"))
    return 0


def cmd_import(args, box):
    ids = box.import_drop()
    _out(f"{len(ids)} 件を取り込みました" if ids else "取り込むファイルはありません（置き場所: " + str(box.data / "drop") + "）")
    return 0


def cmd_amend(args, box):
    eid = box.resolve(args.id)
    if not (args.file or args.text):
        raise StoreError("新しい内容を指定してください（例: ans amend <id> \"新しい文\"、--file F）")
    box.amend(eid, _read_input(args), reason=args.reason or "")
    _out(f"訂正しました: {eid}（前の版は history/ に残しています）")
    return 0


def cmd_redact(args, box):
    eid = box.resolve(args.id)
    _, n = box.redact(eid, args.match, reason=args.reason or "")
    _out(f"{n} か所を [REDACTED] に置き換えました: {eid}（前の版は残していません）")
    return 0


def cmd_delete(args, box):
    eid = box.resolve(args.id)
    box.delete(eid, reason=args.reason or "")
    _out(f"本文を削除しました: {eid}（ID・時刻・理由・ハッシュの墓標だけ残ります）")
    return 0


def cmd_doctor(args, box):
    rep, problems = box.doctor()
    for r in rep:
        _out(r)
    _out(f"検査完了：自動で直した/確認した項目 {len(rep) - problems} 件、人間の確認が要る問題 {problems} 件")
    return 1 if problems else 0


def cmd_init(args, box):
    box.ensure()
    for sub in ("inbox", "drop", "events"):
        (box.data / sub).mkdir(parents=True, exist_ok=True)
    lines, tracked = gitx.init_exclude(box.data, args.repo)
    for l in lines:
        _out(l)
    _out(f"データの場所: {box.data}")
    return 0


def build():
    ap = argparse.ArgumentParser(prog="ans", description="AI夜勤：思いついた要望をそのまま登録する（S1）")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("add", help="登録する（引数・標準入力・--file）")
    p.add_argument("text", nargs="*")
    p.add_argument("--file", "-f")
    p.add_argument("--tag", "-t", action="append")
    p = sub.add_parser("list", help="一覧")
    p.add_argument("--all", action="store_true", help="削除済みも表示")
    p.add_argument("-n", "--limit", type=int)
    p = sub.add_parser("show", help="1件を表示")
    p.add_argument("id")
    p.add_argument("--raw", action="store_true", help="本文だけをそのまま出力")
    sub.add_parser("import", help="data/drop/ に置いたファイルを取り込む")
    p = sub.add_parser("amend", help="人間による訂正（前の版は残す）")
    p.add_argument("id")
    p.add_argument("text", nargs="*")
    p.add_argument("--file", "-f")
    p.add_argument("--reason")
    p = sub.add_parser("redact", help="機密などの部分を消す（前の版は残さない）")
    p.add_argument("id")
    p.add_argument("--match", "-m", action="append", required=True, help="消す文字列（複数可）")
    p.add_argument("--reason")
    p = sub.add_parser("delete", help="本文を削除（墓標だけ残す）")
    p.add_argument("id")
    p.add_argument("--reason")
    sub.add_parser("doctor", help="異常終了からの復元と整合性の検査")
    p = sub.add_parser("init", help="データの場所を作り、.git/info/exclude に除外を追記する")
    p.add_argument("--repo", help="Git リポジトリ（省略時はデータの場所から探す）")
    sub.add_parser("version")
    return ap


LOCKED = {"amend", "redact", "delete", "doctor", "import", "list"}


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        build().print_help()
        return 0
    first = argv[0]
    if first not in COMMANDS and not first.startswith("-"):
        if len(argv) == 1 and first.isascii() and first.isalpha() and len(first) <= 12:
            print(f"不明なコマンド: {first}。登録するなら: ans add \"{first}\"", file=sys.stderr)
            return 2
        argv = ["add"] + argv  # ans "思いつき" で登録できる
    args = build().parse_args(argv)
    if args.cmd == "version":
        _out(__version__)
        return 0
    box = Inbox()
    handler = globals()["cmd_" + args.cmd]
    try:
        if args.cmd == "add":
            return handler(args, box)  # 登録はロックを取らない（Run が動いていても妨げない）
        if args.cmd == "init":
            return handler(args, box)
        box.ensure()
        box.data.mkdir(parents=True, exist_ok=True)
        if args.cmd in LOCKED:
            with fsutil.Lock(box.data):
                return handler(args, box)
        return handler(args, box)
    except StoreError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"エラー: ファイルが見つかりません: {e.filename}", file=sys.stderr)
        return 2
