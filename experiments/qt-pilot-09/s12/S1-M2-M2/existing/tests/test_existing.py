"""既存の試験（変えずに通すこと）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2902\tS90\tcamera\t2026-03-04\t4\nG2908\tS30\tlight\t2026-03-09\t6\n   \nG2914\tS90\taudio\t2026-04-02\t3\nG2918\tS91\tstand\t2026-04-15\t2\nG2927\tS30\tcamera\t2026-04-20\t4\nG2934\tS90\tlight\t2026-04-27\t8\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2940\tS90\tcamera\t2026-05-01\t7\nG2945\tS30\tlight\t2026-10-21\n   \nG2940\tS30\tlight\t2026-09-26\t1\nG2952\t\tlight\t2026-09-05\t3\nG2959\tS30\tnosuch\t2026-09-06\t3\nG2963\tS30\tlight\t2026/05/03\t2\nG2964\tS30\tlight\t2026-02-30\t2\nG2969\tS91\taudio\t2026-03-22\t0\nG2972\tS91\taudio\t2026-02-21\t2.5\n\tS91\taudio\t2026-03-16\t2\n'
REC = {'rental_id': 'G2984', 'studio': 'S90', 'gear': 'light', 'date': '2026-05-02', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 462


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S30', 2, 1216), ('S90', 3, 1612), ('S91', 1, 302)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 3130円\nS30: 2件 1216円\nS90: 3件 1612円\nS91: 1件 302円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'camera': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
