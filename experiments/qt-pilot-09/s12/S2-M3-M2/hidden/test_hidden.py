"""S2-M3-M2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from storefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2225\tC22\tdry\t2026-03-04\t6\nS2234\tC30\tcold\t2026-03-09\t3\n   \nS2237\tC22\tfrozen\t2026-04-02\t6\nS2240\tC45\tbulk\t2026-04-15\t4\nS2242\tC30\tdry\t2026-04-20\t5\nS2248\tC22\tcold\t2026-04-27\t4\n'
TSV_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2253\tC22\tdry\t2026-05-01\t4\nS2260\tC30\tcold\t2026-06-08\n   \nS2253\tC30\tcold\t2026-01-27\t3\nS2269\t\tcold\t2026-07-28\t3\nS2277\tC30\tnosuch\t2026-01-25\t3\nS2285\tC30\tcold\t2026/05/03\t2\nS2291\tC30\tcold\t2026-02-30\t2\nS2297\tC45\tfrozen\t2026-01-08\t0\nS2304\tC45\tfrozen\t2026-02-02\t2.5\n\tC45\tfrozen\t2026-07-23\t2\n'
TSV_DUP = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2317\tC22\tdry\t2026-06-01\t4\nS2310\tC22\tdry\t2026-06-04\tx\n   \nS2310\tC30\tcold\t2026-06-05\t4\nS2321\tC45\tfrozen\t2026-06-09\t1\n'
REC = {'lot_id': 'S2326', 'client': 'C22', 'shelf': 'cold', 'date': '2026-03-05', 'pallet_days': 7}
REC_SHORT = {'lot_id': 'S2329', 'client': 'C30', 'shelf': 'dry', 'date': '2026-02-16', 'pallet_days': 3}
REC_CAPX = {'lot_id': 'S2334', 'client': 'C45', 'shelf': 'cold', 'date': '2026-11-02', 'pallet_days': 8}
TSV_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2341\tC22\tdry\t2026-03-03\t5\tcontract\nS2347\tC30\tcold\t2026-03-05\t6\t\n   \nS2348\tC45\tfrozen\t2026-03-08\t4\tanchor\nS2354\tC22\tbulk\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2359\tC22\tdry\t2026-05-03\t2\tcontract\nS2365\tC30\tdry\t2026-05-04\t2\tGold!\n   \nS2366\tC45\tdry\t2026-05-06\t2\tANCHOR\n'
REC_T2 = {'lot_id': 'S2373', 'client': 'C45', 'shelf': 'frozen', 'date': '2026-08-13', 'pallet_days': 5, 'tier': 'anchor'}
REC_T1 = {'lot_id': 'S2378', 'client': 'C22', 'shelf': 'dry', 'date': '2026-10-06', 'pallet_days': 9, 'tier': 'contract'}
TSV_VOL = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\nS2397\tC22\tbulk\t2026-07-26\t3\nS2423\tC30\tdry\t2026-07-24\t5\n   \nS2412\tC22\tbulk\t2026-08-11\t2\nS2420\tC30\tdry\t2026-07-10\t2\nS2380\tC22\tdry\t2026-07-02\t2\nS2393\tC22\tfrozen\t2026-07-12\t9\nS2410\tC22\tfrozen\t2026-08-03\t3\nS2387\tC22\tcold\t2026-07-08\t1\nS2421\tC30\tdry\t2026-07-20\t6\nS2405\tC22\tcold\t2026-07-26\t7\n'
VP = 27
TSV_VOL_TIER = '# 倉庫の保管料の利用記録\n\nlot_id\tclient\tshelf\tdate\tpallet_days\ttier\nS2432\tC22\tdry\t2026-09-03\t5\tanchor\nS2433\tC22\tcold\t2026-09-04\t6\tcontract\n   \nS2441\tC22\tfrozen\t2026-09-05\t5\tanchor\nS2449\tC22\tbulk\t2026-09-06\t5\tcontract\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['lot_id'], r['client'], r['shelf'], r['date'], r['pallet_days']) for r in load_records(TSV_A)['records']]) == [('S2225', 'C22', 'dry', '2026-03-04', 6), ('S2234', 'C30', 'cold', '2026-03-09', 3), ('S2237', 'C22', 'frozen', '2026-04-02', 6), ('S2240', 'C45', 'bulk', '2026-04-15', 4), ('S2242', 'C30', 'dry', '2026-04-20', 5), ('S2248', 'C22', 'cold', '2026-04-27', 4)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['lot_id'] for r in load_records(TSV_BAD)['records']]) == ['S2253']


def test_duplicate_against_valid_rows_only():
    assert ([r['lot_id'] for r in load_records(TSV_DUP)['records']]) == ['S2317', 'S2310', 'S2321']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1876


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cold': 7}})) == 49


def test_bill_fees():
    assert ([(l['lot_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('S2225', 642), ('S2234', 804), ('S2237', 498), ('S2240', 408), ('S2242', 535), ('S2248', 1072)]


def test_bill_customers():
    assert ([(c['client'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('C22', 3, 2212), ('C30', 2, 1339), ('C45', 1, 408)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3959}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3959円\nC22: 3件 2212円\nC30: 2件 1339円\nC45: 1件 408円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1583円\nC22: 1件 428円\nC30: 1件 1072円\nC45: 1件 83円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'dry': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'dry': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'frozen': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 3})) == 1072


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [321, 0, 249, 102, 214, 268]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 841}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1876})]) == [841, 1876, 1876]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 841})['lines']]) == [642, 804, 498, 408, 535, 841]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1372}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1372})]) == [1340, 1372]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['contract', 'standard', 'anchor', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('lot_id\tclient\tshelf\tdate\tpallet_days\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'anchor': 30}})) == 290


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'contract': 6, 'anchor': 30}})['lines']]) == [502, 1608, 232, 918]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'contract': 6, 'anchor': 30}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'contract': 101}}), validate_config({'tier_discounts': {'contract': 0, 'anchor': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 467, 'tier_discounts': {'contract': 6}})) == 438


def test_volume_flags():
    assert ([(l['lot_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('S2397', True), ('S2423', False), ('S2412', False), ('S2420', False), ('S2380', False), ('S2393', False), ('S2410', False), ('S2387', False), ('S2421', False), ('S2405', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [223, 535, 204, 214, 214, 747, 249, 268, 642, 1369]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, True, False, False, True, False, True, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 2


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 10件 / 合計 4665円\nC22: 7件 3274円\nC30: 3件 1391円\n数量割引の対象: 2件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'contract': 11, 'anchor': 23}})['lines']]) == [411, 1044, 232, 330]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [640, 800, 490, 400, 530, 1070]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [220, 530, 200, 210, 210, 740, 240, 260, 640, 1360]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['client'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 873})['customers']]) == [('C22', 0, 2212), ('C30', 0, 1339), ('C45', 465, 873)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 873})['stats']['total']) == 4424


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 873})['customers']]) == [(0, 2200), (0, 1330), (473, 873)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 873}))) == '請求書: 6件 / 合計 4424円\nC22: 3件 2212円\nC30: 2件 1339円\nC45: 1件 873円（最低料金の調整 465円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 409}))) == '請求書: 6件 / 合計 3960円\nC22: 3件 2212円\nC30: 2件 1339円\nC45: 1件 409円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
  "R3"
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
  "R2"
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
