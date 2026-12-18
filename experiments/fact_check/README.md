# 機械で確認できる事実：設計案の技術検証（2026-12-18）

[設計案](../../docs/design/MACHINE_FACT_CHECK.md) の根拠にした検証のスクリプト。Fake・AI 0 回。毎回、一時フォルダに作業領域を作る（本体のデータには触れない）。

- `PYTHONUTF8=1 python experiments/fact_check/fact_probe.py [結果.md]`：V1〜V8（いまの本文に機械の事実の表示がないこと／検査の指定なしで言える事実／宣言の形の検査／検査の指定の安全／確認 AI に渡す形と増える量／確かめた後の変化の検出／外部 AI の成果物への応用／分からないこと）。27 項目。終了コード 0＝すべて期待どおり。

スクリプトの中の `facts`・`evaluate`・`judge`・`fact_block` は、設計を確かめるための試作で、製品の実装ではない。製品のコード（`code.report`・`workspace`・`run.VERIFY_RULES`）は、読むだけ。何も実行しない（Python のファイルは `ast.parse` で構文を見るだけ）。

この検証で分からないこと：事実を渡すと、実 AI の確認の判定の揺れが実際に減るか（実 AI の試験が要る）。
