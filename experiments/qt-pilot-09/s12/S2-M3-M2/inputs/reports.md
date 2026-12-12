# storefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
lot_id	client	shelf	date	pallet_days
S2461	C12	dry	2026-06-02	5
S2455	C12	cold	2026-06-03	two
S2455	C57	frozen	2026-06-07	3
S2462	C74	bulk	2026-06-08	3
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 841円
C12: 1件 535円
C74: 1件 306円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I2

無料分と上限を両方指定すると、料金が安すぎる。pallet_days が7、free_units が2なので、上限より安い 単価×5 になるはず。

rec = {"lot_id": "S2466", "client": "C12", "shelf": "cold", "date": "2026-10-19", "pallet_days": 7}

呼び出し: `compute_fee(rec, {'free_units': 2, 'cap': 1524})`

結果:
```
988
```

期待（報告者）: 上限より安い 単価×5 の料金

## I3

端数処理の設定 round_to に 0 を指定したら、bill が止まった。

入力（text。タブ区切り。行の終わりは改行）:
```
lot_id	client	shelf	date	pallet_days
S2473	C12	dry	2026-02-03	4
S2474	C57	cold	2026-02-09	3
```

呼び出し: `bill(text, {'round_to': 0})`

結果:
```
ZeroDivisionError: division by zero
```

期待（報告者）: 仕様どおりの扱い（設定の誤りなら、その誤りが分かるように知らせること）

## I4

C12 は anchor の会員なのに、tier_discounts を指定しても割引されない。入力のファイルは今までの5列の形式のまま。

入力（text。タブ区切り。行の終わりは改行）:
```
lot_id	client	shelf	date	pallet_days
S2478	C12	dry	2026-05-02	4
S2486	C57	cold	2026-05-04	3
```

呼び出し: `[l['fee'] for l in bill(text, {'tier_discounts': {'contract': 10, 'anchor': 20}})['lines']]`

結果:
```
[428, 804]
```

期待（報告者）: C12 の行に anchor の割引（20%）がついた値

## I5

2件の記録を読ませたのに、1件しか読まれない。2行目は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
lot_id	client	shelf	date	pallet_days
S2492	C12	dry	2026-07-01	1
S2501 C57 cold 2026-07-02 3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "column_count"}]]
```

期待（報告者）: 2件とも records に入る

## I6

会員区分 anchor の割引をつけると、料金が仕様の計算と合わない。

rec = {"lot_id": "S2624", "client": "C57", "shelf": "bulk", "date": "2026-09-16", "pallet_days": 9, "tier": "anchor"}

呼び出し: `compute_fee(rec, {'free_units': 1, 'cap': 780, 'tier_discounts': {'anchor': 9}})`

結果:
```
617
```

期待（報告者）: 709

## I7

validate_config で設定を事前に確かめたが、round_to が 0 の設定でも誤りがないと言われた。


呼び出し: `validate_config({'round_to': 0, 'minimum_charge': 100})`

結果:
```
[]
```

期待（報告者）: round_to の誤りが分かること
