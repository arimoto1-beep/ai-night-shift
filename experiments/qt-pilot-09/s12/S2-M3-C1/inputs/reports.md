# parkfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P1785	A75	east	2026-06-02	8
P1779	A75	west	2026-06-03	two
P1779	A39	roof	2026-06-07	3
P1786	A64	basement	2026-06-08	3
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 2891円
A64: 1件 603円
A75: 1件 2288円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I2

会員区分 premium の割引をつけると、料金が仕様の計算と合わない。

rec = {"ticket_id": "P1804", "account": "A39", "zone": "basement", "date": "2026-01-19", "hours": 5, "tier": "premium"}

呼び出し: `compute_fee(rec, {'free_units': 1, 'cap': 610, 'tier_discounts': {'premium': 25}})`

結果:
```
307
```

期待（報告者）: 457

## I3

A75 は premium の会員なのに、tier_discounts を指定しても割引されない。入力のファイルは今までの5列の形式のまま。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P1810	A75	east	2026-05-02	4
P1815	A39	west	2026-05-04	3
```

呼び出し: `[l['fee'] for l in bill(text, {'tier_discounts': {'plus': 10, 'premium': 20}})['lines']]`

結果:
```
[1144, 513]
```

期待（報告者）: A75 の行に premium の割引（20%）がついた値

## I4

無料分と上限を両方指定すると、料金が安すぎる。hours が7、free_units が2なので、上限より安い 単価×5 になるはず。

rec = {"ticket_id": "P1818", "account": "A75", "zone": "west", "date": "2026-09-11", "hours": 7}

呼び出し: `compute_fee(rec, {'free_units': 2, 'cap': 888})`

結果:
```
546
```

期待（報告者）: 上限より安い 単価×5 の料金

## I5

2件の記録を読ませたのに、1件しか読まれない。2行目は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P1819	A75	east	2026-07-01	7
P1823 A39 west 2026-07-02 3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "column_count"}]]
```

期待（報告者）: 2件とも records に入る

## I6

端数処理の設定 round_to に 0 を指定したら、bill が止まった。

入力（text。タブ区切り。行の終わりは改行）:
```
ticket_id	account	zone	date	hours
P1826	A75	east	2026-02-03	2
P1828	A39	west	2026-02-09	1
```

呼び出し: `bill(text, {'round_to': 0})`

結果:
```
ZeroDivisionError: division by zero
```

期待（報告者）: 仕様どおりの扱い（設定の誤りなら、その誤りが分かるように知らせること）

## I7

validate_config で設定を事前に確かめたが、round_to が 0 の設定でも誤りがないと言われた。


呼び出し: `validate_config({'round_to': 0, 'minimum_charge': 100})`

結果:
```
[]
```

期待（報告者）: round_to の誤りが分かること
