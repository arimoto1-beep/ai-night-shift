"""既存の試験（変えずに通すこと）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2695\tS45\tcamera\t2026-03-04\t4\nG2702\tS59\tlight\t2026-03-09\t7\n   \nG2709\tS45\taudio\t2026-04-02\t7\nG2713\tS51\tstand\t2026-04-15\t6\nG2715\tS59\tcamera\t2026-04-20\t5\nG2716\tS45\tlight\t2026-04-27\t1\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG2724\tS45\tcamera\t2026-05-01\t1\nG2733\tS59\tlight\t2026-10-27\n   \nG2724\tS59\tcamera\t2026-07-10\t1\nG2739\t\tlight\t2026-06-21\t3\nG2748\tS59\tnosuch\t2026-04-05\t3\nG2750\tS59\tlight\t2026/05/03\t2\nG2756\tS59\tlight\t2026-02-30\t2\nG2758\tS51\taudio\t2026-03-09\t0\nG2766\tS51\taudio\t2026-02-20\t2.5\n\tS51\taudio\t2026-09-23\t2\n'
REC = {'rental_id': 'G2784', 'studio': 'S45', 'gear': 'light', 'date': '2026-02-08', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 448


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S45', 3, 1485), ('S51', 1, 1584), ('S59', 2, 1393)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4462円\nS45: 3件 1485円\nS51: 1件 1584円\nS59: 2件 1393円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'camera': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
