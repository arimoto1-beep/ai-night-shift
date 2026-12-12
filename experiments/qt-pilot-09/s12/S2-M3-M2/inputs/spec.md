# storefee の仕様

## 1. 全体
パッケージ storefee は倉庫の保管料を計算する。from storefee import load_records, compute_fee, bill, render_invoice, validate_config で5つの公開関数を使える。Python 3.12 の標準ライブラリだけを使う。

## 2. 入力の形式
入力は文字列で、各行はタブで区切る。空白だけの行と、空白を除いた先頭が「#」の行は読み飛ばす（見出し行の前でも後でも）。読み飛ばさない最初の行を見出し行とし、タブで分けて前後の空白を除いた列名が lot_id, client, shelf, date, pallet_days の順（5列）、またはその末尾に tier を加えた6列のどちらにも一致しない場合（見出し行がない場合を含む）は ValueError を送出する。

## 3. 無効な行
見出し行より後の各行をタブで分け、各値の前後の空白を除き、次の順に調べる。最初に当てはまった理由で、invalid に {"line": 行番号, "reason": 理由} を加え、records には入れない。行番号は入力の物理的な行番号（1から数え、読み飛ばした行も数える）。1. column_count: 値の数が見出し行の列の数と違う。2. duplicate_id: lot_id が空、またはそれより前の有効な行の lot_id と同じ（無効な行の lot_id とは比べない）。3. empty_customer: client が空。4. bad_category: shelf が料金表にない。5. bad_date: date が YYYY-MM-DD（数字 0〜9）の形の実在する日付でない。6. bad_units: pallet_days が数字 0〜9 だけでできた1以上の整数でない。7. bad_tier: tier の列があり、値が空でなく、standard、contract、anchor のどれでもない。

## 4. 読み込み
load_records(text) は {"records": [...], "invalid": [...]} を返す。records は有効な行を入力の順に並べたもので、各要素は {"lot_id": 文字列, "client": 文字列, "shelf": 文字列, "date": 文字列, "pallet_days": 整数}。tier の列がある入力では、各要素に "tier"（値が空なら "standard"）を加える。

## 5. 料金
料金表（shelf → 1パレット日あたりの単価）: dry: 107円、cold: 268円、frozen: 83円、bulk: 102円。config の rates（shelf → 単価）で上書きできる。compute_fee(record, config=None) は、記録1件の料金（円、整数）を返す。次の順に計算する。1. 対象の量を pallet_days とする。ただし free_units を引き、0 未満なら 0 とする。2. 単価 × 対象の量を料金とする。3. cap が None でなく、料金が cap より大きければ、料金を cap とする。4. 記録の tier（"tier" がない記録は "standard"）の割引率 p（tier_discounts になければ 0）で、料金を 料金 × (100 − p) を 100 で割った商（切り捨て）とする。

## 6. 請求
bill(text, config=None) は、config を検査し、load_records で読み、有効な記録ごとに入力の順で lines に {"lot_id", "client", "date", "fee"} を加える。fee は、compute_fee(record, config) の結果。その後、数量割引: 有効な記録を、client ごと・月（date の先頭7文字 YYYY-MM）ごとに、date の昇順、同じ date なら lot_id の昇順（文字列の比較）に数え、volume_from 件目以降の記録は、料金 × (100 − volume_percent) を 100 で割った商（切り捨て）とする。volume_percent が 0 なら当てはめない。その後、round_to の倍数に切り捨てる（料金を round_to で割った商 × round_to）とする。lines の各要素に "volume"（数量割引を当てはめたら true）を加える。customers は client ごとに1件、client の昇順（文字列の比較）で {"client", "count": 行の数, "total": fee の合計}。customers の各要素に "adjustment" を加える。fee の合計が minimum_charge より小さければ minimum_charge − 合計、そうでなければ 0 とし、total は fee の合計 + adjustment とする。invalid は load_records と同じ。stats は {"records": 有効な記録の数, "invalid": 無効な行の数, "customers": customers の数, "total": customers の total の合計}に "volume_lines"（volume が true の行の数）を加えたもの。結果は {"lines": [...], "customers": [...], "invalid": [...], "stats": {...}}。

## 7. 請求書
render_invoice(result) は bill の結果から請求書の文章を作る。1行目「請求書: N件 / 合計 T円」（N は stats の records、T は stats の total）、続いて customers の順に「client: C件 T円」（C は count、T は total）。adjustment が1以上なら、その行の末尾に「（最低料金の調整 A円を含む）」を加える（かっこは全角）。stats の volume_lines が1以上なら、その後に「数量割引の対象: K件」、最後に「無効な行: K件」（K は stats の invalid）。各行は \n で終わる。

## 8. 設定の検査
validate_config(config) は設定の誤りのコードのリストを返す（誤りがなければ空）。config が辞書でなければ ["config:not_dict"]。辞書なら、キーを config の順に調べ、知らないキーには "unknown_key:<キー>" を、条件を満たさないキーには "<キー>:invalid" を加える。整数は bool を含まない。キーと条件: rates: 辞書で、キーは料金表の shelf、値は1以上の整数。free_units: 0以上の整数。tier_discounts: 辞書で、キーは contract か anchor（standard は不可）、値は0以上100以下の整数。cap: None または1以上の整数。volume_from: 2以上の整数。volume_percent: 0以上100以下の整数。round_to: 1以上の整数。minimum_charge: 0以上の整数。

## 9. 設定の既定値
compute_fee と bill の config は None または辞書。validate_config の結果が空でなければ、そのコードを「, 」でつないだ文字列を内容とする ValueError を送出する。指定のないキーは既定値を使う: rates={}、free_units=0、tier_discounts={}、cap=None、volume_from=4、volume_percent=0、round_to=1、minimum_charge=0。
