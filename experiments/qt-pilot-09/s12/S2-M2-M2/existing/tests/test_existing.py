"""既存の試験（変えずに通すこと）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1786\tT41\tsmall\t2025-03-04\t3\nB1793\tT45\tmedium\t2025-03-09\t2\n   \nB1794\tT41\tlarge\t2025-04-02\t7\nB1801\tT13\thall\t2025-04-15\t7\nB1810\tT45\tsmall\t2025-04-20\t1\nB1813\tT41\tmedium\t2025-04-27\t6\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1821\tT41\tsmall\t2025-05-01\t3\nB1829\tT45\tlarge\t2025-07-03\n   \nB1821\tT45\tlarge\t2025-08-03\t3\nB1836\t\tmedium\t2025-01-28\t3\nB1844\tT45\tnosuch\t2025-07-01\t3\nB1845\tT45\tmedium\t2025/05/03\t2\nB1848\tT45\tmedium\t2025-02-30\t2\nB1856\tT13\tlarge\t2025-10-12\t0\nB1865\tT13\tlarge\t2025-01-17\t2.5\n\tT13\tlarge\t2025-02-27\t2\n'
REC = {'booking_id': 'B1879', 'team': 'T41', 'room': 'medium', 'date': '2025-11-06', 'slots': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1799


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T13', 1, 399), ('T41', 3, 3641), ('T45', 2, 691)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4731円\nT13: 1件 399円\nT41: 3件 3641円\nT45: 2件 691円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
