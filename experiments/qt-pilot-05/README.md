# 予備実験 QT-P05　effort の使い分け

計画・仮説・評価方法・上限・承認の記録は [実験計画](../../docs/research/QUICK_THINKING_PILOT_05_PLAN.md) を参照する。QT-P04 の実装（タグ `research/qt-pilot-04`）を複製して変更した。QT-P04 のフォルダは変更しない。Python の外部パッケージは不要。コマンドはこのフォルダで実行する。

| 条件 | 判断・判断の修復・検証・統合 | 実行（検証の指摘による再実行を含む） |
| --- | --- | --- |
| CT | medium | medium（QT-P04 の CT と同じ指示文） |
| CTL | medium | **low**（指示文と木の作り方は CT と同じ） |

| 段階 | 内容 | 呼び出し |
| --- | --- | --- |
| 1 | effort の適用の確認。QT-P04 の CT の実行の指示1件を low と medium で4回ずつ。不合格なら段階2・3に進まない | 8 |
| 2 | 同じ指示での対比較。QT-P04 の CT の実行の初回の指示30件を low と medium で1回ずつ | 60 |
| 3 | 本実験。CT・CTL × 3回（CT→CTL、CTL→CT、CT→CTL） | 最大360 |

段階1・2の指示は、Git 管理外の `results/qt-pilot-04/20261210-180012/` から読み、記録したハッシュと一致することを確かめる。

## モデルを呼ばずに確認する

```powershell
python -B design.py                     # F1-L4-compare を生成し、正解を確認して tasks.json を書き出す
python -B -m unittest test_pilot -v     # 試験（QT-P04 の題材・CT の指示文との同一性、役割ごとの effort を含む）
python -B run.py dry-run                # 模擬モデルで段階1〜3を通し、採点・集計する
python -B run.py preflight              # 固定イメージ、CLI の版、認証方式を確認する
```

## 実機実行（人間の承認後のみ。2026-12-11 承認済み）

実験条件をコミットしてから行う。未コミットの変更があると起動しない。

```powershell
python -B run.py live --allow-usage-credits-for-qt-p05 --approved   # 段階1→段階2→段階3
```

指示の受け渡し（標準入力）、Docker の制限、停止規則、5時間の利用枠の扱いは QT-P04 と同じ。実行環境が同じため、標準入力の事前確認は繰り返さない。

## effort の証跡

呼び出しごとに `call.json` に次を記録する。評価ではこれらを区別し、思考トークン数の差だけで設定の適用を断定しない（計画書 §16）。

- 指定値：`effort_requested`（条件と役割から決めた値）、`effort_argument`（CLI に渡した値）
- 送信状況：`per_turn_effort_active`（起動時のイベント）、`api_requests`（debug ログの `[API REQUEST]` の行数）
- 拒否による再送：`effort_rejected`（debug ログの `[effort] … rejected output_config.effort`。あれば全体を止める）、`per_turn_effort_changed`
- 思考トークン：`thinking_tokens`

debug ログは `--debug-file /dev/stderr` で取り出し、effort と API リクエストに関する行だけを各呼び出しの `debug_effort.txt` に保存する。ほかの debug の行は保存しない。

## 結果

生ログはリポジトリ直下の `results/qt-pilot-05/<日時>/`（Git 管理外）に保存される。`summary.json` に次の集計が入る。

- 段階1：呼び出しごとの effort・思考トークン・証跡と、合格条件の判定
- 段階2：指示ごとの low と medium の思考トークン・出力トークン・換算額・処理時間・中間成果物の採点（QT-P04 での元の成果物の採点を含む）
- 段階3：採点、木の形、役割別の effort の件数と証跡、実行したノードの検証の初回合格と再実行、役割別の換算額と思考トークン、総トークン数、中間成果物の評価、最終統合担当の行動

再集計は `python -B run.py summarize <結果フォルダ>` で行う。
