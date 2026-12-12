# gearfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1930	S47	camera	2026-06-02	5
G1924	S47	light	2026-06-03	two
G1924	S70	audio	2026-06-07	3
G1935	S29	stand	2026-06-08	4
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 1733円
S29: 1件 748円
S47: 1件 985円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I2

2件の記録を読ませたのに、1件しか読まれない。2行目の日付は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1938	S47	camera	2026-07-01	6
G1941	S70	light	2026/07/02	3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "bad_date"}]]
```

期待（報告者）: 2件とも records に入る

## I3

数量割引が、月が変わっても続いている。S47 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1947	S47	camera	2026-04-02	2
G1949	S47	light	2026-04-05	3
G1952	S47	audio	2026-04-08	9
G1957	S47	stand	2026-04-11	8
G1962	S47	camera	2026-05-06	6
```

呼び出し: `[(l['rental_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["G1947", "2026-04-02", false], ["G1949", "2026-04-05", false], ["G1952", "2026-04-08", false], ["G1957", "2026-04-11", true], ["G1962", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I4

load_records が、正しい行を duplicate_id にしている。同じ rental_id の前の行は無効な行なのに。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1965	S47	camera	2026-06-02	3
G1964	S47	light	2026-06-03	two
G1964	S70	audio	2026-06-07	3
G1974	S29	stand	2026-06-08	5
```

呼び出し: `load_records(text)['invalid']`

結果:
```
[{"line": 3, "reason": "bad_units"}, {"line": 4, "reason": "duplicate_id"}]
```

期待（報告者）: 数字でない量の行だけが無効になること

## I5

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1983	S47	camera	2026-03-02	1
G1984	S47	light	2026-03-03	4
G1987	S47	audio	2026-03-04	7
G1988	S47	stand	2026-03-05	2
G1990	S47	camera	2026-03-06	4
G1995	S70	light	2026-03-09	9
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 6件 / 合計 3042円
S47: 5件 2070円
S70: 1件 972円
数量割引の対象: 6件
無効な行: 0件
```

期待（報告者）: volume が true の行の数
