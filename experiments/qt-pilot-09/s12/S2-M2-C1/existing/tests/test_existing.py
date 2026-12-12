"""既存の試験（変えずに通すこと）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1681\tS27\tcamera\t2026-03-04\t2\nG1689\tS88\tlight\t2026-03-09\t9\n   \nG1692\tS27\taudio\t2026-04-02\t6\nG1695\tS63\tstand\t2026-04-15\t2\nG1704\tS88\tcamera\t2026-04-20\t6\nG1713\tS27\tlight\t2026-04-27\t8\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG1718\tS27\tcamera\t2026-05-01\t5\nG1720\tS88\tcamera\t2026-04-01\n   \nG1718\tS88\tcamera\t2026-01-04\t4\nG1729\t\tlight\t2026-11-28\t3\nG1732\tS88\tnosuch\t2026-04-27\t3\nG1737\tS88\tlight\t2026/05/03\t2\nG1742\tS88\tlight\t2026-02-30\t2\nG1749\tS63\taudio\t2026-03-25\t0\nG1752\tS63\taudio\t2026-05-07\t2.5\n\tS63\taudio\t2026-05-13\t2\n'
REC = {'rental_id': 'G1781', 'studio': 'S27', 'gear': 'light', 'date': '2026-04-14', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 756


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S27', 3, 1648), ('S63', 1, 374), ('S88', 2, 2154)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4176円\nS27: 3件 1648円\nS63: 1件 374円\nS88: 2件 2154円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'camera': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
