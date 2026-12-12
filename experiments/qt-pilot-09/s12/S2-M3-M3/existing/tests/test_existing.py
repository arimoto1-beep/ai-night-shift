"""既存の試験（変えずに通すこと）。"""

import pytest

from gearfee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3577\tS31\tcamera\t2025-03-04\t7\nG3584\tS46\tlight\t2025-03-09\t6\n   \nG3591\tS31\taudio\t2025-04-02\t2\nG3597\tS84\tstand\t2025-04-15\t1\nG3598\tS46\tcamera\t2025-04-20\t2\nG3600\tS31\tlight\t2025-04-27\t9\n'
TSV_BAD = '# 撮影機材の貸し出し料の利用記録\n\nrental_id\tstudio\tgear\tdate\tdays\nG3603\tS31\tcamera\t2025-05-01\t6\nG3607\tS46\tstand\t2025-09-05\n   \nG3603\tS46\tstand\t2025-09-15\t8\nG3615\t\tlight\t2025-07-25\t3\nG3621\tS46\tnosuch\t2025-07-06\t3\nG3625\tS46\tlight\t2025/05/03\t2\nG3630\tS46\tlight\t2025-02-30\t2\nG3631\tS84\taudio\t2025-04-09\t0\nG3634\tS84\taudio\t2025-06-08\t2.5\n\tS84\taudio\t2025-01-23\t2\n'
REC = {'rental_id': 'G3656', 'studio': 'S31', 'gear': 'light', 'date': '2025-08-26', 'days': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('rental_id\tstudio\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1526


def test_bill_customers():
    assert ([(c['studio'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('S31', 3, 2913), ('S46', 2, 1462), ('S84', 1, 107)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 4482円\nS31: 3件 2913円\nS46: 2件 1462円\nS84: 1件 107円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'camera': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
