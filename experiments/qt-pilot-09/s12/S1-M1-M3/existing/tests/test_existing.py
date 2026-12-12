"""既存の試験（変えずに通すこと）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1302\tC95\tdry\t2025-03-04\t8\nS1303\tC33\tcold\t2025-03-09\t3\n   \nS1304\tC95\tfrozen\t2025-04-02\t7\nS1308\tC63\tbulk\t2025-04-15\t9\nS1313\tC33\tdry\t2025-04-20\t8\nS1319\tC95\tcold\t2025-04-27\t4\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1320\tC95\tdry\t2025-05-01\t3\nS1329\tC33\tcold\t2025-02-02\n   \nS1320\tC33\tdry\t2025-01-08\t2\nS1341\t\tcold\t2025-04-12\t3\nS1346\tC33\tnosuch\t2025-02-16\t3\nS1352\tC33\tcold\t2025/05/03\t2\nS1360\tC33\tcold\t2025-02-30\t2\nS1369\tC63\tfrozen\t2025-04-21\t0\nS1377\tC63\tfrozen\t2025-04-07\t2.5\n\tC63\tfrozen\t2025-03-05\t2\n'
REC = {'lot_id': 'S1395', 'client': 'C95', 'shelf': 'cold', 'date': '2025-11-16', 'pallet_days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 952


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C33', 2, 880), ('C63', 1, 603), ('C95', 3, 1611)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3094円\nC33: 2件 880円\nC63: 1件 603円\nC95: 3件 1611円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
