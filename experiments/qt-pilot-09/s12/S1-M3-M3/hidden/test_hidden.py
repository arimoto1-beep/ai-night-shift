"""S1-M3-M3 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2084\tT33\tsmall\t2025-03-04\t6\nB2088\tT78\tmedium\t2025-03-09\t7\n   \nB2094\tT33\tlarge\t2025-04-02\t8\nB2103\tT53\thall\t2025-04-15\t6\nB2112\tT78\tsmall\t2025-04-20\t2\nB2116\tT33\tmedium\t2025-04-27\t8\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2119\tT33\tsmall\t2025-05-01\t1\nB2120\tT78\tmedium\t2025-01-06\n   \nB2119\tT78\tsmall\t2025-01-08\t5\nB2130\t\tmedium\t2025-08-13\t3\nB2139\tT78\tnosuch\t2025-09-13\t3\nB2148\tT78\tmedium\t2025/05/03\t2\nB2149\tT78\tmedium\t2025-02-30\t2\nB2154\tT53\tlarge\t2025-07-23\t0\nB2155\tT53\tlarge\t2025-05-07\t2.5\n\tT53\tlarge\t2025-11-15\t2\n'
TSV_DUP = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2169\tT33\tsmall\t2025-06-01\t4\nB2163\tT33\tsmall\t2025-06-04\tx\n   \nB2163\tT78\tmedium\t2025-06-05\t4\nB2178\tT53\tlarge\t2025-06-09\t5\n'
REC = {'booking_id': 'B2187', 'team': 'T33', 'room': 'medium', 'date': '2025-05-03', 'slots': 7}
REC_SHORT = {'booking_id': 'B2196', 'team': 'T78', 'room': 'small', 'date': '2025-10-04', 'slots': 2}
REC_CAPX = {'booking_id': 'B2202', 'team': 'T53', 'room': 'medium', 'date': '2025-05-13', 'slots': 8}
TSV_TIER = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB2209\tT33\tsmall\t2025-03-03\t5\tmember\nB2212\tT78\tmedium\t2025-03-05\t6\t\n   \nB2214\tT53\tlarge\t2025-03-08\t4\tpartner\nB2215\tT33\thall\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB2221\tT33\tsmall\t2025-05-03\t2\tmember\nB2229\tT78\tsmall\t2025-05-04\t2\tGold!\n   \nB2238\tT53\tsmall\t2025-05-06\t2\tPARTNER\n'
REC_T2 = {'booking_id': 'B2245', 'team': 'T53', 'room': 'large', 'date': '2025-08-20', 'slots': 6, 'tier': 'partner'}
REC_T1 = {'booking_id': 'B2247', 'team': 'T33', 'room': 'small', 'date': '2025-03-14', 'slots': 9, 'tier': 'member'}
TSV_VOL = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB2266\tT33\tlarge\t2025-08-03\t3\nB2259\tT33\tmedium\t2025-07-24\t7\n   \nB2267\tT33\thall\t2025-08-11\t6\nB2256\tT33\tmedium\t2025-07-24\t5\nB2255\tT33\tsmall\t2025-07-10\t9\nB2273\tT78\tsmall\t2025-07-16\t6\n'
VP = 11
TSV_VOL_TIER = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB2280\tT33\tsmall\t2025-09-03\t5\tpartner\nB2287\tT33\tmedium\t2025-09-04\t9\tmember\n   \nB2292\tT33\tlarge\t2025-09-05\t6\tpartner\nB2298\tT33\thall\t2025-09-06\t6\tmember\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['booking_id'], r['team'], r['room'], r['date'], r['slots']) for r in load_records(TSV_A)['records']]) == [('B2084', 'T33', 'small', '2025-03-04', 6), ('B2088', 'T78', 'medium', '2025-03-09', 7), ('B2094', 'T33', 'large', '2025-04-02', 8), ('B2103', 'T53', 'hall', '2025-04-15', 6), ('B2112', 'T78', 'small', '2025-04-20', 2), ('B2116', 'T33', 'medium', '2025-04-27', 8)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['booking_id'] for r in load_records(TSV_BAD)['records']]) == ['B2119']


def test_duplicate_against_valid_rows_only():
    assert ([r['booking_id'] for r in load_records(TSV_DUP)['records']]) == ['B2169', 'B2163', 'B2178']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 868


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'medium': 7}})) == 49


def test_bill_fees():
    assert ([(l['booking_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('B2084', 1086), ('B2088', 868), ('B2094', 840), ('B2103', 546), ('B2112', 362), ('B2116', 992)]


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T33', 3, 2918), ('T53', 1, 546), ('T78', 2, 1230)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4694}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4694円\nT33: 3件 2918円\nT53: 1件 546円\nT78: 2件 1230円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1745円\nT33: 1件 724円\nT53: 1件 525円\nT78: 1件 496円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'small': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'large': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 2})) == 620


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [724, 620, 630, 364, 0, 744]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 465}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 868})]) == [465, 868, 868]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 465})['lines']]) == [465, 465, 465, 465, 362, 465]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 635}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 635})]) == [620, 635]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['member', 'standard', 'partner', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\troom\tdate\tslots\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'partner': 5}})) == 598


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'member': 17, 'partner': 5}})['lines']]) == [751, 744, 399, 819]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'member': 17, 'partner': 5}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'member': 101}}), validate_config({'tier_discounts': {'member': 0, 'partner': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 771, 'tier_discounts': {'member': 17}})) == 639


def test_volume_flags():
    assert ([(l['booking_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('B2266', False), ('B2259', True), ('B2267', True), ('B2256', True), ('B2255', False), ('B2273', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [315, 772, 485, 551, 1629, 1086]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, True, True, True, False, False]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 4838円\nT33: 5件 3752円\nT78: 1件 1086円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'member': 6, 'partner': 29}})['lines']]) == [642, 933, 397, 456]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 50})['lines']]) == [1050, 850, 800, 500, 350, 950]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 50})['lines']]) == [300, 750, 450, 550, 1600, 1050]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['team'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 888})['customers']]) == [('T33', 0, 2918), ('T53', 342, 888), ('T78', 0, 1230)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 888})['stats']['total']) == 5036


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 50, 'minimum_charge': 888})['customers']]) == [(0, 2800), (388, 888), (0, 1200)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 888}))) == '請求書: 6件 / 合計 5036円\nT33: 3件 2918円\nT53: 1件 888円（最低料金の調整 342円を含む）\nT78: 2件 1230円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 547}))) == '請求書: 6件 / 合計 4695円\nT33: 3件 2918円\nT53: 1件 547円（最低料金の調整 1円を含む）\nT78: 2件 1230円\n無効な行: 0件\n'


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
