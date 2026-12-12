"""S1-M2-M1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1274\tC29\tdry\t2025-03-04\t7\nS1283\tC52\tcold\t2025-03-09\t9\n   \nS1290\tC29\tfrozen\t2025-04-02\t9\nS1293\tC94\tbulk\t2025-04-15\t1\nS1300\tC52\tdry\t2025-04-20\t2\nS1309\tC29\tcold\t2025-04-27\t8\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1317\tC29\tdry\t2025-05-01\t2\nS1321\tC52\tcold\t2025-11-21\n   \nS1317\tC52\tbulk\t2025-11-08\t1\nS1325\t\tcold\t2025-04-04\t3\nS1328\tC52\tnosuch\t2025-08-15\t3\nS1335\tC52\tcold\t2025/05/03\t2\nS1341\tC52\tcold\t2025-02-30\t2\nS1343\tC94\tfrozen\t2025-01-16\t0\nS1344\tC94\tfrozen\t2025-11-14\t2.5\n\tC94\tfrozen\t2025-07-17\t2\n'
TSV_DUP = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1352\tC29\tdry\t2025-06-01\t2\nS1345\tC29\tdry\t2025-06-04\tx\n   \nS1345\tC52\tcold\t2025-06-05\t4\nS1359\tC94\tfrozen\t2025-06-09\t4\n'
REC = {'lot_id': 'S1364', 'client': 'C29', 'shelf': 'cold', 'date': '2025-08-18', 'pallet_days': 7}
REC_SHORT = {'lot_id': 'S1369', 'client': 'C52', 'shelf': 'dry', 'date': '2025-09-18', 'pallet_days': 2}
REC_CAPX = {'lot_id': 'S1376', 'client': 'C94', 'shelf': 'cold', 'date': '2025-09-15', 'pallet_days': 8}
TSV_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS1380\tC29\tdry\t2025-03-03\t5\tcontract\nS1386\tC52\tcold\t2025-03-05\t6\t\n   \nS1389\tC94\tfrozen\t2025-03-08\t4\tanchor\nS1391\tC29\tbulk\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS1398\tC29\tdry\t2025-05-03\t2\tcontract\nS1406\tC52\tdry\t2025-05-04\t2\tGold!\n   \nS1412\tC94\tdry\t2025-05-06\t2\tANCHOR\n'
REC_T2 = {'lot_id': 'S1420', 'client': 'C94', 'shelf': 'frozen', 'date': '2025-09-09', 'pallet_days': 5, 'tier': 'anchor'}
REC_T1 = {'lot_id': 'S1421', 'client': 'C29', 'shelf': 'dry', 'date': '2025-04-28', 'pallet_days': 9, 'tier': 'contract'}
TSV_VOL = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1450\tC52\tdry\t2025-07-12\t6\nS1424\tC29\tdry\t2025-07-08\t5\n   \nS1438\tC29\tfrozen\t2025-08-03\t6\nS1431\tC29\tcold\t2025-07-20\t1\nS1444\tC29\tbulk\t2025-08-11\t7\nS1430\tC29\tcold\t2025-07-20\t4\n'
VP = 13
TSV_VOL_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS1457\tC29\tdry\t2025-09-03\t8\tanchor\nS1462\tC29\tcold\t2025-09-04\t6\tcontract\n   \nS1468\tC29\tfrozen\t2025-09-05\t3\tanchor\nS1476\tC29\tbulk\t2025-09-06\t3\tcontract\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['lot_id'], r['client'], r['shelf'], r['date'], r['pallet_days']) for r in load_records(TSV_A)['records']]) == [('S1274', 'C29', 'dry', '2025-03-04', 7), ('S1283', 'C52', 'cold', '2025-03-09', 9), ('S1290', 'C29', 'frozen', '2025-04-02', 9), ('S1293', 'C94', 'bulk', '2025-04-15', 1), ('S1300', 'C52', 'dry', '2025-04-20', 2), ('S1309', 'C29', 'cold', '2025-04-27', 8)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['lot_id'] for r in load_records(TSV_BAD)['records']]) == ['S1317']


def test_duplicate_against_valid_rows_only():
    assert ([r['lot_id'] for r in load_records(TSV_DUP)['records']]) == ['S1352', 'S1345', 'S1359']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1659


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cold': 7}})) == 49


def test_bill_fees():
    assert ([(l['lot_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('S1274', 287), ('S1283', 2133), ('S1290', 2448), ('S1293', 262), ('S1300', 82), ('S1309', 1896)]


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C29', 3, 4631), ('C52', 2, 2215), ('C94', 1, 262)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 7108}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 7108円\nC29: 3件 4631円\nC52: 2件 2215円\nC94: 1件 262円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2118円\nC29: 1件 82円\nC52: 1件 948円\nC94: 1件 1088円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 1185


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [205, 1659, 1904, 0, 0, 1422]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 841}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1659})]) == [841, 1659, 1659]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 841})['lines']]) == [287, 841, 841, 262, 82, 841]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1336}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1336})]) == [1185, 1336]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['contract', 'standard', 'anchor', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\tshelf\tdate\tpallet_days\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'anchor': 17}})) == 1128


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'contract': 8, 'anchor': 17}})['lines']]) == [188, 1422, 903, 2358]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'contract': 8, 'anchor': 17}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'contract': 101}}), validate_config({'tier_discounts': {'contract': 0, 'anchor': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 192, 'tier_discounts': {'contract': 8}})) == 176


def test_volume_flags():
    assert ([(l['lot_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('S1450', False), ('S1424', False), ('S1438', False), ('S1431', True), ('S1444', True), ('S1430', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [246, 205, 1632, 206, 1595, 824]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, False, False, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 4708円\nC29: 5件 4462円\nC52: 1件 246円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'contract': 30, 'anchor': 8}})['lines']]) == [301, 865, 652, 478]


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
  "R8"
 ],
 "test_cap_applies": [
  "R3"
 ],
 "test_cap_bill": [
  "R3"
 ],
 "test_config_cap": [
  "R8"
 ],
 "test_cap_after_free_units": [
  "R3"
 ],
 "test_tier_column_records": [
  "R4"
 ],
 "test_tier_column_invalid": [
  "R4"
 ],
 "test_tier_header_wrong_name": [
  "R4"
 ],
 "test_tier_discount_floor": [
  "R5"
 ],
 "test_tier_discount_bill": [
  "R5"
 ],
 "test_tier_without_column_is_standard": [
  "R5"
 ],
 "test_config_tier_discounts": [
  "R8"
 ],
 "test_tier_discount_after_cap": [
  "R5"
 ],
 "test_volume_flags": [
  "R6"
 ],
 "test_volume_fees": [
  "R6"
 ],
 "test_volume_from_two": [
  "R6"
 ],
 "test_volume_month_resets": [
  "R6"
 ],
 "test_volume_default_off": [
  "R6"
 ],
 "test_volume_stats": [
  "R6"
 ],
 "test_config_volume": [
  "R8"
 ],
 "test_render_volume_line": [
  "R7"
 ],
 "test_volume_after_tier_discount": [
  "R6"
 ]
}
