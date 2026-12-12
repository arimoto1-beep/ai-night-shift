"""集計・予算・定期的な支払いと表の書式。"""

import unicodedata

from .ledger import norm


def width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def name(text, w):
    return text + " " * max(0, w - width(text))


def money(value, w):
    return f"{value:,}".rjust(w)


def month_title(ym, what):
    y, m = ym.split("-")
    return f"{int(y)}年{int(m)}月の{what}"


def _expense_order(categories, config):
    order = []
    for rule in config["rules"]:
        if rule["category"] in categories and rule["category"] not in order:
            order.append(rule["category"])
    rest = sorted(c for c in categories if c not in order and c != "未分類")
    return order + rest + (["未分類"] if "未分類" in categories else [])


def totals(entries, config):
    income, expense = {}, {}
    for e in entries:
        if e["category"] == "振替":
            continue
        if e["category"] in config["income_categories"]:
            income[e["category"]] = income.get(e["category"], 0) + e["amount"]
        else:
            expense[e["category"]] = expense.get(e["category"], 0) - e["amount"]
    return income, expense


def report(entries, config, ym, fmt):
    income, expense = totals(entries, config)
    order = _expense_order(set(expense), config)
    if fmt == "csv":
        lines = ["分類,区分,金額"]
        lines += [f"{c},収入,{income[c]}" for c in config["income_categories"] if c in income]
        lines += [f"{c},支出,{expense[c]}" for c in order]
        return lines
    inc, exp = sum(income.values()), sum(expense.values())
    lines = [month_title(ym, "収支"), name("収入", 12) + money(inc, 10), name("支出", 12) + money(exp, 10),
             name("差額", 12) + money(inc - exp, 10), "", "分類別の支出"]
    lines += [name(c, 12) + money(expense[c], 10) for c in order] or ["（なし）"]
    return lines


def budget(entries, config, ym):
    if not config["has_budget"]:
        return ["予算が設定されていません"]
    _, expense = totals(entries, config)
    lines = [month_title(ym, "予算")]
    for cat, amount in config["budget"].items():
        spent = expense.get(cat, 0)
        state, diff = ("超過", spent - amount) if spent > amount else ("残り", amount - spent)
        lines.append(name(cat, 12) + "予算" + money(amount, 10) + "  支出" + money(spent, 10) + "  " + state + money(diff, 10))
    return lines


def _has_run(months, n=3):
    ordinals = sorted({int(m[:4]) * 12 + int(m[5:7]) for m in months})
    run = best = 1
    for a, b in zip(ordinals, ordinals[1:]):
        run = run + 1 if b == a + 1 else 1
        best = max(best, run)
    return bool(ordinals) and best >= n


def recurring(entries):
    groups = {}
    for e in entries:
        if e["amount"] < 0 and e["category"] != "振替":
            groups.setdefault((norm(e["description"]), e["amount"]), []).append(e)
    found = []
    for (key, amount), items in groups.items():
        months = {e["date"][:7] for e in items}
        if _has_run(months):
            latest = max(items, key=lambda e: (e["date"], e["id"]))
            found.append((-amount, key, latest["description"], sorted(months)))
    found.sort(key=lambda x: (-x[0], x[1]))
    lines = ["定期的な支払い"]
    for pay, _, desc, months in found:
        lines.append(f"{name(desc, 24)}{money(pay, 10)}  {len(months)}か月（{months[0]}〜{months[-1]}）")
    return lines if found else lines + ["定期的な支払いは見つかりませんでした"]
