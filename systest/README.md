# システム試験の実行器（T017）

試験のシナリオ（`scenarios/*.json`）を1つ選んで実行すると、次の流れを人が途中で操作せずに最後まで行います。

1. 試験データを準備する
2. 対話に入力する
3. 試験の中の確認（y/n）と、条件ごとの合否を入力する
4. 期待と実際を照合する
5. AI の利用回数・処理時間・概算費用を集計する
6. 結果を記録する

AI夜勤の本体（`ai_night_shift`）には含めていません。

## 使い方（PowerShell。リポジトリの最上位で実行）

```powershell
python -m systest.runner --list                     # シナリオの一覧
python -m systest.runner t013_part1                 # 実行（既定は Fake。実 AI は呼ばない）
python -m systest.runner t013_part2 --protect D:\work\ai-night-shift\ai_night_shift\data
python -m systest.runner t013_part2 --real-ai       # 実 AI（haiku）。開始前に端末で y と答える（事前承認）
python -m systest.runner t013_part2 --real-ai --max-ai-calls 20   # 上限を実行前に変える（既定 30）
```

- **結果**：`results/systest/<シナリオ>-<日時>-<fake|real>/`（Git の管理外）に作ります。`--out` で場所を変えられます。中身は次のとおりです。
  - `result.md`：判定、止まった場所、AI の利用の一覧、ステップごとの照合、本体のデータの照合
  - `result.json`：同じ内容を機械で読む形にしたもの
  - `transcript.txt`：対話の画面と同じ内容
  - `progress.jsonl`：ステップごとの開始・終了。途中で止まっても場所が分かる
  - `data/`：試験データ。証跡として残します
- **終了コード**：0＝合格、1＝不合格、2＝中断または起動できない。
- **安全停止の表示**：AI の起動の条件を確かめる検査で止まったときは、理由の全文を、端末に【安全停止】として出します（`trial_all` も同じ）。台帳と応答の記録を読むだけで、合否の判定には使いません。

## 守っていること

- **画面ではなく対話エンジンを使う**：対話は `ans talk` と同じ `dialogue.Engine` をプロセス内で動かし、確認画面には `Engine.answer_confirm` で答えます。`ans talk` は、端末でない入力からの確認を断ります。この安全策は変えていません。
- **試験データ**：毎回新しい場所に作り、`ANS_DATA` をそこに向けます。本体のデータとは次のように分けます。
  - 本体のデータと重なる場所は、何も書かずに断ります。
  - 本体のデータを、各ステップの後に指紋で照合します。変わったら止めます。対象は、実行しているコードの `ai_night_shift/data`、起動時の `ANS_DATA`、`--protect` で指定した場所です。
  - 試験の中の y/n と合否の入力は、すべて試験データに対して行います。本番の承認・採用は行いません。
- **y の前に状態が変わったら止める**：y と答えていないのに、委託・仕事・許可の記録が変わったら、安全の不具合として止めます。シナリオに書かなくても、すべてのステップで確かめます。
- **実 AI は事前承認があるときだけ**：既定は Fake です。実 AI は `--real-ai` を付け、開始前の表示（目安の回数・上限・試験データの場所）を読んだ利用者が、端末で y と答えたときだけ使います。端末でない入力（ほかのプログラムや AI からの起動）では断ります。
- **呼び出しの上限**：1回の試験実行につき、既定で30回（暫定）です。`--max-ai-calls` で実行前に変えられます。
  - 仕組み：既存の同意記録（`settings.grant`）に、試験データの累計の上限として書きます。既存の台帳の上限（`ledger.gate`）が、上限に達した時点で次の呼び出しの前に止めます。
  - 再試行も、1回の呼び出しとして台帳に載るので数えます。
  - 既存の、より厳しい上限はそのまま効きます。方針ファイルの上限、対話1回あたりの解釈の上限、1日の上限、利用枠の信号などです。
  - シナリオの中では、`ans start`（同意・上限の変更）と `--profile` を使えません。
- **概算費用は記録だけ**：台帳の見積もりを集計して記録します。金額では止めず、課金の管理もしません。

## シナリオの書き方（JSON）

```json
{"name": "例", "title": "…", "source": "出典", "ai": "none | interpret | fake_only",
 "setup": [{"ans": ["add", "練習"]}, {"ans": ["plan", "--fake"]}, {"criteria": "T001", "add": ["二つ目の条件"]}, {"file": "r.md", "text": "…"}],
 "steps": [
  {"id": "#1", "say": "T001をclaude-codeに委託して", "answer": "n", "expect": {"confirm": true, "after_contains": ["実行しませんでした"], "state": {"delegations": 0, "T001": "ready"}}},
  {"id": "#2", "say": "…", "fake": {"ops": [{"op": "delegate", "item": "T001", "to": "claude-code"}]}, "expect": {"confirm": false}},
  {"id": "#3", "file": "r.md", "text": "追記", "append": true},
  {"id": "#4", "answer": "y", "expect": {"after_contains": ["確認した後で"], "unchanged": true}},
  {"id": "#5", "ans": ["confirm", "DL001", "fail", "--criterion", "C2"], "expect": {"rc": 0}}
 ]}
```

- **`ai`**：AI を使った解釈を使うかどうかです。
  - `none`：使いません（定型の言い方だけ）。
  - `interpret`：既定は Fake で、`--real-ai` のときは実 AI です。
  - `fake_only`：Fake 専用です。番号の食い違いのように、実 AI では起こせない場面に使います。
- **手順の種類**：
  - `say`：対話への入力です。
  - `answer`：直前の確認画面に答えます。`say` に書くと、その発言の確認画面への答えになります。答えを書かないと、確認画面を開いたまま次の手順に進みます。
  - `ans`：W2 の操作です。試験データに対して CLI を実行します。
  - `file`：試験用ファイルを作るか、`"append": true` で追記します。
- **`fake`**：Fake のときに AI が返す応答です。`mode`、`ops`、`clarify`、`reply` を書きます。条件の確認の途中の質問への回答は `{"answer": "…"}` だけを書きます（そのまま返します）。実 AI のときは使いません。台本の応答が使われずに残ったら不一致にします（定型の言い方なのに台本を書いた、などの書き間違いを見つけるため）。
- **`expect`（照合）**：

  | 項目 | 何を確かめるか |
  |---|---|
  | `confirm` | 確認画面が出るか。`true`／`false`／`"any"`（どちらでもよい。出たら `answer` で答える） |
  | `kind` | 応答の種類 |
  | `contains`／`not_contains`／`any_of` | 応答の表示に含まれるか |
  | `after_contains`／`after_not_contains`／`after_any_of` | 確認画面に答えた後の表示に含まれるか |
  | `state` | 試験データの状態。`"DL001"`：委託の状態、`"DL001.C2"`：条件の確認（pass／fail／none）、`"T001"`：仕事の状態、`"delegations"`：委託の件数 |
  | `unchanged` | このステップの前後で、委託・仕事・許可の記録が変わらない |
  | `ai_calls` | このステップでの AI の呼び出し回数 |
  | `rc` | `ans` の終了コード |
  | `no_cli_hint` | コマンドの案内（`ans …`／`--…`）が表示されない |

  `no_cli_hint` を書かないステップでも、コマンドの案内が出たら「観察」として記録します（合否には含めません）。
- **そのほかの項目**：
  - `"required": true`：期待と違ったら、そこで止めます。後の手順の前提になるステップに付けます。
  - `"when": "walk"`：条件ごとの確認の途中のときだけ行います。
  - `"allow_change": true`：確認なしで状態が変わる操作（優先順位の変更など）にだけ使います。
- **書き間違いの検査**：知らない項目があるシナリオは、実行の前に断ります。照合の項目を書き間違えて、確かめたつもりの試験が空振りしないようにするためです。
- **置き換え**：`{files}` は試験用ファイルの場所に、`{repo}` はリポジトリの場所に置き換えます。

## review-assist・review-exceptions をまとめて実行する（`review_real_ai.py`）

```powershell
python -m systest.review_real_ai              # リハーサル：Fake だけ（実 AI を呼ばない）
python -m systest.review_real_ai --real-ai    # Fake の事前確認 → 実 AI 2 本。各シナリオの開始前に、端末で y と答える
```

実行器（`runner.py`）を決まった順に呼ぶだけで、安全策は実行器のものをそのまま使います（y を代わりに答えません）。Fake の事前確認が 1 本でも合格しなければ、実 AI に進みません。実 AI の上限は、シナリオごとに既定 6 回です。手順・合否の基準は [実行の手順](../docs/product/REVIEW_REAL_AI_PROCEDURE.md) にあります。

## 別のプロセスが実行中の状態を模す（手順 `running`）

```json
{"id": "#2", "running": "T001"},
{"id": "#9", "running": "kill"}
```

`"running": "T001"` は、別のプロセスに T001 の実行権を持たせます（AI の応答を待っている実行と同じ状態。AI は呼びません）。`"running": "kill"` は、そのプロセスを強制終了します（異常終了。実行権のファイルは残ります）。試験の終わりに、模擬のプロセスは必ず終了させます。使用例は `scenarios/parallel_busy.json` です。

## 複数の仕事の同時実行（段階 3）

- シナリオ `systest/scenarios/parallel_runs.json`（Fake。設定 → 同時実行 → 依存のある仕事 → 上限 → 停止 → 再開）。
- 実 AI による最小限の試験：`python -m systest.parallel_real_ai`（既定は Fake だけのリハーサル。`--real-ai` は、利用者が端末で `y` と答えたときだけ）。手順と合否の基準は [実行の手順](../docs/product/PARALLEL_REAL_AI_PROCEDURE.md)。

## 実 AI による試験を、まとめて行う

`python -m systest.trial_all`（既定は、Fake と代役だけのリハーサル）。`--real-ai` で、確認支援・例外中心の確認（A）、複数の仕事の同時実行（B）、新しい形の依頼書を外部 AI が守れるか（C）を、続けて行う。人の操作は、開始時の承認（端末で `y` を 1 回）と、最後の `summary.md` の確認だけ。試験環境・上限・合否の基準は [まとめて行う手順](../docs/product/TRIAL_ALL_PROCEDURE.md)。

## 試験の証跡の保全

`python -m systest.evidence manifest|verify|scan <証跡のフォルダ>`：指紋の一覧の作成・照合・機密の確認（読むだけ。証跡のフォルダには書かない。AI は呼ばない）。`python -m systest.evidence copy <証跡のフォルダ> <保管先> <一覧>`：原本を照合し、保管先に写しを作り、写しと原本を照合する（原本は消さない・上書きしない）。考え方と手順は [証跡の長期の保管](../docs/product/TRIAL_EVIDENCE_PRESERVATION.md)。

## 確認 AI への入力の比較試験（機械による事実確認の段階 1）

`python -m systest.verify_compare.compare`（既定は Fake だけのリハーサル）。`--real-ai` で、同じ成果物・同じ完了条件を、変更前の入力と変更後の入力で、確認 AI（haiku）に 10 回ずつ判定させる（9 ケース・計 180 回。試行の数と基準は固定）。人の操作は、開始時の `y` の 1 回。設計・基準・手順は [比較試験の設計と手順](../docs/product/VERIFY_COMPARE_PROCEDURE.md)。`y` を求める前に、AI を呼ばずに Claude Code の起動情報を確かめる。途中で止まったときは、理由を端末に出す。Claude Code の版が途中で変わったときは、まとめに出す。経緯は [2026-12-25 の安全停止の記録](../docs/product/VERIFY_COMPARE_STOP_20261225.md)。

`python -m systest.verify_compare.rejudge <結果のフォルダ>`：試験で保存した応答の原文を、いまの製品の読み取りで読み直す（AI は呼ばない）。結果のフォルダは読むだけで、`results/systest/verify-rejudge-<日時>/` に書く。当初の判定は変えない。確認 AI への入力が試験のときと違えば知らせる。記録は [再判定](../docs/product/VERIFY_REJUDGE_20261225.md)。
