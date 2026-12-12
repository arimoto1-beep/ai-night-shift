# cyclefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R2404	U87	city	2025-06-02	9
R2395	U87	electric	2025-06-03	two
R2395	U85	cargo	2025-06-07	3
R2410	U12	kids	2025-06-08	4
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 1735円
U12: 1件 628円
U87: 1件 1107円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I2

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R2419	U87	city	2025-03-02	8
R2427	U87	electric	2025-03-03	2
R2431	U87	cargo	2025-03-04	7
R2438	U87	kids	2025-03-05	8
R2446	U85	electric	2025-03-09	8
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 5件 / 合計 5809円
U85: 1件 2288円
U87: 4件 3521円
数量割引の対象: 5件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I3

load_records が、正しい行を duplicate_id にしている。同じ ride_id の前の行は無効な行なのに。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R2455	U87	city	2025-06-02	7
R2447	U87	electric	2025-06-03	two
R2447	U85	cargo	2025-06-07	3
R2463	U12	kids	2025-06-08	9
```

呼び出し: `load_records(text)['invalid']`

結果:
```
[{"line": 3, "reason": "bad_units"}, {"line": 4, "reason": "duplicate_id"}]
```

期待（報告者）: 数字でない量の行だけが無効になること

## I4

数量割引が、月が変わっても続いている。U87 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R2469	U87	city	2025-04-02	3
R2474	U87	electric	2025-04-05	3
R2477	U87	cargo	2025-04-08	7
R2481	U87	city	2025-05-06	7
```

呼び出し: `[(l['ride_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["R2469", "2025-04-02", false], ["R2474", "2025-04-05", false], ["R2477", "2025-04-08", true], ["R2481", "2025-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I5

2件の記録を読ませたのに、1件しか読まれない。2行目の日付は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R2488	U87	city	2025-07-01	6
R2492	U85	electric	2025/07/02	3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "bad_date"}]]
```

期待（報告者）: 2件とも records に入る
