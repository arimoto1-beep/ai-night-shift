"""S1-M1-M3 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1302\tC95\tdry\t2025-03-04\t8\nS1303\tC33\tcold\t2025-03-09\t3\n   \nS1304\tC95\tfrozen\t2025-04-02\t7\nS1308\tC63\tbulk\t2025-04-15\t9\nS1313\tC33\tdry\t2025-04-20\t8\nS1319\tC95\tcold\t2025-04-27\t4\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1320\tC95\tdry\t2025-05-01\t3\nS1329\tC33\tcold\t2025-02-02\n   \nS1320\tC33\tdry\t2025-01-08\t2\nS1341\t\tcold\t2025-04-12\t3\nS1346\tC33\tnosuch\t2025-02-16\t3\nS1352\tC33\tcold\t2025/05/03\t2\nS1360\tC33\tcold\t2025-02-30\t2\nS1369\tC63\tfrozen\t2025-04-21\t0\nS1377\tC63\tfrozen\t2025-04-07\t2.5\n\tC63\tfrozen\t2025-03-05\t2\n'
TSV_DUP = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1387\tC95\tdry\t2025-06-01\t7\nS1379\tC95\tdry\t2025-06-04\tx\n   \nS1379\tC33\tcold\t2025-06-05\t4\nS1390\tC63\tfrozen\t2025-06-09\t3\n'
REC = {'lot_id': 'S1395', 'client': 'C95', 'shelf': 'cold', 'date': '2025-11-16', 'pallet_days': 7}
REC_SHORT = {'lot_id': 'S1404', 'client': 'C33', 'shelf': 'dry', 'date': '2025-04-16', 'pallet_days': 2}
REC_CAPX = {'lot_id': 'S1406', 'client': 'C63', 'shelf': 'cold', 'date': '2025-10-26', 'pallet_days': 8}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['lot_id'], r['client'], r['shelf'], r['date'], r['pallet_days']) for r in load_records(TSV_A)['records']]) == [('S1302', 'C95', 'dry', '2025-03-04', 8), ('S1303', 'C33', 'cold', '2025-03-09', 3), ('S1304', 'C95', 'frozen', '2025-04-02', 7), ('S1308', 'C63', 'bulk', '2025-04-15', 9), ('S1313', 'C33', 'dry', '2025-04-20', 8), ('S1319', 'C95', 'cold', '2025-04-27', 4)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['lot_id'] for r in load_records(TSV_BAD)['records']]) == ['S1320']


def test_duplicate_against_valid_rows_only():
    assert ([r['lot_id'] for r in load_records(TSV_DUP)['records']]) == ['S1387', 'S1379', 'S1390']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 952


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cold': 7}})) == 49


def test_bill_fees():
    assert ([(l['lot_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('S1302', 472), ('S1303', 408), ('S1304', 595), ('S1308', 603), ('S1313', 472), ('S1319', 544)]


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C33', 2, 880), ('C63', 1, 603), ('C95', 3, 1611)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3094}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3094円\nC33: 2件 880円\nC63: 1件 603円\nC95: 3件 1611円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1212円\nC33: 1件 544円\nC63: 1件 255円\nC95: 1件 413円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'dry': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'frozen': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 2})) == 680


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [354, 136, 425, 469, 354, 272]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 449}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 952})]) == [449, 952, 952]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 449})['lines']]) == [449, 408, 449, 449, 449, 449]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 698}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 698})]) == [680, 698]


REQUIREMENTS = {
 "test_load_count": [
  "R1"
 ],
 "test_load_fields": [
  "R1"
 ],
 "test_header_mismatch": [
  "R1"
 ],
 "test_header_missing": [
  "R1"
 ],
 "test_invalid_reasons": [
  "R1"
 ],
 "test_invalid_rows_not_in_records": [
  "R1"
 ],
 "test_duplicate_against_valid_rows_only": [
  "R1"
 ],
 "test_duplicate_invalid_list": [
  "R1"
 ],
 "test_fee_basic": [
  "R1"
 ],
 "test_fee_rates_override": [
  "R1"
 ],
 "test_bill_fees": [
  "R1"
 ],
 "test_bill_customers": [
  "R1"
 ],
 "test_bill_stats": [
  "R1"
 ],
 "test_bill_invalid": [
  "R1"
 ],
 "test_render_invoice": [
  "R1"
 ],
 "test_render_invoice_with_invalid": [
  "R1"
 ],
 "test_config_not_dict": [
  "R1"
 ],
 "test_config_codes_in_order": [
  "R1"
 ],
 "test_config_rates_bool_and_category": [
  "R1"
 ],
 "test_bill_bad_config_message": [
  "R1"
 ],
 "test_fee_bad_config_message": [
  "R1"
 ],
 "test_free_units_basic": [
  "R2"
 ],
 "test_free_units_not_below_zero": [
  "R2"
 ],
 "test_free_units_bill": [
  "R2"
 ],
 "test_free_units_config": [
  "R4"
 ],
 "test_cap_applies": [
  "R3"
 ],
 "test_cap_bill": [
  "R3"
 ],
 "test_config_cap": [
  "R4"
 ],
 "test_cap_after_free_units": [
  "R3"
 ]
}
