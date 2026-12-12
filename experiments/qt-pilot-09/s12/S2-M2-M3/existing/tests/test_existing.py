"""既存の試験（変えずに通すこと）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2200\tU20\tcity\t2025-03-04\t2\nR2209\tU68\telectric\t2025-03-09\t7\n   \nR2214\tU20\tcargo\t2025-04-02\t4\nR2215\tU96\tkids\t2025-04-15\t8\nR2220\tU68\tcity\t2025-04-20\t8\nR2227\tU20\telectric\t2025-04-27\t1\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2230\tU20\tcity\t2025-05-01\t7\nR2236\tU68\tcargo\t2025-11-14\n   \nR2230\tU68\tkids\t2025-06-25\t1\nR2244\t\telectric\t2025-10-16\t3\nR2248\tU68\tnosuch\t2025-11-14\t3\nR2249\tU68\telectric\t2025/05/03\t2\nR2252\tU68\telectric\t2025-02-30\t2\nR2253\tU96\tcargo\t2025-10-08\t0\nR2254\tU96\tcargo\t2025-10-10\t2.5\n\tU96\tcargo\t2025-07-01\t2\n'
REC = {'ride_id': 'R2270', 'rider': 'U20', 'bike': 'electric', 'date': '2025-08-16', 'blocks': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 2002


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U20', 3, 1136), ('U68', 2, 2986), ('U96', 1, 1256)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 5378円\nU20: 3件 1136円\nU68: 2件 2986円\nU96: 1件 1256円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'city': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
