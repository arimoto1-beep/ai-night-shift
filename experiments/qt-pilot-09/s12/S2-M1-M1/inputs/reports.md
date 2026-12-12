# gearfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1471	S81	camera	2026-03-02	1
G1480	S81	light	2026-03-03	2
G1486	S81	audio	2026-03-04	1
G1490	S81	stand	2026-03-05	7
G1496	S64	light	2026-03-09	3
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 5件 / 合計 2069円
S64: 1件 282円
S81: 4件 1787円
数量割引の対象: 5件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I2

無料分より短い利用の料金が 0 円になる。短くても、最低1単位分の料金は請求するべきだと思う。

rec = {"rental_id": "G1498", "studio": "S64", "gear": "audio", "date": "2026-04-16", "days": 2}

呼び出し: `compute_fee(rec, {'free_units': 3})`

結果:
```
0
```

期待（報告者）: 149（1単位分）

## I3

数量割引が、月が変わっても続いている。S81 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G1500	S81	camera	2026-04-02	8
G1503	S81	light	2026-04-05	5
G1510	S81	audio	2026-04-08	9
G1516	S81	camera	2026-05-06	7
```

呼び出し: `[(l['rental_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["G1500", "2026-04-02", false], ["G1503", "2026-04-05", false], ["G1510", "2026-04-08", true], ["G1516", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること
