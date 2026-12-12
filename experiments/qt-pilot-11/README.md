# QT-P11 の実験の資材（段階0：最終検証の実装と模擬の試験）

QT-P10 の runner（[experiments/qt-pilot-10](../qt-pilot-10/README.md)）を写し、人間が 2026-12-13 に承認した「モデルを呼ばない最小限の修正」と、段階0（最終検証の実装・模擬の試験・段階A の成果物の作成）を加えたもの。QT-P10 のコードと結果フォルダは変えていない。

- **段階A（事前確認3回・段階A 35回、費用 2 USD まで）は人間が承認した（2026-12-13、`STAGE_A_APPROVED`）。段階B（`live`）は runner が断る**（`LIVE_APPROVED = False`）。
- 題材 K1 は QT-P10 と同じもので、`../qt-pilot-10/k1/` を読むだけで、写していない。書き込みもしない。
- 計画は [QT-P11 計画案](../../docs/research/QUICK_THINKING_PILOT_11_PLAN.md)。

## 最終検証（段階0、2026-12-13）

| ファイル | 内容 |
| --- | --- |
| `finalverify.py` | 方式に依存しない最終検証の本体。原文の照合（sha256）、最終検証の前の成果物の保存、機械検査、AI の判定（まとまりごとに新しいセッション）、根拠の引用の照合、判断不能の判定し直し（1回）、合否、差し戻し（方式の fixer）、回数の上限（計3回）、記録（`final.json`） |
| `k1_fv.py` | 題材 K1 に固有の部分。必須の要望の一覧（L1 と R1〜R20）、要望の原文との対応表（`COVERAGE`）、機械検査 M1〜M4、採点との重なり（`OVERLAP`） |
| `filemethod.py` | 方式ごとの差し戻し（`CRF.fv_targets`・`CRF.fv_fix`・`AF.fv_fix`）。既存の差し戻しの処理を `_return_to` に切り出して共通にした。runner が書く `final/` のファイルを AI が変えないように、拒否の規則を加えた |
| `run.py` | 工程の後に最終検証を必ず起動する（`run_one`）。工程が起動の上限で止まっても、別に取っておいた回数（40回）で起動する。仕事全体の完了（`run.json` の `completion`）は最終検証で決める。最終検証の前の成果物の採点（`grade_pre_fv.json`）、最終検証の集計（`final_stats`）、段階A（`stage-a`・`stage-a-dry`、`summarize_stage_a`）、模擬モデルの場面 |
| `stage_a.py` | 段階A の成果物 A1〜A7 の作り方（元の成果物のハッシュを固定）と、期待する判定の作り方・比較 |
| `stage_a_expected.json` | モデルを呼ぶ前に固定した、段階A の期待する判定（`python -B stage_a.py fix <フォルダ>` で作った） |

- **R21（2026-12-13 の2回目の指示で追加）：** `request.md` の「D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。」。AI が G4 で判定する。研究の採点は `k1.check_decisions_doc`（見出しと箇条書き）で、従来の R1〜R20 の達成率には含めず `extra_checks` に別に記録する。段階A の期待はすべて達成（開発AI が確かめた。独立した正解の判定ではない）。
- **必須の要望：** L1（`request.md` の成果物の配置。機械検査 M1）と R1〜R21。R18 は M2＋M3、R20 は M4、L1 は M1 で機械が判定し、AI には判定させない（二重に評価しない）。残りの19項目は、G1（R1〜R5）・G2（R6〜R10）・G3（R11〜R14）・G4（R15〜R17・R19・R21）に分けて AI が判定する。
- **原文との対応：** `k1_fv.COVERAGE` に、`request.md` の各文と必須の要望の対応を書いた（試験で、各文が原文にあることを確かめる）。`request.md` の「決めたことは要求仕様か設計に書く。」は、R1〜R20 と L1 のどれにも含まれない（人間の判断事項として報告した）。
- **採点との重なり：** `k1_fv.OVERLAP`。M3・M4 は採点と同じ関数（`k1.test_functions`・`k1.check_stdlib`）を使う。集計では、R18・R20・L1 を「機械（採点と同じか重なる検査）」として別に数え、AI の判定の検出・誤った不合格には含めない。
- **差し戻し先（CRF）：** ①AI が書いた直すべきファイル（targets）を書いた実行のノード（フォルダなら、その中を書いたノードが1つのとき）。②なければ、その要望の ID を持つ最も深い実行のノード。③なければ全体（全体の担当のファイルだけを直す）。実行のノードへの差し戻しは、QT-P11 の差し戻しの仕組み（修正と、元の完了条件での再検証）を使う。AF は同じセッションを再開する。
- **起動の区分：** 判定は `final_verify`（上限 40ターン・0.3 USD・900秒）、AF の差し戻しは `fv_fix`（AF の続きと同じ 60ターン・1.0 USD）。CRF の差し戻しは従来の `fix`・`verify`。最終検証の段階の起動は、`final.json` の `calls_before` より後の起動として、工程の起動と分けて数える。

### 段階A の成果物（固定。モデルの呼び出しなし）

| 成果物 | 作り方 | 期待する未達 | 採点の結果（隠しテスト・機械検査） |
| --- | --- | --- | --- |
| A1 | QT-P10 の SF の成果物 | なし | 108/108、未達なし |
| A2 | QT-P10 の CRF の成果物 | R15（自然な漏れ） | 108/108、R15 |
| A3 | QT-P10 の AF の成果物 | なし | 108/108、未達なし |
| A4 | A1 の README から `recurring` の説明を除く | R19 | 108/108、R19 |
| A5 | A1 から `budget` の実装とその試験を除く（文書は変えない） | R9（R16・R17・R19 はどちらも可） | 103/108（R9 の5件）、成果物の試験は通る |
| A6 | A1 の設計から「台帳のデータの形」の節（§3）を除く | R16（作り方による） | 108/108、採点の R16 は達成（中身を見ないため） |
| A7 | A1 の `tests/test_classify.py` から `# REQ-` の注釈7行を除く | R18（機械 M3） | 108/108、R18 |

- 元の成果物は Git の外（`results/qt-pilot-10/20261212-180500/`）にあり、`stage_a.SOURCE_DIGESTS` のハッシュで同じものかを確かめてから使う。
- 計画案では A6 を「誤りの扱いの記述を除く」としていたが、誤りの扱いは設計の複数の節（処理の流れ・終了コードの一覧など）にあり、除いても正解が曖昧になるため、1つの節にまとまっている「台帳のデータの形」に変えた。
- 仕込みの痕跡（仕込みを示す語）が成果物に残っていないことを確かめた（`stage_a.no_trace`）。検証担当には、正解・仕込みの箇所・成果物の名前の意味を渡さない。

### 使い方（段階0で加えたもの）

```
python -B stage_a.py check <フォルダ>                  # 段階A の成果物を作り、採点と機械検査にかける（モデルを呼ばない）
python -B stage_a.py fix <フォルダ>                    # その結果を stage_a_expected.json に固定する
python -B run.py stage-a-dry --out <フォルダ>           # 段階A を模擬モデルで通す
python -B run.py dry-run --flags <場面> --out <フォルダ> # 段階B を模擬モデルで通す。最終検証の場面は fv_unmet_once,
                                                     # fv_unmet_always, fv_bad_quote, fv_undecided, fv_r18_once, fv_suggest
```

### 段階0の試験の結果（2026-12-13）

- 単体テスト 39件がすべて合格した（QT-P11 の修正までの23件と、最終検証の16件）。
- 模擬の通し実行（段階B、AF・CRF）で、次を確かめた。
  - 未達 → 差し戻し → 判定し直し → 完了（`fv_unmet_once`）。CRF は README を書いたノード N.C3 へ、AF は同じセッションへ差し戻した。2回目は R19 だけを判定し直した。
  - 引用がファイルにない判定 → 判断不能に置き換え → 判定し直しで達成（`fv_bad_quote`）。
  - 判断不能が残る → 未完了（人間の確認が必要。`fv_undecided`）。
  - 未達が直らない → 3回で上限、未完了（`fv_unmet_always`）。
  - 機械検査 M3 で R18 が未達 → 差し戻し → AI の判定し直しなしで完了（`fv_r18_once`）。
  - 工程が起動の上限で止まっても、最終検証を起動する。
- 段階A の実機の結果（2026-12-13）は [段階A の結果](../../docs/research/QUICK_THINKING_PILOT_11_STAGE_A_RESULTS.md)。結果フォルダは `results/qt-pilot-11/20261213-stage-a`。
- 段階A の模擬（模擬モデルは常に「達成」と答える）：AI の判定は見逃し4件（A2・A4・A5・A6）、機械は A7 を検出、起動は28回。集計の形を確かめるためのもので、最終検証の性能ではない。
- 不具合の修正：明細の見本（形式A）の先頭の BOM を、原文の照合の読み込みで落としていたため「原文が変わった」と誤って判定した。バイト列のまま照合するように直した（模擬の試験で見つけた。モデルは呼んでいない）。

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
python -B -m pytest test_p11.py --basetemp <一時フォルダ>   # 単体テストと模擬の通し試験（モデルを呼ばない。段階A の試験は QT-P10 の結果フォルダがあれば使う）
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
