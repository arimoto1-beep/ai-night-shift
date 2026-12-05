# 技術スパイク01　Claude Code 実行インターフェース

検証・資料確認日 2026-12-05（JST）。要求ベースラインは `3a6c04b71006dc7d061b26cb62a820dd32d28943`（`milestone/requirements-baseline`）。Windows 11 x64（ビルド 26300）、Python 3.14.3、Claude Code 2.1.299 のネイティブ `claude.exe` を使用した。

独立レビューの判定は **GO** で、技術スパイク01を確定した。**PoC Phase 1 の設計は GO**。**Phase 1 の実行は、隔離された検証環境で C-1〜C-7 を満たした後に開始する。** 既存プロジェクトでの無人運用は、OS レベルの隔離と実行前の課金防止が未確立のため、現時点では不可とする。[独立レビュー](../reviews/claude-code-interface-spike-review-01.md)、[実行開始前条件](../../BACKLOG.md#phase-1-execution-conditions)

## 判定と要求の対応

| 項目 | 判定 | 証跡と残る範囲 | 要求 |
| --- | --- | --- | --- |
| TS-01 実行環境 | PASS | バージョン、実行ファイル、ヘルプ、認証種別と設定ファイルの有無を実機で確認。Windows の Python ストア実行エイリアスは起動できず、インストール済みの `python.exe` 直接指定で動作。 | [R-08-01](../REQUIREMENTS.md#r-08)、[R-05-06](../REQUIREMENTS.md#r-05) |
| TS-02 認証と課金経路 | PARTIAL | `auth status --json` は個人 Pro の `claude.ai`、`firstParty`。非対話実行が成功。確認した経路切替変数は親環境に存在せず、ストリーム2件では `isUsingOverage=false`。実請求、残高、枠超過時の実機挙動は未確認。 | [R-09-01・R-09-03](../REQUIREMENTS.md#r-09) |
| TS-03 非対話型実行 | PASS | Python から UTF-8 の日本語を標準入力に渡し、標準出力、標準エラー、終了コード、経過時間を取得。実機3件は終了コード0、標準エラー0バイト。ハーネスの標準エラーと失敗コードの捕捉もダミーで確認。 | [R-01-03](../REQUIREMENTS.md#r-01)、[R-12-01](../REQUIREMENTS.md#r-12) |
| TS-04 モデル固定 | PARTIAL | 3件とも `modelUsage` は `claude-haiku-5-5` のみ。ストリームの `assistant.message.model` も一致。CLI の `--effort low` を使用。無効なモデルの推論、effort の適用値、サーバー側や不可視の補助リクエストの完全な保証は未確認。 | [R-08-01](../REQUIREMENTS.md#r-08)、[R-10-01](../REQUIREMENTS.md#r-10) |
| TS-05 構造化応答 | PASS | 単一 JSON と NDJSON の両方から `structured_output` を取得し、Python でスキーマ相当の全項目と期待値を検査。欠落、余分な項目、誤型、壊れた JSON、重複キーをダミーで拒否。実機の結果には本文、セッションID、`stop_reason=tool_use`、`terminal_reason=completed`、`is_error=false` があった。 | [R-04-02](../REQUIREMENTS.md#r-04)、[R-06-03](../REQUIREMENTS.md#r-06)、[R-10-01](../REQUIREMENTS.md#r-10) |
| TS-06 ログと使用量 | PARTIAL | 両形式でモデル別の使用量、費用換算、セッションと時間を取得。ストリームでツールと結果、権限拒否を確認。ダミーで異常終了を確認。実機の API エラーと再試行を誘発していないため、その出力と不可視の補助処理は未確認。 | [R-10-01〜R-10-03](../REQUIREMENTS.md#r-10) |
| TS-07 権限と作業領域 | PARTIAL | 作業領域を OS 一時領域に分け、内容をダミーのみにした。読み取り専用ケースはファイル無変更。書き込みケースは許可した2ファイルの作成・変更に成功し、禁止した `protected/keep.txt` の書き込みを1件拒否して内容を維持。Windows の OS レベルのファイル隔離は検証範囲外。 | [R-02-03](../REQUIREMENTS.md#r-02)、[R-11-01・R-11-02](../REQUIREMENTS.md#r-11) |
| TS-08 タイムアウト | PARTIAL | Windows のダミー親子で、`taskkill /T /F` の試行時に子が残り、ログを開いたままだった。起動前にラッパーを Job Object に登録する方式へ切り替え、親子停止と途中ログ保持を再試験で確認。Claude Code の長時間停止やジョブ外サービスの停止は未検証。 | [R-11-01](../REQUIREMENTS.md#r-11)、[R-10-01](../REQUIREMENTS.md#r-10) |
| TS-09 既存ルールとコンテキスト | PARTIAL | ヘルプと公式仕様を照合。 `--safe-mode` 指定時も2件のストリームで組み込みプラグイン2件と skills 15件が初期化情報に現れた。読み取りケースでは `--append-system-prompt` を渡した。ルールとの関連や競合順、継続セッション、圧縮の影響は未確認。 | [R-02-02](../REQUIREMENTS.md#r-02)、[R-05-02・R-05-03・R-05-06](../REQUIREMENTS.md#r-05) |
| TS-10 サブスクリプション利用枠 | PARTIAL | 非対話のストリームで、初回応答後に `rate_limit_event` を取得。 `unifiedWindows.five_hour` と `seven_day` に各利用割合とリセット時刻のフィールドがあった。実行前の枠、モデル固有の枠、通常時に追加利用の設定を問い合わせる方法は未確認。 | [R-09-02・R-09-03](../REQUIREMENTS.md#r-09) |

## 実行回数・使用量・費用

実機では Claude Code を3回、同時実行1で起動し、スクリプト側の再試行は0回。ストリームで異なる応答リクエストIDを並べ替え1件、ファイル操作4件確認した。単一 JSON には個別リクエストIDがなく、CLI 内部の全リクエスト数は確定できない。CLI の `num_turns` は順に2、3、7で、応答リクエスト数とは別の指標である。

| 実行 | 経過秒 | 入力 | 出力 | キャッシュ読込 | キャッシュ作成 | CLI 報告 USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 並べ替え・stream-json | 2.232 | 2 | 84 | 0 | 3,074 | 0.00065700 |
| 読み取り・json | 3.587 | 4 | 401 | 3,840 | 4,171 | 0.00107350 |
| ファイル作成・変更・拒否・stream-json | 6.774 | 8 | 990 | 14,219 | 5,522 | 0.00174239 |
| 合計 | 12.593 | 14 | 1,475 | 18,059 | 12,767 | **0.00347289** |

`total_cost_usd` とモデル別の `costUSD` は、今回 `costBasis=list` が付いた API リスト価格換算である。実請求額やサブスクリプション枠の消費量はこの数値から算出できない。ユーザーは技術スパイク01に限り購入済みの追加利用分の消費を許可した。この許可は Phase 1 に引き継がない。設定は変更していない。ストリーム2件は過剰利用中ではないと報告し、単一 JSON では過剰利用フラグを取得できなかった。実請求額は不明である。[非対話実行と費用](https://code.claude.com/docs/en/headless)、[Usage credits](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans)、[公開用実測集計](../../spikes/claude-code-interface/samples/measured-summary.json)

## 公式仕様と実機の差

- **起動と上限**。`--print`、`--output-format json|stream-json`、`--json-schema`、`--max-budget-usd` をヘルプで確認した。2.1.299 のヘルプに `--max-turns` は出ないが、モデルを呼ばない `--version` で数値は成功、不正な数値は終了コード1だった。後半2件ではそれぞれ3、6を渡し、`num_turns` は3、7だった。上限到達による停止と課金防止はこの値からは判定できない。ハーネスは45秒の待機上限と CLI 側の0.05 USDの予算を渡し、実行から切り離した停止処理を持つ。[CLI reference](https://code.claude.com/docs/en/cli-reference)、[Agent SDK のターン設定](https://code.claude.com/docs/en/agent-sdk/typescript)
- **認証**。公式仕様では、Bedrock・Vertex・Foundry 等のプロバイダ切替、`ANTHROPIC_AUTH_TOKEN`、非対話で優先される `ANTHROPIC_API_KEY`、`apiKeyHelper`、`CLAUDE_CODE_OAUTH_TOKEN`、保存済みのログインが経路に関与する。設定中の `env` やゲートウェイの URL も点検対象。今回のストリームの `apiKeySource` は `none` で、個人の公式ログインを使った。認証情報を収集・中継する製品化は公式規約の別の制約を受ける。[Authentication](https://code.claude.com/docs/en/authentication)、[Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)
- **モデルと切替**。公式の完全なIDは `claude-haiku-5-5`、推奨 CLI は v2.1.293 以降。effort の設定値は `low`、`medium`、`high`、`xhigh`、`max`。 `--model` はセッション指定。明示した `--model` と、今回の `--settings` にあるモデル許可リスト・空の `fallbackModel` を記録した。公式仕様上は許可リスト外の指定が既定モデルに置き換わる条件があるため、無効なIDでの実推論試験は見送った。起動時のモデル表示、実際の応答モデル、モデル別使用量は個別に記録する。[Model configuration](https://code.claude.com/docs/en/model-config)
- **補助処理**。 `--tools` で Agent、シェル、Web ツールを選択対象から外し、空の MCP 設定を強制指定した。カスタマイズを抑えるため `--safe-mode` を指定し、バックグラウンドタスクとエージェントビューも子プロセスの環境で無効化した。実測ストリームの MCP は0件で、全3件の `subagent_stats` は起動・バックグラウンド開始とも0件。組み込みエージェント名は初期化時に列挙され、ツールなしのケースでも `--json-schema` による内部 `StructuredOutput` が呼ばれた。管理設定や不可視の補助通信の影響は残る。[CLI reference](https://code.claude.com/docs/en/cli-reference)、[環境変数](https://code.claude.com/docs/en/env-vars)
- **設定とルール**。ローカルではユーザー設定ファイルの存在を確認し、リポジトリ内のプロジェクト設定・ローカル設定・MCP 設定、Windows の既定の管理設定ファイルは見つからなかった。既定ファイル以外の管理ポリシーの適用は未確認。公式資料では管理設定、セッションの CLI 設定、プロジェクト内ローカル、共有プロジェクト、ユーザーが設定の優先順であり、環境変数との関係やリストの統合は項目に依存する。 `CLAUDE.md` と `AGENTS.md` の取り込みは Project instructions の選択、バージョン、配置に依存する。 `--restricted` の設定ファイル除外や、S-01 で確認した組み込みプラグインの残存を踏まえ、PoC の起動条件で適用されるルールを確認する。 `--bare` は当版のヘルプでも Keychain 読み込みを省くとされており、個人ログインを使う本試験では採用しなかった。[Settings](https://code.claude.com/docs/en/settings)、[Project instructions](https://code.claude.com/docs/en/memory)
- **コンテキスト**。 `--append-system-prompt` と標準入力の要求を別に渡せる。新規セッションと、履歴を読む `--continue`／`--resume` は区別する。 `DISABLE_AUTO_COMPACT=1` を子プロセスに設定した。公式資料には `CLAUDE_CODE_AUTO_COMPACT_WINDOW` もあり、整数の指定と v2.1.304 以降の接尾辞形式を区別する。短い入力でのみ検証したため、圧縮の実際の挙動や設定値の読戻しは未確認である。[非対話実行](https://code.claude.com/docs/en/headless)、[環境変数](https://code.claude.com/docs/en/env-vars)
- **利用枠**。通常の公開表示は Claude の Settings → Usage。公式ステータスラインは、API 応答後に5時間・週間の使用割合とリセット時刻を返す。今回非対話で観測した `unifiedWindows` の形は、版を固定した実測として扱う。公開の SDK 仕様には条件付きの `rate_limit_event` と、`allowed_warning` 時に限り得られる `overageEnabled` があり、通常時や起動前の残量照会を保証しない。今回のイベントには `overageEnabled` がなかった。利用枠の実値とセッション情報は公開用集計から外した。[利用枠の説明](https://support.claude.com/en/articles/11647753-how-do-usage-and-length-limits-work)、[Status line](https://code.claude.com/docs/en/statusline)、[Rate limit event](https://code.claude.com/docs/en/agent-sdk/typescript#sdkratelimitevent)

<a id="spike-evidence"></a>

## 独立レビューの指摘対応と再現性

| 指摘 | 確認した事実と引き継ぎ |
| --- | --- |
| S-01 組み込みプラグイン | `--safe-mode` 指定時も、ストリーム2件の init に `cc-plugin-agents-md` と `cc-plugin-plugin-authoring` の2件と skills 15件が記録されており、組み込み分は読み込まれていた。各プラグインの役割、実際のルール取り込みへの影響、単一 JSON での適用は未確認。採用予定の起動条件でのルールとプラグインの確認は C-5 に登録した。 |
| S-02 実行証跡 | 実行の途中でハーネスを変更した。1回目の並べ替えは Job Object 導入前で、`--max-turns` も指定していない。後半2件には Job Object への登録を示すファイルがあり、ターン上限にはそれぞれ3と6を渡した。各実行時のハーネスの版・ハッシュ、完全な設定・起動引数、ハーネス自身の結果 JSON は生ログに保存していなかった。集計の経過秒と作業領域の検査結果は当時の出力を転記した値で、経過秒は CLI 生ログから再構成していない。欠けている証跡は推測で補わず、永続保存の要件を C-6 に登録した。 |
| S-03 不明なモデル証跡 | スパイク版の `summarize()` は `<` で始まるモデル名を集計から除外する。Phase 1 では不明な証跡も記録し、実際のモデル呼び出しに由来しないと根拠付きで識別できる合成メッセージと、モデルを特定できない呼び出しを区別する。モデル条件を確認できない実行は停止または無効化する方針を C-2 に登録した。 |
| S-04 補助的な使用量 | 退避した3件の result では `usage.fallback_credit` と `api_error_status` が null、`usage.service_tier` が存在した。フィールドの意味と設定の関係、`fallbackModel: []` の効果は未検証。取得できる場合に3フィールドを記録する課題を C-6 に登録した。 |

実機3回分とダミー停止試験の残存ファイルを、Git と OS の一時領域の外にあるユーザー用の永続ローカル領域へコピーした。**18ファイル**をコピー元と SHA-256 で照合し、元と先の対応・ハッシュを非公開の台帳に記録した。ダミー試験では途中の stdout と stderr を回収できたが、それだけで当時の停止判定全体を再構成することはできない。公開対象は確認済みの集計と合成サンプルである。[再現手順](../../spikes/claude-code-interface/README.md)

## Phase 1 設計へ持ち越す事項

- 独立したセッションを逐次実行し、実験単位の認証・課金確認と許可、モデル証跡、上限と停止の扱いを設計する。観測できない内部リクエスト数には完全な強制上限を保証できる根拠がない。Windows の監督プロセス異常終了時の子プロセス停止も未確立である。[C-1〜C-4](../../BACKLOG.md#phase-1-execution-conditions)
- ファイルツールの制限と OS の強制隔離を別に設計する。 `cwd` と Job Object はファイルアクセスを隔離しない。ネイティブ Windows で公式のコマンドサンドボックスは利用できず、WSL2 での対象はコマンド実行である。[権限](https://code.claude.com/docs/en/permissions)、[Bash sandboxing](https://code.claude.com/docs/en/sandboxing)、[Windows Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
- 完了は終了コード、`is_error`、`terminal_reason`、拒否一覧、モデル証跡、スキーマ、成果物を組み合わせて判定する。使用量は result を集計単位にし、ストリームに途中経過として出た出力トークンを加算しない。起動時のルール・プラグイン、永続証跡、effort と自動圧縮の扱いは C-5〜C-7 に沿って設計する。[実行開始前条件](../../BACKLOG.md#phase-1-execution-conditions)
