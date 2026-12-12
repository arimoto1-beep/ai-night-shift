"""S2-M1-M3 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3109\tA62\teast\t2026-03-04\t7\nP3115\tA53\twest\t2026-03-09\t8\n   \nP3116\tA62\troof\t2026-04-02\t5\nP3122\tA45\tbasement\t2026-04-15\t6\nP3127\tA53\teast\t2026-04-20\t5\nP3131\tA62\twest\t2026-04-27\t2\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3138\tA62\teast\t2026-05-01\t9\nP3145\tA53\teast\t2026-11-24\n   \nP3138\tA53\troof\t2026-10-11\t5\nP3149\t\twest\t2026-02-04\t3\nP3157\tA53\tnosuch\t2026-02-07\t3\nP3161\tA53\twest\t2026/05/03\t2\nP3164\tA53\twest\t2026-02-30\t2\nP3173\tA45\troof\t2026-04-04\t0\nP3177\tA45\troof\t2026-03-16\t2.5\n\tA45\troof\t2026-08-06\t2\n'
TSV_DUP = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3185\tA62\teast\t2026-06-01\t9\nP3180\tA62\teast\t2026-06-04\tx\n   \nP3180\tA53\twest\t2026-06-05\t4\nP3194\tA45\troof\t2026-06-09\t8\n'
REC = {'ticket_id': 'P3202', 'account': 'A62', 'zone': 'west', 'date': '2026-06-02', 'hours': 7}
REC_SHORT = {'ticket_id': 'P3208', 'account': 'A53', 'zone': 'east', 'date': '2026-08-23', 'hours': 1}
REC_CAPX = {'ticket_id': 'P3214', 'account': 'A45', 'zone': 'west', 'date': '2026-10-23', 'hours': 8}
TSV_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP3223\tA62\teast\t2026-03-03\t5\tplus\nP3226\tA53\twest\t2026-03-05\t6\t\n   \nP3234\tA45\troof\t2026-03-08\t4\tpremium\nP3243\tA62\tbasement\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP3251\tA62\teast\t2026-05-03\t2\tplus\nP3260\tA53\teast\t2026-05-04\t2\tGold!\n   \nP3267\tA45\teast\t2026-05-06\t2\tPREMIUM\n'
REC_T2 = {'ticket_id': 'P3271', 'account': 'A45', 'zone': 'roof', 'date': '2026-02-05', 'hours': 6, 'tier': 'premium'}
REC_T1 = {'ticket_id': 'P3276', 'account': 'A62', 'zone': 'east', 'date': '2026-03-21', 'hours': 9, 'tier': 'plus'}
TSV_VOL = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3290\tA62\twest\t2026-07-26\t2\nP3288\tA62\twest\t2026-07-26\t2\n   \nP3293\tA62\troof\t2026-08-03\t5\nP3285\tA62\teast\t2026-07-19\t3\nP3308\tA53\teast\t2026-07-13\t6\nP3301\tA62\tbasement\t2026-08-11\t4\n'
VP = 17
TSV_VOL_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP3311\tA62\teast\t2026-09-03\t7\tpremium\nP3313\tA62\twest\t2026-09-04\t3\tplus\n   \nP3316\tA62\troof\t2026-09-05\t6\tpremium\nP3321\tA62\tbasement\t2026-09-06\t8\tplus\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ticket_id'], r['account'], r['zone'], r['date'], r['hours']) for r in load_records(TSV_A)['records']]) == [('P3109', 'A62', 'east', '2026-03-04', 7), ('P3115', 'A53', 'west', '2026-03-09', 8), ('P3116', 'A62', 'roof', '2026-04-02', 5), ('P3122', 'A45', 'basement', '2026-04-15', 6), ('P3127', 'A53', 'east', '2026-04-20', 5), ('P3131', 'A62', 'west', '2026-04-27', 2)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ticket_id'] for r in load_records(TSV_BAD)['records']]) == ['P3138']


def test_duplicate_against_valid_rows_only():
    assert ([r['ticket_id'] for r in load_records(TSV_DUP)['records']]) == ['P3185', 'P3180', 'P3194']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1169


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'west': 7}})) == 49


def test_bill_fees():
    assert ([(l['ticket_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('P3109', 1379), ('P3115', 1336), ('P3116', 910), ('P3122', 888), ('P3127', 985), ('P3131', 334)]


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A45', 1, 888), ('A53', 2, 2321), ('A62', 3, 2623)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 5832}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5832円\nA45: 1件 888円\nA53: 2件 2321円\nA62: 3件 2623円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 3897円\nA45: 1件 1456円\nA53: 1件 668円\nA62: 1件 1773円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'east': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'east': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'roof': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 1})) == 1002


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [1182, 1169, 728, 740, 788, 167]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 620}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1169})]) == [620, 1169, 1169]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 620})['lines']]) == [620, 620, 620, 620, 620, 334]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 918}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 918})]) == [835, 918]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['plus', 'standard', 'premium', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\tzone\tdate\thours\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'premium': 34}})) == 720


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'plus': 13, 'premium': 34}})['lines']]) == [856, 1002, 480, 1332]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'plus': 13, 'premium': 34}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'plus': 101}}), validate_config({'tier_discounts': {'plus': 0, 'premium': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 930, 'tier_discounts': {'plus': 13}})) == 809


def test_volume_flags():
    assert ([(l['ticket_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('P3290', True), ('P3288', True), ('P3293', False), ('P3285', False), ('P3308', False), ('P3301', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [277, 277, 910, 591, 1182, 491]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, False, False, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 3728円\nA53: 1件 1182円\nA62: 5件 2546円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'plus': 10, 'premium': 12}})['lines']]) == [1213, 373, 796, 883]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 100})['lines']]) == [1300, 1300, 900, 800, 900, 300]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 100})['lines']]) == [200, 200, 900, 500, 1100, 400]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['account'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1604})['customers']]) == [('A45', 716, 1604), ('A53', 0, 2321), ('A62', 0, 2623)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1604})['stats']['total']) == 6548


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 1604})['customers']]) == [(724, 1604), (0, 2310), (0, 2610)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1604}))) == '請求書: 6件 / 合計 6548円\nA45: 1件 1604円（最低料金の調整 716円を含む）\nA53: 2件 2321円\nA62: 3件 2623円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 889}))) == '請求書: 6件 / 合計 5833円\nA45: 1件 889円（最低料金の調整 1円を含む）\nA53: 2件 2321円\nA62: 3件 2623円\n無効な行: 0件\n'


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
