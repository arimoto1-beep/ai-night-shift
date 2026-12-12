"""S1-M1-M1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from roomfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB3870\tT15\tsmall\t2025-03-04\t6\nB3876\tT55\tmedium\t2025-03-09\t1\n   \nB3881\tT15\tlarge\t2025-04-02\t1\nB3887\tT75\thall\t2025-04-15\t2\nB3896\tT55\tsmall\t2025-04-20\t4\nB3901\tT15\tmedium\t2025-04-27\t2\n'
TSV_BAD = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB3905\tT15\tsmall\t2025-05-01\t4\nB3908\tT55\tlarge\t2025-06-08\n   \nB3905\tT55\thall\t2025-09-14\t9\nB3925\t\tmedium\t2025-10-19\t3\nB3926\tT55\tnosuch\t2025-07-23\t3\nB3933\tT55\tmedium\t2025/05/03\t2\nB3936\tT55\tmedium\t2025-02-30\t2\nB3938\tT75\tlarge\t2025-03-19\t0\nB3943\tT75\tlarge\t2025-02-14\t2.5\n\tT75\tlarge\t2025-08-07\t2\n'
TSV_DUP = '# 会議室の利用料の利用記録\n\nbooking_id\tteam\troom\tdate\tslots\nB3955\tT15\tsmall\t2025-06-01\t7\nB3946\tT15\tsmall\t2025-06-04\tx\n   \nB3946\tT55\tmedium\t2025-06-05\t4\nB3964\tT75\tlarge\t2025-06-09\t9\n'
REC = {'booking_id': 'B3972', 'team': 'T15', 'room': 'medium', 'date': '2025-05-02', 'slots': 7}
REC_SHORT = {'booking_id': 'B3981', 'team': 'T55', 'room': 'small', 'date': '2025-06-03', 'slots': 2}
REC_CAPX = {'booking_id': 'B3990', 'team': 'T75', 'room': 'medium', 'date': '2025-01-23', 'slots': 8}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['booking_id'], r['team'], r['room'], r['date'], r['slots']) for r in load_records(TSV_A)['records']]) == [('B3870', 'T15', 'small', '2025-03-04', 6), ('B3876', 'T55', 'medium', '2025-03-09', 1), ('B3881', 'T15', 'large', '2025-04-02', 1), ('B3887', 'T75', 'hall', '2025-04-15', 2), ('B3896', 'T55', 'small', '2025-04-20', 4), ('B3901', 'T15', 'medium', '2025-04-27', 2)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('booking_id\tteam\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['booking_id'] for r in load_records(TSV_BAD)['records']]) == ['B3905']


def test_duplicate_against_valid_rows_only():
    assert ([r['booking_id'] for r in load_records(TSV_DUP)['records']]) == ['B3955', 'B3946', 'B3964']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 665


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'medium': 7}})) == 49


def test_bill_fees():
    assert ([(l['booking_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('B3870', 1596), ('B3876', 95), ('B3881', 234), ('B3887', 150), ('B3896', 1064), ('B3901', 190)]


def test_bill_customers():
    assert ([(c['team'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('T15', 3, 2020), ('T55', 2, 1159), ('T75', 1, 150)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 3329}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3329円\nT15: 3件 2020円\nT55: 2件 1159円\nT75: 1件 150円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 4348円\nT15: 1件 1862円\nT55: 1件 380円\nT75: 1件 2106円\n無効な行: 1件\n'


def test_config_not_dict():
    assert (validate_config([])) == ['config:not_dict']


def test_config_codes_in_order():
    assert (validate_config({'rates': {'small': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']


def test_config_rates_bool_and_category():
    assert ([validate_config({'rates': {'small': True}}), validate_config({'rates': {'nosuch': 5}}), validate_config({'rates': {'large': 12}})]) == [['rates:invalid'], ['rates:invalid'], []]


def test_bill_bad_config_message():
    with pytest.raises(ValueError) as error:
        bill(TSV_A, {'rates': 3, 'foo': 1})
    assert str(error.value) == 'rates:invalid, unknown_key:foo'


def test_fee_bad_config_message():
    with pytest.raises(ValueError) as error:
        compute_fee(REC, 'x')
    assert str(error.value) == 'config:not_dict'


def test_free_units_basic():
    assert (compute_fee(REC, {'free_units': 2})) == 475


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 2}), compute_fee(REC_SHORT, {'free_units': 4})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 2})['lines']]) == [1064, 0, 0, 0, 532, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 375}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 665})]) == [375, 665, 665]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 375})['lines']]) == [375, 95, 234, 150, 375, 190]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 567}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 567})]) == [475, 567]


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
  "R4"
 ],
 "test_cap_applies": [
  "R3"
 ],
 "test_cap_bill": [
  "R3"
 ],
 "test_config_cap": [
  "R4"
 ],
 "test_cap_after_free_units": [
  "R3"
 ]
}
