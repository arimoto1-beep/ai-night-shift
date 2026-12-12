"""S1-M1-M2 の隠しテスト（実験用AIには渡さない）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2311\tU88\tcity\t2026-03-04\t5\nR2316\tU68\telectric\t2026-03-09\t8\n   \nR2325\tU88\tcargo\t2026-04-02\t8\nR2327\tU36\tkids\t2026-04-15\t2\nR2335\tU68\tcity\t2026-04-20\t4\nR2344\tU88\telectric\t2026-04-27\t5\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2345\tU88\tcity\t2026-05-01\t8\nR2349\tU68\tcity\t2026-11-20\n   \nR2345\tU68\tkids\t2026-06-08\t8\nR2358\t\telectric\t2026-10-17\t3\nR2361\tU68\tnosuch\t2026-10-17\t3\nR2369\tU68\telectric\t2026/05/03\t2\nR2374\tU68\telectric\t2026-02-30\t2\nR2377\tU36\tcargo\t2026-04-24\t0\nR2386\tU36\tcargo\t2026-11-02\t2.5\n\tU36\tcargo\t2026-05-04\t2\n'
TSV_DUP = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2404\tU88\tcity\t2026-06-01\t2\nR2395\tU88\tcity\t2026-06-04\tx\n   \nR2395\tU68\telectric\t2026-06-05\t4\nR2406\tU36\tcargo\t2026-06-09\t2\n'
REC = {'ride_id': 'R2407', 'rider': 'U88', 'bike': 'electric', 'date': '2026-09-16', 'blocks': 7}
REC_SHORT = {'ride_id': 'R2410', 'rider': 'U68', 'bike': 'city', 'date': '2026-02-04', 'blocks': 1}
REC_CAPX = {'ride_id': 'R2419', 'rider': 'U36', 'bike': 'electric', 'date': '2026-01-03', 'blocks': 8}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_load_fields():
    assert ([(r['ride_id'], r['rider'], r['bike'], r['date'], r['blocks']) for r in load_records(TSV_A)['records']]) == [('R2311', 'U88', 'city', '2026-03-04', 5), ('R2316', 'U68', 'electric', '2026-03-09', 8), ('R2325', 'U88', 'cargo', '2026-04-02', 8), ('R2327', 'U36', 'kids', '2026-04-15', 2), ('R2335', 'U68', 'city', '2026-04-20', 4), ('R2344', 'U88', 'electric', '2026-04-27', 5)]


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_header_missing():
    with pytest.raises(ValueError):
        load_records('# comment\n\n   \n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_invalid_rows_not_in_records():
    assert ([r['ride_id'] for r in load_records(TSV_BAD)['records']]) == ['R2345']


def test_duplicate_against_valid_rows_only():
    assert ([r['ride_id'] for r in load_records(TSV_DUP)['records']]) == ['R2404', 'R2395', 'R2406']


def test_duplicate_invalid_list():
    assert (load_records(TSV_DUP)['invalid']) == [{'line': 5, 'reason': 'bad_units'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1687


def test_fee_rates_override():
    assert (compute_fee(REC, {'rates': {'electric': 7}})) == 49


def test_bill_fees():
    assert ([(l['ride_id'], l['fee']) for l in bill(TSV_A)['lines']]) == [('R2311', 535), ('R2316', 1928), ('R2325', 1872), ('R2327', 70), ('R2335', 428), ('R2344', 1205)]


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U36', 1, 70), ('U68', 2, 2356), ('U88', 3, 3612)]


def test_bill_stats():
    assert ({k: bill(TSV_A)['stats'][k] for k in ('records', 'invalid', 'customers', 'total')}) == {'records': 6, 'invalid': 0, 'customers': 3, 'total': 6038}


def test_bill_invalid():
    assert (bill(TSV_BAD)['invalid'] == load_records(TSV_BAD)['invalid']) == True


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 6038円\nU36: 1件 70円\nU68: 2件 2356円\nU88: 3件 3612円\n無効な行: 0件\n'


def test_render_invoice_with_invalid():
    assert (render_invoice(bill(TSV_DUP))) == '請求書: 3件 / 合計 1646円\nU36: 1件 468円\nU68: 1件 964円\nU88: 1件 214円\n無効な行: 1件\n'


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
    assert (compute_fee(REC, {'free_units': 1})) == 1446


def test_free_units_not_below_zero():
    assert ([compute_fee(REC_SHORT, {'free_units': 1}), compute_fee(REC_SHORT, {'free_units': 3})]) == [0, 0]


def test_free_units_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'free_units': 1})['lines']]) == [428, 1687, 1638, 35, 321, 964]


def test_free_units_config():
    assert ([validate_config({'free_units': -1}), validate_config({'free_units': True}), validate_config({'free_units': 0})]) == [['free_units:invalid'], ['free_units:invalid'], []]


def test_cap_applies():
    assert ([compute_fee(REC, {'cap': 853}), compute_fee(REC, {'cap': None}), compute_fee(REC, {'cap': 1687})]) == [853, 1687, 1687]


def test_cap_bill():
    assert ([l['fee'] for l in bill(TSV_A, {'cap': 853})['lines']]) == [535, 853, 853, 70, 428, 853]


def test_config_cap():
    assert ([validate_config({'cap': 0}), validate_config({'cap': None}), validate_config({'cap': '100'})]) == [['cap:invalid'], [], ['cap:invalid']]


def test_cap_after_free_units():
    assert ([compute_fee(REC_CAPX, {'free_units': 3, 'cap': 1370}), compute_fee(REC_CAPX, {'free_units': 2, 'cap': 1370})]) == [1205, 1370]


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
