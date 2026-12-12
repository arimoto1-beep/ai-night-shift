"""S1-M2-M2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2902\tS90\tcamera\t2026-03-04\t4\nG2908\tS30\tlight\t2026-03-09\t6\n   \nG2914\tS90\taudio\t2026-04-02\t3\nG2918\tS91\tstand\t2026-04-15\t2\nG2927\tS30\tcamera\t2026-04-20\t4\nG2934\tS90\tlight\t2026-04-27\t8\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2940\tS90\tcamera\t2026-05-01\t7\nG2945\tS30\tlight\t2026-10-21\n   \nG2940\tS30\tlight\t2026-09-26\t1\nG2952\t\tlight\t2026-09-05\t3\nG2959\tS30\tnosuch\t2026-09-06\t3\nG2963\tS30\tlight\t2026/05/03\t2\nG2964\tS30\tlight\t2026-02-30\t2\nG2969\tS91\taudio\t2026-03-22\t0\nG2972\tS91\taudio\t2026-02-21\t2.5\n\tS91\taudio\t2026-03-16\t2\n'
TSV_DUP = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2974\tS90\tcamera\t2026-06-01\t2\nG2973\tS90\tcamera\t2026-06-04\tx\n   \nG2973\tS30\tlight\t2026-06-05\t4\nG2978\tS91\taudio\t2026-06-09\t6\n'
REC = {'rental_id': 'G2984', 'studio': 'S90', 'gear': 'light', 'date': '2026-05-02', 'days': 7}
REC_SHORT = {'rental_id': 'G2993', 'studio': 'S30', 'gear': 'camera', 'date': '2026-09-18', 'days': 3}
REC_CAPX = {'rental_id': 'G3002', 'studio': 'S91', 'gear': 'light', 'date': '2026-06-01', 'days': 8}
TSV_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG3003\tS90\tcamera\t2026-03-03\t5\tregular\nG3011\tS30\tlight\t2026-03-05\t6\t\n   \nG3019\tS91\taudio\t2026-03-08\t4\tvip\nG3020\tS90\tstand\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG3025\tS90\tcamera\t2026-05-03\t2\tregular\nG3028\tS30\tcamera\t2026-05-04\t2\tGold!\n   \nG3030\tS91\tcamera\t2026-05-06\t2\tVIP\n'
REC_T2 = {'rental_id': 'G3037', 'studio': 'S91', 'gear': 'audio', 'date': '2026-05-19', 'days': 8, 'tier': 'vip'}
REC_T1 = {'rental_id': 'G3040', 'studio': 'S90', 'gear': 'camera', 'date': '2026-06-12', 'days': 9, 'tier': 'regular'}
TSV_VOL = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3080\tS30\tcamera\t2026-07-25\t7\nG3054\tS90\taudio\t2026-07-24\t6\n   \nG3043\tS90\tcamera\t2026-07-02\t8\nG3079\tS30\tcamera\t2026-07-06\t4\nG3047\tS90\tlight\t2026-07-13\t6\nG3063\tS90\tlight\t2026-07-26\t2\nG3059\tS90\tstand\t2026-07-26\t1\nG3072\tS90\tstand\t2026-08-11\t6\nG3068\tS90\taudio\t2026-08-03\t1\nG3084\tS30\tcamera\t2026-07-26\t8\n'
VP = 28
TSV_VOL_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG3093\tS90\tcamera\t2026-09-03\t7\tvip\nG3097\tS90\tlight\t2026-09-04\t6\tregular\n   \nG3101\tS90\taudio\t2026-09-05\t8\tvip\nG3108\tS90\tstand\t2026-09-06\t6\tregular\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['rental_id'], r['studio'], r['gear'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('G2902', 'S90', 'camera', '2026-03-04', 4), ('G2908', 'S30', 'light', '2026-03-09', 6), ('G2914', 'S90', 'audio', '2026-04-02', 3), ('G2918', 'S91', 'stand', '2026-04-15', 2), ('G2927', 'S30', 'camera', '2026-04-20', 4), ('G2934', 'S90', 'light', '2026-04-27', 8)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['rental_id'] for r in load_records(TSV_BAD)['records']]) == ['G2940']


def test_duplicate_against_valid_rows_only():
    assert ([r['rental_id'] for r in load_records(TSV_DUP)['records']]) == ['G2974', 'G2973', 'G2978']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 462


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'light': 7}})) == 49


def test_bill_fees():
    assert ([(l['rental_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('G2902', 820), ('G2908', 396), ('G2914', 264), ('G2918', 302), ('G2927', 820), ('G2934', 528)]


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S30', 2, 1216), ('S90', 3, 1612), ('S91', 1, 302)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3130}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3130円\nS30: 2件 1216円\nS90: 3件 1612円\nS91: 1件 302円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1202円\nS30: 1件 264円\nS90: 1件 410円\nS91: 1件 528円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 3})) == 264


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [205, 198, 0, 0, 205, 330]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 234}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 462})]) == [234, 462, 462]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 234})['lines']]) == [234, 234, 234, 234, 234, 234]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 339}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 339})]) == [330, 339]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['regular', 'standard', 'vip', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\tgear\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'vip': 5}})) == 668


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'regular': 19, 'vip': 5}})['lines']]) == [830, 396, 334, 1359]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'regular': 19, 'vip': 5}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'regular': 101}}), validate_config({'tier_discounts': {'regular': 0, 'vip': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 940, 'tier_discounts': {'regular': 19}})) == 761


def test_volume_flags():
    assert ([(l['rental_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('G3080', False), ('G3054', False), ('G3043', False), ('G3079', False), ('G3047', False), ('G3063', True), ('G3059', True), ('G3072', False), ('G3068', False), ('G3084', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [1435, 528, 1640, 820, 396, 95, 108, 906, 88, 1640]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, False, False, True, True, True, True, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 10件 / 合計 7656円\nS30: 3件 3895円\nS90: 7件 3761円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'regular': 7, 'vip': 10}})['lines']]) == [1291, 264, 455, 606]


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
