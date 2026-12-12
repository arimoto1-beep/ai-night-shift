# cyclefee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

会員区分 platinum の割引をつけると、料金が仕様の計算と合わない。

rec = {"ride_id": "R4066", "rider": "U52", "bike": "kids", "date": "2025-08-18", "blocks": 8, "tier": "platinum"}

呼び出し: `compute_fee(rec, {'free_units': 1, 'cap': 532, 'tier_discounts': {'platinum': 19}})`

結果:
```
363
```

期待（報告者）: 430

## I2

端数処理の設定 round_to に 0 を指定したら、bill が止まった。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R4075	U73	city	2025-02-03	3
R4076	U52	electric	2025-02-09	8
```

呼び出し: `bill(text, {'round_to': 0})`

結果:
```
ZeroDivisionError: division by zero
```

期待（報告者）: 仕様どおりの扱い（設定の誤りなら、その誤りが分かるように知らせること）

## I3

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R4086	U73	city	2025-06-02	4
R4079	U73	electric	2025-06-03	two
R4079	U52	cargo	2025-06-07	3
R4095	U20	kids	2025-06-08	3
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 592円
U20: 1件 252円
U73: 1件 340円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I4

U73 は platinum の会員なのに、tier_discounts を指定しても割引されない。入力のファイルは今までの5列の形式のまま。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R4100	U73	city	2025-05-02	4
R4108	U52	electric	2025-05-04	3
```

呼び出し: `[l['fee'] for l in bill(text, {'tier_discounts': {'bronze': 10, 'platinum': 20}})['lines']]`

結果:
```
[340, 855]
```

期待（報告者）: U73 の行に platinum の割引（20%）がついた値

## I5

2件の記録を読ませたのに、1件しか読まれない。2行目は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ride_id	rider	bike	date	blocks
R4117	U73	city	2025-07-01	8
R4120 U52 electric 2025-07-02 3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "column_count"}]]
```

期待（報告者）: 2件とも records に入る

## I6

無料分と上限を両方指定すると、料金が安すぎる。blocks が7、free_units が2なので、上限より安い 単価×5 になるはず。

rec = {"ride_id": "R4128", "rider": "U73", "bike": "electric", "date": "2025-11-24", "blocks": 7}

呼び出し: `compute_fee(rec, {'free_units': 2, 'cap': 1527})`

結果:
```
957
```

期待（報告者）: 上限より安い 単価×5 の料金

## I7

validate_config で設定を事前に確かめたが、round_to が 0 の設定でも誤りがないと言われた。


呼び出し: `validate_config({'round_to': 0, 'minimum_charge': 100})`

結果:
```
[]
```

期待（報告者）: round_to の誤りが分かること
