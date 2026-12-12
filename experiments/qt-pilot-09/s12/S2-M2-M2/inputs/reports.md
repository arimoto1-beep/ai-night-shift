# roomfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2011	T23	small	2025-06-02	6
B2004	T23	medium	2025-06-03	two
B2004	T39	large	2025-06-07	3
B2014	T63	hall	2025-06-08	8
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 1518円
T23: 1件 1062円
T63: 1件 456円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I2

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2015	T23	small	2025-03-02	5
B2024	T23	medium	2025-03-03	6
B2029	T23	large	2025-03-04	1
B2036	T23	hall	2025-03-05	4
B2040	T39	medium	2025-03-09	7
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 5件 / 合計 4609円
T23: 4件 2810円
T39: 1件 1799円
数量割引の対象: 5件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I3

2件の記録を読ませたのに、1件しか読まれない。2行目の日付は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2043	T23	small	2025-07-01	7
B2052	T39	medium	2025/07/02	3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "bad_date"}]]
```

期待（報告者）: 2件とも records に入る

## I4

数量割引が、月が変わっても続いている。T23 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2058	T23	small	2025-04-02	8
B2061	T23	medium	2025-04-05	7
B2065	T23	large	2025-04-08	2
B2068	T23	small	2025-05-06	5
```

呼び出し: `[(l['booking_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["B2058", "2025-04-02", false], ["B2061", "2025-04-05", false], ["B2065", "2025-04-08", true], ["B2068", "2025-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I5

load_records が、正しい行を duplicate_id にしている。同じ booking_id の前の行は無効な行なのに。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2075	T23	small	2025-06-02	7
B2069	T23	medium	2025-06-03	two
B2069	T39	large	2025-06-07	3
B2083	T63	hall	2025-06-08	8
```

呼び出し: `load_records(text)['invalid']`

結果:
```
[{"line": 3, "reason": "bad_units"}, {"line": 4, "reason": "duplicate_id"}]
```

期待（報告者）: 数字でない量の行だけが無効になること
