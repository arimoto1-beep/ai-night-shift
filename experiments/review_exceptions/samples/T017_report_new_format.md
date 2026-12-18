依頼ID: DL001

（試験用サンプル。T017 の実際の報告書の内容を、新しい形に写したもの。正式な報告書ではない）

## 完了の条件ごとの根拠

| 条件 | 評価 | 根拠の種類 | 試験名 | 説明 |
|---|---|---|---|---|
| C1 | 満たした | 試験 | Scenarios.test_every_scenario_runs_to_the_end_and_passes_with_fake | （元の評価の注記: Fake・実 AI）`python -m systest.runner t013_part1` などの 1 コマンドで、データの準備・入力・試験上の y/n と合否・照合・記録まで進む。試験 Scenarios.test_every_scenario_runs_to_the_end_and_passes_with_fake：4 シナリオ合格、結果の4ファイルあり。実行：4 本とも合格（48/24/5/11 ステップ）。実 AI：第2部と再確認が、開始時の y（事前承認）のほかは人の操作なしで最後まで進み、合格（試験の中の y 5 回・n 7 回・合否 3 回も自動） |
| C2 | 満たした | 試験 | Metrics | （元の評価の注記: Fake・実 AI）result.md §1 の表（区分ごとの回数・合計と平均の秒・概算費用、呼び出しごとのステップ・時刻・目的・モデル・状態・秒・トークン・費用）と result.json。試験 Metrics。実 AI：第2部 19 回・77.99 秒・0.0115 USD、再確認 9 回・35.62 秒・0.0055 USD が、呼び出しごとの行（モデル claude-haiku-5-5、状態 ok）とともに残った。回数は試験データの台帳の記録数と一致（意図 19・9 件） |
| C3 | 満たした | 試験 | Mismatch、Stopped | 試験 Mismatch（3 件）・Stopped（4 件）。不一致は「×」と詳細（実際の表示）、停止は「○○ で停止：理由」を result.md と progress.jsonl に記録。想定外のエラーも、場所と記録を残す |
| C4 | 満たした | 人の確認 | - | （元の評価の注記: 判断は利用者）`inventory.md` §2。本体の変更は 0 行。対話エンジン・CLI の実行・同意と上限・台帳・委託の記録の照合は既存を使い、足りない部分（シナリオを流す、照合、記録）だけを作った |
| C5 | 満たした | 人の確認 | - | （元の評価の注記: 判断は利用者）`inventory.md` §1（試験 26 ファイル・738 件、補助スクリプト 11 件、リポジトリのほかのスクリプト 5 種） |
| C6 | 満たした | 人の確認 | - | （元の評価の注記: 判断は利用者）`inventory.md` §2（試験の流れの段階ごとに、再利用と新規を対にした表。作らなかったもの） |
| C7 | 満たした | 試験 | Scenarios.test_part1_covers_refusals_cancel_and_stale_confirmation | （元の評価の注記: Fake）第1部の13場面（否定・相談・引用、二重の委託、リポジトリなし、コミットIDの形式、合否として受け付けない言葉、不合格が残っている採用、まとめての合格など）、第2部の8場面、§4 の5場面。試験 Scenarios.test_part1_covers_refusals_cancel_and_stale_confirmation。変異試験で、否定・相談の検出を外すと検出 |
| C8 | 満たした | 試験 | Scenarios.test_c8_task_state_is_explicitly_checked_after_cancel、Scenarios.test_part1_covers_refusals_cancel_and_stale_confirmation | （元の評価の注記: Fake）n での取り消し（第1部 #5・#16c-17・#30、第2部 #3・#13・#14・#21、§4 の2場面）と、条件の確認の中止（#20b・#21b）。仕事の状態（T001／T002 が ready）・委託の状態を明示的に照合し、全ステップで「y の前は状態が変わらない」を照合。試験 Scenarios（2 件）。変異試験で、n でも実行するようにすると検出 |
| C9 | 満たした | 試験 | Scenarios.test_part1_covers_refusals_cancel_and_stale_confirmation | （元の評価の注記: Fake）内容：取り込みの確認画面の後に報告書を書き換え → y → 「確認した後で…」で取り込まれない（第1部 #9〜#10）。状態：採用の確認画面の後に別の合否を記録 → y → 採用されない（#26〜#27）。どちらも、y の前後で記録が変わらないことを照合した。変異試験で、二重の守りを両方外すと検出 |
| C10 | 満たした | 試験 | Isolation | （元の評価の注記: Fake・実 AI）試験 Isolation（重なる場所は何も書かずに断る、実行中の本体の変化で止める）。実行：本体のデータ（`--protect`）の指紋が、4 本とも前後で一致。実 AI：2 本とも、各ステップの後と前後で一致（97 ファイル）。利用者の `fp_real_before.txt`／`fp_real_after.txt` の比較も、すべて一致。作業・マージ・マージ後の全回帰試験の前後も、本体のデータは一致（変わったのは main の HEAD だけ。マージと完了記録による意図した変化） |
| C11 | 満たした | 試験 | Isolation.test_approvals_in_the_test_happen_only_in_the_test_data | （元の評価の注記: Fake・実 AI）試験 Isolation.test_approvals_in_the_test_happen_only_in_the_test_data：試験データでは採用まで進むが、本体の委託の記録は1バイトも変わらない。result.md §3 に、試験の中の y/n・合否の回数と、すべて試験データに対して行ったことを記録。実 AI：第2部では試験データの DL001 を採用まで進めたが、正式な DL003・DL004 の記録と依頼書の SHA256 は不変 |
| C12 | 満たした | 試験 | FakeByDefault、Approval | 試験 FakeByDefault（既定では実 AI のアダプタを作らない）・Approval（端末でない入力では断り何も作らない、y 以外は中止、AI を使わないシナリオには付けられない）。実 AI：2 本とも、利用者が開始前の表示を読んで端末で y と答えた記録（result.json の approval：21:24:14・21:24:47）があり、そのときだけ実 AI を使った |
| C13 | 満たした | 試験 | Cap | （元の評価の注記: 上限の到達は試験用アダプタで確認）試験 Cap（6 件）：既定 30 で 31 回目を呼ばない／4 回に変更／整理のやり直しも数え、上限ではやり直しも呼ばない／方針ファイルの 2 回が優先／対話 1 回の解釈の上限 3 回が効く／費用 999 USD でも止めない。上限の仕組みは既存の同意記録と台帳の上限のまま（緩めていない）。実 AI：上限 30 回（実行ごと）のうち 19 回・9 回で、上限には達していない。再試行は起きなかった（台帳の意図と結果の件数が一致）。費用は記録だけ |
