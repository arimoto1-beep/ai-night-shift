# 予備実験 QT-P02　難易度確認と、入力不足を親に要求する経路の比較

計画・仮説・評価方法・上限は [実験計画](../../docs/research/QUICK_THINKING_PILOT_02_PLAN.md) を参照する。QT-P01 の実装（タグ `research/qt-pilot-01`）を複製して変更した。Python の外部パッケージは不要。コマンドはこのフォルダで実行する。

## モデルを呼ばずに確認する

```powershell
python -B design.py                     # 全16題材を生成し、正解・参照解を確認して tasks.json を書き出す
python -B -m unittest test_pilot -v     # 試験
python -B run.py dry-run                # 模擬モデルで段階1・選定・段階2を通し、採点・集計する
python -B run.py preflight              # 固定イメージ、CLI の版、認証方式を確認する
```

## 実機実行（人間の承認後のみ）

1. 実験条件をコミットする。未コミットの変更があると起動しない。
2. 次を実行する。段階1（A のみの難易度確認）、事前に固定した基準による水準の選定、段階2（A・C0・C1 の比較）を続けて行う。

```powershell
python -B run.py live --allow-usage-credits-for-qt-p02 --approved
```

`--allow-usage-credits-for-qt-p02` は、人間が QT-P02 に限り追加利用を許可したことを示す（2026-12-09 に許可済み）。Usage credits を無効にして実行する場合は `--usage-credits-off` を使う。

生ログはリポジトリ直下の `results/qt-pilot-02/<日時>/`（Git 管理外）に、段階ごとのフォルダ（`screen/`・`compare/`）で保存される。選定の結果は `progress.json` の `selection` に記録される。終了時に `summary.json`（採点、入力不足の指標、中間成果物の評価、最終統合担当の行動）と集計表を出力する。人間の作業時間は同じフォルダの `human_time.json` に手で記録する。再集計は `python -B run.py summarize <結果フォルダ>`。
