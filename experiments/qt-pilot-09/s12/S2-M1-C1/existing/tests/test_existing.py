"""既存の試験（変えずに通すこと）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3569\tU83\tcity\t2026-03-04\t2\nR3576\tU97\telectric\t2026-03-09\t6\n   \nR3585\tU83\tcargo\t2026-04-02\t5\nR3589\tU30\tkids\t2026-04-15\t7\nR3593\tU97\tcity\t2026-04-20\t9\nR3599\tU83\telectric\t2026-04-27\t9\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3608\tU83\tcity\t2026-05-01\t8\nR3616\tU97\tcity\t2026-03-22\n   \nR3608\tU97\telectric\t2026-03-24\t8\nR3623\t\telectric\t2026-08-01\t3\nR3630\tU97\tnosuch\t2026-04-12\t3\nR3635\tU97\telectric\t2026/05/03\t2\nR3644\tU97\telectric\t2026-02-30\t2\nR3647\tU30\tcargo\t2026-01-03\t0\nR3652\tU30\tcargo\t2026-05-11\t2.5\n\tU30\tcargo\t2026-06-15\t2\n'
REC = {'ride_id': 'R3672', 'rider': 'U83', 'bike': 'electric', 'date': '2026-02-23', 'blocks': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 245


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U30', 1, 1204), ('U83', 3, 839), ('U97', 2, 1848)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3891円\nU30: 1件 1204円\nU83: 3件 839円\nU97: 2件 1848円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'city': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
