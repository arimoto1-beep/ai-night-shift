# QT-P11 の実験の資材（準備中）

QT-P10 の runner（[experiments/qt-pilot-10](../qt-pilot-10/README.md)）を写し、人間が 2026-12-13 に承認した「モデルを呼ばない最小限の修正」を加えたもの。QT-P10 のコードと結果フォルダは変えていない。

- **最終検証は、まだ入れていない。** 実装方針と予備実験の計画案は [QT-P11 計画案](../../docs/research/QUICK_THINKING_PILOT_11_PLAN.md)。本実装・モデルの呼び出し・実機の実験は、承認されるまで行わない。
- **実機の実行（事前確認を含む）は、runner が断る**（`run.py` の `LIVE_APPROVED = False`）。
- 題材 K1 は QT-P10 と同じもので、`../qt-pilot-10/k1/` を読むだけで、写していない。書き込みもしない。

## 修正の内容（2026-12-13、[QT-P10 の確認 §5](../../docs/research/QUICK_THINKING_PILOT_10_REVIEW.md)）

| 修正 | 場所 |
| --- | --- |
| 判断の作業指示に、`requirement_ids`・`integration`・`common` に書ける要件の ID（人間の要件）を示す。形式の修復の指示にも、書ける ID と、AI が作った ID（REQ- など）の書き場所（goal・output・done_when）を示す（F1） | `filemethod.py`：`render_instruction`、`CRF.decide`、判断の規則 |
| 子作業の goal・output・done_when にある AI が作った ID を Python が抜き出し、計画の記録（`derived_ids`）と `process.md` に残す（人間の要件との対応） | `filemethod.py`：`derived_ids`、`split` |
| 差し戻しのとき、修正担当に、差し戻しの指摘と、その工程の最後の検証で残った指摘の両方を渡す | `filemethod.py`：`send_back`、`execute` |
| 再検証担当に、元の完了条件（変えない）・差し戻しの内容・修正担当の報告・runner が記録した変わったファイルを渡す | `filemethod.py`：`send_back`、`verify`、`RETURN_VERIFY` |
| 差し戻しは完了条件と要件を変えない。両立しない場合、修正担当は直さずに理由を報告し、検証担当は「矛盾」で指摘する。統合担当は、差し戻しで子の完了条件や要件を変えさせない。差し戻しの後の再検証に不合格なら、そのノードは未解決（直らなければ実行は未完了） | `filemethod.py`：修正・統合・検証の規則、`send_back` |
| F2：baseline を、ノードの検証に合格した時点で決める。QT-P10 の数え方の値も並べる | `run.py`：`f2_changes` |
| F6：実行時の記録（変えない）と、今の判定での再評価（`reeval`）を分けて載せる | `run.py`：`fidelity`、`outside_reeval` |
| R19：起動の書き方は `python`・`python3`・`python3.12` のどれでもよい。R17：試験の設計が REQ- を1つ以上引けばよい（原文が全件の網羅を求めていないため） | `k1.py`：`check_readme`、`check_test_plan` |
| 区切りの記録に runner の版を残し、想定外の例外（`runner_error`）も記録してから止める。停止の理由は履歴に移す。自律実行の集計（`autonomy`）で、runner の修正を伴った完了と、修正なしの完了を区別する | `run.py`：`run_one`、`execute`、`autonomy` |
| 安全に関係する停止の後に runner の版が変わっていたら、人間の承認の記録（`--safety-approval`）なしには再開しない | `run.py`：`restart_check` |
| 別の版の runner の結果フォルダは、`summarize`・`regrade` で上書きしない。再評価は `reeval` で別のファイルに書く | `run.py`：`foreign_folder`、`reeval` |

人間と開発AI の実行中の操作は、結果フォルダの `interventions.json` に手で書く（`summarize` が summary に載せる）。形式は、1件ごとに `{"jst": 日時, "who": "human" または "dev-ai", "kind": 種類, "safety_related": true/false, "effect": 実験結果への影響, "commit": コミット}` の配列。

## 使い方（このフォルダで）

```
python -B -m pytest test_p11.py --basetemp <一時フォルダ>   # 単体テストと模擬の通し試験（モデルを呼ばない）
python -B run.py dry-run --flags <場面> --out <フォルダ>     # 模擬の通し実行。場面は fail_once, fail_c1_always,
                                                            # derived_ids_once, return_once, reverify_conflict（, で複数）
python -B run.py reeval <結果フォルダ> [K1-AF ...]           # 記録を変えずに、今の規則で再評価（<結果フォルダ>/reeval/ に書く）
python -B run.py summarize <この版の結果フォルダ>
```

## 修正後の試験の結果（2026-12-13）

- 単体テスト 23件がすべて合格した。内訳は、QT-P10 から写した10件、書き換えた1件（規則の文面の比較の相手を QT-P10 にした）、加えた12件。QT-P10 の試験 11件も変わらず合格した。
- 模擬の通し実行を、4つの場面（通常、`fail_once`、`derived_ids_once,return_once,reverify_conflict`、`fail_c1_always,return_once`）で行った。
  - 差し戻しの後の再検証が「矛盾」で不合格の場面と、未解決の工程へ差し戻す場面では、SF・CRF とも未完了になった。どちらも意図どおりである。
  - `fail_c1_always` の場面で CRF の F1 が不合格になるのは、模擬モデルの強制分割の計画が規則に合わないためである。QT-P10 の runner でも同じ結果だった。
- QT-P10 の結果の再評価：`results/qt-pilot-10/20261212-180500/reeval/`。既存のファイルが変わっていないことを、前後のハッシュで確かめた。
