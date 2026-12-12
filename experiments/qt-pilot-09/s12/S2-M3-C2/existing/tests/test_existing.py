"""既存の試験（変えずに通すこと）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2640\tT53\tsmall\t2026-03-04\t7\nB2643\tT79\tmedium\t2026-03-09\t6\n   \nB2651\tT53\tlarge\t2026-04-02\t7\nB2657\tT83\thall\t2026-04-15\t5\nB2663\tT79\tsmall\t2026-04-20\t2\nB2670\tT53\tmedium\t2026-04-27\t7\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2674\tT53\tsmall\t2026-05-01\t6\nB2680\tT79\thall\t2026-04-24\n   \nB2674\tT79\tsmall\t2026-10-14\t8\nB2690\t\tmedium\t2026-11-20\t3\nB2692\tT79\tnosuch\t2026-07-27\t3\nB2698\tT79\tmedium\t2026/05/03\t2\nB2702\tT79\tmedium\t2026-02-30\t2\nB2703\tT83\tlarge\t2026-11-25\t0\nB2709\tT83\tlarge\t2026-03-22\t2.5\n\tT83\tlarge\t2026-02-01\t2\n'
REC = {'booking_id': 'B2731', 'team': 'T53', 'room': 'medium', 'date': '2026-06-17', 'slots': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 518


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T53', 3, 3367), ('T79', 2, 722), ('T83', 1, 975)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5064円\nT53: 3件 3367円\nT79: 2件 722円\nT83: 1件 975円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
