"""S1-M3-M1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL3764\tM53\tbook\t2026-03-04\t2\nL3772\tM11\tcd\t2026-03-09\t5\n   \nL3781\tM53\tdvd\t2026-04-02\t9\nL3785\tM38\tmagazine\t2026-04-15\t8\nL3788\tM11\tbook\t2026-04-20\t2\nL3793\tM53\tcd\t2026-04-27\t8\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL3797\tM53\tbook\t2026-05-01\t3\nL3801\tM11\tbook\t2026-10-21\n   \nL3797\tM11\tmagazine\t2026-04-13\t9\nL3807\t\tcd\t2026-11-05\t3\nL3812\tM11\tnosuch\t2026-06-12\t3\nL3817\tM11\tcd\t2026/05/03\t2\nL3824\tM11\tcd\t2026-02-30\t2\nL3830\tM38\tdvd\t2026-08-27\t0\nL3837\tM38\tdvd\t2026-05-24\t2.5\n\tM38\tdvd\t2026-04-02\t2\n'
TSV_DUP = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL3851\tM53\tbook\t2026-06-01\t6\nL3845\tM53\tbook\t2026-06-04\tx\n   \nL3845\tM11\tcd\t2026-06-05\t4\nL3853\tM38\tdvd\t2026-06-09\t8\n'
REC = {'loan_id': 'L3854', 'member': 'M53', 'media': 'cd', 'date': '2026-02-26', 'days': 7}
REC_SHORT = {'loan_id': 'L3863', 'member': 'M11', 'media': 'book', 'date': '2026-10-09', 'days': 3}
REC_CAPX = {'loan_id': 'L3864', 'member': 'M38', 'media': 'cd', 'date': '2026-03-20', 'days': 8}
TSV_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL3865\tM53\tbook\t2026-03-03\t5\tsilver\nL3867\tM11\tcd\t2026-03-05\t6\t\n   \nL3872\tM38\tdvd\t2026-03-08\t4\tgold\nL3874\tM53\tmagazine\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL3876\tM53\tbook\t2026-05-03\t2\tsilver\nL3880\tM11\tbook\t2026-05-04\t2\tGold!\n   \nL3888\tM38\tbook\t2026-05-06\t2\tGOLD\n'
REC_T2 = {'loan_id': 'L3895', 'member': 'M38', 'media': 'dvd', 'date': '2026-05-25', 'days': 4, 'tier': 'gold'}
REC_T1 = {'loan_id': 'L3897', 'member': 'M53', 'media': 'book', 'date': '2026-09-19', 'days': 9, 'tier': 'silver'}
TSV_VOL = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL3938\tM53\tcd\t2026-07-21\t4\nL3958\tM11\tbook\t2026-07-16\t4\n   \nL3922\tM53\tdvd\t2026-07-15\t8\nL3952\tM53\tmagazine\t2026-08-11\t9\nL3967\tM11\tbook\t2026-07-26\t7\nL3944\tM53\tdvd\t2026-08-03\t3\nL3904\tM53\tbook\t2026-07-08\t6\nL3913\tM53\tcd\t2026-07-12\t4\nL3931\tM53\tmagazine\t2026-07-21\t2\nL3965\tM11\tbook\t2026-07-17\t3\n'
VP = 11
TSV_VOL_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL3971\tM53\tbook\t2026-09-03\t8\tgold\nL3974\tM53\tcd\t2026-09-04\t3\tsilver\n   \nL3983\tM53\tdvd\t2026-09-05\t6\tgold\nL3991\tM53\tmagazine\t2026-09-06\t9\tsilver\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['loan_id'], r['member'], r['media'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('L3764', 'M53', 'book', '2026-03-04', 2), ('L3772', 'M11', 'cd', '2026-03-09', 5), ('L3781', 'M53', 'dvd', '2026-04-02', 9), ('L3785', 'M38', 'magazine', '2026-04-15', 8), ('L3788', 'M11', 'book', '2026-04-20', 2), ('L3793', 'M53', 'cd', '2026-04-27', 8)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['loan_id'] for r in load_records(TSV_BAD)['records']]) == ['L3797']


def test_duplicate_against_valid_rows_only():
    assert ([r['loan_id'] for r in load_records(TSV_DUP)['records']]) == ['L3851', 'L3845', 'L3853']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 546


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cd': 7}})) == 49


def test_bill_fees():
    assert ([(l['loan_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('L3764', 126), ('L3772', 390), ('L3781', 2106), ('L3785', 1288), ('L3788', 126), ('L3793', 624)]


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M11', 2, 516), ('M38', 1, 1288), ('M53', 3, 2856)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4660}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4660円\nM11: 2件 516円\nM38: 1件 1288円\nM53: 3件 2856円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2562円\nM11: 1件 312円\nM38: 1件 1872円\nM53: 1件 378円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 3})) == 312


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [0, 156, 1404, 805, 0, 390]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 278}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 546})]) == [278, 546, 546]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 278})['lines']]) == [126, 278, 278, 278, 126, 278]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 467}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 467})]) == [390, 467]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['silver', 'standard', 'gold', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\tmedia\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'gold': 29}})) == 664


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'silver': 17, 'gold': 29}})['lines']]) == [261, 468, 664, 1449]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'silver': 17, 'gold': 29}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'silver': 101}}), validate_config({'tier_discounts': {'silver': 0, 'gold': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 279, 'tier_discounts': {'silver': 17}})) == 231


def test_volume_flags():
    assert ([(l['loan_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('L3938', True), ('L3958', False), ('L3922', False), ('L3952', False), ('L3967', False), ('L3944', False), ('L3904', False), ('L3913', False), ('L3931', True), ('L3965', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [277, 252, 1872, 1449, 441, 702, 378, 312, 286, 189]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, False, True, True, True, False, False, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 10件 / 合計 6158円\nM11: 3件 882円\nM53: 7件 5276円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'silver': 15, 'gold': 25}})['lines']]) == [378, 176, 937, 1095]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 50})['lines']]) == [100, 350, 2100, 1250, 100, 600]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 50})['lines']]) == [250, 250, 1850, 1400, 400, 700, 350, 300, 250, 150]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['member'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 902})['customers']]) == [('M11', 386, 902), ('M38', 0, 1288), ('M53', 0, 2856)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 902})['stats']['total']) == 5046


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 902})['customers']]) == [(392, 902), (0, 1280), (0, 2840)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 902}))) == '請求書: 6件 / 合計 5046円\nM11: 2件 902円（最低料金の調整 386円を含む）\nM38: 1件 1288円\nM53: 3件 2856円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 517}))) == '請求書: 6件 / 合計 4661円\nM11: 2件 517円（最低料金の調整 1円を含む）\nM38: 1件 1288円\nM53: 3件 2856円\n無効な行: 0件\n'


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
