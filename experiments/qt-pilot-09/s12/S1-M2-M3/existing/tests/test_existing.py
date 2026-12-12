"""既存の試験（変えずに通すこと）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2554\tM84\tbook\t2025-03-04\t9\nL2557\tM79\tcd\t2025-03-09\t7\n   \nL2562\tM84\tdvd\t2025-04-02\t6\nL2565\tM60\tmagazine\t2025-04-15\t3\nL2573\tM79\tbook\t2025-04-20\t1\nL2578\tM84\tcd\t2025-04-27\t1\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2584\tM84\tbook\t2025-05-01\t3\nL2590\tM79\tmagazine\t2025-02-03\n   \nL2584\tM79\tmagazine\t2025-07-13\t9\nL2602\t\tcd\t2025-08-07\t3\nL2604\tM79\tnosuch\t2025-06-27\t3\nL2608\tM79\tcd\t2025/05/03\t2\nL2615\tM79\tcd\t2025-02-30\t2\nL2616\tM60\tdvd\t2025-11-01\t0\nL2620\tM60\tdvd\t2025-06-23\t2.5\n\tM60\tdvd\t2025-10-15\t2\n'
REC = {'loan_id': 'L2648', 'member': 'M84', 'media': 'cd', 'date': '2025-10-02', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1743


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M60', 1, 402), ('M79', 2, 1861), ('M84', 3, 1953)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4216円\nM60: 1件 402円\nM79: 2件 1861円\nM84: 3件 1953円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'book': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
