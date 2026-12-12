"""既存の試験（変えずに通すこと）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2093\tC84\tdry\t2026-03-04\t7\nS2097\tC29\tcold\t2026-03-09\t2\n   \nS2100\tC84\tfrozen\t2026-04-02\t3\nS2104\tC89\tbulk\t2026-04-15\t4\nS2107\tC29\tdry\t2026-04-20\t7\nS2109\tC84\tcold\t2026-04-27\t1\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2110\tC84\tdry\t2026-05-01\t8\nS2119\tC29\tcold\t2026-03-20\n   \nS2110\tC29\tcold\t2026-02-22\t1\nS2121\t\tcold\t2026-09-28\t3\nS2128\tC29\tnosuch\t2026-03-08\t3\nS2132\tC29\tcold\t2026/05/03\t2\nS2133\tC29\tcold\t2026-02-30\t2\nS2137\tC89\tfrozen\t2026-11-05\t0\nS2141\tC89\tfrozen\t2026-03-13\t2.5\n\tC89\tfrozen\t2026-08-13\t2\n'
REC = {'lot_id': 'S2157', 'client': 'C84', 'shelf': 'cold', 'date': '2026-03-20', 'pallet_days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1652


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C29', 2, 2271), ('C84', 3, 2332), ('C89', 1, 924)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5527円\nC29: 2件 2271円\nC84: 3件 2332円\nC89: 1件 924円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
