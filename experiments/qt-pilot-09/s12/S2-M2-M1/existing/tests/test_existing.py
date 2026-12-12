"""既存の試験（変えずに通すこと）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1937\tA66\teast\t2025-03-04\t6\nP1943\tA26\twest\t2025-03-09\t7\n   \nP1951\tA66\troof\t2025-04-02\t4\nP1957\tA83\tbasement\t2025-04-15\t1\nP1959\tA26\teast\t2025-04-20\t7\nP1963\tA66\twest\t2025-04-27\t8\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1968\tA66\teast\t2025-05-01\t9\nP1975\tA26\tbasement\t2025-04-27\n   \nP1968\tA26\twest\t2025-01-23\t2\nP1986\t\twest\t2025-04-20\t3\nP1994\tA26\tnosuch\t2025-08-01\t3\nP1995\tA26\twest\t2025/05/03\t2\nP2004\tA26\twest\t2025-02-30\t2\nP2008\tA83\troof\t2025-10-22\t0\nP2016\tA83\troof\t2025-03-20\t2.5\n\tA83\troof\t2025-09-01\t2\n'
REC = {'ticket_id': 'P2032', 'account': 'A66', 'zone': 'west', 'date': '2025-04-14', 'hours': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1582


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A26', 2, 2534), ('A66', 3, 2940), ('A83', 1, 163)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5637円\nA26: 2件 2534円\nA66: 3件 2940円\nA83: 1件 163円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'east': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
