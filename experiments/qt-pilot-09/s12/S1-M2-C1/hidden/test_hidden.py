"""S1-M2-C1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1063\tT35\tsmall\t2026-03-04\t8\nB1070\tT12\tmedium\t2026-03-09\t2\n   \nB1079\tT35\tlarge\t2026-04-02\t3\nB1086\tT49\thall\t2026-04-15\t4\nB1087\tT12\tsmall\t2026-04-20\t4\nB1095\tT35\tmedium\t2026-04-27\t5\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1102\tT35\tsmall\t2026-05-01\t5\nB1103\tT12\tmedium\t2026-07-01\n   \nB1102\tT12\tlarge\t2026-11-12\t5\nB1115\t\tmedium\t2026-04-24\t3\nB1123\tT12\tnosuch\t2026-07-12\t3\nB1129\tT12\tmedium\t2026/05/03\t2\nB1131\tT12\tmedium\t2026-02-30\t2\nB1136\tT49\tlarge\t2026-03-10\t0\nB1145\tT49\tlarge\t2026-06-11\t2.5\n\tT49\tlarge\t2026-04-26\t2\n'
TSV_DUP = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1152\tT35\tsmall\t2026-06-01\t7\nB1151\tT35\tsmall\t2026-06-04\tx\n   \nB1151\tT12\tmedium\t2026-06-05\t4\nB1155\tT49\tlarge\t2026-06-09\t2\n'
REC = {'booking_id': 'B1162', 'team': 'T35', 'room': 'medium', 'date': '2026-08-21', 'slots': 7}
REC_SHORT = {'booking_id': 'B1167', 'team': 'T12', 'room': 'small', 'date': '2026-07-16', 'slots': 2}
REC_CAPX = {'booking_id': 'B1170', 'team': 'T49', 'room': 'medium', 'date': '2026-02-07', 'slots': 8}
TSV_TIER = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB1174\tT35\tsmall\t2026-03-03\t5\tmember\nB1179\tT12\tmedium\t2026-03-05\t6\t\n   \nB1182\tT49\tlarge\t2026-03-08\t4\tpartner\nB1183\tT35\thall\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB1186\tT35\tsmall\t2026-05-03\t2\tmember\nB1190\tT12\tsmall\t2026-05-04\t2\tGold!\n   \nB1193\tT49\tsmall\t2026-05-06\t2\tPARTNER\n'
REC_T2 = {'booking_id': 'B1197', 'team': 'T49', 'room': 'large', 'date': '2026-06-27', 'slots': 7, 'tier': 'partner'}
REC_T1 = {'booking_id': 'B1198', 'team': 'T35', 'room': 'small', 'date': '2026-05-16', 'slots': 9, 'tier': 'member'}
TSV_VOL = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB1214\tT35\tlarge\t2026-08-03\t4\nB1205\tT35\tmedium\t2026-07-16\t4\n   \nB1222\tT35\thall\t2026-08-11\t5\nB1229\tT12\tsmall\t2026-07-26\t5\nB1199\tT35\tsmall\t2026-07-09\t6\nB1206\tT35\tmedium\t2026-07-16\t1\n'
VP = 26
TSV_VOL_TIER = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\ttier\nB1232\tT35\tsmall\t2026-09-03\t7\tpartner\nB1240\tT35\tmedium\t2026-09-04\t7\tmember\n   \nB1243\tT35\tlarge\t2026-09-05\t8\tpartner\nB1248\tT35\thall\t2026-09-06\t6\tmember\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['booking_id'], r['team'], r['room'], r['date'], r['slots']) for r in load_records(TSV_A)['records']]) == [('B1063', 'T35', 'small', '2026-03-04', 8), ('B1070', 'T12', 'medium', '2026-03-09', 2), ('B1079', 'T35', 'large', '2026-04-02', 3), ('B1086', 'T49', 'hall', '2026-04-15', 4), ('B1087', 'T12', 'small', '2026-04-20', 4), ('B1095', 'T35', 'medium', '2026-04-27', 5)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['booking_id'] for r in load_records(TSV_BAD)['records']]) == ['B1102']


def test_duplicate_against_valid_rows_only():
    assert ([r['booking_id'] for r in load_records(TSV_DUP)['records']]) == ['B1152', 'B1151', 'B1155']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 882


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'medium': 7}})) == 49


def test_bill_fees():
    assert ([(l['booking_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('B1063', 496), ('B1070', 252), ('B1079', 93), ('B1086', 1116), ('B1087', 248), ('B1095', 630)]


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T12', 2, 500), ('T35', 3, 1219), ('T49', 1, 1116)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 2835}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 2835円\nT12: 2件 500円\nT35: 3件 1219円\nT49: 1件 1116円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1000円\nT12: 1件 504円\nT35: 1件 434円\nT49: 1件 62円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 630


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [372, 0, 31, 558, 124, 378]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 495}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 882})]) == [495, 882, 882]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 495})['lines']]) == [495, 252, 93, 495, 248, 495]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 735}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 735})]) == [630, 735]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['member', 'standard', 'partner', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\troom\tdate\tslots\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'partner': 19}})) == 175


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'member': 23, 'partner': 19}})['lines']]) == [238, 756, 100, 2511]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'member': 23, 'partner': 19}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'member': 101}}), validate_config({'tier_discounts': {'member': 0, 'partner': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 273, 'tier_discounts': {'member': 23}})) == 210


def test_volume_flags():
    assert ([(l['booking_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('B1214', False), ('B1205', True), ('B1222', True), ('B1229', False), ('B1199', False), ('B1206', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [124, 372, 1032, 310, 372, 93]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, True, True, False, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 2303円\nT12: 1件 310円\nT35: 5件 1993円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'member': 21, 'partner': 23}})['lines']]) == [334, 515, 140, 978]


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
