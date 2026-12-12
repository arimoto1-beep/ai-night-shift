"""既存の試験（変えずに通すこと）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2311\tU88\tcity\t2026-03-04\t5\nR2316\tU68\telectric\t2026-03-09\t8\n   \nR2325\tU88\tcargo\t2026-04-02\t8\nR2327\tU36\tkids\t2026-04-15\t2\nR2335\tU68\tcity\t2026-04-20\t4\nR2344\tU88\telectric\t2026-04-27\t5\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2345\tU88\tcity\t2026-05-01\t8\nR2349\tU68\tcity\t2026-11-20\n   \nR2345\tU68\tkids\t2026-06-08\t8\nR2358\t\telectric\t2026-10-17\t3\nR2361\tU68\tnosuch\t2026-10-17\t3\nR2369\tU68\telectric\t2026/05/03\t2\nR2374\tU68\telectric\t2026-02-30\t2\nR2377\tU36\tcargo\t2026-04-24\t0\nR2386\tU36\tcargo\t2026-11-02\t2.5\n\tU36\tcargo\t2026-05-04\t2\n'
REC = {'ride_id': 'R2407', 'rider': 'U88', 'bike': 'electric', 'date': '2026-09-16', 'blocks': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1687


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U36', 1, 70), ('U68', 2, 2356), ('U88', 3, 3612)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 6038円\nU36: 1件 70円\nU68: 2件 2356円\nU88: 3件 3612円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'city': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
