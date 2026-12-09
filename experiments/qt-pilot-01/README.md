# 予備実験 QT-P01　クイック思考の3方式比較

計画・仮説・評価方法・上限は [実験計画](../../docs/research/QUICK_THINKING_PILOT_01.md) を参照する。Python の外部パッケージは不要。コマンドはこのフォルダで実行する。

## モデルを呼ばずに確認する

```powershell
python -B design.py                     # 題材・正解を再計算して tasks.json を書き出す
python -B -m unittest test_pilot -v     # 試験
python -B run.py dry-run                # 模擬モデルで12実行を通し、採点・集計する
python -B run.py preflight              # 固定イメージ、CLI の版、認証方式を確認する
```

`dry-run` と `preflight` は Haiku を呼ばない。`preflight` は AI実験室の固定 Docker イメージと分離認証 volume で `claude --version` と `claude auth status` だけを実行する。

## 実機実行（人間の承認後のみ）

1. 実験条件をコミットする。未コミットの変更があると起動しない。
2. 本人が Claude の **Settings → Usage** で Usage credits が無効であることを確認する。
3. 次を実行する。サブスクリプションの利用枠を消費する。

```powershell
python -B run.py live --usage-credits-off --approved
```

人間が当該実験に限り追加利用を許可した場合は `--usage-credits-off` の代わりに `--allow-usage-credits-for-qt-p01` を使う（QT-P01 では 2026-12-09 に許可済み）。追加利用中の呼び出しは件数と API 換算額を別に記録する。実際の追加課金額は CLI の記録から算出できないため、本人が Settings → Usage で確認する。

生ログはリポジトリ直下の `results/qt-pilot-01/<日時>/`（Git 管理外）に保存され、終了時に `summary.json` と集計表を出力する。人間の作業時間は同じフォルダの `human_time.json` に手で記録する。再集計は `python -B run.py summarize <結果フォルダ>`。
