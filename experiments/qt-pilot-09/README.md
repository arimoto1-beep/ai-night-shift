# 予備実験 QT-P09　ファイル方式（CRF・AF）の小規模な試行

計画・評価・上限・承認の記録は [実験計画](../../docs/research/QUICK_THINKING_PILOT_09_PLAN.md)、方式の考え方は [ファイルを介した処理方式の検討](../../docs/research/QUICK_THINKING_FILE_BASED_METHOD.md) を参照する。CR の判断・検証の規則の文面と検査のコードは QT-P08 の methods.py（タグ `research/qt-pilot-08`）から写した（同一であることを test_pilot.py で確かめる）。QT-P08 のフォルダは変更しない。Python の外部パッケージは不要（試験の実行に pytest を使う）。コマンドはこのフォルダで実行する。

| 方式 | セッションの構成 |
| --- | --- |
| CRF（CR のファイル方式） | 工程（判断・実行・検証・修正・統合）ごとに新しいセッションを1つ起動し、決められたファイルを書いて終わる。指示は規則ファイルと作業指示ファイルのパスだけ。状態は作業フォルダの外の `runner/state.json` |
| AF（ファイル操作ありの直接実行） | 1つのセッションで依頼を読み、成果物を書く。runner が試験を実行し、失敗・0件なら結果のファイルを示して同じセッションを `--resume` で続ける（試験の実行は最大2回） |

| ファイル | 内容 |
| --- | --- |
| filemethod.py | CRF と AF の runner。作業フォルダ、規則ファイル、作業指示、工程の起動、変更範囲の検査と写しからの復元、計画の検査（ファイルの割り当て）、baseline と差し戻し、`state.json` からの再開 |
| u1.py・u1/ | 題材 U1（録画ファイルの重複候補の検出ツール）の L1・L2。依頼の作成と採点（隠しテスト、AI の試験の妥当性と変異の検出、説明書の確認） |
| sandbox.py | 試験の隔離実行（QT-P08 と同じ起動条件で pytest を実行する） |
| run.py | 実行・上限・記録・事前確認・再開の試験・集計 |
| test_pilot.py | 段階0の試験（モデルを呼ばない） |

## モデルを呼ばずに確認する

```powershell
python -B -m pytest -q -p no:cacheprovider --basetemp <一時フォルダ> test_pilot.py
python -B run.py dry-run --out <一時フォルダ>                                   # 模擬モデルで5実行を通す
python -B run.py dry-run --flags bad_plan,fail_once,return_once,stray,kill --out <一時フォルダ>  # 異常の模擬
```

## 実機実行（人間の承認後のみ。2026-12-12 承認済み）

```powershell
python -B run.py preflight --approved --out ..\..\results\qt-pilot-09\<日時>
python -B run.py live --approved --allow-usage-credits-for-qt-p09 --out ..\..\results\qt-pilot-09\<日時>
python -B run.py summarize ..\..\results\qt-pilot-09\<日時>
```

`live` は事前確認の合格（`preflight.json` の ok）と、実験条件のコミット済み（未コミットの変更なし）を確かめてから始める。結果フォルダは Git の管理外。

## 続き：分割規則の最小修正と題材 S1・S2 の難易度確認（2026-12-12 承認）

計画と承認の記録は [続きの計画](../../docs/research/QUICK_THINKING_PILOT_09_NEXT_PLAN.md)。段階1の結果を再現するときは、コミット `5ed27c4` の版を使う（filemethod.py はこの後に分割規則を直した）。

| ファイル | 内容 |
| --- | --- |
| filemethod.py | 分割規則の最小修正を加えた（現在の規則で分割できない場合の直接実行 `direct_unsplittable`、未解決の子作業の親への受け渡しと、未完了の判定）。runner の試験の実行は、題材のパッケージ名を `code_prefix` で受け取る |
| test_split_fix.py | 分割規則の最小修正の試験（模擬モデル） |
| s12gen.py・s12/ | 題材 S1・S2 の生成器と、生成した30題（系統 × 水準 × 難易度確認用2題・方式比較用3題）。生成規則は [s12/GENERATION_RULES.md](s12/GENERATION_RULES.md)、題材の確かめの結果は `s12/check.json` |
| s12.py | 題材 S1・S2 の依頼の作成と採点、題材の確かめ（`python -B s12.py`） |
| difficulty.py | 難易度確認（AF だけの24実行）の実行・集計・水準の選択。記録と安全の扱いは run.py を使い、上限と追加利用の禁止を加えた |
| test_difficulty.py | difficulty.py と題材の読み込みの試験（モデルを呼ばない） |

```powershell
python -B -m pytest -q -p no:cacheprovider --basetemp <一時フォルダ> test_pilot.py test_split_fix.py test_difficulty.py
python -B s12gen.py                                   # 題材を作り直す（決定的。差分が出ないこと）
python -B s12.py                                      # 題材の確かめ（隔離実行）
python -B difficulty.py dry-run --out <一時フォルダ>     # 模擬モデルで24実行を通す
python -B difficulty.py preflight --approved --out ..\..\results\qt-pilot-09-difficulty\<日時>
python -B difficulty.py live --approved --out ..\..\results\qt-pilot-09-difficulty\<日時>
python -B difficulty.py summarize ..\..\results\qt-pilot-09-difficulty\<日時>
```
