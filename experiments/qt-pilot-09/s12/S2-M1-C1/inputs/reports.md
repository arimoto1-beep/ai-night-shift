# cyclefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

数量割引が、月が変わっても続いている。U32 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R3785	U32	city	2026-04-02	3
R3787	U32	electric	2026-04-05	8
R3795	U32	city	2026-05-06	4
```

呼び出し: `[(l['ride_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["R3785", "2026-04-02", false], ["R3787", "2026-04-05", true], ["R3795", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I2

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R3804	U32	city	2026-03-02	4
R3806	U32	electric	2026-03-03	3
R3807	U32	cargo	2026-03-04	4
R3810	U56	electric	2026-03-09	6
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 4件 / 合計 1135円
U32: 3件 925円
U56: 1件 210円
数量割引の対象: 4件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I3

無料分より短い利用の料金が 0 円になる。短くても、最低1単位分の料金は請求するべきだと思う。

rec = {"ride_id": "R3812", "rider": "U56", "bike": "cargo", "date": "2026-08-09", "blocks": 2}

呼び出し: `compute_fee(rec, {'free_units': 3})`

結果:
```
0
```

期待（報告者）: 32（1単位分）
