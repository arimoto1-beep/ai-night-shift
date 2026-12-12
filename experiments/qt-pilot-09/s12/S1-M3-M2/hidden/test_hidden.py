"""S1-M3-M2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3191\tA69\teast\t2026-03-04\t9\nP3194\tA61\twest\t2026-03-09\t9\n   \nP3199\tA69\troof\t2026-04-02\t5\nP3208\tA82\tbasement\t2026-04-15\t4\nP3217\tA61\teast\t2026-04-20\t4\nP3219\tA69\twest\t2026-04-27\t5\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3220\tA69\teast\t2026-05-01\t4\nP3222\tA61\tbasement\t2026-06-20\n   \nP3220\tA61\troof\t2026-10-19\t4\nP3228\t\twest\t2026-04-19\t3\nP3237\tA61\tnosuch\t2026-04-14\t3\nP3244\tA61\twest\t2026/05/03\t2\nP3250\tA61\twest\t2026-02-30\t2\nP3253\tA82\troof\t2026-04-28\t0\nP3260\tA82\troof\t2026-07-28\t2.5\n\tA82\troof\t2026-10-23\t2\n'
TSV_DUP = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3273\tA69\teast\t2026-06-01\t2\nP3268\tA69\teast\t2026-06-04\tx\n   \nP3268\tA61\twest\t2026-06-05\t4\nP3282\tA82\troof\t2026-06-09\t6\n'
REC = {'ticket_id': 'P3285', 'account': 'A69', 'zone': 'west', 'date': '2026-02-08', 'hours': 7}
REC_SHORT = {'ticket_id': 'P3293', 'account': 'A61', 'zone': 'east', 'date': '2026-07-03', 'hours': 1}
REC_CAPX = {'ticket_id': 'P3295', 'account': 'A82', 'zone': 'west', 'date': '2026-05-25', 'hours': 8}
TSV_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP3299\tA69\teast\t2026-03-03\t5\tplus\nP3301\tA61\twest\t2026-03-05\t6\t\n   \nP3303\tA82\troof\t2026-03-08\t4\tpremium\nP3305\tA69\tbasement\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP3306\tA69\teast\t2026-05-03\t2\tplus\nP3313\tA61\teast\t2026-05-04\t2\tGold!\n   \nP3322\tA82\teast\t2026-05-06\t2\tPREMIUM\n'
REC_T2 = {'ticket_id': 'P3325', 'account': 'A82', 'zone': 'roof', 'date': '2026-06-06', 'hours': 3, 'tier': 'premium'}
REC_T1 = {'ticket_id': 'P3327', 'account': 'A69', 'zone': 'east', 'date': '2026-04-16', 'hours': 9, 'tier': 'plus'}
TSV_VOL = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3354\tA69\tbasement\t2026-08-11\t6\nP3331\tA69\teast\t2026-07-17\t9\n   \nP3332\tA69\twest\t2026-07-21\t5\nP3335\tA69\troof\t2026-07-23\t7\nP3356\tA61\teast\t2026-07-09\t4\nP3344\tA69\twest\t2026-07-23\t6\nP3349\tA69\troof\t2026-08-03\t2\nP3361\tA61\teast\t2026-07-12\t7\n'
VP = 21
TSV_VOL_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP3363\tA69\teast\t2026-09-03\t6\tpremium\nP3370\tA69\twest\t2026-09-04\t5\tplus\n   \nP3379\tA69\troof\t2026-09-05\t7\tpremium\nP3387\tA69\tbasement\t2026-09-06\t4\tplus\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ticket_id'], r['account'], r['zone'], r['date'], r['hours']) for r in load_records(TSV_A)['records']]) == [('P3191', 'A69', 'east', '2026-03-04', 9), ('P3194', 'A61', 'west', '2026-03-09', 9), ('P3199', 'A69', 'roof', '2026-04-02', 5), ('P3208', 'A82', 'basement', '2026-04-15', 4), ('P3217', 'A61', 'east', '2026-04-20', 4), ('P3219', 'A69', 'west', '2026-04-27', 5)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ticket_id'] for r in load_records(TSV_BAD)['records']]) == ['P3220']


def test_duplicate_against_valid_rows_only():
    assert ([r['ticket_id'] for r in load_records(TSV_DUP)['records']]) == ['P3273', 'P3268', 'P3282']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1897


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'west': 7}})) == 49


def test_bill_fees():
    assert ([(l['ticket_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('P3191', 1521), ('P3194', 2439), ('P3199', 1145), ('P3208', 1088), ('P3217', 676), ('P3219', 1355)]


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A61', 2, 3115), ('A69', 3, 4021), ('A82', 1, 1088)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 8224}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 8224円\nA61: 2件 3115円\nA69: 3件 4021円\nA82: 1件 1088円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2796円\nA61: 1件 1084円\nA69: 1件 338円\nA82: 1件 1374円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 1})) == 1626


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [1352, 2168, 916, 816, 507, 1084]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 849}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1897})]) == [849, 1897, 1897]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 849})['lines']]) == [849, 849, 849, 849, 676, 849]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1612}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1612})]) == [1355, 1612]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['plus', 'standard', 'premium', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\tzone\tdate\thours\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'premium': 6}})) == 645


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'plus': 11, 'premium': 6}})['lines']]) == [752, 1626, 861, 2448]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'plus': 11, 'premium': 6}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'plus': 101}}), validate_config({'tier_discounts': {'plus': 0, 'premium': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 685, 'tier_discounts': {'plus': 11}})) == 609


def test_volume_flags():
    assert ([(l['ticket_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('P3354', False), ('P3331', False), ('P3332', False), ('P3335', True), ('P3356', False), ('P3344', True), ('P3349', False), ('P3361', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [1632, 1521, 1355, 1266, 676, 1284, 458, 1183]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, False, True, True, False, True, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 9375円\nA61: 2件 1859円\nA69: 6件 7516円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'plus': 8, 'premium': 20}})['lines']]) == [811, 984, 1012, 790]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 100})['lines']]) == [1500, 2400, 1100, 1000, 600, 1300]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 100})['lines']]) == [1600, 1500, 1300, 1200, 600, 1200, 400, 1100]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['account'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 2101})['customers']]) == [('A61', 0, 3115), ('A69', 0, 4021), ('A82', 1013, 2101)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 2101})['stats']['total']) == 9237


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 100, 'minimum_charge': 2101})['customers']]) == [(0, 3000), (0, 3900), (1101, 2101)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 2101}))) == '請求書: 6件 / 合計 9237円\nA61: 2件 3115円\nA69: 3件 4021円\nA82: 1件 2101円（最低料金の調整 1013円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1089}))) == '請求書: 6件 / 合計 8225円\nA61: 2件 3115円\nA69: 3件 4021円\nA82: 1件 1089円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
