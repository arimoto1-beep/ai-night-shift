"""S2-M2-M1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1937\tA66\teast\t2025-03-04\t6\nP1943\tA26\twest\t2025-03-09\t7\n   \nP1951\tA66\troof\t2025-04-02\t4\nP1957\tA83\tbasement\t2025-04-15\t1\nP1959\tA26\teast\t2025-04-20\t7\nP1963\tA66\twest\t2025-04-27\t8\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP1968\tA66\teast\t2025-05-01\t9\nP1975\tA26\tbasement\t2025-04-27\n   \nP1968\tA26\twest\t2025-01-23\t2\nP1986\t\twest\t2025-04-20\t3\nP1994\tA26\tnosuch\t2025-08-01\t3\nP1995\tA26\twest\t2025/05/03\t2\nP2004\tA26\twest\t2025-02-30\t2\nP2008\tA83\troof\t2025-10-22\t0\nP2016\tA83\troof\t2025-03-20\t2.5\n\tA83\troof\t2025-09-01\t2\n'
TSV_DUP = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP2027\tA66\teast\t2025-06-01\t4\nP2021\tA66\teast\t2025-06-04\tx\n   \nP2021\tA26\twest\t2025-06-05\t4\nP2031\tA83\troof\t2025-06-09\t4\n'
REC = {'ticket_id': 'P2032', 'account': 'A66', 'zone': 'west', 'date': '2025-04-14', 'hours': 7}
REC_SHORT = {'ticket_id': 'P2037', 'account': 'A26', 'zone': 'east', 'date': '2025-08-04', 'hours': 1}
REC_CAPX = {'ticket_id': 'P2044', 'account': 'A83', 'zone': 'west', 'date': '2025-10-09', 'hours': 8}
TSV_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP2048\tA66\teast\t2025-03-03\t5\tplus\nP2051\tA26\twest\t2025-03-05\t6\t\n   \nP2060\tA83\troof\t2025-03-08\t4\tpremium\nP2063\tA66\tbasement\t2025-03-12\t9\tstandard\n'
TSV_TIER_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP2064\tA66\teast\t2025-05-03\t2\tplus\nP2071\tA26\teast\t2025-05-04\t2\tGold!\n   \nP2076\tA83\teast\t2025-05-06\t2\tPREMIUM\n'
REC_T2 = {'ticket_id': 'P2080', 'account': 'A83', 'zone': 'roof', 'date': '2025-10-23', 'hours': 2, 'tier': 'premium'}
REC_T1 = {'ticket_id': 'P2081', 'account': 'A66', 'zone': 'east', 'date': '2025-04-04', 'hours': 9, 'tier': 'plus'}
TSV_VOL = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP2085\tA66\teast\t2025-07-03\t6\nP2119\tA26\teast\t2025-07-14\t4\n   \nP2093\tA66\twest\t2025-07-10\t3\nP2109\tA66\troof\t2025-08-03\t7\nP2113\tA66\tbasement\t2025-08-11\t7\nP2100\tA66\twest\t2025-07-10\t7\n'
VP = 26
TSV_VOL_TIER = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\ttier\nP2122\tA66\teast\t2025-09-03\t5\tpremium\nP2126\tA66\twest\t2025-09-04\t3\tplus\n   \nP2129\tA66\troof\t2025-09-05\t4\tpremium\nP2137\tA66\tbasement\t2025-09-06\t8\tplus\n'


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ticket_id'], r['account'], r['zone'], r['date'], r['hours']) for r in load_records(TSV_A)['records']]) == [('P1937', 'A66', 'east', '2025-03-04', 6), ('P1943', 'A26', 'west', '2025-03-09', 7), ('P1951', 'A66', 'roof', '2025-04-02', 4), ('P1957', 'A83', 'basement', '2025-04-15', 1), ('P1959', 'A26', 'east', '2025-04-20', 7), ('P1963', 'A66', 'west', '2025-04-27', 8)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ticket_id'] for r in load_records(TSV_BAD)['records']]) == ['P1968']


def test_duplicate_against_valid_rows_only():
    assert ([r['ticket_id'] for r in load_records(TSV_DUP)['records']]) == ['P2027', 'P2021', 'P2031']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1582


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'west': 7}})) == 49


def test_bill_fees():
    assert ([(l['ticket_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('P1937', 816), ('P1943', 1582), ('P1951', 316), ('P1957', 163), ('P1959', 952), ('P1963', 1808)]


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A26', 2, 2534), ('A66', 3, 2940), ('A83', 1, 163)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 5637}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5637円\nA26: 2件 2534円\nA66: 3件 2940円\nA83: 1件 163円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1764円\nA26: 1件 904円\nA66: 1件 544円\nA83: 1件 316円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 1})) == 1356


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [680, 1356, 237, 0, 816, 1582]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 722}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1582})]) == [722, 1582, 1582]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 722})['lines']]) == [722, 722, 316, 163, 722, 722]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1247}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1247})]) == [1130, 1247]


def test_tier_column_records():
    assert ([r['tier'] for r in load_records(TSV_TIER)['records']]) == ['plus', 'standard', 'premium', 'standard']


def test_tier_column_invalid():
    assert (load_records(TSV_TIER_BAD)['invalid']) == [{'line': 5, 'reason': 'bad_tier'}, {'line': 7, 'reason': 'bad_tier'}]


def test_tier_header_wrong_name():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\tzone\tdate\thours\trank\n')


def test_tier_discount_floor():
    assert (compute_fee(REC_T2, {'tier_discounts': {'premium': 16}})) == 132


def test_tier_discount_bill():
    assert ([l['fee'] for l in bill(TSV_TIER, {'tier_discounts': {'plus': 19, 'premium': 16}})['lines']]) == [550, 1356, 265, 1467]


def test_tier_without_column_is_standard():
    assert ([l['fee'] for l in bill(TSV_A, {'tier_discounts': {'plus': 19, 'premium': 16}})['lines']] == [l['fee'] for l in bill(TSV_A)['lines']]) == True


def test_config_tier_discounts():
    assert ([validate_config({'tier_discounts': {'standard': 5}}), validate_config({'tier_discounts': {'plus': 101}}), validate_config({'tier_discounts': {'plus': 0, 'premium': 100}}), validate_config({'tier_discounts': [5]})]) == [['tier_discounts:invalid'], ['tier_discounts:invalid'], [], ['tier_discounts:invalid']]


def test_tier_discount_after_cap():
    assert (compute_fee(REC_T1, {'cap': 558, 'tier_discounts': {'plus': 19}})) == 451


def test_volume_flags():
    assert ([(l['ticket_id'], l['volume']) for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [('P2085', False), ('P2119', False), ('P2093', True), ('P2109', False), ('P2113', True), ('P2100', True)]


def test_volume_fees():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP})['lines']]) == [816, 544, 501, 553, 844, 1170]


def test_volume_from_two():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines']]) == [False, False, True, False, True, True]


def test_volume_month_resets():
    assert ([l['volume'] for l in bill(TSV_VOL, {'volume_percent': VP, 'volume_from': 2})['lines'] if l['date'][5:7] == '08']) == [False, True]


def test_volume_default_off():
    assert ([[l['volume'] for l in bill(TSV_VOL)['lines']], bill(TSV_VOL)['stats']['volume_lines']]) == [[False, False, False, False, False, False], 0]


def test_volume_stats():
    assert (bill(TSV_VOL, {'volume_percent': VP})['stats']['volume_lines']) == 3


def test_config_volume():
    assert ([validate_config({'volume_from': 1}), validate_config({'volume_percent': 101}), validate_config({'volume_from': 2, 'volume_percent': 100}), validate_config({'volume_percent': 1.5})]) == [['volume_from:invalid'], ['volume_percent:invalid'], [], ['volume_percent:invalid']]


def test_render_volume_line():
    assert (render_invoice(bill(TSV_VOL, {'volume_percent': VP}))) == '請求書: 6件 / 合計 4428円\nA26: 1件 544円\nA66: 5件 3884円\n数量割引の対象: 3件\n無効な行: 0件\n'


def test_volume_after_tier_discount():
    assert ([l['fee'] for l in bill(TSV_VOL_TIER, {'volume_percent': VP, 'volume_from': 2, 'tier_discounts': {'plus': 17, 'premium': 6}})['lines']]) == [639, 415, 219, 800]


def test_round_to():
    assert ([l['fee'] for l in bill(TSV_A, {'round_to': 10})['lines']]) == [810, 1580, 310, 160, 950, 1800]


def test_round_after_volume():
    assert ([l['fee'] for l in bill(TSV_VOL, {'volume_percent': VP, 'round_to': 10})['lines']]) == [810, 540, 500, 550, 840, 1170]


def test_config_round_to():
    assert ([validate_config({'round_to': 0}), validate_config({'round_to': 5})]) == [['round_to:invalid'], []]


def test_bill_round_to_zero_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'round_to': 0})
    assert str(error.value) == 'round_to:invalid'


def test_minimum_adjustment():
    assert ([(c['account'], c['adjustment'], c['total']) for c in bill(TSV_A, {'minimum_charge': 1348})['customers']]) == [('A26', 0, 2534), ('A66', 0, 2940), ('A83', 1185, 1348)]


def test_minimum_stats_total():
    assert (bill(TSV_A, {'minimum_charge': 1348})['stats']['total']) == 6822


def test_minimum_after_round():
    assert ([(c['adjustment'], c['total']) for c in bill(TSV_A, {'round_to': 10, 'minimum_charge': 1348})['customers']]) == [(0, 2530), (0, 2920), (1188, 1348)]


def test_minimum_default_zero():
    assert ([c['adjustment'] for c in bill(TSV_A)['customers']]) == [0, 0, 0]


def test_config_minimum():
    assert ([validate_config({'minimum_charge': -5}), validate_config({'minimum_charge': 0})]) == [['minimum_charge:invalid'], []]


def test_render_minimum():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 1348}))) == '請求書: 6件 / 合計 6822円\nA26: 2件 2534円\nA66: 3件 2940円\nA83: 1件 1348円（最低料金の調整 1185円を含む）\n無効な行: 0件\n'


def test_render_minimum_one_yen():
    assert (render_invoice(bill(TSV_A, {'minimum_charge': 164}))) == '請求書: 6件 / 合計 5638円\nA26: 2件 2534円\nA66: 3件 2940円\nA83: 1件 164円（最低料金の調整 1円を含む）\n無効な行: 0件\n'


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
