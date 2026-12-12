# latefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

2件の記録を読ませたのに、1件しか読まれない。2行目の日付は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L1484	M86	book	2026-07-01	5
L1485	M14	cd	2026/07/02	3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "bad_date"}]]
```

期待（報告者）: 2件とも records に入る

## I2

数量割引が、月が変わっても続いている。M86 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L1490	M86	book	2026-04-02	8
L1492	M86	cd	2026-04-05	5
L1499	M86	book	2026-05-06	3
```

呼び出し: `[(l['loan_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["L1490", "2026-04-02", false], ["L1492", "2026-04-05", true], ["L1499", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I3

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L1502	M86	book	2026-03-02	5
L1508	M86	cd	2026-03-03	9
L1514	M86	dvd	2026-03-04	4
L1517	M14	cd	2026-03-09	9
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 4件 / 合計 3205円
M14: 1件 1125円
M86: 3件 2080円
数量割引の対象: 4件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I4

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L1523	M86	book	2026-06-02	3
L1519	M86	cd	2026-06-03	two
L1519	M14	dvd	2026-06-07	3
L1524	M77	magazine	2026-06-08	4
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 736円
M77: 1件 208円
M86: 1件 528円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I5

load_records が、正しい行を duplicate_id にしている。同じ loan_id の前の行は無効な行なのに。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L1532	M86	book	2026-06-02	3
L1527	M86	cd	2026-06-03	two
L1527	M14	dvd	2026-06-07	3
L1537	M77	magazine	2026-06-08	1
```

呼び出し: `load_records(text)['invalid']`

結果:
```
[{"line": 3, "reason": "bad_units"}, {"line": 4, "reason": "duplicate_id"}]
```

期待（報告者）: 数字でない量の行だけが無効になること
