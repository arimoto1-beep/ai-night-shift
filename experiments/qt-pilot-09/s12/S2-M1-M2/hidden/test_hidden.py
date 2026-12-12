"""S2-M1-M2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1951\tM32\tbook\t2026-03-04\t8\nL1952\tM21\tcd\t2026-03-09\t9\n   \nL1955\tM32\tdvd\t2026-04-02\t2\nL1961\tM59\tmagazine\t2026-04-15\t1\nL1969\tM21\tbook\t2026-04-20\t9\nL1976\tM32\tcd\t2026-04-27\t2\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1978\tM32\tbook\t2026-05-01\t7\nL1987\tM21\tcd\t2026-11-04\n   \nL1978\tM21\tmagazine\t2026-07-08\t1\nL1996\t\tcd\t2026-02-24\t3\nL1998\tM21\tnosuch\t2026-10-13\t3\nL2006\tM21\tcd\t2026/05/03\t2\nL2011\tM21\tcd\t2026-02-30\t2\nL2018\tM59\tdvd\t2026-03-12\t0\nL2024\tM59\tdvd\t2026-09-06\t2.5\n\tM59\tdvd\t2026-10-05\t2\n'
TSV_DUP = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2033\tM32\tbook\t2026-06-01\t7\nL2032\tM32\tbook\t2026-06-04\tx\n   \nL2032\tM21\tcd\t2026-06-05\t4\nL2034\tM59\tdvd\t2026-06-09\t5\n'
REC = {'loan_id': 'L2042', 'member': 'M32', 'media': 'cd', 'date': '2026-10-18', 'days': 7}
REC_SHORT = {'loan_id': 'L2044', 'member': 'M21', 'media': 'book', 'date': '2026-01-07', 'days': 1}
REC_CAPX = {'loan_id': 'L2051', 'member': 'M59', 'media': 'cd', 'date': '2026-04-26', 'days': 8}
TSV_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL2060\tM32\tbook\t2026-03-03\t5\tsilver\nL2069\tM21\tcd\t2026-03-05\t6\t\n   \nL2073\tM59\tdvd\t2026-03-08\t4\tgold\nL2077\tM32\tmagazine\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL2078\tM32\tbook\t2026-05-03\t2\tsilver\nL2084\tM21\tbook\t2026-05-04\t2\tGold!\n   \nL2090\tM59\tbook\t2026-05-06\t2\tGOLD\n'
REC_T2 = {'loan_id': 'L2093', 'member': 'M59', 'media': 'dvd', 'date': '2026-10-12', 'days': 5, 'tier': 'gold'}
REC_T1 = {'loan_id': 'L2100', 'member': 'M32', 'media': 'book', 'date': '2026-11-02', 'days': 9, 'tier': 'silver'}
TSV_VOL = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2104\tM32\tcd\t2026-07-16\t4\nL2118\tM32\tmagazine\t2026-08-11\t4\n   \nL2102\tM32\tbook\t2026-07-03\t8\nL2112\tM32\tdvd\t2026-08-03\t3\nL2120\tM21\tbook\t2026-07-13\t2\nL2105\tM32\tcd\t2026-07-16\t4\n'
VP = 21
TSV_VOL_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL2122\tM32\tbook\t2026-09-03\t7\tgold\nL2131\tM32\tcd\t2026-09-04\t6\tsilver\n   \nL2135\tM32\tdvd\t2026-09-05\t5\tgold\nL2143\tM32\tmagazine\t2026-09-06\t6\tsilver\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['loan_id'], r['member'], r['media'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('L1951', 'M32', 'book', '2026-03-04', 8), ('L1952', 'M21', 'cd', '2026-03-09', 9), ('L1955', 'M32', 'dvd', '2026-04-02', 2), ('L1961', 'M59', 'magazine', '2026-04-15', 1), ('L1969', 'M21', 'book', '2026-04-20', 9), ('L1976', 'M32', 'cd', '2026-04-27', 2)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['loan_id'] for r in load_records(TSV_BAD)['records']]) == ['L1978']


def test_duplicate_against_valid_rows_only():
    assert ([r['loan_id'] for r in load_records(TSV_DUP)['records']]) == ['L2033', 'L2032', 'L2034']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 651


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cd': 7}})) == 49


def test_bill_fees():
    assert ([(l['loan_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('L1951', 816), ('L1952', 837), ('L1955', 450), ('L1961', 268), ('L1969', 918), ('L1976', 186)]


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M21', 2, 1755), ('M32', 3, 1452), ('M59', 1, 268)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3475}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3475円\nM21: 2件 1755円\nM32: 3件 1452円\nM59: 1件 268円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2211円\nM21: 1件 372円\nM32: 1件 714円\nM59: 1件 1125円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'book': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'book': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'dvd': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 1})) == 558


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [714, 744, 225, 0, 816, 93]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 286}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 651})]) == [286, 651, 651]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 286})['lines']]) == [286, 286, 286, 268, 286, 186]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 482}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 482})]) == [465, 482]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['silver', 'standard', 'gold', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\tmedia\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'gold': 21}})) == 888


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'silver': 19, 'gold': 21}})['lines']]) == [413, 558, 711, 2412]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'silver': 19, 'gold': 21}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'silver': 101}}), validate_config({'tier_discounts': {'silver': 0, 'gold': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 468, 'tier_discounts': {'silver': 19}})) == 379


def test_volume_flags():
    assert ([(l['loan_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('L2104', True), ('L2118', True), ('L2102', False), ('L2112', False), ('L2120', False), ('L2105', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [293, 846, 816, 675, 204, 293]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, False, False, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 3127円\nM21: 1件 204円\nM32: 5件 2923円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'silver': 25, 'gold': 16}})['lines']]) == [599, 330, 746, 952]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [810, 830, 450, 260, 910, 180]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [290, 840, 810, 670, 200, 290]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['member'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 860})['customers']]) == [('M21', 0, 1755), ('M32', 0, 1452), ('M59', 592, 860)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 860})['stats']['total']) == 4067


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 100, 'minimum_charge': 860})['customers']]) == [(0, 1700), (0, 1300), (660, 860)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 860}))) == '請求書: 6件 / 合計 4067円\nM21: 2件 1755円\nM32: 3件 1452円\nM59: 1件 860円（最低料金の調整 592円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 269}))) == '請求書: 6件 / 合計 3476円\nM21: 2件 1755円\nM32: 3件 1452円\nM59: 1件 269円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
