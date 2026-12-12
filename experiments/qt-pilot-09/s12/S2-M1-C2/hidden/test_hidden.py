"""S2-M1-C2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2093\tC84\tdry\t2026-03-04\t7\nS2097\tC29\tcold\t2026-03-09\t2\n   \nS2100\tC84\tfrozen\t2026-04-02\t3\nS2104\tC89\tbulk\t2026-04-15\t4\nS2107\tC29\tdry\t2026-04-20\t7\nS2109\tC84\tcold\t2026-04-27\t1\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2110\tC84\tdry\t2026-05-01\t8\nS2119\tC29\tcold\t2026-03-20\n   \nS2110\tC29\tcold\t2026-02-22\t1\nS2121\t\tcold\t2026-09-28\t3\nS2128\tC29\tnosuch\t2026-03-08\t3\nS2132\tC29\tcold\t2026/05/03\t2\nS2133\tC29\tcold\t2026-02-30\t2\nS2137\tC89\tfrozen\t2026-11-05\t0\nS2141\tC89\tfrozen\t2026-03-13\t2.5\n\tC89\tfrozen\t2026-08-13\t2\n'
TSV_DUP = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2149\tC84\tdry\t2026-06-01\t4\nS2148\tC84\tdry\t2026-06-04\tx\n   \nS2148\tC29\tcold\t2026-06-05\t4\nS2155\tC89\tfrozen\t2026-06-09\t7\n'
REC = {'lot_id': 'S2157', 'client': 'C84', 'shelf': 'cold', 'date': '2026-03-20', 'pallet_days': 7}
REC_SHORT = {'lot_id': 'S2166', 'client': 'C29', 'shelf': 'dry', 'date': '2026-02-26', 'pallet_days': 2}
REC_CAPX = {'lot_id': 'S2167', 'client': 'C89', 'shelf': 'cold', 'date': '2026-01-19', 'pallet_days': 8}
TSV_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2168\tC84\tdry\t2026-03-03\t5\tcontract\nS2177\tC29\tcold\t2026-03-05\t6\t\n   \nS2183\tC89\tfrozen\t2026-03-08\t4\tanchor\nS2185\tC84\tbulk\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2187\tC84\tdry\t2026-05-03\t2\tcontract\nS2193\tC29\tdry\t2026-05-04\t2\tGold!\n   \nS2194\tC89\tdry\t2026-05-06\t2\tANCHOR\n'
REC_T2 = {'lot_id': 'S2197', 'client': 'C89', 'shelf': 'frozen', 'date': '2026-05-07', 'pallet_days': 9, 'tier': 'anchor'}
REC_T1 = {'lot_id': 'S2199', 'client': 'C84', 'shelf': 'dry', 'date': '2026-09-17', 'pallet_days': 9, 'tier': 'contract'}
TSV_VOL = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2247\tC84\tbulk\t2026-08-11\t3\nS2235\tC84\tcold\t2026-07-23\t9\n   \nS2227\tC84\tbulk\t2026-07-23\t8\nS2224\tC84\tfrozen\t2026-07-17\t6\nS2248\tC29\tdry\t2026-07-02\t5\nS2206\tC84\tdry\t2026-07-03\t7\nS2243\tC84\tfrozen\t2026-08-03\t1\nS2249\tC29\tdry\t2026-07-10\t3\nS2215\tC84\tcold\t2026-07-06\t7\nS2258\tC29\tdry\t2026-07-16\t7\n'
VP = 23
TSV_VOL_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2260\tC84\tdry\t2026-09-03\t6\tanchor\nS2264\tC84\tcold\t2026-09-04\t6\tcontract\n   \nS2265\tC84\tfrozen\t2026-09-05\t3\tanchor\nS2269\tC84\tbulk\t2026-09-06\t6\tcontract\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['lot_id'], r['client'], r['shelf'], r['date'], r['pallet_days']) for r in load_records(TSV_A)['records']]) == [('S2093', 'C84', 'dry', '2026-03-04', 7), ('S2097', 'C29', 'cold', '2026-03-09', 2), ('S2100', 'C84', 'frozen', '2026-04-02', 3), ('S2104', 'C89', 'bulk', '2026-04-15', 4), ('S2107', 'C29', 'dry', '2026-04-20', 7), ('S2109', 'C84', 'cold', '2026-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['lot_id'] for r in load_records(TSV_BAD)['records']]) == ['S2110']


def test_duplicate_against_valid_rows_only():
    assert ([r['lot_id'] for r in load_records(TSV_DUP)['records']]) == ['S2149', 'S2148', 'S2155']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1652


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cold': 7}})) == 49


def test_bill_fees():
    assert ([(l['lot_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('S2093', 1799), ('S2097', 472), ('S2100', 297), ('S2104', 924), ('S2107', 1799), ('S2109', 236)]


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C29', 2, 2271), ('C84', 3, 2332), ('C89', 1, 924)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 5527}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5527円\nC29: 2件 2271円\nC84: 3件 2332円\nC89: 1件 924円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2665円\nC29: 1件 944円\nC84: 1件 1028円\nC89: 1件 693円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 1180


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [1285, 0, 99, 462, 1285, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 774}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1652})]) == [774, 1652, 1652]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 774})['lines']]) == [774, 472, 297, 774, 774, 236]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1190}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1190})]) == [1180, 1190]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['contract', 'standard', 'anchor', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\tshelf\tdate\tpallet_days\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'anchor': 9}})) == 810


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'contract': 22, 'anchor': 9}})['lines']]) == [1002, 1416, 360, 2079]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'contract': 22, 'anchor': 9}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'contract': 101}}), validate_config({'tier_discounts': {'contract': 0, 'anchor': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 1045, 'tier_discounts': {'contract': 22}})) == 815


def test_volume_flags():
    assert ([(l['lot_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('S2247', False), ('S2235', True), ('S2227', True), ('S2224', False), ('S2248', False), ('S2206', False), ('S2243', False), ('S2249', False), ('S2215', False), ('S2258', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [693, 1635, 1422, 594, 1285, 1799, 99, 771, 1652, 1799]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, True, True, False, False, False, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 10件 / 合計 11749円\nC29: 3件 3855円\nC84: 7件 7894円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'contract': 28, 'anchor': 15}})['lines']]) == [1310, 784, 194, 767]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [1790, 470, 290, 920, 1790, 230]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [690, 1630, 1420, 590, 1280, 1790, 90, 770, 1650, 1790]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['client'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1597})['customers']]) == [('C29', 0, 2271), ('C84', 0, 2332), ('C89', 673, 1597)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1597})['stats']['total']) == 6200


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 100, 'minimum_charge': 1597})['customers']]) == [(0, 2100), (0, 2100), (697, 1597)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1597}))) == '請求書: 6件 / 合計 6200円\nC29: 2件 2271円\nC84: 3件 2332円\nC89: 1件 1597円（最低料金の調整 673円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 925}))) == '請求書: 6件 / 合計 5528円\nC29: 2件 2271円\nC84: 3件 2332円\nC89: 1件 925円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


REQUIREMENTS = {
 "test_load_count": [
  "R3"
 ],
 "test_load_fields": [
  "R3"
 ],
 "test_header_mismatch": [
  "R3"
 ],
 "test_header_missing": [
  "R3"
 ],
 "test_invalid_reasons": [
  "R3"
 ],
 "test_invalid_rows_not_in_records": [
  "R3"
 ],
 "test_duplicate_against_valid_rows_only": [
  "R3"
 ],
 "test_duplicate_invalid_list": [
  "R3"
 ],
 "test_fee_basic": [
  "R3"
 ],
 "test_fee_rates_override": [
  "R3"
 ],
 "test_bill_fees": [
  "R3"
 ],
 "test_bill_customers": [
  "R3"
 ],
 "test_bill_stats": [
  "R3"
 ],
 "test_bill_invalid": [
  "R3"
 ],
 "test_render_invoice": [
  "R3"
 ],
 "test_render_invoice_with_invalid": [
  "R3"
 ],
 "test_config_not_dict": [
  "R3"
 ],
 "test_config_codes_in_order": [
  "R3"
 ],
 "test_config_rates_bool_and_category": [
  "R3"
 ],
 "test_bill_bad_config_message": [
  "R3"
 ],
 "test_fee_bad_config_message": [
  "R3"
 ],
 "test_free_units_basic": [
  "R3"
 ],
 "test_free_units_not_below_zero": [
  "R3"
 ],
 "test_free_units_bill": [
  "R3"
 ],
 "test_free_units_config": [
  "R3"
 ],
 "test_cap_applies": [
  "R3"
 ],
 "test_cap_bill": [
  "R3"
 ],
 "test_config_cap": [
  "R3"
 ],
 "test_cap_after_free_units": [
  "R3"
 ],
 "test_tier_column_records": [
  "R3"
 ],
 "test_tier_column_invalid": [
  "R3"
 ],
 "test_tier_header_wrong_name": [
  "R3"
 ],
 "test_tier_discount_floor": [
  "R3"
 ],
 "test_tier_discount_bill": [
  "R3"
 ],
 "test_tier_without_column_is_standard": [
  "R3"
 ],
 "test_config_tier_discounts": [
  "R3"
 ],
 "test_tier_discount_after_cap": [
  "R3"
 ],
 "test_volume_flags": [
  "R2"
 ],
 "test_volume_fees": [
  "R2"
 ],
 "test_volume_from_two": [
  "R2"
 ],
 "test_volume_month_resets": [
  "R2"
 ],
 "test_volume_default_off": [
  "R3"
 ],
 "test_volume_stats": [
  "R2"
 ],
 "test_config_volume": [
  "R3"
 ],
 "test_render_volume_line": [
  "R2"
 ],
 "test_volume_after_tier_discount": [
  "R3"
 ],
 "test_round_to": [
  "R3"
 ],
 "test_round_after_volume": [
  "R2"
 ],
 "test_config_round_to": [
  "R3"
 ],
 "test_bill_round_to_zero_message": [
  "R3"
 ],
 "test_minimum_adjustment": [
  "R3"
 ],
 "test_minimum_stats_total": [
  "R3"
 ],
 "test_minimum_after_round": [
  "R3"
 ],
 "test_minimum_default_zero": [
  "R3"
 ],
 "test_config_minimum": [
  "R3"
 ],
 "test_render_minimum": [
  "R3"
 ],
 "test_render_minimum_one_yen": [
  "R3"
 ]
}
