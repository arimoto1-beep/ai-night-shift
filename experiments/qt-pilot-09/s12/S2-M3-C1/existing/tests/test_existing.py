"""既存の試験（変えずに通すこと）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1556\tA97\teast\t2026-03-04\t6\nP1557\tA67\twest\t2026-03-09\t8\n   \nP1565\tA97\troof\t2026-04-02\t3\nP1566\tA51\tbasement\t2026-04-15\t9\nP1574\tA67\teast\t2026-04-20\t8\nP1577\tA97\twest\t2026-04-27\t3\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1585\tA97\teast\t2026-05-01\t4\nP1592\tA67\teast\t2026-10-08\n   \nP1585\tA67\twest\t2026-08-22\t1\nP1607\t\twest\t2026-02-23\t3\nP1610\tA67\tnosuch\t2026-05-21\t3\nP1617\tA67\twest\t2026/05/03\t2\nP1625\tA67\twest\t2026-02-30\t2\nP1627\tA51\troof\t2026-05-03\t0\nP1631\tA51\troof\t2026-06-16\t2.5\n\tA51\troof\t2026-04-23\t2\n'
REC = {'ticket_id': 'P1653', 'account': 'A97', 'zone': 'west', 'date': '2026-11-23', 'hours': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1197


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A51', 1, 1809), ('A67', 2, 3656), ('A97', 3, 2727)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 8192円\nA51: 1件 1809円\nA67: 2件 3656円\nA97: 3件 2727円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'east': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
