"""S2-M2-M2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1786\tT41\tsmall\t2025-03-04\t3\nB1793\tT45\tmedium\t2025-03-09\t2\n   \nB1794\tT41\tlarge\t2025-04-02\t7\nB1801\tT13\thall\t2025-04-15\t7\nB1810\tT45\tsmall\t2025-04-20\t1\nB1813\tT41\tmedium\t2025-04-27\t6\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1821\tT41\tsmall\t2025-05-01\t3\nB1829\tT45\tlarge\t2025-07-03\n   \nB1821\tT45\tlarge\t2025-08-03\t3\nB1836\t\tmedium\t2025-01-28\t3\nB1844\tT45\tnosuch\t2025-07-01\t3\nB1845\tT45\tmedium\t2025/05/03\t2\nB1848\tT45\tmedium\t2025-02-30\t2\nB1856\tT13\tlarge\t2025-10-12\t0\nB1865\tT13\tlarge\t2025-01-17\t2.5\n\tT13\tlarge\t2025-02-27\t2\n'
TSV_DUP = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1872\tT41\tsmall\t2025-06-01\t2\nB1869\tT41\tsmall\t2025-06-04\tx\n   \nB1869\tT45\tmedium\t2025-06-05\t4\nB1875\tT13\tlarge\t2025-06-09\t3\n'
REC = {'booking_id': 'B1879', 'team': 'T41', 'room': 'medium', 'date': '2025-11-06', 'slots': 7}
REC_SHORT = {'booking_id': 'B1887', 'team': 'T45', 'room': 'small', 'date': '2025-11-11', 'slots': 2}
REC_CAPX = {'booking_id': 'B1896', 'team': 'T13', 'room': 'medium', 'date': '2025-10-12', 'slots': 8}
TSV_TIER = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB1898\tT41\tsmall\t2025-03-03\t5\tmember\nB1903\tT45\tmedium\t2025-03-05\t6\t\n   \nB1905\tT13\tlarge\t2025-03-08\t4\tpartner\nB1906\tT41\thall\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB1913\tT41\tsmall\t2025-05-03\t2\tmember\nB1915\tT45\tsmall\t2025-05-04\t2\tGold!\n   \nB1922\tT13\tsmall\t2025-05-06\t2\tPARTNER\n'
REC_T2 = {'booking_id': 'B1925', 'team': 'T13', 'room': 'large', 'date': '2025-01-25', 'slots': 8, 'tier': 'partner'}
REC_T1 = {'booking_id': 'B1933', 'team': 'T41', 'room': 'small', 'date': '2025-08-11', 'slots': 9, 'tier': 'member'}
TSV_VOL = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1971\tT45\tsmall\t2025-07-11\t1\nB1954\tT41\tmedium\t2025-07-19\t7\n   \nB1946\tT41\tmedium\t2025-07-13\t9\nB1960\tT41\tlarge\t2025-08-03\t1\nB1969\tT45\tsmall\t2025-07-04\t4\nB1951\tT41\tlarge\t2025-07-19\t5\nB1937\tT41\tsmall\t2025-07-02\t7\nB1962\tT41\thall\t2025-08-11\t1\n'
VP = 12
TSV_VOL_TIER = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB1980\tT41\tsmall\t2025-09-03\t9\tpartner\nB1989\tT41\tmedium\t2025-09-04\t3\tmember\n   \nB1991\tT41\tlarge\t2025-09-05\t7\tpartner\nB1997\tT41\thall\t2025-09-06\t4\tmember\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['booking_id'], r['team'], r['room'], r['date'], r['slots']) for r in load_records(TSV_A)['records']]) == [('B1786', 'T41', 'small', '2025-03-04', 3), ('B1793', 'T45', 'medium', '2025-03-09', 2), ('B1794', 'T41', 'large', '2025-04-02', 7), ('B1801', 'T13', 'hall', '2025-04-15', 7), ('B1810', 'T45', 'small', '2025-04-20', 1), ('B1813', 'T41', 'medium', '2025-04-27', 6)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['booking_id'] for r in load_records(TSV_BAD)['records']]) == ['B1821']


def test_duplicate_against_valid_rows_only():
    assert ([r['booking_id'] for r in load_records(TSV_DUP)['records']]) == ['B1872', 'B1869', 'B1875']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1799


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'medium': 7}})) == 49


def test_bill_fees():
    assert ([(l['booking_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('B1786', 531), ('B1793', 514), ('B1794', 1568), ('B1801', 399), ('B1810', 177), ('B1813', 1542)]


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T13', 1, 399), ('T41', 3, 3641), ('T45', 2, 691)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4731}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4731円\nT13: 1件 399円\nT41: 3件 3641円\nT45: 2件 691円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2054円\nT13: 1件 672円\nT41: 1件 354円\nT45: 1件 1028円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 1285


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [177, 0, 1120, 285, 0, 1028]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 974}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1799})]) == [974, 1799, 1799]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 974})['lines']]) == [531, 514, 974, 399, 177, 974]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1492}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1492})]) == [1285, 1492]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['member', 'standard', 'partner', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\troom\tdate\tslots\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'partner': 11}})) == 1594


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'member': 30, 'partner': 11}})['lines']]) == [619, 1542, 797, 513]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'member': 30, 'partner': 11}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'member': 101}}), validate_config({'tier_discounts': {'member': 0, 'partner': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 870, 'tier_discounts': {'member': 30}})) == 609


def test_volume_flags():
    assert ([(l['booking_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('B1971', False), ('B1954', True), ('B1946', False), ('B1960', False), ('B1969', False), ('B1951', True), ('B1937', False), ('B1962', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [177, 1583, 2313, 224, 708, 985, 1239, 57]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, True, False, False, True, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 7286円\nT41: 6件 6401円\nT45: 2件 885円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'member': 7, 'partner': 24}})['lines']]) == [1210, 630, 1048, 186]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [530, 510, 1560, 390, 170, 1540]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [170, 1580, 2310, 220, 700, 980, 1230, 50]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['team'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 545})['customers']]) == [('T13', 146, 545), ('T41', 0, 3641), ('T45', 0, 691)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 545})['stats']['total']) == 4877


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 545})['customers']]) == [(155, 545), (0, 3630), (0, 680)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 545}))) == '請求書: 6件 / 合計 4877円\nT13: 1件 545円（最低料金の調整 146円を含む）\nT41: 3件 3641円\nT45: 2件 691円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 400}))) == '請求書: 6件 / 合計 4732円\nT13: 1件 400円（最低料金の調整 1円を含む）\nT41: 3件 3641円\nT45: 2件 691円\n無効な行: 0件\n'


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
