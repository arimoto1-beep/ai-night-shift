"""既存の試験（変えずに通すこと）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1063\tT35\tsmall\t2026-03-04\t8\nB1070\tT12\tmedium\t2026-03-09\t2\n   \nB1079\tT35\tlarge\t2026-04-02\t3\nB1086\tT49\thall\t2026-04-15\t4\nB1087\tT12\tsmall\t2026-04-20\t4\nB1095\tT35\tmedium\t2026-04-27\t5\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1102\tT35\tsmall\t2026-05-01\t5\nB1103\tT12\tmedium\t2026-07-01\n   \nB1102\tT12\tlarge\t2026-11-12\t5\nB1115\t\tmedium\t2026-04-24\t3\nB1123\tT12\tnosuch\t2026-07-12\t3\nB1129\tT12\tmedium\t2026/05/03\t2\nB1131\tT12\tmedium\t2026-02-30\t2\nB1136\tT49\tlarge\t2026-03-10\t0\nB1145\tT49\tlarge\t2026-06-11\t2.5\n\tT49\tlarge\t2026-04-26\t2\n'
REC = {'booking_id': 'B1162', 'team': 'T35', 'room': 'medium', 'date': '2026-08-21', 'slots': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 882


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T12', 2, 500), ('T35', 3, 1219), ('T49', 1, 1116)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 2835円\nT12: 2件 500円\nT35: 3件 1219円\nT49: 1件 1116円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
