# 予備実験 QT-P03　分解の終了条件と、必要な入力だけの受け渡し

計画・仮説・評価方法・上限・承認の記録は [実験計画](../../docs/research/QUICK_THINKING_PILOT_03_PLAN.md) を参照する。QT-P02 の実装（タグ `research/qt-pilot-02`）を複製して変更した。QT-P02 のフォルダは変更しない。Python の外部パッケージは不要。コマンドはこのフォルダで実行する。

| 条件 | 終了条件 | 受け渡し |
| --- | --- | --- |
| A | — | — |
| C0 | QT-P02 の C0（parts・stages・volume） | 親の成果物をすべて引き継ぐ |
| CT | T（4つの質問と単純な規則） | すべて引き継ぐ |
| CP | QT-P02 の C0 | P（`input_ids` で選んだものだけ） |
| CTP | T | P |

## モデルを呼ばずに確認する

```powershell
python -B design.py                     # F1-L4-compare を生成し、正解を確認して tasks.json を書き出す
python -B -m unittest test_pilot -v     # 試験（QT-P02 の題材・C0 の指示文との同一性を含む）
python -B run.py dry-run                # 模擬モデルで10実行を通し、採点・集計する
python -B run.py preflight              # 固定イメージ、CLI の版、認証方式を確認する
```

## 実機実行（人間の承認後のみ。2026-12-10 承認済み）

実験条件をコミットしてから行う。未コミットの変更があると起動しない。

```powershell
python -B run.py stdin-check --allow-usage-credits-for-qt-p03 --approved   # 標準入力の最小限の試験（Haiku 2回）
python -B run.py live --allow-usage-credits-for-qt-p03 --approved          # 本実験（10実行）
```

指示は標準入力で `claude -p` に渡す（`docker run -i`）。そのほかの引数と Docker の制限は QT-P02 と同じ。5時間の利用枠の消費率が80%以上の呼び出しがあると、次の呼び出しの前に回復まで待つ。待機時間は処理時間と分けて記録される。

生ログはリポジトリ直下の `results/qt-pilot-03/<日時>/`（Git 管理外）に実行ごとのフォルダで保存される。`progress.json` に累計と待機の記録、終了時の `summary.json` に採点、木の形、4つの質問の回答、受け渡しの量、指示の文字数とトークン数（従来の24,000字の超過件数を含む）、中間成果物の評価、最終統合担当の行動が入る。再集計は `python -B run.py summarize <結果フォルダ>`。人間の作業時間は同じフォルダの `human_time.json` に手で記録する。
