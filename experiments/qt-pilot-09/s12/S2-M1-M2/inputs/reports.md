# latefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

数量割引が、月が変わっても続いている。M56 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L2150	M56	book	2026-04-02	7
L2152	M56	cd	2026-04-05	7
L2154	M56	book	2026-05-06	2
```

呼び出し: `[(l['loan_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["L2150", "2026-04-02", false], ["L2152", "2026-04-05", true], ["L2154", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I2

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
loan_id	member	media	date	days
L2162	M56	book	2026-03-02	6
L2171	M56	cd	2026-03-03	1
L2175	M56	dvd	2026-03-04	3
L2176	M38	cd	2026-03-09	7
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 4件 / 合計 1915円
M38: 1件 651円
M56: 3件 1264円
数量割引の対象: 4件
無効な行: 0件
```

期待（報告者）: volume が true の行の数

## I3

無料分より短い利用の料金が 0 円になる。短くても、最低1単位分の料金は請求するべきだと思う。

rec = {"loan_id": "L2179", "member": "M38", "media": "dvd", "date": "2026-02-01", "days": 2}

呼び出し: `compute_fee(rec, {'free_units': 3})`

結果:
```
0
```

期待（報告者）: 225（1単位分）
