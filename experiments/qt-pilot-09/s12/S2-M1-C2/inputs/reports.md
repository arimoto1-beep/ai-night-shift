# storefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

無料分より短い利用の料金が 0 円になる。短くても、最低1単位分の料金は請求するべきだと思う。

rec = {"lot_id": "S2278", "client": "C78", "shelf": "frozen", "date": "2026-01-25", "pallet_days": 2}

呼び出し: `compute_fee(rec, {'free_units': 3})`

結果:
```
0
```

期待（報告者）: 99（1単位分）

## I2

数量割引が、月が変わっても続いている。C67 の5月の最初の記録にも割引がついている。

入力（text。タブ区切り。行の終わりは改行）:
```
lot_id	client	shelf	date	pallet_days
S2284	C67	dry	2026-04-02	6
S2289	C67	cold	2026-04-05	5
S2293	C67	frozen	2026-04-08	5
S2298	C67	bulk	2026-04-11	8
S2301	C67	dry	2026-05-06	6
```

呼び出し: `[(l['lot_id'], l['date'], l['volume']) for l in bill(text, {'volume_percent': 20})['lines']]`

結果:
```
[["S2284", "2026-04-02", false], ["S2289", "2026-04-05", false], ["S2293", "2026-04-08", false], ["S2298", "2026-04-11", true], ["S2301", "2026-05-06", true]]
```

期待（報告者）: 月ごとに数え直されること

## I3

請求書の「数量割引の対象」の件数が、bill の結果で volume が true の行の数と合わない。

入力（text。タブ区切り。行の終わりは改行）:
```
lot_id	client	shelf	date	pallet_days
S2305	C67	dry	2026-03-02	3
S2311	C67	cold	2026-03-03	4
S2317	C67	frozen	2026-03-04	1
S2323	C67	bulk	2026-03-05	4
S2329	C67	dry	2026-03-06	4
S2335	C78	cold	2026-03-09	6
```

呼び出し: `render_invoice(bill(text, {'volume_percent': 15}))`

結果:
```
請求書: 6件 / 合計 4888円
C67: 5件 3472円
C78: 1件 1416円
数量割引の対象: 6件
無効な行: 0件
```

期待（報告者）: volume が true の行の数
