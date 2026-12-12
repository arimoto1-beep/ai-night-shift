"""S2-M2-M3 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2200\tU20\tcity\t2025-03-04\t2\nR2209\tU68\telectric\t2025-03-09\t7\n   \nR2214\tU20\tcargo\t2025-04-02\t4\nR2215\tU96\tkids\t2025-04-15\t8\nR2220\tU68\tcity\t2025-04-20\t8\nR2227\tU20\telectric\t2025-04-27\t1\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2230\tU20\tcity\t2025-05-01\t7\nR2236\tU68\tcargo\t2025-11-14\n   \nR2230\tU68\tkids\t2025-06-25\t1\nR2244\t\telectric\t2025-10-16\t3\nR2248\tU68\tnosuch\t2025-11-14\t3\nR2249\tU68\telectric\t2025/05/03\t2\nR2252\tU68\telectric\t2025-02-30\t2\nR2253\tU96\tcargo\t2025-10-08\t0\nR2254\tU96\tcargo\t2025-10-10\t2.5\n\tU96\tcargo\t2025-07-01\t2\n'
TSV_DUP = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2264\tU20\tcity\t2025-06-01\t2\nR2259\tU20\tcity\t2025-06-04\tx\n   \nR2259\tU68\telectric\t2025-06-05\t4\nR2269\tU96\tcargo\t2025-06-09\t2\n'
REC = {'ride_id': 'R2270', 'rider': 'U20', 'bike': 'electric', 'date': '2025-08-16', 'blocks': 7}
REC_SHORT = {'ride_id': 'R2279', 'rider': 'U68', 'bike': 'city', 'date': '2025-03-26', 'blocks': 1}
REC_CAPX = {'ride_id': 'R2282', 'rider': 'U96', 'bike': 'electric', 'date': '2025-06-01', 'blocks': 8}
TSV_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR2290\tU20\tcity\t2025-03-03\t5\tbronze\nR2297\tU68\telectric\t2025-03-05\t6\t\n   \nR2298\tU96\tcargo\t2025-03-08\t4\tplatinum\nR2307\tU20\tkids\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR2311\tU20\tcity\t2025-05-03\t2\tbronze\nR2315\tU68\tcity\t2025-05-04\t2\tGold!\n   \nR2321\tU96\tcity\t2025-05-06\t2\tPLATINUM\n'
REC_T2 = {'ride_id': 'R2326', 'rider': 'U96', 'bike': 'cargo', 'date': '2025-10-01', 'blocks': 5, 'tier': 'platinum'}
REC_T1 = {'ride_id': 'R2329', 'rider': 'U20', 'bike': 'city', 'date': '2025-08-21', 'blocks': 9, 'tier': 'bronze'}
TSV_VOL = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2352\tU20\telectric\t2025-07-25\t2\nR2367\tU68\tcity\t2025-07-15\t7\n   \nR2362\tU20\tkids\t2025-08-11\t4\nR2372\tU68\tcity\t2025-07-25\t4\nR2346\tU20\tcargo\t2025-07-25\t8\nR2356\tU20\tcargo\t2025-08-03\t1\nR2335\tU20\tcity\t2025-07-17\t7\nR2341\tU20\telectric\t2025-07-18\t9\n'
VP = 15
TSV_VOL_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR2373\tU20\tcity\t2025-09-03\t9\tplatinum\nR2377\tU20\telectric\t2025-09-04\t3\tbronze\n   \nR2382\tU20\tcargo\t2025-09-05\t7\tplatinum\nR2388\tU20\tkids\t2025-09-06\t6\tbronze\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ride_id'], r['rider'], r['bike'], r['date'], r['blocks']) for r in load_records(TSV_A)['records']]) == [('R2200', 'U20', 'city', '2025-03-04', 2), ('R2209', 'U68', 'electric', '2025-03-09', 7), ('R2214', 'U20', 'cargo', '2025-04-02', 4), ('R2215', 'U96', 'kids', '2025-04-15', 8), ('R2220', 'U68', 'city', '2025-04-20', 8), ('R2227', 'U20', 'electric', '2025-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ride_id'] for r in load_records(TSV_BAD)['records']]) == ['R2230']


def test_duplicate_against_valid_rows_only():
    assert ([r['ride_id'] for r in load_records(TSV_DUP)['records']]) == ['R2264', 'R2259', 'R2269']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 2002


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'electric': 7}})) == 49


def test_bill_fees():
    assert ([(l['ride_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('R2200', 246), ('R2209', 2002), ('R2214', 604), ('R2215', 1256), ('R2220', 984), ('R2227', 286)]


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U20', 3, 1136), ('U68', 2, 2986), ('U96', 1, 1256)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 5378}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5378円\nU20: 3件 1136円\nU68: 2件 2986円\nU96: 1件 1256円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1692円\nU20: 1件 246円\nU68: 1件 1144円\nU96: 1件 302円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'city': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'city': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'cargo': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 1})) == 1716


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [123, 1716, 453, 1099, 861, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 1055}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 2002})]) == [1055, 2002, 2002]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 1055})['lines']]) == [246, 1055, 604, 1055, 984, 286]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1611}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1611})]) == [1430, 1611]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['bronze', 'standard', 'platinum', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\tbike\tdate\tblocks\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'platinum': 24}})) == 573


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'bronze': 9, 'platinum': 24}})['lines']]) == [559, 1716, 459, 1413]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'bronze': 9, 'platinum': 24}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'bronze': 101}}), validate_config({'tier_discounts': {'bronze': 0, 'platinum': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 577, 'tier_discounts': {'bronze': 9}})) == 525


def test_volume_flags():
    assert ([(l['ride_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('R2352', True), ('R2367', False), ('R2362', False), ('R2372', False), ('R2346', True), ('R2356', False), ('R2335', False), ('R2341', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [486, 861, 628, 492, 1026, 151, 861, 2574]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, False, True, True, True, False, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 7079円\nU20: 6件 5726円\nU68: 2件 1353円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'bronze': 9, 'platinum': 27}})['lines']]) == [808, 663, 655, 728]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [240, 2000, 600, 1250, 980, 280]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [480, 860, 620, 490, 1020, 150, 860, 2570]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['rider'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1196})['customers']]) == [('U20', 60, 1196), ('U68', 0, 2986), ('U96', 0, 1256)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1196})['stats']['total']) == 5438


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 100, 'minimum_charge': 1196})['customers']]) == [(196, 1196), (0, 2900), (0, 1200)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1196}))) == '請求書: 6件 / 合計 5438円\nU20: 3件 1196円（最低料金の調整 60円を含む）\nU68: 2件 2986円\nU96: 1件 1256円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1137}))) == '請求書: 6件 / 合計 5379円\nU20: 3件 1137円（最低料金の調整 1円を含む）\nU68: 2件 2986円\nU96: 1件 1256円\n無効な行: 0件\n'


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
  "R2"
 ],
 "test_duplicate_invalid_list": [
  "R2"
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
  "R2"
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
