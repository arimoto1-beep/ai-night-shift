"""既存の試験（変えずに通すこと）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL3764\tM53\tbook\t2026-03-04\t2\nL3772\tM11\tcd\t2026-03-09\t5\n   \nL3781\tM53\tdvd\t2026-04-02\t9\nL3785\tM38\tmagazine\t2026-04-15\t8\nL3788\tM11\tbook\t2026-04-20\t2\nL3793\tM53\tcd\t2026-04-27\t8\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL3797\tM53\tbook\t2026-05-01\t3\nL3801\tM11\tbook\t2026-10-21\n   \nL3797\tM11\tmagazine\t2026-04-13\t9\nL3807\t\tcd\t2026-11-05\t3\nL3812\tM11\tnosuch\t2026-06-12\t3\nL3817\tM11\tcd\t2026/05/03\t2\nL3824\tM11\tcd\t2026-02-30\t2\nL3830\tM38\tdvd\t2026-08-27\t0\nL3837\tM38\tdvd\t2026-05-24\t2.5\n\tM38\tdvd\t2026-04-02\t2\n'
REC = {'loan_id': 'L3854', 'member': 'M53', 'media': 'cd', 'date': '2026-02-26', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 546


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M11', 2, 516), ('M38', 1, 1288), ('M53', 3, 2856)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4660円\nM11: 2件 516円\nM38: 1件 1288円\nM53: 3件 2856円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'book': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
