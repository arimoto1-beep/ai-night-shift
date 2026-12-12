"""既存の試験（変えずに通すこと）。"""

import pytest

from cyclefee import bill, compute_fee, load_records, render_invoice, validate_config

TSV_A = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2138\tU30\tcity\t2025-03-04\t8\nR2141\tU17\telectric\t2025-03-09\t7\n   \nR2143\tU30\tcargo\t2025-04-02\t4\nR2147\tU85\tkids\t2025-04-15\t2\nR2150\tU17\tcity\t2025-04-20\t7\nR2156\tU30\telectric\t2025-04-27\t7\n'
TSV_BAD = '# 自転車の貸し出し料の利用記録\n\nride_id\trider\tbike\tdate\tblocks\nR2165\tU30\tcity\t2025-05-01\t9\nR2171\tU17\tcargo\t2025-08-12\n   \nR2165\tU17\tcity\t2025-01-11\t3\nR2181\t\telectric\t2025-08-05\t3\nR2184\tU17\tnosuch\t2025-01-19\t3\nR2188\tU17\telectric\t2025/05/03\t2\nR2189\tU17\telectric\t2025-02-30\t2\nR2194\tU85\tcargo\t2025-11-19\t0\nR2195\tU85\tcargo\t2025-08-22\t2.5\n\tU85\tcargo\t2025-07-21\t2\n'
REC = {'ride_id': 'R2212', 'rider': 'U30', 'bike': 'electric', 'date': '2025-04-11', 'blocks': 7}


def test_load_count():
    assert (len(load_records(TSV_A)['records'])) == 6


def test_header_mismatch():
    with pytest.raises(ValueError):
        load_records('ride_id\trider\n')


def test_invalid_reasons():
    assert (load_records(TSV_BAD)['invalid']) == [{'line': 5, 'reason': 'column_count'}, {'line': 7, 'reason': 'duplicate_id'}, {'line': 8, 'reason': 'empty_customer'}, {'line': 9, 'reason': 'bad_category'}, {'line': 10, 'reason': 'bad_date'}, {'line': 11, 'reason': 'bad_date'}, {'line': 12, 'reason': 'bad_units'}, {'line': 13, 'reason': 'bad_units'}, {'line': 14, 'reason': 'duplicate_id'}]


def test_fee_basic():
    assert (compute_fee(REC)) == 1666


def test_bill_customers():
    assert ([(c['rider'], c['count'], c['total']) for c in bill(TSV_A)['customers']]) == [('U17', 2, 2989), ('U30', 3, 4246), ('U85', 1, 168)]


def test_render_invoice():
    assert (render_invoice(bill(TSV_A))) == '請求書: 6件 / 合計 7403円\nU17: 2件 2989円\nU30: 3件 4246円\nU85: 1件 168円\n無効な行: 0件\n'


def test_config_codes_in_order():
    assert (validate_config({'rates': {'city': 0}, 'zzz': 1})) == ['rates:invalid', 'unknown_key:zzz']
