"""S2-M2-C1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1681\tS27\tcamera\t2026-03-04\t2\nG1689\tS88\tlight\t2026-03-09\t9\n   \nG1692\tS27\taudio\t2026-04-02\t6\nG1695\tS63\tstand\t2026-04-15\t2\nG1704\tS88\tcamera\t2026-04-20\t6\nG1713\tS27\tlight\t2026-04-27\t8\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1718\tS27\tcamera\t2026-05-01\t5\nG1720\tS88\tcamera\t2026-04-01\n   \nG1718\tS88\tcamera\t2026-01-04\t4\nG1729\t\tlight\t2026-11-28\t3\nG1732\tS88\tnosuch\t2026-04-27\t3\nG1737\tS88\tlight\t2026/05/03\t2\nG1742\tS88\tlight\t2026-02-30\t2\nG1749\tS63\taudio\t2026-03-25\t0\nG1752\tS63\taudio\t2026-05-07\t2.5\n\tS63\taudio\t2026-05-13\t2\n'
TSV_DUP = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1768\tS27\tcamera\t2026-06-01\t1\nG1760\tS27\tcamera\t2026-06-04\tx\n   \nG1760\tS88\tlight\t2026-06-05\t4\nG1775\tS63\taudio\t2026-06-09\t4\n'
REC = {'rental_id': 'G1781', 'studio': 'S27', 'gear': 'light', 'date': '2026-04-14', 'days': 7}
REC_SHORT = {'rental_id': 'G1783', 'studio': 'S88', 'gear': 'camera', 'date': '2026-06-24', 'days': 1}
REC_CAPX = {'rental_id': 'G1792', 'studio': 'S63', 'gear': 'light', 'date': '2026-06-05', 'days': 8}
TSV_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG1795\tS27\tcamera\t2026-03-03\t5\tregular\nG1802\tS88\tlight\t2026-03-05\t6\t\n   \nG1803\tS63\taudio\t2026-03-08\t4\tvip\nG1811\tS27\tstand\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG1814\tS27\tcamera\t2026-05-03\t2\tregular\nG1822\tS88\tcamera\t2026-05-04\t2\tGold!\n   \nG1825\tS63\tcamera\t2026-05-06\t2\tVIP\n'
REC_T2 = {'rental_id': 'G1831', 'studio': 'S63', 'gear': 'audio', 'date': '2026-05-28', 'days': 9, 'tier': 'vip'}
REC_T1 = {'rental_id': 'G1835', 'studio': 'S27', 'gear': 'camera', 'date': '2026-01-25', 'days': 9, 'tier': 'regular'}
TSV_VOL = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1872\tS27\taudio\t2026-08-03\t4\nG1844\tS27\tlight\t2026-07-12\t1\n   \nG1838\tS27\tcamera\t2026-07-08\t4\nG1880\tS27\tstand\t2026-08-11\t3\nG1867\tS27\tlight\t2026-07-26\t6\nG1858\tS27\tstand\t2026-07-26\t3\nG1900\tS88\tcamera\t2026-07-18\t9\nG1849\tS27\taudio\t2026-07-18\t4\nG1888\tS88\tcamera\t2026-07-15\t4\nG1895\tS88\tcamera\t2026-07-17\t6\n'
VP = 21
TSV_VOL_TIER = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\ttier\nG1905\tS27\tcamera\t2026-09-03\t7\tvip\nG1908\tS27\tlight\t2026-09-04\t3\tregular\n   \nG1912\tS27\taudio\t2026-09-05\t7\tvip\nG1917\tS27\tstand\t2026-09-06\t8\tregular\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['rental_id'], r['studio'], r['gear'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('G1681', 'S27', 'camera', '2026-03-04', 2), ('G1689', 'S88', 'light', '2026-03-09', 9), ('G1692', 'S27', 'audio', '2026-04-02', 6), ('G1695', 'S63', 'stand', '2026-04-15', 2), ('G1704', 'S88', 'camera', '2026-04-20', 6), ('G1713', 'S27', 'light', '2026-04-27', 8)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['rental_id'] for r in load_records(TSV_BAD)['records']]) == ['G1718']


def test_duplicate_against_valid_rows_only():
    assert ([r['rental_id'] for r in load_records(TSV_DUP)['records']]) == ['G1768', 'G1760', 'G1775']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 756


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'light': 7}})) == 49


def test_bill_fees():
    assert ([(l['rental_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('G1681', 394), ('G1689', 972), ('G1692', 390), ('G1695', 374), ('G1704', 1182), ('G1713', 864)]


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S27', 3, 1648), ('S63', 1, 374), ('S88', 2, 2154)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 4176}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4176円\nS27: 3件 1648円\nS63: 1件 374円\nS88: 2件 2154円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 889円\nS27: 1件 197円\nS63: 1件 260円\nS88: 1件 432円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 1})) == 648


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [197, 864, 325, 187, 985, 756]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 401}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 756})]) == [401, 756, 756]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 401})['lines']]) == [394, 401, 390, 374, 401, 401]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 544}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 544})]) == [540, 544]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['regular', 'standard', 'vip', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\tgear\tdate\tdays\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'vip': 13}})) == 508


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'regular': 11, 'vip': 13}})['lines']]) == [876, 648, 226, 1683]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'regular': 11, 'vip': 13}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'regular': 101}}), validate_config({'tier_discounts': {'regular': 0, 'vip': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 804, 'tier_discounts': {'regular': 11}})) == 715


def test_volume_flags():
    assert ([(l['rental_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('G1872', False), ('G1844', False), ('G1838', False), ('G1880', False), ('G1867', True), ('G1858', True), ('G1900', False), ('G1849', False), ('G1888', False), ('G1895', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [260, 108, 788, 561, 511, 443, 1773, 260, 788, 1182]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, True, False, True, True, True, True, True, False, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 10件 / 合計 6674円\nS27: 7件 2931円\nS88: 3件 3743円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'regular': 26, 'vip': 23}})['lines']]) == [1061, 188, 276, 874]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 50})['lines']]) == [350, 950, 350, 350, 1150, 850]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 50})['lines']]) == [250, 100, 750, 550, 500, 400, 1750, 250, 750, 1150]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['studio'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1011})['customers']]) == [('S27', 0, 1648), ('S63', 637, 1011), ('S88', 0, 2154)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1011})['stats']['total']) == 4813


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 1011})['customers']]) == [(0, 1640), (641, 1011), (0, 2150)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1011}))) == '請求書: 6件 / 合計 4813円\nS27: 3件 1648円\nS63: 1件 1011円（最低料金の調整 637円を含む）\nS88: 2件 2154円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 375}))) == '請求書: 6件 / 合計 4177円\nS27: 3件 1648円\nS63: 1件 375円（最低料金の調整 1円を含む）\nS88: 2件 2154円\n無効な行: 0件\n'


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
