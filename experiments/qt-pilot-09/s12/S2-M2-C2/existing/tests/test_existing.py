"""既存の試験（変えずに通すこと）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1285\tM63\tbook\t2026-03-04\t5\nL1290\tM81\tcd\t2026-03-09\t6\n   \nL1293\tM63\tdvd\t2026-04-02\t2\nL1296\tM38\tmagazine\t2026-04-15\t7\nL1302\tM81\tbook\t2026-04-20\t4\nL1309\tM63\tcd\t2026-04-27\t6\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1314\tM63\tbook\t2026-05-01\t4\nL1323\tM81\tbook\t2026-06-20\n   \nL1314\tM81\tcd\t2026-08-22\t8\nL1329\t\tcd\t2026-11-26\t3\nL1331\tM81\tnosuch\t2026-07-01\t3\nL1337\tM81\tcd\t2026/05/03\t2\nL1345\tM81\tcd\t2026-02-30\t2\nL1347\tM38\tdvd\t2026-02-11\t0\nL1350\tM38\tdvd\t2026-08-04\t2.5\n\tM38\tdvd\t2026-04-01\t2\n'
REC = {'loan_id': 'L1369', 'member': 'M63', 'media': 'cd', 'date': '2026-11-09', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 875


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M38', 1, 364), ('M63', 3, 1774), ('M81', 2, 1454)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3592円\nM38: 1件 364円\nM63: 3件 1774円\nM81: 2件 1454円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'book': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
