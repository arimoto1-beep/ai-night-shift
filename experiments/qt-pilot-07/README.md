# 予備実験 QT-P07　分解時の要件と責任範囲の分離

計画・仮説・評価方法・上限・承認の記録は [実験計画](../../docs/research/QUICK_THINKING_PILOT_07_PLAN.md) を参照する。QT-P05 のフォルダ（タグ `research/qt-pilot-05`）を複製して使った。QT-P05 のフォルダは変更しない。Python の外部パッケージは不要。コマンドはこのフォルダで実行する。

| 方式 | 内容 |
| --- | --- |
| CT（基準） | QT-P05 の CT と同じ（指示が同一であることを試験で確かめる）。親の要件IDをすべて子作業に割り当て、要件の原文を渡す |
| CR（責任範囲の分離） | 子作業を入力・出力・変換目的・完了条件で定義させる。親の要件IDを、子作業・統合の段階・共通の制約に振り分けさせ、すべてがどれかに入っていることを Python が検査する。子作業の検証は完了条件・出力・共通の制約の範囲で行い、先行作業の値は正しいものとして扱う。統合と根の検証は現行と同じ |

| ファイル | 内容 |
| --- | --- |
| stage0.py | 段階0：QT-P03〜QT-P05 の生ログから、要件の割り当て方の集計と、検証の不合格の抜き出し・分類の集計（モデルの呼び出しなし） |
| stage0_labels.json | 段階0の分類（開発AIが原文と参照値で判定。A 要件の範囲の不一致、B 責任範囲外の確認、C 出力の境界のあいまいさ、D その他） |
| stage0.json | 段階0の集計（数値だけ） |
| methods.py | CT（QT-P05 と同じ）と CR の判断・実行・検証・統合の指示、要件の振り分けの検査 |
| evaluate.py | 採点（QT-P05 と同じ）と、QT-P07 の評価項目・観点・改善とみなす条件（`qt_p07`）。規則は実行前に固定 |
| run.py | CT・CR × 4回の実行、上限、記録（QT-P05 と同じ証跡）、集計 |
| design.py・tasks.json | 題材 F1-L4-compare（QT-P02〜QT-P05 と同一） |
| manual_labels.json | 段階1の開発AIの判定（不合格の正誤と分類、分割ごとの意味的な充足・重複の必要性・完了条件の一致） |
| pilot-results.json | 段階1の集計（summary.json の写し） |

## モデルを呼ばずに確認する

```powershell
python -B -m unittest test_pilot -v     # 試験（CT の指示が QT-P05 と同一、CR の追加文に題材の語がない、振り分けの検査、模擬モデルでの通し試験、段階0の分類が全件そろっていること）
python -B stage0.py summary             # 段階0の集計（stage0.json を書き出す）
python -B run.py dry-run                # 模擬モデルで段階1を通し、採点・集計する
python -B run.py preflight              # 固定イメージ、CLI の版、認証方式を確認する
```

## 実機実行（人間の承認後のみ。2026-12-11 承認済み）

実験条件をコミットしてから行う。未コミットの変更があると起動しない。

```powershell
python -B run.py live --allow-usage-credits-for-qt-p07 --approved   # CT・CR × 4回（計8実行）
```

## 結果

生ログはリポジトリ直下の `results/qt-pilot-07/<日時>/`（Git 管理外）に保存される。`summary.json` の `qt_p07` に、実行ごと・方式ごとの評価項目と観点の材料、改善とみなす条件の判定が入る。

検証の不合格のうち自動で正誤を決められないものと、分割ごとの意味的な充足・重複の必要性・完了条件の一致は、開発AIが原文と参照値で判定して `manual_labels.json` に記録し、`python -B run.py summarize <結果フォルダ>` で再集計する。記録がそろうまで、改善の判定は `null` になる。

2026-12-11 の段階1の結果は [結果](../../docs/research/QUICK_THINKING_PILOT_07_RESULTS.md) にまとめた。[pilot-results.json](pilot-results.json) は `results/qt-pilot-07/20261211-204351/summary.json` の写し、[manual_labels.json](manual_labels.json) は開発AIの判定（不合格13件、分割27回）である。
