"""S2-M3-M1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3857\tU75\tcity\t2025-03-04\t6\nR3866\tU23\telectric\t2025-03-09\t4\n   \nR3872\tU75\tcargo\t2025-04-02\t2\nR3874\tU86\tkids\t2025-04-15\t8\nR3877\tU23\tcity\t2025-04-20\t3\nR3880\tU75\telectric\t2025-04-27\t1\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3884\tU75\tcity\t2025-05-01\t3\nR3890\tU23\telectric\t2025-07-14\n   \nR3884\tU23\telectric\t2025-10-11\t8\nR3897\t\telectric\t2025-08-01\t3\nR3898\tU23\tnosuch\t2025-05-28\t3\nR3904\tU23\telectric\t2025/05/03\t2\nR3912\tU23\telectric\t2025-02-30\t2\nR3916\tU86\tcargo\t2025-09-21\t0\nR3923\tU86\tcargo\t2025-07-24\t2.5\n\tU86\tcargo\t2025-11-06\t2\n'
TSV_DUP = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3933\tU75\tcity\t2025-06-01\t2\nR3928\tU75\tcity\t2025-06-04\tx\n   \nR3928\tU23\telectric\t2025-06-05\t4\nR3934\tU86\tcargo\t2025-06-09\t9\n'
REC = {'ride_id': 'R3942', 'rider': 'U75', 'bike': 'electric', 'date': '2025-08-25', 'blocks': 7}
REC_SHORT = {'ride_id': 'R3944', 'rider': 'U23', 'bike': 'city', 'date': '2025-06-22', 'blocks': 3}
REC_CAPX = {'ride_id': 'R3947', 'rider': 'U86', 'bike': 'electric', 'date': '2025-04-21', 'blocks': 8}
TSV_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR3951\tU75\tcity\t2025-03-03\t5\tbronze\nR3954\tU23\telectric\t2025-03-05\t6\t\n   \nR3962\tU86\tcargo\t2025-03-08\t4\tplatinum\nR3963\tU75\tkids\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR3965\tU75\tcity\t2025-05-03\t2\tbronze\nR3967\tU23\tcity\t2025-05-04\t2\tGold!\n   \nR3971\tU86\tcity\t2025-05-06\t2\tPLATINUM\n'
REC_T2 = {'ride_id': 'R3977', 'rider': 'U86', 'bike': 'cargo', 'date': '2025-10-22', 'blocks': 3, 'tier': 'platinum'}
REC_T1 = {'ride_id': 'R3981', 'rider': 'U75', 'bike': 'city', 'date': '2025-09-13', 'blocks': 9, 'tier': 'bronze'}
TSV_VOL = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR4022\tU75\tkids\t2025-08-11\t5\nR4006\tU75\tcargo\t2025-07-26\t4\n   \nR4011\tU75\telectric\t2025-07-26\t1\nR4028\tU23\tcity\t2025-07-15\t1\nR3988\tU75\tcity\t2025-07-12\t3\nR4024\tU23\tcity\t2025-07-06\t7\nR3997\tU75\telectric\t2025-07-19\t9\nR4016\tU75\tcargo\t2025-08-03\t6\n'
VP = 29
TSV_VOL_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR4032\tU75\tcity\t2025-09-03\t3\tplatinum\nR4035\tU75\telectric\t2025-09-04\t6\tbronze\n   \nR4041\tU75\tcargo\t2025-09-05\t6\tplatinum\nR4043\tU75\tkids\t2025-09-06\t3\tbronze\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ride_id'], r['rider'], r['bike'], r['date'], r['blocks']) for r in load_records(TSV_A)['records']]) == [('R3857', 'U75', 'city', '2025-03-04', 6), ('R3866', 'U23', 'electric', '2025-03-09', 4), ('R3872', 'U75', 'cargo', '2025-04-02', 2), ('R3874', 'U86', 'kids', '2025-04-15', 8), ('R3877', 'U23', 'city', '2025-04-20', 3), ('R3880', 'U75', 'electric', '2025-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ride_id'] for r in load_records(TSV_BAD)['records']]) == ['R3884']


def test_duplicate_against_valid_rows_only():
    assert ([r['ride_id'] for r in load_records(TSV_DUP)['records']]) == ['R3933', 'R3928', 'R3934']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1995


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'electric': 7}})) == 49


def test_bill_fees():
    assert ([(l['ride_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('R3857', 510), ('R3866', 1140), ('R3872', 178), ('R3874', 672), ('R3877', 255), ('R3880', 285)]


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U23', 2, 1395), ('U75', 3, 973), ('U86', 1, 672)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3040}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3040円\nU23: 2件 1395円\nU75: 3件 973円\nU86: 1件 672円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2111円\nU23: 1件 1140円\nU75: 1件 170円\nU86: 1件 801円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 3})) == 1140


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [255, 285, 0, 420, 0, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 1013}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1995})]) == [1013, 1995, 1995]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 1013})['lines']]) == [510, 1013, 178, 672, 255, 285]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1474}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1474})]) == [1425, 1474]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['bronze', 'standard', 'platinum', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\tbike\tdate\tblocks\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'platinum': 29}})) == 189


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'bronze': 10, 'platinum': 29}})['lines']]) == [382, 1710, 252, 756]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'bronze': 10, 'platinum': 29}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'bronze': 101}}), validate_config({'tier_discounts': {'bronze': 0, 'platinum': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 370, 'tier_discounts': {'bronze': 10}})) == 333


def test_volume_flags():
    assert ([(l['ride_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('R4022', False), ('R4006', True), ('R4011', True), ('R4028', False), ('R3988', False), ('R4024', False), ('R3997', False), ('R4016', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [420, 252, 202, 85, 255, 595, 2565, 534]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, True, True, False, False, True, False]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 4908円\nU23: 2件 680円\nU75: 6件 4228円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'bronze': 22, 'platinum': 27}})['lines']]) == [186, 946, 276, 139]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 100})['lines']]) == [500, 1100, 100, 600, 200, 200]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 100})['lines']]) == [400, 200, 200, 0, 200, 500, 2500, 500]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['rider'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 822})['customers']]) == [('U23', 0, 1395), ('U75', 0, 973), ('U86', 150, 822)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 822})['stats']['total']) == 3190


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 50, 'minimum_charge': 822})['customers']]) == [(0, 1350), (0, 900), (172, 822)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 822}))) == '請求書: 6件 / 合計 3190円\nU23: 2件 1395円\nU75: 3件 973円\nU86: 1件 822円（最低料金の調整 150円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 673}))) == '請求書: 6件 / 合計 3041円\nU23: 2件 1395円\nU75: 3件 973円\nU86: 1件 673円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
