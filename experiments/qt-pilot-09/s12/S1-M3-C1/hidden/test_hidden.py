"""S1-M3-C1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1923\tC38\tdry\t2026-03-04\t3\nS1932\tC92\tcold\t2026-03-09\t8\n   \nS1939\tC38\tfrozen\t2026-04-02\t6\nS1943\tC50\tbulk\t2026-04-15\t2\nS1949\tC92\tdry\t2026-04-20\t8\nS1953\tC38\tcold\t2026-04-27\t1\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS1957\tC38\tdry\t2026-05-01\t3\nS1962\tC92\tdry\t2026-06-10\n   \nS1957\tC92\tfrozen\t2026-07-15\t5\nS1969\t\tcold\t2026-02-24\t3\nS1977\tC92\tnosuch\t2026-07-19\t3\nS1979\tC92\tcold\t2026/05/03\t2\nS1984\tC92\tcold\t2026-02-30\t2\nS1989\tC50\tfrozen\t2026-01-23\t0\nS1998\tC50\tfrozen\t2026-07-02\t2.5\n\tC50\tfrozen\t2026-09-23\t2\n'
TSV_DUP = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2008\tC38\tdry\t2026-06-01\t9\nS2002\tC38\tdry\t2026-06-04\tx\n   \nS2002\tC92\tcold\t2026-06-05\t4\nS2015\tC50\tfrozen\t2026-06-09\t1\n'
REC = {'lot_id': 'S2020', 'client': 'C38', 'shelf': 'cold', 'date': '2026-05-05', 'pallet_days': 7}
REC_SHORT = {'lot_id': 'S2028', 'client': 'C92', 'shelf': 'dry', 'date': '2026-10-02', 'pallet_days': 1}
REC_CAPX = {'lot_id': 'S2032', 'client': 'C50', 'shelf': 'cold', 'date': '2026-06-01', 'pallet_days': 8}
TSV_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2036\tC38\tdry\t2026-03-03\t5\tcontract\nS2042\tC92\tcold\t2026-03-05\t6\t\n   \nS2046\tC50\tfrozen\t2026-03-08\t4\tanchor\nS2051\tC38\tbulk\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2058\tC38\tdry\t2026-05-03\t2\tcontract\nS2062\tC92\tdry\t2026-05-04\t2\tGold!\n   \nS2069\tC50\tdry\t2026-05-06\t2\tANCHOR\n'
REC_T2 = {'lot_id': 'S2072', 'client': 'C50', 'shelf': 'frozen', 'date': '2026-04-05', 'pallet_days': 7, 'tier': 'anchor'}
REC_T1 = {'lot_id': 'S2079', 'client': 'C38', 'shelf': 'dry', 'date': '2026-05-18', 'pallet_days': 9, 'tier': 'contract'}
TSV_VOL = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2120\tC92\tdry\t2026-07-06\t3\nS2085\tC38\tdry\t2026-07-05\t6\n   \nS2106\tC38\tfrozen\t2026-08-03\t8\nS2115\tC38\tbulk\t2026-08-11\t9\nS2088\tC38\tcold\t2026-07-06\t2\nS2124\tC92\tdry\t2026-07-24\t5\nS2097\tC38\tcold\t2026-07-16\t9\nS2091\tC38\tfrozen\t2026-07-16\t1\n'
VP = 19
TSV_VOL_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2131\tC38\tdry\t2026-09-03\t7\tanchor\nS2137\tC38\tcold\t2026-09-04\t5\tcontract\n   \nS2138\tC38\tfrozen\t2026-09-05\t5\tanchor\nS2142\tC38\tbulk\t2026-09-06\t8\tcontract\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['lot_id'], r['client'], r['shelf'], r['date'], r['pallet_days']) for r in load_records(TSV_A)['records']]) == [('S1923', 'C38', 'dry', '2026-03-04', 3), ('S1932', 'C92', 'cold', '2026-03-09', 8), ('S1939', 'C38', 'frozen', '2026-04-02', 6), ('S1943', 'C50', 'bulk', '2026-04-15', 2), ('S1949', 'C92', 'dry', '2026-04-20', 8), ('S1953', 'C38', 'cold', '2026-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['lot_id'] for r in load_records(TSV_BAD)['records']]) == ['S1957']


def test_duplicate_against_valid_rows_only():
    assert ([r['lot_id'] for r in load_records(TSV_DUP)['records']]) == ['S2008', 'S2002', 'S2015']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1365


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cold': 7}})) == 49


def test_bill_fees():
    assert ([(l['lot_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('S1923', 819), ('S1932', 1560), ('S1939', 1356), ('S1943', 432), ('S1949', 2184), ('S1953', 195)]


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C38', 3, 2370), ('C50', 1, 432), ('C92', 2, 3744)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 6546}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 6546円\nC38: 3件 2370円\nC50: 1件 432円\nC92: 2件 3744円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 3463円\nC38: 1件 2457円\nC50: 1件 226円\nC92: 1件 780円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 1})) == 1170


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [546, 1365, 1130, 216, 1911, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 665}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1365})]) == [665, 1365, 1365]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 665})['lines']]) == [665, 665, 665, 432, 665, 195]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1015}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1015})]) == [975, 1015]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['contract', 'standard', 'anchor', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\tshelf\tdate\tpallet_days\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'anchor': 22}})) == 1233


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'contract': 20, 'anchor': 22}})['lines']]) == [1092, 1170, 705, 1944]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'contract': 20, 'anchor': 22}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'contract': 101}}), validate_config({'tier_discounts': {'contract': 0, 'anchor': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 1259, 'tier_discounts': {'contract': 20}})) == 1007


def test_volume_flags():
    assert ([(l['lot_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('S2120', False), ('S2085', False), ('S2106', False), ('S2115', False), ('S2088', False), ('S2124', False), ('S2097', True), ('S2091', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [819, 1638, 1808, 1944, 390, 1365, 1421, 183]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, False, False, True, True, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 9568円\nC38: 6件 7384円\nC92: 2件 2184円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'contract': 28, 'anchor': 14}})['lines']]) == [1643, 568, 786, 1007]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 50})['lines']]) == [800, 1550, 1350, 400, 2150, 150]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 50})['lines']]) == [800, 1600, 1800, 1900, 350, 1350, 1400, 150]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['client'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1401})['customers']]) == [('C38', 0, 2370), ('C50', 969, 1401), ('C92', 0, 3744)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1401})['stats']['total']) == 7515


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 100, 'minimum_charge': 1401})['customers']]) == [(0, 2200), (1001, 1401), (0, 3600)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1401}))) == '請求書: 6件 / 合計 7515円\nC38: 3件 2370円\nC50: 1件 1401円（最低料金の調整 969円を含む）\nC92: 2件 3744円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 433}))) == '請求書: 6件 / 合計 6547円\nC38: 3件 2370円\nC50: 1件 433円（最低料金の調整 1円を含む）\nC92: 2件 3744円\n無効な行: 0件\n'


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
  "R11"
 ],
 "test_cap_applies": [
  "R3"
 ],
 "test_cap_bill": [
  "R3"
 ],
 "test_config_cap": [
  "R11"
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
  "R11"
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
  "R11"
 ],
 "test_render_volume_line": [
  "R7"
 ],
 "test_volume_after_tier_discount": [
  "R6"
 ],
 "test_round_to": [
  "R8"
 ],
 "test_round_after_volume": [
  "R8"
 ],
 "test_config_round_to": [
  "R11"
 ],
 "test_bill_round_to_zero_message": [
  "R11"
 ],
 "test_minimum_adjustment": [
  "R9"
 ],
 "test_minimum_stats_total": [
  "R9"
 ],
 "test_minimum_after_round": [
  "R9"
 ],
 "test_minimum_default_zero": [
  "R9"
 ],
 "test_config_minimum": [
  "R11"
 ],
 "test_render_minimum": [
  "R10"
 ],
 "test_render_minimum_one_yen": [
  "R10"
 ]
}
