"""S2-M3-C1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1556\tA97\teast\t2026-03-04\t6\nP1557\tA67\twest\t2026-03-09\t8\n   \nP1565\tA97\troof\t2026-04-02\t3\nP1566\tA51\tbasement\t2026-04-15\t9\nP1574\tA67\teast\t2026-04-20\t8\nP1577\tA97\twest\t2026-04-27\t3\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1585\tA97\teast\t2026-05-01\t4\nP1592\tA67\teast\t2026-10-08\n   \nP1585\tA67\twest\t2026-08-22\t1\nP1607\t\twest\t2026-02-23\t3\nP1610\tA67\tnosuch\t2026-05-21\t3\nP1617\tA67\twest\t2026/05/03\t2\nP1625\tA67\twest\t2026-02-30\t2\nP1627\tA51\troof\t2026-05-03\t0\nP1631\tA51\troof\t2026-06-16\t2.5\n\tA51\troof\t2026-04-23\t2\n'
TSV_DUP = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1647\tA97\teast\t2026-06-01\t3\nP1640\tA97\teast\t2026-06-04\tx\n   \nP1640\tA67\twest\t2026-06-05\t4\nP1652\tA51\troof\t2026-06-09\t8\n'
REC = {'ticket_id': 'P1653', 'account': 'A97', 'zone': 'west', 'date': '2026-11-23', 'hours': 7}
REC_SHORT = {'ticket_id': 'P1660', 'account': 'A67', 'zone': 'east', 'date': '2026-03-04', 'hours': 2}
REC_CAPX = {'ticket_id': 'P1669', 'account': 'A51', 'zone': 'west', 'date': '2026-08-09', 'hours': 8}
TSV_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP1673\tA97\teast\t2026-03-03\t5\tplus\nP1682\tA67\twest\t2026-03-05\t6\t\n   \nP1686\tA51\troof\t2026-03-08\t4\tpremium\nP1690\tA97\tbasement\t2026-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP1693\tA97\teast\t2026-05-03\t2\tplus\nP1700\tA67\teast\t2026-05-04\t2\tGold!\n   \nP1702\tA51\teast\t2026-05-06\t2\tPREMIUM\n'
REC_T2 = {'ticket_id': 'P1709', 'account': 'A51', 'zone': 'roof', 'date': '2026-09-02', 'hours': 2, 'tier': 'premium'}
REC_T1 = {'ticket_id': 'P1718', 'account': 'A97', 'zone': 'east', 'date': '2026-04-05', 'hours': 9, 'tier': 'plus'}
TSV_VOL = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1747\tA97\tbasement\t2026-08-11\t7\nP1735\tA97\twest\t2026-07-09\t8\n   \nP1741\tA97\troof\t2026-08-03\t3\nP1732\tA97\twest\t2026-07-09\t8\nP1755\tA67\teast\t2026-07-17\t2\nP1727\tA97\teast\t2026-07-05\t7\n'
VP = 22
TSV_VOL_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP1757\tA97\teast\t2026-09-03\t9\tpremium\nP1761\tA97\twest\t2026-09-04\t8\tplus\n   \nP1770\tA97\troof\t2026-09-05\t3\tpremium\nP1776\tA97\tbasement\t2026-09-06\t5\tplus\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ticket_id'], r['account'], r['zone'], r['date'], r['hours']) for r in load_records(TSV_A)['records']]) == [('P1556', 'A97', 'east', '2026-03-04', 6), ('P1557', 'A67', 'west', '2026-03-09', 8), ('P1565', 'A97', 'roof', '2026-04-02', 3), ('P1566', 'A51', 'basement', '2026-04-15', 9), ('P1574', 'A67', 'east', '2026-04-20', 8), ('P1577', 'A97', 'west', '2026-04-27', 3)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ticket_id'] for r in load_records(TSV_BAD)['records']]) == ['P1585']


def test_duplicate_against_valid_rows_only():
    assert ([r['ticket_id'] for r in load_records(TSV_DUP)['records']]) == ['P1647', 'P1640', 'P1652']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1197


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'west': 7}})) == 49


def test_bill_fees():
    assert ([(l['ticket_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('P1556', 1716), ('P1557', 1368), ('P1565', 498), ('P1566', 1809), ('P1574', 2288), ('P1577', 513)]


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A51', 1, 1809), ('A67', 2, 3656), ('A97', 3, 2727)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 8192}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 8192円\nA51: 1件 1809円\nA67: 2件 3656円\nA97: 3件 2727円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 2870円\nA51: 1件 1328円\nA67: 1件 684円\nA97: 1件 858円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 2})) == 855


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [1144, 1026, 166, 1407, 1716, 171]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 651}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1197})]) == [651, 1197, 1197]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 651})['lines']]) == [651, 651, 498, 651, 651, 513]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 882}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 882})]) == [855, 882]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['plus', 'standard', 'premium', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\tzone\tdate\thours\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'premium': 10}})) == 298


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'plus': 28, 'premium': 10}})['lines']]) == [1029, 1026, 597, 1809]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'plus': 28, 'premium': 10}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'plus': 101}}), validate_config({'tier_discounts': {'plus': 0, 'premium': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 1406, 'tier_discounts': {'plus': 28}})) == 1012


def test_volume_flags():
    assert ([(l['ticket_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('P1747', True), ('P1735', True), ('P1741', False), ('P1732', True), ('P1755', False), ('P1727', False)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [1097, 1067, 498, 1067, 572, 2002]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [True, True, False, True, False, False]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [True, False]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 6303円\nA67: 1件 572円\nA97: 5件 5731円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'plus': 5, 'premium': 9}})['lines']]) == [2342, 1013, 353, 744]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 100})['lines']]) == [1700, 1300, 400, 1800, 2200, 500]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 100})['lines']]) == [1000, 1000, 400, 1000, 500, 2000]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['account'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 2268})['customers']]) == [('A51', 459, 2268), ('A67', 0, 3656), ('A97', 0, 2727)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 2268})['stats']['total']) == 8651


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 2268})['customers']]) == [(468, 2268), (0, 3640), (0, 2710)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 2268}))) == '請求書: 6件 / 合計 8651円\nA51: 1件 2268円（最低料金の調整 459円を含む）\nA67: 2件 3656円\nA97: 3件 2727円\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1810}))) == '請求書: 6件 / 合計 8193円\nA51: 1件 1810円（最低料金の調整 1円を含む）\nA67: 2件 3656円\nA97: 3件 2727円\n無効な行: 0件\n'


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
