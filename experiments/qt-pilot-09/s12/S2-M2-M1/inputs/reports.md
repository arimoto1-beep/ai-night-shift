# parkfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

2件の記録を読ませたのに、1件しか読まれない。2行目の日付は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P2142	A36	east	2025-07-01	5
P2145	A13	west	2025/07/02	3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "bad_date"}]]
```

期待（報告者）: 2件とも records に入る

## I2

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P2148	A36	east	2025-03-02	5
P2157	A36	west	2025-03-03	8
P2158	A36	roof	2025-03-04	8
P2159	A13	west	2025-03-09	9
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 4件 / 合計 4787円
A13: 1件 2034円
A36: 3件 2753円
数量割引の対象: 4件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I3

数量割引が、月が変わっても続いている。A36 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P2163	A36	east	2025-04-02	9
P2167	A36	west	2025-04-05	1
P2169	A36	east	2025-05-06	1
```

呼び出し: `[(l['ticket_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["P2163", "2025-04-02", false], ["P2167", "2025-04-05", true], ["P2169", "2025-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I4

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P2173	A36	east	2025-06-02	4
P2170	A36	west	2025-06-03	two
P2170	A13	roof	2025-06-07	3
P2179	A29	basement	2025-06-08	2
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 870円
A29: 1件 326円
A36: 1件 544円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I5

load_records が、正しい行を duplicate_id にしている。同じ ticket_id の前の行は無効な行なのに。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P2191	A36	east	2025-06-02	7
P2184	A36	west	2025-06-03	two
P2184	A13	roof	2025-06-07	3
P2199	A29	basement	2025-06-08	6
```

呼び出し: `load_records(text)['invalid']`

結果:
```
[{"line": 3, "reason": "bad_units"}, {"line": 4, "reason": "duplicate_id"}]
```

期待（報告者）: 数字でない量の行だけが無効になること
