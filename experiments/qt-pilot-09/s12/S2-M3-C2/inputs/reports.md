# roomfee への報告

利用者から届いた報告です。報告の id は届いた順です。

## I1

端数処理の設定 round_to に 0 を指定したら、bill が止まった。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2858	T61	small	2026-02-03	5
B2863	T28	medium	2026-02-09	6
```

呼び出し: `bill(text, {'round_to': 0})`

結果:
```
ZeroDivisionError: division by zero
```

期待（報告者）: 仕様どおりの扱い（設定の誤りなら、その誤りが分かるように知らせること）

## I2

2件の記録を読ませたのに、1件しか読まれない。2行目は正しく書いたはず。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2869	T61	small	2026-07-01	2
B2877 T28 medium 2026-07-02 3
```

呼び出し: `[len(load_records(text)['records']), load_records(text)['invalid']]`

結果:
```
[1, [{"line": 3, "reason": "column_count"}]]
```

期待（報告者）: 2件とも records に入る

## I3

請求書の件数が、入力の正しい行の数より少ない。4行のうち、数字でない量の1行だけが無効のはず。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2895	T61	small	2026-06-02	6
B2886	T61	medium	2026-06-03	two
B2886	T28	large	2026-06-07	3
B2901	T33	hall	2026-06-08	5
```

呼び出し: `render_invoice(bill(text))`

結果:
```
請求書: 2件 / 合計 1809円
T33: 1件 975円
T61: 1件 834円
無効な行: 2件
```

期待（報告者）: 正しい3行が請求書に数えられること

## I4

validate_config で設定を事前に確かめたが、round_to が 0 の設定でも誤りがないと言われた。


呼び出し: `validate_config({'round_to': 0, 'minimum_charge': 100})`

結果:
```
[]
```

期待（報告者）: round_to の誤りが分かること

## I5

無料分と上限を両方指定すると、料金が安すぎる。slots が7、free_units が2なので、上限より安い 単価×5 になるはず。

rec = {"booking_id": "B2903", "team": "T61", "room": "medium", "date": "2026-02-27", "slots": 7}

呼び出し: `compute_fee(rec, {'free_units': 2, 'cap': 384})`

結果:
```
236
```

期待（報告者）: 上限より安い 単価×5 の料金

## I6

会員区分 partner の割引をつけると、料金が仕様の計算と合わない。

rec = {"booking_id": "B2925", "team": "T28", "room": "hall", "date": "2026-02-06", "slots": 5, "tier": "partner"}

呼び出し: `compute_fee(rec, {'free_units': 1, 'cap': 663, 'tier_discounts': {'partner': 27}})`

結果:
```
342
```

期待（報告者）: 483

## I7

T61 は partner の会員なのに、tier_discounts を指定しても割引されない。入力のファイルは今までの5列の形式のまま。

入力（text。タブ区切り。行の終わりは改行）:
```
booking_id	team	room	date	slots
B2932	T61	small	2026-05-02	4
B2939	T28	medium	2026-05-04	3
```

呼び出し: `[l['fee'] for l in bill(text, {'tier_discounts': {'member': 10, 'partner': 20}})['lines']]`

結果:
```
[556, 222]
```

期待（報告者）: T61 の行に partner の割引（20%）がついた値
