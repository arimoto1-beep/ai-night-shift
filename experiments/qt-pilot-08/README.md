# 予備実験 QT-P08　仕事の種類をまたぐ汎用性

計画・仮説・評価方法・上限・承認の記録は [実験計画](../../docs/research/QUICK_THINKING_PILOT_08_PLAN.md) を参照する。方式のコードは QT-P07 のフォルダ（タグ `research/qt-pilot-07`）から複製した。QT-P07 のフォルダは変更しない。Python の外部パッケージは不要。コマンドはこのフォルダで実行する。

| 方式 | 内容 |
| --- | --- |
| A（通常の一括実行） | 題材の文書をそのまま1回で実行する。分解・検証・再実行なし |
| CT（従来の基本方式） | QT-P07 の CT。範囲分割の例だけを題材によらない例に置き換えた |
| CR（責任範囲の分離） | QT-P07 の CR。範囲分割の例だけを題材によらない例に置き換えた |

| 題材 | 仕事の種類 | 採点（機械的） |
| --- | --- | --- |
| T1 社内備品貸出システムの要求仕様の作成 | 要求分析・ドキュメント整備 | 依頼メモ45文の分類（要求26事項・対象外5・未決事項5・背景11）と、出典の文番号・数値の照合 |
| T2 配送料金の計算のテストケースの作成 | 品質管理 | 参照実装との期待値の照合と、規則を1つずつ壊した変異版23件の検出 |
| T3 会議室予約の検査・集計モジュールの開発 | 新規プログラム開発（T3a） | 隠しテスト36件を、隔離したコンテナで実行 |

| ファイル | 内容 |
| --- | --- |
| tasks.py・tasks.json | 3題材の文書・正解・採点。T2 の参照実装と変異版、T3 の参照実装と隠しテスト |
| methods.py | A・CT・CR（QT-P07 と同じ。範囲分割の例だけを置き換えた） |
| sandbox.py | T3 の採点用の隔離実行（ネットワークなし、読み取り専用、ファイルの接続なし、権限なし、資源と出力の上限） |
| sandbox_check.py・sandbox_check.json | 隔離実行の最小限の動作確認とその結果 |
| run.py | 27実行、上限、記録（QT-P07 と同じ証跡）、採点、集計 |
| evaluate.py | 評価項目と判定の規則（計画書 §6）。規則は実行前に固定 |
| test_pilot.py | 試験（方式の指示が QT-P07 と同一、採点、実行順と上限、隔離実行の確認結果） |
| manual_labels.json | 開発AIの判定（検証の不合格の正誤と分類 A〜D、分割ごとの意味的な充足）。機械的な採点とは別 |
| pilot-results.json | 公開用の集計（実機実行 `results/qt-pilot-08/20261211-225001/summary.json` の写し） |

## モデルを呼ばずに確認する

```powershell
python -B -m unittest test_pilot -v     # 試験
python -B tasks.py                      # 題材の生成（tasks.json を書き出す）
python -B sandbox_check.py              # 隔離実行の動作確認（sandbox_check.json を書き出す）
python -B run.py dry-run                # 模擬モデルで27実行を通し、採点・集計する
python -B run.py preflight              # 固定イメージ、CLI の版、認証方式を確認する
```

## 実機実行（人間の承認後のみ。2026-12-11 承認済み）

実験条件をコミットしてから行う。未コミットの変更があると起動しない。

```powershell
python -B run.py live --allow-usage-credits-for-qt-p08 --approved   # 3題材 × A・CT・CR × 3回（計27実行）
```

## 結果

生ログはリポジトリ直下の `results/qt-pilot-08/<日時>/`（Git 管理外）に保存される。各実行のフォルダの `grade.json` に採点の結果（T3 は隔離実行の結果）を保存し、再集計で再利用する。`summary.json` の `qt_p08` に、評価項目と判定の規則の結果が入る。

検証の不合格の正誤と分類、分割ごとの意味的な充足は、開発AIが原文と正解で判定して `manual_labels.json` に記録し、`python -B run.py summarize <結果フォルダ>` で再集計する。記録がそろうまで、CR の維持の判定は `null` になる。

実機実行（2026-12-11〜12）の結果は [QT-P08 の結果](../../docs/research/QUICK_THINKING_PILOT_08_RESULTS.md) にまとめた。
