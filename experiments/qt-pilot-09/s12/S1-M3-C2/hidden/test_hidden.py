"""S1-M3-C2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2695\tS45\tcamera\t2026-03-04\t4\nG2702\tS59\tlight\t2026-03-09\t7\n   \nG2709\tS45\taudio\t2026-04-02\t7\nG2713\tS51\tstand\t2026-04-15\t6\nG2715\tS59\tcamera\t2026-04-20\t5\nG2716\tS45\tlight\t2026-04-27\t1\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2724\tS45\tcamera\t2026-05-01\t1\nG2733\tS59\tlight\t2026-10-27\n   \nG2724\tS59\tcamera\t2026-07-10\t1\nG2739\t\tlight\t2026-06-21\t3\nG2748\tS59\tnosuch\t2026-04-05\t3\nG2750\tS59\tlight\t2026/05/03\t2\nG2756\tS59\tlight\t2026-02-30\t2\nG2758\tS51\taudio\t2026-03-09\t0\nG2766\tS51\taudio\t2026-02-20\t2.5\n\tS51\taudio\t2026-09-23\t2\n'
TSV_DUP = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2777\tS45\tcamera\t2026-06-01\t6\nG2772\tS45\tcamera\t2026-06-04\tx\n   \nG2772\tS59\tlight\t2026-06-05\t4\nG2783\tS51\taudio\t2026-06-09\t9\n'
REC = {'rental_id': 'G2784', 'studio': 'S45', 'gear': 'light', 'date': '2026-02-08', 'days': 7}
REC_SHORT = {'rental_id': 'G2791', 'studio': 'S59', 'gear': 'camera', 'date': '2026-05-04', 'days': 1}
REC_CAPX = {'rental_id': 'G2795', 'studio': 'S51', 'gear': 'light', 'date': '2026-04-13', 'days': 8}
TSV_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG2796\tS45\tcamera\t2026-03-03\t5\tregular\nG2803\tS59\tlight\t2026-03-05\t6\t\n   \nG2804\tS51\taudio\t2026-03-08\t4\tvip\nG2808\tS45\tstand\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG2813\tS45\tcamera\t2026-05-03\t2\tregular\nG2817\tS59\tcamera\t2026-05-04\t2\tGold!\n   \nG2822\tS51\tcamera\t2026-05-06\t2\tVIP\n'
REC_T2 = {'rental_id': 'G2827', 'studio': 'S51', 'gear': 'audio', 'date': '2026-06-22', 'days': 7, 'tier': 'vip'}
REC_T1 = {'rental_id': 'G2829', 'studio': 'S45', 'gear': 'camera', 'date': '2026-09-17', 'days': 9, 'tier': 'regular'}
TSV_VOL = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2851\tS45\taudio\t2026-08-03\t6\nG2853\tS45\tstand\t2026-08-11\t1\n   \nG2861\tS59\tcamera\t2026-07-18\t5\nG2838\tS45\tlight\t2026-07-13\t9\nG2848\tS45\tlight\t2026-07-18\t4\nG2842\tS45\taudio\t2026-07-18\t7\nG2869\tS59\tcamera\t2026-07-26\t1\nG2830\tS45\tcamera\t2026-07-10\t9\n'
VP = 11
TSV_VOL_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG2870\tS45\tcamera\t2026-09-03\t3\tvip\nG2873\tS45\tlight\t2026-09-04\t3\tregular\n   \nG2878\tS45\taudio\t2026-09-05\t6\tvip\nG2880\tS45\tstand\t2026-09-06\t9\tregular\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['rental_id'], r['studio'], r['gear'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('G2695', 'S45', 'camera', '2026-03-04', 4), ('G2702', 'S59', 'light', '2026-03-09', 7), ('G2709', 'S45', 'audio', '2026-04-02', 7), ('G2713', 'S51', 'stand', '2026-04-15', 6), ('G2715', 'S59', 'camera', '2026-04-20', 5), ('G2716', 'S45', 'light', '2026-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['rental_id'] for r in load_records(TSV_BAD)['records']]) == ['G2724']


def test_duplicate_against_valid_rows_only():
    assert ([r['rental_id'] for r in load_records(TSV_DUP)['records']]) == ['G2777', 'G2772', 'G2783']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 448


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'light': 7}})) == 49


def test_bill_fees():
    assert ([(l['rental_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('G2695', 756), ('G2702', 448), ('G2709', 665), ('G2713', 1584), ('G2715', 945), ('G2716', 64)]


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S45', 3, 1485), ('S51', 1, 1584), ('S59', 2, 1393)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4462}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4462円\nS45: 3件 1485円\nS51: 1件 1584円\nS59: 2件 1393円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2245円\nS45: 1件 1134円\nS51: 1件 855円\nS59: 1件 256円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'camera': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'camera': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'audio': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 1})) == 384


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [567, 384, 570, 1320, 756, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 211}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 448})]) == [211, 448, 448]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 211})['lines']]) == [211, 211, 211, 211, 211, 64]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 373}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 373})]) == [320, 373]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['regular', 'standard', 'vip', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\tgear\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'vip': 25}})) == 498


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'regular': 29, 'vip': 25}})['lines']]) == [670, 384, 285, 2376]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'regular': 29, 'vip': 25}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'regular': 101}}), validate_config({'tier_discounts': {'regular': 0, 'vip': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 836, 'tier_discounts': {'regular': 29}})) == 593


def test_volume_flags():
    assert ([(l['rental_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('G2851', False), ('G2853', False), ('G2861', False), ('G2838', False), ('G2848', True), ('G2842', True), ('G2869', False), ('G2830', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [570, 264, 945, 576, 227, 591, 189, 1701]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, True, False, True, True, True, True, False]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 5063円\nS45: 6件 3929円\nS59: 2件 1134円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'regular': 20, 'vip': 8}})['lines']]) == [521, 136, 466, 1691]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [750, 440, 660, 1580, 940, 60]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [570, 260, 940, 570, 220, 590, 180, 1700]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['studio'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1439})['customers']]) == [('S45', 0, 1485), ('S51', 0, 1584), ('S59', 46, 1439)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1439})['stats']['total']) == 4508


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 50, 'minimum_charge': 1439})['customers']]) == [(0, 1450), (0, 1550), (139, 1439)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1439}))) == '請求書: 6件 / 合計 4508円\nS45: 3件 1485円\nS51: 1件 1584円\nS59: 2件 1439円（最低料金の調整 46円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1394}))) == '請求書: 6件 / 合計 4463円\nS45: 3件 1485円\nS51: 1件 1584円\nS59: 2件 1394円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
