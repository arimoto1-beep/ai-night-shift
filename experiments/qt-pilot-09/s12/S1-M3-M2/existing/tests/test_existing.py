"""既存の試験（変えずに通すこと）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3191\tA69\teast\t2026-03-04\t9\nP3194\tA61\twest\t2026-03-09\t9\n   \nP3199\tA69\troof\t2026-04-02\t5\nP3208\tA82\tbasement\t2026-04-15\t4\nP3217\tA61\teast\t2026-04-20\t4\nP3219\tA69\twest\t2026-04-27\t5\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3220\tA69\teast\t2026-05-01\t4\nP3222\tA61\tbasement\t2026-06-20\n   \nP3220\tA61\troof\t2026-10-19\t4\nP3228\t\twest\t2026-04-19\t3\nP3237\tA61\tnosuch\t2026-04-14\t3\nP3244\tA61\twest\t2026/05/03\t2\nP3250\tA61\twest\t2026-02-30\t2\nP3253\tA82\troof\t2026-04-28\t0\nP3260\tA82\troof\t2026-07-28\t2.5\n\tA82\troof\t2026-10-23\t2\n'
REC = {'ticket_id': 'P3285', 'account': 'A69', 'zone': 'west', 'date': '2026-02-08', 'hours': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1897


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A61', 2, 3115), ('A69', 3, 4021), ('A82', 1, 1088)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 8224円\nA61: 2件 3115円\nA69: 3件 4021円\nA82: 1件 1088円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'east': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
