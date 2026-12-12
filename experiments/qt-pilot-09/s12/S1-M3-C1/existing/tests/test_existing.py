"""既存の試験（変えずに通すこと）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1923\tC38\tdry\t2026-03-04\t3\nS1932\tC92\tcold\t2026-03-09\t8\n   \nS1939\tC38\tfrozen\t2026-04-02\t6\nS1943\tC50\tbulk\t2026-04-15\t2\nS1949\tC92\tdry\t2026-04-20\t8\nS1953\tC38\tcold\t2026-04-27\t1\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1957\tC38\tdry\t2026-05-01\t3\nS1962\tC92\tdry\t2026-06-10\n   \nS1957\tC92\tfrozen\t2026-07-15\t5\nS1969\t\tcold\t2026-02-24\t3\nS1977\tC92\tnosuch\t2026-07-19\t3\nS1979\tC92\tcold\t2026/05/03\t2\nS1984\tC92\tcold\t2026-02-30\t2\nS1989\tC50\tfrozen\t2026-01-23\t0\nS1998\tC50\tfrozen\t2026-07-02\t2.5\n\tC50\tfrozen\t2026-09-23\t2\n'
REC = {'lot_id': 'S2020', 'client': 'C38', 'shelf': 'cold', 'date': '2026-05-05', 'pallet_days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1365


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C38', 3, 2370), ('C50', 1, 432), ('C92', 2, 3744)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 6546円\nC38: 3件 2370円\nC50: 1件 432円\nC92: 2件 3744円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
