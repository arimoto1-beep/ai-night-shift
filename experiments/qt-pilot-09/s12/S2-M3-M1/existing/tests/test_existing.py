"""既存の試験（変えずに通すこと）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3857\tU75\tcity\t2025-03-04\t6\nR3866\tU23\telectric\t2025-03-09\t4\n   \nR3872\tU75\tcargo\t2025-04-02\t2\nR3874\tU86\tkids\t2025-04-15\t8\nR3877\tU23\tcity\t2025-04-20\t3\nR3880\tU75\telectric\t2025-04-27\t1\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3884\tU75\tcity\t2025-05-01\t3\nR3890\tU23\telectric\t2025-07-14\n   \nR3884\tU23\telectric\t2025-10-11\t8\nR3897\t\telectric\t2025-08-01\t3\nR3898\tU23\tnosuch\t2025-05-28\t3\nR3904\tU23\telectric\t2025/05/03\t2\nR3912\tU23\telectric\t2025-02-30\t2\nR3916\tU86\tcargo\t2025-09-21\t0\nR3923\tU86\tcargo\t2025-07-24\t2.5\n\tU86\tcargo\t2025-11-06\t2\n'
REC = {'ride_id': 'R3942', 'rider': 'U75', 'bike': 'electric', 'date': '2025-08-25', 'blocks': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1995


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U23', 2, 1395), ('U75', 3, 973), ('U86', 1, 672)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3040円\nU23: 2件 1395円\nU75: 3件 973円\nU86: 1件 672円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'city': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
