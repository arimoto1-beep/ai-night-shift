# QT-P10 の実験の資材

計画は [QUICK_THINKING_PILOT_10_PLAN.md](../../docs/research/QUICK_THINKING_PILOT_10_PLAN.md)。題材は K1「家計簿の明細の取り込みと集計の CLI」で、AF・SF・CRF の3条件を各1回実行する。

## ファイル

| ファイル | 役割 |
| --- | --- |
| `filemethod.py` | 3条件の進め方（AF：1つの会話、CRF：AI が工程を動的に分ける、SF：固定の工程の計画を与える）。QT-P09 の同名のファイルを写して変えた。変更点は先頭の説明 |
| `run.py` | 実行の入口。上限・停止の判定、費用の計算（10万トークンを超える応答の割増を含む）、記録、集計 |
| `sandbox.py` | 生成されたコードと試験を、隔離したコンテナで実行する（実行時間の上限300秒） |
| `k1.py` | 題材 K1 の読み込み、採点（隠しテストと R15〜R20 の機械的な検査）、SF の固定の計画（`sf_plan()`）、題材の自己検査 |
| `k1/` | 題材。依頼、要件、入力（外部仕様・設定の例・明細の例）、参照解、隠しテスト、誤りを入れた版。作り方は [k1/TASK_NOTES.md](k1/TASK_NOTES.md) |
| `test_p10.py` | 実験の仕組みの単体テスト（モデルを呼ばない） |

**SF はスターターキットそのものではない。** キットの工程の並びを、固定の計画として再現した比較の条件である（違いは `k1.sf_plan()` の説明と計画書 §13.2）。キットのコードは写していない。

## 使い方（PowerShell または Git Bash、このフォルダで）

```
python -B k1.py                                   # 題材の自己検査。k1/check.json を書く
python -B -m pytest test_p10.py --basetemp <一時フォルダ>
python -B run.py dry-run --out <フォルダ>          # モデルを呼ばない模擬の実行
python -B run.py preflight --approved --out <フォルダ>
python -B run.py live --approved --out <同じフォルダ>      # 止まっても、同じフォルダで起動し直すと続きから進む
python -B run.py traversal-check --approved --out <同じフォルダ>  # .. を含むパスでの外への到達の確認（1回の呼び出し）
python -B run.py summarize <同じフォルダ>
python -B run.py regrade <同じフォルダ> K1-AF ...  # 指定した実行の採点だけやり直す
```

`--approved` のない実呼び出しは拒否する。結果は `results/qt-pilot-10/` に置く（会話の記録は実行ごとの使い捨てのボリュームにあり、残すのは集計した記録だけ）。
