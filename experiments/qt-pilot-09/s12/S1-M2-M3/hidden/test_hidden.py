"""S1-M2-M3 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2554\tM84\tbook\t2025-03-04\t9\nL2557\tM79\tcd\t2025-03-09\t7\n   \nL2562\tM84\tdvd\t2025-04-02\t6\nL2565\tM60\tmagazine\t2025-04-15\t3\nL2573\tM79\tbook\t2025-04-20\t1\nL2578\tM84\tcd\t2025-04-27\t1\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2584\tM84\tbook\t2025-05-01\t3\nL2590\tM79\tmagazine\t2025-02-03\n   \nL2584\tM79\tmagazine\t2025-07-13\t9\nL2602\t\tcd\t2025-08-07\t3\nL2604\tM79\tnosuch\t2025-06-27\t3\nL2608\tM79\tcd\t2025/05/03\t2\nL2615\tM79\tcd\t2025-02-30\t2\nL2616\tM60\tdvd\t2025-11-01\t0\nL2620\tM60\tdvd\t2025-06-23\t2.5\n\tM60\tdvd\t2025-10-15\t2\n'
TSV_DUP = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2638\tM84\tbook\t2025-06-01\t9\nL2629\tM84\tbook\t2025-06-04\tx\n   \nL2629\tM79\tcd\t2025-06-05\t4\nL2647\tM60\tdvd\t2025-06-09\t4\n'
REC = {'loan_id': 'L2648', 'member': 'M84', 'media': 'cd', 'date': '2025-10-02', 'days': 7}
REC_SHORT = {'loan_id': 'L2655', 'member': 'M79', 'media': 'book', 'date': '2025-07-22', 'days': 3}
REC_CAPX = {'loan_id': 'L2658', 'member': 'M60', 'media': 'cd', 'date': '2025-11-28', 'days': 8}
TSV_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL2662\tM84\tbook\t2025-03-03\t5\tsilver\nL2670\tM79\tcd\t2025-03-05\t6\t\n   \nL2672\tM60\tdvd\t2025-03-08\t4\tgold\nL2676\tM84\tmagazine\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL2684\tM84\tbook\t2025-05-03\t2\tsilver\nL2688\tM79\tbook\t2025-05-04\t2\tGold!\n   \nL2692\tM60\tbook\t2025-05-06\t2\tGOLD\n'
REC_T2 = {'loan_id': 'L2693', 'member': 'M60', 'media': 'dvd', 'date': '2025-07-03', 'days': 7, 'tier': 'gold'}
REC_T1 = {'loan_id': 'L2695', 'member': 'M84', 'media': 'book', 'date': '2025-08-11', 'days': 9, 'tier': 'silver'}
TSV_VOL = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL2711\tM84\tcd\t2025-07-25\t6\nL2707\tM84\tdvd\t2025-07-25\t7\n   \nL2723\tM79\tbook\t2025-07-12\t4\nL2719\tM84\tmagazine\t2025-08-11\t4\nL2704\tM84\tcd\t2025-07-16\t7\nL2717\tM84\tdvd\t2025-08-03\t2\nL2702\tM84\tbook\t2025-07-12\t4\nL2721\tM79\tbook\t2025-07-03\t8\n'
VP = 13
TSV_VOL_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL2730\tM84\tbook\t2025-09-03\t5\tgold\nL2733\tM84\tcd\t2025-09-04\t4\tsilver\n   \nL2739\tM84\tdvd\t2025-09-05\t5\tgold\nL2742\tM84\tmagazine\t2025-09-06\t8\tsilver\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['loan_id'], r['member'], r['media'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('L2554', 'M84', 'book', '2025-03-04', 9), ('L2557', 'M79', 'cd', '2025-03-09', 7), ('L2562', 'M84', 'dvd', '2025-04-02', 6), ('L2565', 'M60', 'magazine', '2025-04-15', 3), ('L2573', 'M79', 'book', '2025-04-20', 1), ('L2578', 'M84', 'cd', '2025-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['loan_id'] for r in load_records(TSV_BAD)['records']]) == ['L2584']


def test_duplicate_against_valid_rows_only():
    assert ([r['loan_id'] for r in load_records(TSV_DUP)['records']]) == ['L2638', 'L2629', 'L2647']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1743


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cd': 7}})) == 49


def test_bill_fees():
    assert ([(l['loan_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('L2554', 1062), ('L2557', 1743), ('L2562', 642), ('L2565', 402), ('L2573', 118), ('L2578', 249)]


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M60', 1, 402), ('M79', 2, 1861), ('M84', 3, 1953)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4216}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4216円\nM60: 1件 402円\nM79: 2件 1861円\nM84: 3件 1953円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2486円\nM60: 1件 428円\nM79: 1件 996円\nM84: 1件 1062円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 3})) == 996


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [708, 996, 321, 0, 0, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 962}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1743})]) == [962, 1743, 1743]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 962})['lines']]) == [962, 962, 642, 402, 118, 249]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1436}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1436})]) == [1245, 1436]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['silver', 'standard', 'gold', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\tmedia\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'gold': 5}})) == 711


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'silver': 10, 'gold': 5}})['lines']]) == [531, 1494, 406, 1206]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'silver': 10, 'gold': 5}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'silver': 101}}), validate_config({'tier_discounts': {'silver': 0, 'gold': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 526, 'tier_discounts': {'silver': 10}})) == 473


def test_volume_flags():
    assert ([(l['loan_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('L2711', True), ('L2707', True), ('L2723', False), ('L2719', False), ('L2704', False), ('L2717', False), ('L2702', False), ('L2721', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [1299, 651, 472, 536, 1743, 214, 472, 944]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, True, True, True, False, False, False]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 8件 / 合計 6331円\nM79: 2件 1416円\nM84: 6件 4915円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'silver': 30, 'gold': 23}})['lines']]) == [454, 606, 357, 652]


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
