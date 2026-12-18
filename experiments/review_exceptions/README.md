# 例外中心の確認：検証のスクリプト（2026-12-18）

[例外中心の確認](../../docs/product/REVIEW_EXCEPTIONS.md) の検証に使ったスクリプトの保存。Fake・AI 0 回。毎回、一時フォルダに新しい試験データを作る（本体のデータには触れない）。リポジトリの直下で実行する。

- `PYTHONUTF8=1 python experiments/review_exceptions/detect_eval.py [出力.md]`：欠陥を埋め込んだ報告書・試験記録 85 通りで、見逃しと過剰検出を数える。語の有無による判定との比較つき。結果は [RESULT.md](RESULT.md)
- `PYTHONUTF8=1 python experiments/review_exceptions/real_reports.py`：実際の報告書（`D:\work\ans-delegation\T017`・`T013`。読み取りのみ・複製して使う）を機械の照合にかける
- `PYTHONUTF8=1 python experiments/review_exceptions/v5_recheck.py`：報告書と試験記録の食い違い（調査文書の V5）の、修正後の再確認
- 並列実行の衝突（V4）の再確認は `python experiments/human_time_minimization/v4b.py .`
- `PYTHONUTF8=1 python experiments/review_exceptions/new_format_samples.py [出力.md]`：T013・T017 の実際の報告書と証跡（読み取りのみ）から、新しい形の試験用サンプル（`samples/`）を作り、以前の形と比べる。結果は [COMPARISON.md](COMPARISON.md)。サンプルは試験用で、正式な報告書ではない
- `PYTHONUTF8=1 python experiments/review_exceptions/same_data_parallel.py`：同じデータの場所で、別々の仕事を同時に実行したときの現状（全体のロックで順番待ち・長い実行の最中は失敗）

確定の後に足したもの（2026-12-18）：

- `PYTHONUTF8=1 python experiments/review_exceptions/external_ai_trial_prep.py <新しく作るフォルダ>`：外部 AI が新しい形の依頼書を守れるかの試験の準備（試験データ・製品の文面の依頼書・空の作業場所）。AI 0 回。外部 AI は起動しない
- `PYTHONUTF8=1 python experiments/review_exceptions/format_compliance.py <報告書> --criteria <条件の数> [--test-log <試験記録>] [--trap C4]`：返ってきた報告書と試験記録が形を守っているかの採点（F1〜F8）。設計は [最小限の試験の設計](../../docs/product/NEW_FORMAT_EXTERNAL_AI_TEST.md)
- `samples/*.log` は Git で管理していない。作り直し方は [samples/README.md](samples/README.md)
- 同じデータの場所での並列実行の設計案の技術検証は `experiments/same_data_parallel/`
