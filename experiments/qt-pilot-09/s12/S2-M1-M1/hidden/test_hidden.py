"""S2-M1-M1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1239\tS10\tcamera\t2026-03-04\t4\nG1241\tS47\tlight\t2026-03-09\t8\n   \nG1244\tS10\taudio\t2026-04-02\t4\nG1253\tS83\tstand\t2026-04-15\t9\nG1259\tS47\tcamera\t2026-04-20\t9\nG1268\tS10\tlight\t2026-04-27\t2\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1276\tS10\tcamera\t2026-05-01\t2\nG1283\tS47\tlight\t2026-06-21\n   \nG1276\tS47\taudio\t2026-11-01\t6\nG1286\t\tlight\t2026-01-18\t3\nG1290\tS47\tnosuch\t2026-05-13\t3\nG1299\tS47\tlight\t2026/05/03\t2\nG1306\tS47\tlight\t2026-02-30\t2\nG1314\tS83\taudio\t2026-05-09\t0\nG1316\tS83\taudio\t2026-09-08\t2.5\n\tS83\taudio\t2026-06-12\t2\n'
TSV_DUP = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1327\tS10\tcamera\t2026-06-01\t5\nG1318\tS10\tcamera\t2026-06-04\tx\n   \nG1318\tS47\tlight\t2026-06-05\t4\nG1336\tS83\taudio\t2026-06-09\t5\n'
REC = {'rental_id': 'G1339', 'studio': 'S10', 'gear': 'light', 'date': '2026-01-28', 'days': 7}
REC_SHORT = {'rental_id': 'G1348', 'studio': 'S47', 'gear': 'camera', 'date': '2026-05-17', 'days': 2}
REC_CAPX = {'rental_id': 'G1352', 'studio': 'S83', 'gear': 'light', 'date': '2026-03-08', 'days': 8}
TSV_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG1357\tS10\tcamera\t2026-03-03\t5\tregular\nG1366\tS47\tlight\t2026-03-05\t6\t\n   \nG1371\tS83\taudio\t2026-03-08\t4\tvip\nG1379\tS10\tstand\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG1383\tS10\tcamera\t2026-05-03\t2\tregular\nG1387\tS47\tcamera\t2026-05-04\t2\tGold!\n   \nG1388\tS83\tcamera\t2026-05-06\t2\tVIP\n'
REC_T2 = {'rental_id': 'G1397', 'studio': 'S83', 'gear': 'audio', 'date': '2026-08-08', 'days': 5, 'tier': 'vip'}
REC_T1 = {'rental_id': 'G1403', 'studio': 'S10', 'gear': 'camera', 'date': '2026-08-23', 'days': 9, 'tier': 'regular'}
TSV_VOL = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1440\tS47\tcamera\t2026-07-03\t1\nG1409\tS10\tlight\t2026-07-16\t3\n   \nG1431\tS47\tcamera\t2026-07-02\t9\nG1426\tS10\tlight\t2026-07-20\t6\nG1417\tS10\taudio\t2026-07-20\t8\nG1429\tS10\tstand\t2026-08-11\t3\nG1428\tS10\taudio\t2026-08-03\t1\nG1406\tS10\tcamera\t2026-07-08\t1\n'
VP = 11
TSV_VOL_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG1447\tS10\tcamera\t2026-09-03\t5\tvip\nG1452\tS10\tlight\t2026-09-04\t4\tregular\n   \nG1458\tS10\taudio\t2026-09-05\t5\tvip\nG1467\tS10\tstand\t2026-09-06\t5\tregular\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['rental_id'], r['studio'], r['gear'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('G1239', 'S10', 'camera', '2026-03-04', 4), ('G1241', 'S47', 'light', '2026-03-09', 8), ('G1244', 'S10', 'audio', '2026-04-02', 4), ('G1253', 'S83', 'stand', '2026-04-15', 9), ('G1259', 'S47', 'camera', '2026-04-20', 9), ('G1268', 'S10', 'light', '2026-04-27', 2)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['rental_id'] for r in load_records(TSV_BAD)['records']]) == ['G1276']


def test_duplicate_against_valid_rows_only():
    assert ([r['rental_id'] for r in load_records(TSV_DUP)['records']]) == ['G1327', 'G1318', 'G1336']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 658


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'light': 7}})) == 49


def test_bill_fees():
    assert ([(l['rental_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('G1239', 752), ('G1241', 752), ('G1244', 596), ('G1253', 1944), ('G1259', 1692), ('G1268', 188)]


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S10', 3, 1536), ('S47', 2, 2444), ('S83', 1, 1944)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 5924}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5924円\nS10: 3件 1536円\nS47: 2件 2444円\nS83: 1件 1944円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2061円\nS10: 1件 940円\nS47: 1件 376円\nS83: 1件 745円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 470


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [376, 564, 298, 1512, 1316, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 335}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 658})]) == [335, 658, 658]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 335})['lines']]) == [335, 335, 335, 335, 335, 188]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 530}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 530})]) == [470, 530]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['regular', 'standard', 'vip', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\tgear\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'vip': 12}})) == 655


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'regular': 27, 'vip': 12}})['lines']]) == [686, 564, 524, 1944]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'regular': 27, 'vip': 12}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'regular': 101}}), validate_config({'tier_discounts': {'regular': 0, 'vip': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 899, 'tier_discounts': {'regular': 27}})) == 656


def test_volume_flags():
    assert ([(l['rental_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('G1440', False), ('G1409', False), ('G1431', False), ('G1426', True), ('G1417', True), ('G1429', False), ('G1428', False), ('G1406', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [188, 282, 1692, 501, 1060, 648, 149, 188]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, False, True, True, True, False, False]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 4708円\nS10: 6件 2828円\nS47: 2件 1880円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'regular': 14, 'vip': 27}})['lines']]) == [686, 287, 483, 825]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [750, 750, 590, 1940, 1690, 180]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [180, 280, 1690, 500, 1060, 640, 140, 180]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['studio'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1740})['customers']]) == [('S10', 204, 1740), ('S47', 0, 2444), ('S83', 0, 1944)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1740})['stats']['total']) == 6128


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 1740})['customers']]) == [(220, 1740), (0, 2440), (0, 1940)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1740}))) == '請求書: 6件 / 合計 6128円\nS10: 3件 1740円（最低料金の調整 204円を含む）\nS47: 2件 2444円\nS83: 1件 1944円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1537}))) == '請求書: 6件 / 合計 5925円\nS10: 3件 1537円（最低料金の調整 1円を含む）\nS47: 2件 2444円\nS83: 1件 1944円\n無効な行: 0件\n'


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
