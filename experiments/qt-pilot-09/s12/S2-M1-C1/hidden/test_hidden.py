"""S2-M1-C1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3569\tU83\tcity\t2026-03-04\t2\nR3576\tU97\telectric\t2026-03-09\t6\n   \nR3585\tU83\tcargo\t2026-04-02\t5\nR3589\tU30\tkids\t2026-04-15\t7\nR3593\tU97\tcity\t2026-04-20\t9\nR3599\tU83\telectric\t2026-04-27\t9\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3608\tU83\tcity\t2026-05-01\t8\nR3616\tU97\tcity\t2026-03-22\n   \nR3608\tU97\telectric\t2026-03-24\t8\nR3623\t\telectric\t2026-08-01\t3\nR3630\tU97\tnosuch\t2026-04-12\t3\nR3635\tU97\telectric\t2026/05/03\t2\nR3644\tU97\telectric\t2026-02-30\t2\nR3647\tU30\tcargo\t2026-01-03\t0\nR3652\tU30\tcargo\t2026-05-11\t2.5\n\tU30\tcargo\t2026-06-15\t2\n'
TSV_DUP = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3660\tU83\tcity\t2026-06-01\t8\nR3653\tU83\tcity\t2026-06-04\tx\n   \nR3653\tU97\telectric\t2026-06-05\t4\nR3669\tU30\tcargo\t2026-06-09\t4\n'
REC = {'ride_id': 'R3672', 'rider': 'U83', 'bike': 'electric', 'date': '2026-02-23', 'blocks': 7}
REC_SHORT = {'ride_id': 'R3677', 'rider': 'U97', 'bike': 'city', 'date': '2026-10-09', 'blocks': 2}
REC_CAPX = {'ride_id': 'R3685', 'rider': 'U30', 'bike': 'electric', 'date': '2026-04-10', 'blocks': 8}
TSV_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR3691\tU83\tcity\t2026-03-03\t5\tbronze\nR3699\tU97\telectric\t2026-03-05\t6\t\n   \nR3707\tU30\tcargo\t2026-03-08\t4\tplatinum\nR3708\tU83\tkids\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR3711\tU83\tcity\t2026-05-03\t2\tbronze\nR3715\tU97\tcity\t2026-05-04\t2\tGold!\n   \nR3721\tU30\tcity\t2026-05-06\t2\tPLATINUM\n'
REC_T2 = {'ride_id': 'R3723', 'rider': 'U30', 'bike': 'cargo', 'date': '2026-09-10', 'blocks': 6, 'tier': 'platinum'}
REC_T1 = {'ride_id': 'R3727', 'rider': 'U83', 'bike': 'city', 'date': '2026-04-01', 'blocks': 9, 'tier': 'bronze'}
TSV_VOL = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR3746\tU83\tkids\t2026-08-11\t9\nR3732\tU83\tcity\t2026-07-15\t7\n   \nR3755\tU97\tcity\t2026-07-11\t4\nR3744\tU83\tcargo\t2026-08-03\t3\nR3737\tU83\telectric\t2026-07-16\t4\nR3734\tU83\telectric\t2026-07-16\t6\n'
VP = 27
TSV_VOL_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR3764\tU83\tcity\t2026-09-03\t9\tplatinum\nR3767\tU83\telectric\t2026-09-04\t3\tbronze\n   \nR3772\tU83\tcargo\t2026-09-05\t8\tplatinum\nR3777\tU83\tkids\t2026-09-06\t5\tbronze\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ride_id'], r['rider'], r['bike'], r['date'], r['blocks']) for r in load_records(TSV_A)['records']]) == [('R3569', 'U83', 'city', '2026-03-04', 2), ('R3576', 'U97', 'electric', '2026-03-09', 6), ('R3585', 'U83', 'cargo', '2026-04-02', 5), ('R3589', 'U30', 'kids', '2026-04-15', 7), ('R3593', 'U97', 'city', '2026-04-20', 9), ('R3599', 'U83', 'electric', '2026-04-27', 9)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ride_id'] for r in load_records(TSV_BAD)['records']]) == ['R3608']


def test_duplicate_against_valid_rows_only():
    assert ([r['ride_id'] for r in load_records(TSV_DUP)['records']]) == ['R3660', 'R3653', 'R3669']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 245


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'electric': 7}})) == 49


def test_bill_fees():
    assert ([(l['ride_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('R3569', 364), ('R3576', 210), ('R3585', 160), ('R3589', 1204), ('R3593', 1638), ('R3599', 315)]


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U30', 1, 1204), ('U83', 3, 839), ('U97', 2, 1848)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3891}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3891円\nU30: 1件 1204円\nU83: 3件 839円\nU97: 2件 1848円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1724円\nU30: 1件 128円\nU83: 1件 1456円\nU97: 1件 140円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 175


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [0, 140, 96, 860, 1274, 245]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 109}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 245})]) == [109, 245, 245]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 109})['lines']]) == [109, 109, 109, 109, 109, 109]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 195}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 195})]) == [175, 195]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['bronze', 'standard', 'platinum', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\tbike\tdate\tblocks\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'platinum': 19}})) == 155


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'bronze': 14, 'platinum': 19}})['lines']]) == [782, 210, 103, 1548]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'bronze': 14, 'platinum': 19}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'bronze': 101}}), validate_config({'tier_discounts': {'bronze': 0, 'platinum': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 747, 'tier_discounts': {'bronze': 14}})) == 642


def test_volume_flags():
    assert ([(l['ride_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('R3746', True), ('R3732', False), ('R3755', False), ('R3744', False), ('R3737', True), ('R3734', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [1130, 1274, 728, 96, 102, 153]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, False, False, False, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 3483円\nU83: 5件 2755円\nU97: 1件 728円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'bronze': 10, 'platinum': 15}})['lines']]) == [1392, 68, 158, 565]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 50})['lines']]) == [350, 200, 150, 1200, 1600, 300]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 50})['lines']]) == [1100, 1250, 700, 50, 100, 150]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['rider'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1021})['customers']]) == [('U30', 0, 1204), ('U83', 182, 1021), ('U97', 0, 1848)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1021})['stats']['total']) == 4073


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 1021})['customers']]) == [(0, 1200), (191, 1021), (0, 1840)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1021}))) == '請求書: 6件 / 合計 4073円\nU30: 1件 1204円\nU83: 3件 1021円（最低料金の調整 182円を含む）\nU97: 2件 1848円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 840}))) == '請求書: 6件 / 合計 3892円\nU30: 1件 1204円\nU83: 3件 840円（最低料金の調整 1円を含む）\nU97: 2件 1848円\n無効な行: 0件\n'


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
  "R3"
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
