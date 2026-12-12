"""既存の試験（変えずに通すこと）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1695\tM52\tbook\t2025-03-04\t1\nL1697\tM29\tcd\t2025-03-09\t5\n   \nL1705\tM52\tdvd\t2025-04-02\t9\nL1712\tM97\tmagazine\t2025-04-15\t4\nL1719\tM29\tbook\t2025-04-20\t5\nL1725\tM52\tcd\t2025-04-27\t1\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1733\tM52\tbook\t2025-05-01\t6\nL1736\tM29\tbook\t2025-01-01\n   \nL1733\tM29\tbook\t2025-11-26\t5\nL1752\t\tcd\t2025-07-17\t3\nL1755\tM29\tnosuch\t2025-02-12\t3\nL1758\tM29\tcd\t2025/05/03\t2\nL1762\tM29\tcd\t2025-02-30\t2\nL1767\tM97\tdvd\t2025-03-07\t0\nL1771\tM97\tdvd\t2025-04-28\t2.5\n\tM97\tdvd\t2025-11-23\t2\n'
REC = {'loan_id': 'L1788', 'member': 'M52', 'media': 'cd', 'date': '2025-09-07', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1757


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M29', 2, 1460), ('M52', 3, 985), ('M97', 1, 500)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 2945円\nM29: 2件 1460円\nM52: 3件 985円\nM97: 1件 500円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'book': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
