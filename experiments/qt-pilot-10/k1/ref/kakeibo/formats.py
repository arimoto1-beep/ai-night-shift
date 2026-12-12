"""明細の3形式の判別と読み取り。"""

import csv
import datetime
import io
import re

HEADERS = {
    "A": ["日付", "摘要", "お支払金額", "お預り金額", "残高"],
    "B": ["取引日", "内容", "金額", "メモ"],
    "C": ["利用日", "利用店名", "利用金額", "支払区分", "備考"],
}
AMOUNT = re.compile(r"^[+-]?\d{1,3}(,\d{3})*$|^[+-]?\d+$")


class FormatError(Exception):
    """形式を判別できない、または読めないファイル。"""


def parse_amount(text):
    text = text.strip()
    if not AMOUNT.match(text):
        raise ValueError(f"金額として読めません: {text!r}")
    return int(text.replace(",", ""))


def parse_date(kind, text):
    text = text.strip()
    patterns = {"A": r"^(\d{4})/(\d{1,2})/(\d{1,2})$", "B": r"^(\d{4})-(\d{2})-(\d{2})$",
                "C": r"^(\d{4})年(\d{1,2})月(\d{1,2})日$"}
    m = re.match(patterns[kind], text)
    if not m:
        raise ValueError(f"日付として読めません: {text!r}")
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        raise ValueError(f"存在しない日付です: {text!r}") from None


def _rows(text):
    """(物理的な行番号, 列の一覧) の列。引用符の中の改行は扱わない（明細の CSV にはない）。"""
    for number, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        yield number, next(csv.reader(io.StringIO(line)))


def read_statement(raw):
    """バイト列を読み、(形式, 明細の一覧, 誤りの一覧) を返す。明細は (date, description, amount)。"""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise FormatError("UTF-8 として読めません") from None
    rows = list(_rows(text))
    if not rows:
        raise FormatError("見出しがありません")
    header = [c.strip() for c in rows[0][1]]
    kind = next((k for k, h in HEADERS.items() if h == header), None)
    if kind is None:
        raise FormatError("見出しから形式を判別できません")
    entries, errors = [], []
    for number, cells in rows[1:]:
        cells = [c.strip() for c in cells]
        if kind == "C" and cells and cells[0] == "合計":
            continue
        if len(cells) != len(header):
            errors.append((number, f"列の数が {len(cells)} です（{len(header)} のはず）"))
            continue
        try:
            entries.append(_entry(kind, cells))
        except ValueError as exc:
            errors.append((number, str(exc)))
    return kind, entries, errors


def _entry(kind, cells):
    date = parse_date(kind, cells[0])
    desc = cells[1]
    if not desc:
        raise ValueError("摘要が空です")
    if kind == "A":
        pay, dep = cells[2], cells[3]
        if bool(pay) == bool(dep):
            raise ValueError("お支払金額とお預り金額のどちらか一方だけに値が必要です")
        amount = -parse_amount(pay) if pay else parse_amount(dep)
        if (pay and amount > 0) or (dep and amount < 0):
            raise ValueError("金額の符号が正しくありません")
    elif kind == "B":
        amount = parse_amount(cells[2])
    else:
        amount = -parse_amount(cells[2])
    return date, desc, amount
