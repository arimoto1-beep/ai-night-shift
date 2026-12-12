"""既存の試験（変えずに通すこと）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3109\tA62\teast\t2026-03-04\t7\nP3115\tA53\twest\t2026-03-09\t8\n   \nP3116\tA62\troof\t2026-04-02\t5\nP3122\tA45\tbasement\t2026-04-15\t6\nP3127\tA53\teast\t2026-04-20\t5\nP3131\tA62\twest\t2026-04-27\t2\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3138\tA62\teast\t2026-05-01\t9\nP3145\tA53\teast\t2026-11-24\n   \nP3138\tA53\troof\t2026-10-11\t5\nP3149\t\twest\t2026-02-04\t3\nP3157\tA53\tnosuch\t2026-02-07\t3\nP3161\tA53\twest\t2026/05/03\t2\nP3164\tA53\twest\t2026-02-30\t2\nP3173\tA45\troof\t2026-04-04\t0\nP3177\tA45\troof\t2026-03-16\t2.5\n\tA45\troof\t2026-08-06\t2\n'
REC = {'ticket_id': 'P3202', 'account': 'A62', 'zone': 'west', 'date': '2026-06-02', 'hours': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1169


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A45', 1, 888), ('A53', 2, 2321), ('A62', 3, 2623)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5832円\nA45: 1件 888円\nA53: 2件 2321円\nA62: 3件 2623円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'east': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
