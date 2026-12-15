# T008 の手動委譲の準備と評価の記録枠（2026-12-15）

手順の土台は [DELEGATION_MANUAL_TRIAL.md](DELEGATION_MANUAL_TRIAL.md)。**今回は補正結果の記録と、手動委譲の準備まで。T008 の実装開始は、利用枠の残量を確認してから別途承認。** T004・T007 は変更しない。AI夜勤による追加の実 AI 呼び出し、委譲機能の新規実装、無人運用、本体へのマージは行わない。

## 1. 補正結果の記録（人間が承認。追加の補正は不要）
- `ans fix T008` で、修正 **C003** として記録された。Haiku 1 回（累計 13 回）。C1〜C3 の文言は維持され（「あなたの修正で直した」の印）、**C4〜C6 が追加**された（印は「あなたの修正で追加」。C4〜C6 には原文の断片への対応はなく、修正 C003 が根拠）。目的も補正の言葉を反映して書き直された。能力の判断は `code_exec` のまま、関連は T001、他の仕事は変更されていない（`ans backlog` で確認）。
- 完了の条件（確認済みの記録、抜粋）：C1 手で設定を触らず初めて起動して 1 件登録できる／C2 手作業の設定が安全な初期値として自動で適用される／C3 設定を変えなくても上限を超える動作・許可されていない動作が起きないことを確認できる／C4 要望の文章を入れると AI が作業ごとに分けた一覧を作り、設定を触らずに進められる／C5 AI に実行させる前に、利用者が許可するかどうかを画面で確認でき、許可なしには実行されない／C6 AI が実際に仕事を実行し結果を返せる。追加料金が発生しないよう上限が守られ、その上限が利用者に分かる形で示される。
- **委譲の原本は `ans item T008` の出力そのもの**（目的・C1〜C6・原文の対応・修正 C003）。開発担当 AI へは、これをそのまま渡す（言い換えない）。

## 2. 実装時の注意（人間の指示。依頼文に含める）
- C5 の「画面」は、現段階では **CLI の表示**でよい。GUI の新規開発は不要。
- **内部設定の簡素化と、仕事の実行許可の自動化を混同しない。** 簡素化するのは設定ファイル・環境変数・許可リスト・上限の初期値などの内部設定。**実行してよいかの利用者の許可の確認は、省かず、自動化しない。**
- 既存の安全機構（許可・HALT・STOP・認証・追加利用・安全停止・利用上限・呼び出し回数の上限）を弱めない。**利用上限を確認できない場合の扱い（信号が不明・古い・単位が未確認なら、0 や余裕ありとして扱わない）を維持する。**
- **追加課金を完全に防げると、根拠なく保証しない**（画面・メッセージ・文書にも書かない。防げるのは「起動時に従量課金の兆候を検出して止める」「上限を超えて呼ばない」などの確認できる範囲）。
- 既存の開発環境・開発ルール（AGENTS.md）・テスト・Git を使う。仮想環境（VM・WSL2・Docker）を必要としない構成を維持する。
- 作業ツリーの分離は **OS の隔離ではなく**、権限制御や機密情報へのアクセス防止の保証ではない。

## 3. 準備のコマンド（人間が PowerShell で。AI は呼ばない）

**A. 作業ツリーと、引き渡しの文書の作成（AI夜勤のウィンドウ）**
```powershell
cd D:\work\ai-night-shift
$env:PYTHONPATH = "D:\work\ai-night-shift"
$env:PYTHONIOENCODING = "utf-8"; [Console]::OutputEncoding = [Text.Encoding]::UTF8
git pull
git status --short                                   # 何も表示されないこと（本体は clean）
python -m ai_night_shift ledger                      # 「AI 呼び出し: 13 回」であること（今回の委譲では増やさない）

# 本体とは別の作業ツリー・ブランチ（main から）
git worktree add ..\ai-night-shift-t008 -b feature/t008-easy-start main
git worktree list                                    # 2 行（本体と t008）が出ること

# 引き渡しと記録の置き場所（リポジトリの外）
$dir = "D:\work\ans-delegation\T008"
New-Item -ItemType Directory -Force $dir | Out-Null
python -m ai_night_shift item T008 | Out-File -Encoding utf8 "$dir\T008_item.txt"     # 委譲の原本（そのまま）
Get-Content "$dir\T008_item.txt" | Select-Object -First 6                              # 中身を確かめる
```

**B. 依頼文の作成（`request.md`。仕事の部分は原本をそのまま差し込む）**
```powershell
$template = @'
あなたは AI夜勤の開発担当です（この依頼文は、特定の AI サービスの機能に依存しません）。作業場所は D:\work\ai-night-shift-t008（ブランチ feature/t008-easy-start）。最初にリポジトリの AGENTS.md を読み、AGENTS.md と docs の既存のルールに従ってください。会話は日本語。

# 仕事（AI夜勤が整理し、利用者が補正した内容。そのまま。言い換え・要求の拡大をしない）
{{ITEM}}

# 要求の範囲（これ以外を足さない）
- 満たすのは、上の「目的」「完了の条件 C1〜C6」「あなたの修正（C003）」だけです。条件にない機能・設計・リファクタリング・GUI を足さないでください。解釈が分かれる点・決められない点は、推測で進めず、質問として返してください。
- C5 の「画面」は、現段階では CLI の表示で構いません。GUI の新規開発は不要です。
- 「内部設定の簡素化」と「仕事の実行許可の自動化」を混同しないでください。簡素化するのは設定ファイル・環境変数・許可リスト・上限の初期値などの内部設定です。仕事を実行してよいかという利用者の許可の確認は、省かず、自動化しません。
- 既存の安全機構（実行許可、HALT・STOP、認証、追加利用の検出、安全停止、利用上限、呼び出し回数の上限）を弱めない・迂回しない。利用上限を確認できない場合の扱い（信号が不明・古い・単位が未確認なら、0 や「余裕あり」として扱わない）を維持してください。安全機構を緩める必要が出たら、変更せずに報告してください。
- 追加課金を完全に防げるとは、根拠なく保証しないでください（画面・メッセージ・文書にも書かない）。防げるのは、確認できる範囲（従量課金の兆候の検出と停止、上限を超えて呼ばない、など）だけです。
- 仮想環境（VM・WSL2・Docker）を必要としない構成を維持してください。通常のデータ（ai_night_shift/data）・認証情報・機密に触れない。実 AI（Haiku など）を呼ばない（試験は Fake だけ）。無人運用・スケジューラ・HD-3 に関わる変更をしない。
- 既存の開発環境・テスト・Git を使います。変更はこのブランチへのコミットだけ。push・マージ・本体のチェックアウト（D:\work\ai-night-shift）の変更はしないでください（人間が判断します）。作業ツリーの分離は OS の隔離ではありません。

# 進め方（2 段階。段階 1 の後で止まり、人間の承認を待つ）
段階 1（実装しない）：C1〜C6 のそれぞれについて、(a) 何をどのファイルにどう変えるか、(b) 既存の安全機構への影響、(c) 試験の方法、(d) 決められない点（質問）を、短く示してください。また、既存のコードを読んで分かった「現在の設定の仕組み」の事実（どの設定を人間が手で行っているか）を、推測と区別して書いてください。
段階 2（承認後）：承認された範囲だけを実装し、試験を追加・更新して、python -m unittest discover -s tests をこの作業ツリーで実行してください（作業前の基準は 493 件が通ること）。

# 返すもの（最終の報告）
1. 変更したファイルと要点  2. 完了の条件 C1〜C6 のそれぞれについて：満たした根拠（試験名・実行結果）／満たしていない／確認できていない（実 AI や実際の利用でしか確認できないものは「未確認」と書く）  3. 実行したテストのコマンドと結果  4. 前提・未確認・質問  5. 範囲の拡大になりうるため実装しなかった事項と、追加で必要と思った機能（候補）
'@
$item = Get-Content -Raw -Encoding UTF8 "$dir\T008_item.txt"
$template.Replace("{{ITEM}}", $item) | Out-File -Encoding utf8 "$dir\request.md"
Get-Content "$dir\request.md" -TotalCount 12
```

**C. 開発AIのウィンドウ（別の PowerShell）：本体の環境を引き継いでいないことの確認と、基準の試験**
```powershell
cd D:\work\ai-night-shift-t008
# 本体の環境（PYTHONPATH・データの場所 ANS_DATA・方針 ANS_POLICY）を引き継がない。ANS_* と PYTHON* の変数名と、従量課金の兆候になりうる変数名（値は表示しない）
"ANS_*/PYTHON* の変数:"; Get-ChildItem Env: | Where-Object { $_.Name -like "ANS_*" -or $_.Name -like "PYTHON*" } | ForEach-Object { $_.Name }
"従量課金の兆候になりうる変数:"; Get-ChildItem Env: | Where-Object { $_.Name -like "ANTHROPIC_*" -or $_.Name -like "CLAUDE_CODE_USE_*" -or $_.Name -like "AWS_BEARER*" -or $_.Name -like "CLOUD_ML_*" -or $_.Name -eq "CLAUDE_CODE_OAUTH_TOKEN" } | ForEach-Object { $_.Name }
# 何か表示されたら、そのウィンドウでは削除してから進む（例：Remove-Item Env:ANS_POLICY / Env:PYTHONPATH）。何も表示されないのが基準
git branch --show-current                                       # feature/t008-easy-start
git status --short                                              # clean
# 作業ツリーのコードが読み込まれることの確認（試験の実行の後に、読み込まれたパッケージの場所を表示する）
python -c "import unittest,ai_night_shift; r=unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.discover('tests')); print('loaded:', ai_night_shift.__file__); print('ok' if r.wasSuccessful() else 'FAILED')"
# 「loaded: D:\work\ai-night-shift-t008\ai_night_shift\__init__.py」と「ok」（493 件）が基準。本体（D:\work\ai-night-shift）が表示されたら中止
# ここで、いつもの方法で開発AI（Claude Code、Codex など）をこのフォルダで起動し、request.md の中身を最初の依頼として渡す（別途承認の後）
# 権限の確認の画面は、対象プロジェクトの既存の運用のまま、人間が答える（確認を省く設定・オプションは使わない）
```

## 4. 評価の記録枠（委譲の手順自体の評価。`$dir\trial-log.md` に人間が記入）
```powershell
@'
# T008 手動委譲の試行ログ
## 作業量（人間）
- 準備の開始/終了時刻、操作（コマンド・貼り付け）の回数：
- 段階 1 のレビュー（開始/終了、直した点・質問への回答の数）：
- 権限の確認への回答回数（開発AI側）：
- 段階 2 のレビュー・試験の確認（所要時間）：
## AI の呼び出し
- AI夜勤の呼び出し：0 回（ans ledger が 13 回のままか）
- 開発AI：対話の往復の数、利用状況画面の前後の記録（5 時間枠・週間枠・リセット・追加利用）。※AI夜勤の台帳には入らない（D-6）
## 成果物の確認方法と結果
- git log / git diff --stat（main...feature/t008-easy-start）、試験の結果、C1〜C6 ごとの根拠の確認、範囲の拡大の有無（条件にない変更）、既存の安全機構が弱まっていないか：
## AI夜勤への結果の取り込みで不足した点（D-1〜D-8 との対応）
-
## その他の気づき
-
'@ | Out-File -Encoding utf8 "$dir\trial-log.md"
```
**委譲後の確認用（AI は呼ばない）：** `git -C D:\work\ai-night-shift-t008 log --oneline main..` ／ `git -C D:\work\ai-night-shift-t008 diff main...feature/t008-easy-start --stat` ／ 作業ツリーで試験 ／ 本体で `git status --short`（clean のまま）・`python -m ai_night_shift ledger`（13 回のまま）。

## 5. 承認の段階（未承認のものを含む）
| 段階 | 状態 |
| --- | --- |
| 補正結果の記録・手動委譲の準備（この資料） | 今回 |
| 作業ツリーの作成・依頼文の作成（§3 A・B） | 準備。実装の開始ではない（AI を呼ばない）。人間が実行 |
| 開発AIの起動・段階 1（計画の提示） | **別途承認**（利用枠の残量を確認してから） |
| 段階 2（実装）・コミット | 段階 1 の承認の後 |
| 本体へのマージ・push | **別途承認** |
