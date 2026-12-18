# 同じデータ環境の中での並列実行：設計案の技術検証（2026-12-18）

[設計案](../../docs/design/SAME_DATA_PARALLEL.md) の根拠にした検証のスクリプト。Fake・AI 0 回。毎回、一時フォルダに新しい試験データを作る（本体のデータには触れない）。本体のコードは変えない。リポジトリの最上位で実行する。

- `PYTHONUTF8=1 python experiments/same_data_parallel/reserve_probe.py`：8 プロセスを同時に動かし、全体のロックを外したときに起きること（上限の超過・台帳の行の喪失・番号の重なり）と、設計案の部品（短いロックの中での「数える＋書く」・排他的作成の番号・仕事ごとの実行権）で防げることを確かめる。いまのロックの、取り合いの中での失敗も数える。1 回に 1〜2 分かかる

スクリプトの中の B・D・E・G は、設計を確かめるための試作で、製品の実装ではない。いまの実装での並列の現状（全体のロックで順番待ち・長い実行の最中は失敗）は `experiments/review_exceptions/same_data_parallel.py`。

追記（2026-12-18）：ブランチ `feature/parallel-foundation` で、ロックの修正と追記のロックを製品に入れた。このスクリプトを修正後のコードで実行すると、F（台帳の追記）は 800 行すべて残り、H（ロックの取り合い）の `PermissionError` は 0 回になる。A（`gate` と `intent` を別々に呼ぶ、以前の数え方）は、いまも上限を超える。製品は `Ledger.reserve`（B と同じ考え方）を使う。製品のコードに対する並行試験は `tests/test_parallel_foundation.py`。

追記 2（2026-12-18）：`PYTHONUTF8=1 python experiments/same_data_parallel/timing.py [仕事の数] [待ち秒] [結果.md]` は、段階 3（ブランチ `feature/parallel-runs`）の、1 つずつの実行と複数の同時実行の処理時間の比較。Fake の応答を、試験用の仕掛け（`tests/par_site`）で遅らせて測る。結果は [複数の仕事の同時実行（段階 3）](../../docs/product/PARALLEL_RUNS.md) §4.4。
