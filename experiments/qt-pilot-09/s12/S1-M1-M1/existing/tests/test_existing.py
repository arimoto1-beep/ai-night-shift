"""既存の試験（変えずに通すこと）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB3870\tT15\tsmall\t2025-03-04\t6\nB3876\tT55\tmedium\t2025-03-09\t1\n   \nB3881\tT15\tlarge\t2025-04-02\t1\nB3887\tT75\thall\t2025-04-15\t2\nB3896\tT55\tsmall\t2025-04-20\t4\nB3901\tT15\tmedium\t2025-04-27\t2\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB3905\tT15\tsmall\t2025-05-01\t4\nB3908\tT55\tlarge\t2025-06-08\n   \nB3905\tT55\thall\t2025-09-14\t9\nB3925\t\tmedium\t2025-10-19\t3\nB3926\tT55\tnosuch\t2025-07-23\t3\nB3933\tT55\tmedium\t2025/05/03\t2\nB3936\tT55\tmedium\t2025-02-30\t2\nB3938\tT75\tlarge\t2025-03-19\t0\nB3943\tT75\tlarge\t2025-02-14\t2.5\n\tT75\tlarge\t2025-08-07\t2\n'
REC = {'booking_id': 'B3972', 'team': 'T15', 'room': 'medium', 'date': '2025-05-02', 'slots': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 665


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T15', 3, 2020), ('T55', 2, 1159), ('T75', 1, 150)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3329円\nT15: 3件 2020円\nT55: 2件 1159円\nT75: 1件 150円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
