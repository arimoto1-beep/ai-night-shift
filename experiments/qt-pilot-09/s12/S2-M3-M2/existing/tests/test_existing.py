"""既存の試験（変えずに通すこと）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2225\tC22\tdry\t2026-03-04\t6\nS2234\tC30\tcold\t2026-03-09\t3\n   \nS2237\tC22\tfrozen\t2026-04-02\t6\nS2240\tC45\tbulk\t2026-04-15\t4\nS2242\tC30\tdry\t2026-04-20\t5\nS2248\tC22\tcold\t2026-04-27\t4\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2253\tC22\tdry\t2026-05-01\t4\nS2260\tC30\tcold\t2026-06-08\n   \nS2253\tC30\tcold\t2026-01-27\t3\nS2269\t\tcold\t2026-07-28\t3\nS2277\tC30\tnosuch\t2026-01-25\t3\nS2285\tC30\tcold\t2026/05/03\t2\nS2291\tC30\tcold\t2026-02-30\t2\nS2297\tC45\tfrozen\t2026-01-08\t0\nS2304\tC45\tfrozen\t2026-02-02\t2.5\n\tC45\tfrozen\t2026-07-23\t2\n'
REC = {'lot_id': 'S2326', 'client': 'C22', 'shelf': 'cold', 'date': '2026-03-05', 'pallet_days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1876


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C22', 3, 2212), ('C30', 2, 1339), ('C45', 1, 408)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3959円\nC22: 3件 2212円\nC30: 2件 1339円\nC45: 1件 408円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
