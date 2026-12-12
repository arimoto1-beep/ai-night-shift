# parkfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P3329	A66	east	2026-03-02	9
P3334	A66	west	2026-03-03	4
P3336	A66	roof	2026-03-04	9
P3342	A55	west	2026-03-09	9
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 4件 / 合計 5235円
A55: 1件 1503円
A66: 3件 3732円
数量割引の対象: 4件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I2

数量割引が、月が変わっても続いている。A66 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P3349	A66	east	2026-04-02	4
P3354	A66	west	2026-04-05	2
P3360	A66	east	2026-05-06	6
```

呼び出し: `[(l['ticket_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["P3349", "2026-04-02", false], ["P3354", "2026-04-05", true], ["P3360", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I3

無料分より短い利用の料金が 0 円になる。短くても、最低1単位分の料金は請求するべきだと思う。

rec = {"ticket_id": "P3365", "account": "A55", "zone": "roof", "date": "2026-04-19", "hours": 2}

呼び出し: `compute_fee(rec, {'free_units': 3})`

結果:
```
0
```

期待（報告者）: 182（1単位分）
