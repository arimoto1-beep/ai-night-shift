"""既存の試験（変えずに通すこと）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1274\tC29\tdry\t2025-03-04\t7\nS1283\tC52\tcold\t2025-03-09\t9\n   \nS1290\tC29\tfrozen\t2025-04-02\t9\nS1293\tC94\tbulk\t2025-04-15\t1\nS1300\tC52\tdry\t2025-04-20\t2\nS1309\tC29\tcold\t2025-04-27\t8\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1317\tC29\tdry\t2025-05-01\t2\nS1321\tC52\tcold\t2025-11-21\n   \nS1317\tC52\tbulk\t2025-11-08\t1\nS1325\t\tcold\t2025-04-04\t3\nS1328\tC52\tnosuch\t2025-08-15\t3\nS1335\tC52\tcold\t2025/05/03\t2\nS1341\tC52\tcold\t2025-02-30\t2\nS1343\tC94\tfrozen\t2025-01-16\t0\nS1344\tC94\tfrozen\t2025-11-14\t2.5\n\tC94\tfrozen\t2025-07-17\t2\n'
REC = {'lot_id': 'S1364', 'client': 'C29', 'shelf': 'cold', 'date': '2025-08-18', 'pallet_days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1659


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C29', 3, 4631), ('C52', 2, 2215), ('C94', 1, 262)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 7108円\nC29: 3件 4631円\nC52: 2件 2215円\nC94: 1件 262円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
