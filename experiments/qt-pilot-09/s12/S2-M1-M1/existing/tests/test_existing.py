"""既存の試験（変えずに通すこと）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1239\tS10\tcamera\t2026-03-04\t4\nG1241\tS47\tlight\t2026-03-09\t8\n   \nG1244\tS10\taudio\t2026-04-02\t4\nG1253\tS83\tstand\t2026-04-15\t9\nG1259\tS47\tcamera\t2026-04-20\t9\nG1268\tS10\tlight\t2026-04-27\t2\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1276\tS10\tcamera\t2026-05-01\t2\nG1283\tS47\tlight\t2026-06-21\n   \nG1276\tS47\taudio\t2026-11-01\t6\nG1286\t\tlight\t2026-01-18\t3\nG1290\tS47\tnosuch\t2026-05-13\t3\nG1299\tS47\tlight\t2026/05/03\t2\nG1306\tS47\tlight\t2026-02-30\t2\nG1314\tS83\taudio\t2026-05-09\t0\nG1316\tS83\taudio\t2026-09-08\t2.5\n\tS83\taudio\t2026-06-12\t2\n'
REC = {'rental_id': 'G1339', 'studio': 'S10', 'gear': 'light', 'date': '2026-01-28', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 658


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S10', 3, 1536), ('S47', 2, 2444), ('S83', 1, 1944)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5924円\nS10: 3件 1536円\nS47: 2件 2444円\nS83: 1件 1944円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'camera': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
