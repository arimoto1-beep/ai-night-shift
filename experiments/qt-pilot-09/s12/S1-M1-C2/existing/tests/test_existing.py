"""既存の試験（変えずに通すこと）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3946\tA96\teast\t2025-03-04\t9\nP3955\tA52\twest\t2025-03-09\t7\n   \nP3958\tA96\troof\t2025-04-02\t2\nP3961\tA63\tbasement\t2025-04-15\t6\nP3967\tA52\teast\t2025-04-20\t4\nP3972\tA96\twest\t2025-04-27\t3\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3975\tA96\teast\t2025-05-01\t1\nP3982\tA52\teast\t2025-09-08\n   \nP3975\tA52\teast\t2025-09-17\t3\nP3989\t\twest\t2025-10-24\t3\nP3998\tA52\tnosuch\t2025-11-07\t3\nP3999\tA52\twest\t2025/05/03\t2\nP4000\tA52\twest\t2025-02-30\t2\nP4008\tA63\troof\t2025-11-02\t0\nP4011\tA63\troof\t2025-08-19\t2.5\n\tA63\troof\t2025-11-05\t2\n'
REC = {'ticket_id': 'P4036', 'account': 'A96', 'zone': 'west', 'date': '2025-10-24', 'hours': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1932


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A52', 2, 2736), ('A63', 1, 750), ('A96', 3, 3063)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 6549円\nA52: 2件 2736円\nA63: 1件 750円\nA96: 3件 3063円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'east': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
