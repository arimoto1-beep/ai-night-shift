"""S1-M2-C2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2138\tU30\tcity\t2025-03-04\t8\nR2141\tU17\telectric\t2025-03-09\t7\n   \nR2143\tU30\tcargo\t2025-04-02\t4\nR2147\tU85\tkids\t2025-04-15\t2\nR2150\tU17\tcity\t2025-04-20\t7\nR2156\tU30\telectric\t2025-04-27\t7\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2165\tU30\tcity\t2025-05-01\t9\nR2171\tU17\tcargo\t2025-08-12\n   \nR2165\tU17\tcity\t2025-01-11\t3\nR2181\t\telectric\t2025-08-05\t3\nR2184\tU17\tnosuch\t2025-01-19\t3\nR2188\tU17\telectric\t2025/05/03\t2\nR2189\tU17\telectric\t2025-02-30\t2\nR2194\tU85\tcargo\t2025-11-19\t0\nR2195\tU85\tcargo\t2025-08-22\t2.5\n\tU85\tcargo\t2025-07-21\t2\n'
TSV_DUP = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2205\tU30\tcity\t2025-06-01\t9\nR2203\tU30\tcity\t2025-06-04\tx\n   \nR2203\tU17\telectric\t2025-06-05\t4\nR2210\tU85\tcargo\t2025-06-09\t4\n'
REC = {'ride_id': 'R2212', 'rider': 'U30', 'bike': 'electric', 'date': '2025-04-11', 'blocks': 7}
REC_SHORT = {'ride_id': 'R2217', 'rider': 'U17', 'bike': 'city', 'date': '2025-07-15', 'blocks': 1}
REC_CAPX = {'ride_id': 'R2220', 'rider': 'U85', 'bike': 'electric', 'date': '2025-01-21', 'blocks': 8}
TSV_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR2228\tU30\tcity\t2025-03-03\t5\tbronze\nR2229\tU17\telectric\t2025-03-05\t6\t\n   \nR2238\tU85\tcargo\t2025-03-08\t4\tplatinum\nR2247\tU30\tkids\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR2252\tU30\tcity\t2025-05-03\t2\tbronze\nR2257\tU17\tcity\t2025-05-04\t2\tGold!\n   \nR2262\tU85\tcity\t2025-05-06\t2\tPLATINUM\n'
REC_T2 = {'ride_id': 'R2266', 'rider': 'U85', 'bike': 'cargo', 'date': '2025-01-23', 'blocks': 3, 'tier': 'platinum'}
REC_T1 = {'ride_id': 'R2275', 'rider': 'U30', 'bike': 'city', 'date': '2025-07-07', 'blocks': 9, 'tier': 'bronze'}
TSV_VOL = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2307\tU17\tcity\t2025-07-24\t8\nR2295\tU30\tcargo\t2025-08-03\t6\n   \nR2281\tU30\tcity\t2025-07-02\t7\nR2285\tU30\telectric\t2025-07-06\t7\nR2288\tU30\telectric\t2025-07-06\t8\nR2302\tU30\tkids\t2025-08-11\t4\n'
VP = 27
TSV_VOL_TIER = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\ttier\nR2314\tU30\tcity\t2025-09-03\t9\tplatinum\nR2320\tU30\telectric\t2025-09-04\t5\tbronze\n   \nR2325\tU30\tcargo\t2025-09-05\t5\tplatinum\nR2333\tU30\tkids\t2025-09-06\t5\tbronze\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ride_id'], r['rider'], r['bike'], r['date'], r['blocks']) for r in load_records(TSV_A)['records']]) == [('R2138', 'U30', 'city', '2025-03-04', 8), ('R2141', 'U17', 'electric', '2025-03-09', 7), ('R2143', 'U30', 'cargo', '2025-04-02', 4), ('R2147', 'U85', 'kids', '2025-04-15', 2), ('R2150', 'U17', 'city', '2025-04-20', 7), ('R2156', 'U30', 'electric', '2025-04-27', 7)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ride_id'] for r in load_records(TSV_BAD)['records']]) == ['R2165']


def test_duplicate_against_valid_rows_only():
    assert ([r['ride_id'] for r in load_records(TSV_DUP)['records']]) == ['R2205', 'R2203', 'R2210']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1666


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'electric': 7}})) == 49


def test_bill_fees():
    assert ([(l['ride_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('R2138', 1512), ('R2141', 1666), ('R2143', 1068), ('R2147', 168), ('R2150', 1323), ('R2156', 1666)]


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U17', 2, 2989), ('U30', 3, 4246), ('U85', 1, 168)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 7403}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 7403円\nU17: 2件 2989円\nU30: 3件 4246円\nU85: 1件 168円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 3721円\nU17: 1件 952円\nU30: 1件 1701円\nU85: 1件 1068円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 1})) == 1428


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [1323, 1428, 801, 84, 1134, 1428]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 783}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1666})]) == [783, 1666, 1666]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 783})['lines']]) == [783, 783, 783, 168, 783, 783]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1287}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1287})]) == [1190, 1287]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['bronze', 'standard', 'platinum', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\tbike\tdate\tblocks\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'platinum': 17}})) == 664


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'bronze': 7, 'platinum': 17}})['lines']]) == [878, 1428, 886, 756]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'bronze': 7, 'platinum': 17}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'bronze': 101}}), validate_config({'tier_discounts': {'bronze': 0, 'platinum': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 820, 'tier_discounts': {'bronze': 7}})) == 762


def test_volume_flags():
    assert ([(l['ride_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('R2307', False), ('R2295', False), ('R2281', False), ('R2285', True), ('R2288', True), ('R2302', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [1512, 1602, 1323, 1216, 1389, 245]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, False, False, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 7287円\nU17: 1件 1512円\nU30: 5件 5775円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'bronze': 27, 'platinum': 30}})['lines']]) == [1190, 633, 681, 223]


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
