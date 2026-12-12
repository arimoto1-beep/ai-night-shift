# gearfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

端数処理の設定 round_to に 0 を指定したら、bill が止まった。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G3798	S45	camera	2025-02-03	4
G3806	S69	light	2025-02-09	6
```

呼び出し: `bill(text, {'round_to': 0})`

結果:
```
ZeroDivisionError: division by zero
```

期待（報告者）: 仕様どおりの扱い（設定の誤りなら、その誤りが分かるように知らせること）

## I2

無料分と上限を両方指定すると、料金が安すぎる。days が7、free_units が2なので、上限より安い 単価×5 になるはず。

rec = {"rental_id": "G3811", "studio": "S45", "gear": "light", "date": "2025-10-19", "days": 7}

呼び出し: `compute_fee(rec, {'free_units': 2, 'cap': 1154})`

結果:
```
718
```

期待（報告者）: 上限より安い 単価×5 の料金

## I3

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G3820	S45	camera	2025-06-02	1
G3818	S45	light	2025-06-03	two
G3818	S69	audio	2025-06-07	3
G3824	S98	stand	2025-06-08	4
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 505円
S45: 1件 77円
S98: 1件 428円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I4

2件の記録を読ませたのに、1件しか読まれない。2行目は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G3826	S45	camera	2025-07-01	9
G3828 S69 light 2025-07-02 3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "column_count"}]]
```

期待（報告者）: 2件とも records に入る

## I5

S45 は vip の会員なのに、tier_discounts を指定しても割引されない。入力のファイルは今までの5列の形式のまま。

入力（text。タブ区切り。行の終わりは改行）:
```
rental_id	studio	gear	date	days
G3837	S45	camera	2025-05-02	4
G3846	S69	light	2025-05-04	3
```

呼び出し: `[l['fee'] for l in bill(text, {'tier_discounts': {'regular': 10, 'vip': 20}})['lines']]`

結果:
```
[308, 654]
```

期待（報告者）: S45 の行に vip の割引（20%）がついた値

## I6

会員区分 vip の割引をつけると、料金が仕様の計算と合わない。

rec = {"rental_id": "G3857", "studio": "S69", "gear": "stand", "date": "2025-02-20", "days": 9, "tier": "vip"}

呼び出し: `compute_fee(rec, {'free_units': 1, 'cap': 841, 'tier_discounts': {'vip': 15}})`

結果:
```
624
```

期待（報告者）: 714

## I7

validate_config で設定を事前に確かめたが、round_to が 0 の設定でも誤りがないと言われた。


呼び出し: `validate_config({'round_to': 0, 'minimum_charge': 100})`

結果:
```
[]
```

期待（報告者）: round_to の誤りが分かること
