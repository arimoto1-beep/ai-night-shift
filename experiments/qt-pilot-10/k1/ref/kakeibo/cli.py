"""コマンドラインの入口。main(argv) は終了コードを返す。"""

import argparse
import csv
import io
import os
import re
import sys

from . import config as cfg
from . import formats, reports
from .ledger import Ledger, LedgerError, classify, norm


def _month(text):
    m = re.match(r"^(\d{4})-(\d{2})$", text)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise argparse.ArgumentTypeError(f"YYYY-MM の形にしてください: {text}")
    return text


def parser():
    p = argparse.ArgumentParser(prog="kakeibo")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("import")
    s.add_argument("--ledger", required=True)
    s.add_argument("--config")
    s.add_argument("--account")
    s.add_argument("files", nargs="+")
    s = sub.add_parser("report")
    s.add_argument("--ledger", required=True)
    s.add_argument("--config")
    s.add_argument("--month", required=True, type=_month)
    s.add_argument("--format", choices=("text", "csv"), default="text")
    s = sub.add_parser("budget")
    s.add_argument("--ledger", required=True)
    s.add_argument("--config", required=True)
    s.add_argument("--month", required=True, type=_month)
    s = sub.add_parser("recurring")
    s.add_argument("--ledger", required=True)
    s = sub.add_parser("list")
    s.add_argument("--ledger", required=True)
    s.add_argument("--month", type=_month)
    s.add_argument("--category")
    s.add_argument("--account")
    s.add_argument("--search")
    s = sub.add_parser("set-category")
    s.add_argument("--ledger", required=True)
    s.add_argument("entry_id", type=int)
    s.add_argument("category")
    s = sub.add_parser("recategorize")
    s.add_argument("--ledger", required=True)
    s.add_argument("--config", required=True)
    s = sub.add_parser("export")
    s.add_argument("--ledger", required=True)
    s.add_argument("--month", required=True, type=_month)
    s.add_argument("--out", required=True)
    s = sub.add_parser("check-config")
    s.add_argument("--config", required=True)
    return p


def out(line=""):
    print(line, file=sys.stdout)


def err(line):
    print(line, file=sys.stderr)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        conf = cfg.load(getattr(args, "config", None))
    except cfg.ConfigError as exc:
        for e in exc.errors:
            err(f"設定の誤り: {e}")
        return 2
    if args.command == "check-config":
        out("設定に誤りはありません")
        return 0
    try:
        ledger = Ledger(args.ledger)
    except LedgerError as exc:
        err(str(exc))
        return 1
    return COMMANDS[args.command](args, conf, ledger)


def cmd_import(args, conf, ledger):
    total, failed = 0, False
    for path in args.files:
        label = os.path.basename(path)
        try:
            with open(path, "rb") as f:
                raw = f.read()
            kind, entries, errors = formats.read_statement(raw)
        except (OSError, formats.FormatError) as exc:
            err(f"{path}: {exc}")
            out(f"{label}: 取り込みませんでした")
            failed = True
            continue
        if errors:
            for number, reason in errors:
                err(f"{path}:{number}: {reason}")
            out(f"{label}: 取り込みませんでした")
            failed = True
            continue
        account = args.account or kind
        groups = {}
        for date, desc, amount in entries:
            groups.setdefault((date, desc, amount), []).append(None)
        added = 0
        existing = {k: ledger.count(account, k[0], k[2], k[1]) for k in groups}
        used = {}
        for date, desc, amount in entries:
            k = (date, desc, amount)
            used[k] = used.get(k, 0) + 1
            if used[k] > existing[k]:
                ledger.add(account, date, desc, amount, classify(desc, amount, conf))
                added += 1
        out(f"{label}: 形式{kind} {added}件を追加（重複 {len(entries) - added}件）")
        total += added
    ledger.save()
    out(f"合計 {total}件を追加")
    return 1 if failed else 0


def cmd_report(args, conf, ledger):
    for line in reports.report(ledger.month(args.month), conf, args.month, args.format):
        out(line)
    return 0


def cmd_budget(args, conf, ledger):
    for line in reports.budget(ledger.month(args.month), conf, args.month):
        out(line)
    return 0


def cmd_recurring(args, conf, ledger):
    for line in reports.recurring(ledger.entries):
        out(line)
    return 0


def cmd_list(args, conf, ledger):
    rows = sorted(ledger.entries, key=lambda e: (e["date"], e["id"]))
    if args.month:
        rows = [e for e in rows if e["date"][:7] == args.month]
    if args.category is not None:
        rows = [e for e in rows if e["category"] == args.category]
    if args.account is not None:
        rows = [e for e in rows if e["account"] == args.account]
    if args.search is not None:
        rows = [e for e in rows if norm(args.search) in norm(e["description"])]
    for e in rows:
        out("\t".join(str(x) for x in (e["id"], e["date"], e["account"], e["category"], e["amount"], e["description"])))
    out(f"{len(rows)}件")
    return 0


def cmd_set_category(args, conf, ledger):
    entry = ledger.get(args.entry_id)
    if entry is None:
        err(f"明細が見つかりません: {args.entry_id}")
        return 1
    entry["category"], entry["manual"] = args.category, True
    ledger.save()
    out(f"明細 {entry['id']} の分類を「{args.category}」に変更しました")
    return 0


def cmd_recategorize(args, conf, ledger):
    targets = [e for e in ledger.entries if not e.get("manual")]
    changed = 0
    for e in targets:
        new = classify(e["description"], e["amount"], conf)
        if new != e["category"]:
            e["category"] = new
            changed += 1
    ledger.save()
    out(f"再分類 {len(targets)}件（変更 {changed}件）")
    return 0


def cmd_export(args, conf, ledger):
    rows = ledger.month(args.month)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["日付", "口座", "分類", "金額", "摘要"])
    for e in rows:
        w.writerow([e["date"], e["account"], e["category"], e["amount"], e["description"]])
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        f.write(buf.getvalue())
    out(f"{len(rows)}件を書き出しました: {args.out}")
    return 0


COMMANDS = {"import": cmd_import, "report": cmd_report, "budget": cmd_budget, "recurring": cmd_recurring,
            "list": cmd_list, "set-category": cmd_set_category, "recategorize": cmd_recategorize,
            "export": cmd_export}
