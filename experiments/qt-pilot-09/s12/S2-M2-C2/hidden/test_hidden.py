"""S2-M2-C2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1285\tM63\tbook\t2026-03-04\t5\nL1290\tM81\tcd\t2026-03-09\t6\n   \nL1293\tM63\tdvd\t2026-04-02\t2\nL1296\tM38\tmagazine\t2026-04-15\t7\nL1302\tM81\tbook\t2026-04-20\t4\nL1309\tM63\tcd\t2026-04-27\t6\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1314\tM63\tbook\t2026-05-01\t4\nL1323\tM81\tbook\t2026-06-20\n   \nL1314\tM81\tcd\t2026-08-22\t8\nL1329\t\tcd\t2026-11-26\t3\nL1331\tM81\tnosuch\t2026-07-01\t3\nL1337\tM81\tcd\t2026/05/03\t2\nL1345\tM81\tcd\t2026-02-30\t2\nL1347\tM38\tdvd\t2026-02-11\t0\nL1350\tM38\tdvd\t2026-08-04\t2.5\n\tM38\tdvd\t2026-04-01\t2\n'
TSV_DUP = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1360\tM63\tbook\t2026-06-01\t2\nL1357\tM63\tbook\t2026-06-04\tx\n   \nL1357\tM81\tcd\t2026-06-05\t4\nL1365\tM38\tdvd\t2026-06-09\t6\n'
REC = {'loan_id': 'L1369', 'member': 'M63', 'media': 'cd', 'date': '2026-11-09', 'days': 7}
REC_SHORT = {'loan_id': 'L1376', 'member': 'M81', 'media': 'book', 'date': '2026-10-22', 'days': 2}
REC_CAPX = {'loan_id': 'L1379', 'member': 'M38', 'media': 'cd', 'date': '2026-09-08', 'days': 8}
TSV_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL1382\tM63\tbook\t2026-03-03\t5\tsilver\nL1385\tM81\tcd\t2026-03-05\t6\t\n   \nL1389\tM38\tdvd\t2026-03-08\t4\tgold\nL1391\tM63\tmagazine\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL1398\tM63\tbook\t2026-05-03\t2\tsilver\nL1399\tM81\tbook\t2026-05-04\t2\tGold!\n   \nL1405\tM38\tbook\t2026-05-06\t2\tGOLD\n'
REC_T2 = {'loan_id': 'L1414', 'member': 'M38', 'media': 'dvd', 'date': '2026-09-08', 'days': 3, 'tier': 'gold'}
REC_T1 = {'loan_id': 'L1419', 'member': 'M63', 'media': 'book', 'date': '2026-05-10', 'days': 9, 'tier': 'silver'}
TSV_VOL = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1445\tM63\tmagazine\t2026-08-11\t9\nL1437\tM63\tdvd\t2026-08-03\t9\n   \nL1449\tM81\tbook\t2026-07-20\t1\nL1436\tM63\tcd\t2026-07-22\t2\nL1428\tM63\tbook\t2026-07-04\t1\nL1431\tM63\tcd\t2026-07-22\t2\n'
VP = 14
TSV_VOL_TIER = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\ttier\nL1456\tM63\tbook\t2026-09-03\t9\tgold\nL1464\tM63\tcd\t2026-09-04\t3\tsilver\n   \nL1468\tM63\tdvd\t2026-09-05\t5\tgold\nL1476\tM63\tmagazine\t2026-09-06\t4\tsilver\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['loan_id'], r['member'], r['media'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('L1285', 'M63', 'book', '2026-03-04', 5), ('L1290', 'M81', 'cd', '2026-03-09', 6), ('L1293', 'M63', 'dvd', '2026-04-02', 2), ('L1296', 'M38', 'magazine', '2026-04-15', 7), ('L1302', 'M81', 'book', '2026-04-20', 4), ('L1309', 'M63', 'cd', '2026-04-27', 6)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['loan_id'] for r in load_records(TSV_BAD)['records']]) == ['L1314']


def test_duplicate_against_valid_rows_only():
    assert ([r['loan_id'] for r in load_records(TSV_DUP)['records']]) == ['L1360', 'L1357', 'L1365']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 875


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cd': 7}})) == 49


def test_bill_fees():
    assert ([(l['loan_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('L1285', 880), ('L1290', 750), ('L1293', 144), ('L1296', 364), ('L1302', 704), ('L1309', 750)]


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M38', 1, 364), ('M63', 3, 1774), ('M81', 2, 1454)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3592}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3592円\nM38: 1件 364円\nM63: 3件 1774円\nM81: 2件 1454円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1284円\nM38: 1件 432円\nM63: 1件 352円\nM81: 1件 500円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 625


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [528, 500, 0, 260, 352, 500]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 482}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 875})]) == [482, 875, 875]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 482})['lines']]) == [482, 482, 144, 364, 482, 482]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 732}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 732})]) == [625, 732]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['silver', 'standard', 'gold', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\tmedia\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'gold': 20}})) == 172


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'silver': 25, 'gold': 20}})['lines']]) == [660, 750, 230, 468]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'silver': 25, 'gold': 20}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'silver': 101}}), validate_config({'tier_discounts': {'silver': 0, 'gold': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 801, 'tier_discounts': {'silver': 25}})) == 600


def test_volume_flags():
    assert ([(l['loan_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('L1445', True), ('L1437', False), ('L1449', False), ('L1436', True), ('L1428', False), ('L1431', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [402, 648, 176, 215, 176, 215]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, False, False, True, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 1832円\nM63: 5件 1656円\nM81: 1件 176円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'silver': 15, 'gold': 5}})['lines']]) == [1504, 273, 294, 151]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 50})['lines']]) == [850, 750, 100, 350, 700, 750]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 50})['lines']]) == [400, 600, 150, 200, 150, 200]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['member'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 909})['customers']]) == [('M38', 545, 909), ('M63', 0, 1774), ('M81', 0, 1454)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 909})['stats']['total']) == 4137


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 50, 'minimum_charge': 909})['customers']]) == [(559, 909), (0, 1700), (0, 1450)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 909}))) == '請求書: 6件 / 合計 4137円\nM38: 1件 909円（最低料金の調整 545円を含む）\nM63: 3件 1774円\nM81: 2件 1454円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 365}))) == '請求書: 6件 / 合計 3593円\nM38: 1件 365円（最低料金の調整 1円を含む）\nM63: 3件 1774円\nM81: 2件 1454円\n無効な行: 0件\n'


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
