"""既存の試験（変えずに通すこと）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2084\tT33\tsmall\t2025-03-04\t6\nB2088\tT78\tmedium\t2025-03-09\t7\n   \nB2094\tT33\tlarge\t2025-04-02\t8\nB2103\tT53\thall\t2025-04-15\t6\nB2112\tT78\tsmall\t2025-04-20\t2\nB2116\tT33\tmedium\t2025-04-27\t8\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2119\tT33\tsmall\t2025-05-01\t1\nB2120\tT78\tmedium\t2025-01-06\n   \nB2119\tT78\tsmall\t2025-01-08\t5\nB2130\t\tmedium\t2025-08-13\t3\nB2139\tT78\tnosuch\t2025-09-13\t3\nB2148\tT78\tmedium\t2025/05/03\t2\nB2149\tT78\tmedium\t2025-02-30\t2\nB2154\tT53\tlarge\t2025-07-23\t0\nB2155\tT53\tlarge\t2025-05-07\t2.5\n\tT53\tlarge\t2025-11-15\t2\n'
REC = {'booking_id': 'B2187', 'team': 'T33', 'room': 'medium', 'date': '2025-05-03', 'slots': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 868


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T33', 3, 2918), ('T53', 1, 546), ('T78', 2, 1230)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4694円\nT33: 3件 2918円\nT53: 1件 546円\nT78: 2件 1230円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
