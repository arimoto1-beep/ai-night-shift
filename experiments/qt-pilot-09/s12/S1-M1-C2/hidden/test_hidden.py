"""S1-M1-C2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from parkfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3946\tA96\teast\t2025-03-04\t9\nP3955\tA52\twest\t2025-03-09\t7\n   \nP3958\tA96\troof\t2025-04-02\t2\nP3961\tA63\tbasement\t2025-04-15\t6\nP3967\tA52\teast\t2025-04-20\t4\nP3972\tA96\twest\t2025-04-27\t3\n'
TSV_BAD = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP3975\tA96\teast\t2025-05-01\t1\nP3982\tA52\teast\t2025-09-08\n   \nP3975\tA52\teast\t2025-09-17\t3\nP3989\t\twest\t2025-10-24\t3\nP3998\tA52\tnosuch\t2025-11-07\t3\nP3999\tA52\twest\t2025/05/03\t2\nP4000\tA52\twest\t2025-02-30\t2\nP4008\tA63\troof\t2025-11-02\t0\nP4011\tA63\troof\t2025-08-19\t2.5\n\tA63\troof\t2025-11-05\t2\n'
TSV_DUP = '# 駐車場の利用料の利用記録\n\nticket_id\taccount\tzone\tdate\thours\nP4027\tA96\teast\t2025-06-01\t7\nP4020\tA96\teast\t2025-06-04\tx\n   \nP4020\tA52\twest\t2025-06-05\t4\nP4031\tA63\troof\t2025-06-09\t6\n'
REC = {'ticket_id': 'P4036', 'account': 'A96', 'zone': 'west', 'date': '2025-10-24', 'hours': 7}
REC_SHORT = {'ticket_id': 'P4044', 'account': 'A52', 'zone': 'east', 'date': '2025-01-08', 'hours': 3}
REC_CAPX = {'ticket_id': 'P4047', 'account': 'A63', 'zone': 'west', 'date': '2025-06-22', 'hours': 8}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ticket_id'], r['account'], r['zone'], r['date'], r['hours']) for r in load_records(TSV_A)['records']]) == [('P3946', 'A96', 'east', '2025-03-04', 9), ('P3955', 'A52', 'west', '2025-03-09', 7), ('P3958', 'A96', 'roof', '2025-04-02', 2), ('P3961', 'A63', 'basement', '2025-04-15', 6), ('P3967', 'A52', 'east', '2025-04-20', 4), ('P3972', 'A96', 'west', '2025-04-27', 3)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ticket_id\taccount\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ticket_id'] for r in load_records(TSV_BAD)['records']]) == ['P3975']


def test_duplicate_against_valid_rows_only():
    assert ([r['ticket_id'] for r in load_records(TSV_DUP)['records']]) == ['P4027', 'P4020', 'P4031']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1932


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'west': 7}})) == 49


def test_bill_fees():
    assert ([(l['ticket_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('P3946', 1809), ('P3955', 1932), ('P3958', 426), ('P3961', 750), ('P3967', 804), ('P3972', 828)]


def test_bill_customers():
    assert ([(c['account'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('A52', 2, 2736), ('A63', 1, 750), ('A96', 3, 3063)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 6549}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 6549円\nA52: 2件 2736円\nA63: 1件 750円\nA96: 3件 3063円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 3789円\nA52: 1件 1104円\nA63: 1件 1278円\nA96: 1件 1407円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 3})) == 1104


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 3}), compute_fee(REC_SHORT, {'free_units': 5})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 3})['lines']]) == [1206, 1104, 0, 375, 201, 0]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 910}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1932})]) == [910, 1932, 1932]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 910})['lines']]) == [910, 910, 426, 750, 804, 828]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1527}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1527})]) == [1380, 1527]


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
