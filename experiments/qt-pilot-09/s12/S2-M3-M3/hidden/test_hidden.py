"""S2-M3-M3 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3577\tS31\tcamera\t2025-03-04\t7\nG3584\tS46\tlight\t2025-03-09\t6\n   \nG3591\tS31\taudio\t2025-04-02\t2\nG3597\tS84\tstand\t2025-04-15\t1\nG3598\tS46\tcamera\t2025-04-20\t2\nG3600\tS31\tlight\t2025-04-27\t9\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3603\tS31\tcamera\t2025-05-01\t6\nG3607\tS46\tstand\t2025-09-05\n   \nG3603\tS46\tstand\t2025-09-15\t8\nG3615\t\tlight\t2025-07-25\t3\nG3621\tS46\tnosuch\t2025-07-06\t3\nG3625\tS46\tlight\t2025/05/03\t2\nG3630\tS46\tlight\t2025-02-30\t2\nG3631\tS84\taudio\t2025-04-09\t0\nG3634\tS84\taudio\t2025-06-08\t2.5\n\tS84\taudio\t2025-01-23\t2\n'
TSV_DUP = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3645\tS31\tcamera\t2025-06-01\t8\nG3641\tS31\tcamera\t2025-06-04\tx\n   \nG3641\tS46\tlight\t2025-06-05\t4\nG3652\tS84\taudio\t2025-06-09\t2\n'
REC = {'rental_id': 'G3656', 'studio': 'S31', 'gear': 'light', 'date': '2025-08-26', 'days': 7}
REC_SHORT = {'rental_id': 'G3659', 'studio': 'S46', 'gear': 'camera', 'date': '2025-09-15', 'days': 2}
REC_CAPX = {'rental_id': 'G3663', 'studio': 'S84', 'gear': 'light', 'date': '2025-10-08', 'days': 8}
TSV_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG3667\tS31\tcamera\t2025-03-03\t5\tregular\nG3674\tS46\tlight\t2025-03-05\t6\t\n   \nG3677\tS84\taudio\t2025-03-08\t4\tvip\nG3683\tS31\tstand\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG3686\tS31\tcamera\t2025-05-03\t2\tregular\nG3692\tS46\tcamera\t2025-05-04\t2\tGold!\n   \nG3699\tS84\tcamera\t2025-05-06\t2\tVIP\n'
REC_T2 = {'rental_id': 'G3704', 'studio': 'S84', 'gear': 'audio', 'date': '2025-11-23', 'days': 4, 'tier': 'vip'}
REC_T1 = {'rental_id': 'G3712', 'studio': 'S31', 'gear': 'camera', 'date': '2025-11-08', 'days': 9, 'tier': 'regular'}
TSV_VOL = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3750\tS31\taudio\t2025-08-03\t4\nG3715\tS31\tcamera\t2025-07-07\t3\n   \nG3761\tS46\tcamera\t2025-07-02\t3\nG3770\tS46\tcamera\t2025-07-14\t5\nG3742\tS31\tlight\t2025-07-21\t5\nG3726\tS31\taudio\t2025-07-20\t9\nG3771\tS46\tcamera\t2025-07-21\t6\nG3758\tS31\tstand\t2025-08-11\t2\nG3735\tS31\tstand\t2025-07-21\t5\nG3721\tS31\tlight\t2025-07-09\t5\n'
VP = 29
TSV_VOL_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG3776\tS31\tcamera\t2025-09-03\t7\tvip\nG3779\tS31\tlight\t2025-09-04\t8\tregular\n   \nG3788\tS31\taudio\t2025-09-05\t7\tvip\nG3792\tS31\tstand\t2025-09-06\t6\tregular\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['rental_id'], r['studio'], r['gear'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('G3577', 'S31', 'camera', '2025-03-04', 7), ('G3584', 'S46', 'light', '2025-03-09', 6), ('G3591', 'S31', 'audio', '2025-04-02', 2), ('G3597', 'S84', 'stand', '2025-04-15', 1), ('G3598', 'S46', 'camera', '2025-04-20', 2), ('G3600', 'S31', 'light', '2025-04-27', 9)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['rental_id'] for r in load_records(TSV_BAD)['records']]) == ['G3603']


def test_duplicate_against_valid_rows_only():
    assert ([r['rental_id'] for r in load_records(TSV_DUP)['records']]) == ['G3645', 'G3641', 'G3652']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1526


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'light': 7}})) == 49


def test_bill_fees():
    assert ([(l['rental_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('G3577', 539), ('G3584', 1308), ('G3591', 412), ('G3597', 107), ('G3598', 154), ('G3600', 1962)]


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S31', 3, 2913), ('S46', 2, 1462), ('S84', 1, 107)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4482}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4482円\nS31: 3件 2913円\nS46: 2件 1462円\nS84: 1件 107円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1900円\nS31: 1件 616円\nS46: 1件 872円\nS84: 1件 412円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 1090


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [385, 872, 0, 0, 0, 1526]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 826}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1526})]) == [826, 1526, 1526]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 826})['lines']]) == [539, 826, 412, 107, 154, 826]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1096}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1096})]) == [1090, 1096]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['regular', 'standard', 'vip', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\tgear\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'vip': 22}})) == 642


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'regular': 22, 'vip': 22}})['lines']]) == [300, 1308, 642, 963]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'regular': 22, 'vip': 22}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'regular': 101}}), validate_config({'tier_discounts': {'regular': 0, 'vip': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 362, 'tier_discounts': {'regular': 22}})) == 282


def test_volume_flags():
    assert ([(l['rental_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('G3750', False), ('G3715', False), ('G3761', False), ('G3770', False), ('G3742', True), ('G3726', False), ('G3771', False), ('G3758', False), ('G3735', True), ('G3721', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [824, 231, 231, 385, 773, 1854, 462, 214, 379, 1090]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, False, False, True, True, True, True, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 10件 / 合計 6443円\nS31: 7件 5365円\nS46: 3件 1078円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'regular': 30, 'vip': 13}})['lines']]) == [468, 866, 890, 318]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [530, 1300, 410, 100, 150, 1960]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [820, 230, 230, 380, 770, 1850, 460, 210, 370, 1090]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['studio'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 784})['customers']]) == [('S31', 0, 2913), ('S46', 0, 1462), ('S84', 677, 784)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 784})['stats']['total']) == 5159


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 50, 'minimum_charge': 784})['customers']]) == [(0, 2850), (0, 1450), (684, 784)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 784}))) == '請求書: 6件 / 合計 5159円\nS31: 3件 2913円\nS46: 2件 1462円\nS84: 1件 784円（最低料金の調整 677円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 108}))) == '請求書: 6件 / 合計 4483円\nS31: 3件 2913円\nS46: 2件 1462円\nS84: 1件 108円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
  "R2"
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
  "R2"
 ],
 "test_tier_discount_bill": [
  "R2"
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
  "R3"
 ],
 "test_volume_fees": [
  "R3"
 ],
 "test_volume_from_two": [
  "R3"
 ],
 "test_volume_month_resets": [
  "R3"
 ],
 "test_volume_default_off": [
  "R3"
 ],
 "test_volume_stats": [
  "R3"
 ],
 "test_config_volume": [
  "R3"
 ],
 "test_render_volume_line": [
  "R3"
 ],
 "test_volume_after_tier_discount": [
  "R2"
 ],
 "test_round_to": [
  "R3"
 ],
 "test_round_after_volume": [
  "R3"
 ],
 "test_config_round_to": [
  "R2"
 ],
 "test_bill_round_to_zero_message": [
  "R2"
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
