"""S1-M1-C1 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from latefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1695\tM52\tbook\t2025-03-04\t1\nL1697\tM29\tcd\t2025-03-09\t5\n   \nL1705\tM52\tdvd\t2025-04-02\t9\nL1712\tM97\tmagazine\t2025-04-15\t4\nL1719\tM29\tbook\t2025-04-20\t5\nL1725\tM52\tcd\t2025-04-27\t1\n'
TSV_BAD = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1733\tM52\tbook\t2025-05-01\t6\nL1736\tM29\tbook\t2025-01-01\n   \nL1733\tM29\tbook\t2025-11-26\t5\nL1752\t\tcd\t2025-07-17\t3\nL1755\tM29\tnosuch\t2025-02-12\t3\nL1758\tM29\tcd\t2025/05/03\t2\nL1762\tM29\tcd\t2025-02-30\t2\nL1767\tM97\tdvd\t2025-03-07\t0\nL1771\tM97\tdvd\t2025-04-28\t2.5\n\tM97\tdvd\t2025-11-23\t2\n'
TSV_DUP = '# 図書館の延滞料の利用記録\n\nloan_id\tmember\tmedia\tdate\tdays\nL1779\tM52\tbook\t2025-06-01\t1\nL1773\tM52\tbook\t2025-06-04\tx\n   \nL1773\tM29\tcd\t2025-06-05\t4\nL1780\tM97\tdvd\t2025-06-09\t2\n'
REC = {'loan_id': 'L1788', 'member': 'M52', 'media': 'cd', 'date': '2025-09-07', 'days': 7}
REC_SHORT = {'loan_id': 'L1793', 'member': 'M29', 'media': 'book', 'date': '2025-01-01', 'days': 3}
REC_CAPX = {'loan_id': 'L1795', 'member': 'M97', 'media': 'cd', 'date': '2025-07-01', 'days': 8}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['loan_id'], r['member'], r['media'], r['date'], r['days']) for r in load_records(TSV_A)['records']]) == [('L1695', 'M52', 'book', '2025-03-04', 1), ('L1697', 'M29', 'cd', '2025-03-09', 5), ('L1705', 'M52', 'dvd', '2025-04-02', 9), ('L1712', 'M97', 'magazine', '2025-04-15', 4), ('L1719', 'M29', 'book', '2025-04-20', 5), ('L1725', 'M52', 'cd', '2025-04-27', 1)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('loan_id\tmember\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['loan_id'] for r in load_records(TSV_BAD)['records']]) == ['L1733']


def test_duplicate_against_valid_rows_only():
    assert ([r['loan_id'] for r in load_records(TSV_DUP)['records']]) == ['L1779', 'L1773', 'L1780']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1757


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'cd': 7}})) == 49


def test_bill_fees():
    assert ([(l['loan_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('L1695', 41), ('L1697', 1255), ('L1705', 693), ('L1712', 500), ('L1719', 205), ('L1725', 251)]


def test_bill_customers():
    assert ([(c['member'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('M29', 2, 1460), ('M52', 3, 985), ('M97', 1, 500)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 2945}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 2945円\nM29: 2件 1460円\nM52: 3件 985円\nM97: 1件 500円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1199円\nM29: 1件 1004円\nM52: 1件 41円\nM97: 1件 154円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 3})) == 1004


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [0, 502, 462, 125, 82, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 856}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1757})]) == [856, 1757, 1757]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 856})['lines']]) == [41, 856, 693, 500, 205, 251]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1361}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1361})]) == [1255, 1361]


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
