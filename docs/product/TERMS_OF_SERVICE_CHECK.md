# CK-01 利用規約の確認（無人・定期実行、サブスクリプション認証での CLI 利用）

作成 2026-12-14（第2版：独立レビュー 01 への対応で再構成）。人間の承認（2026-12-14、公式の規約・ドキュメントの調査）による。**法的な助言ではない。** 設計担当AI が公開ページの引用を整理した記録で、独立した評価ではない。

## 0. 調査の範囲と限界（必ず読む）

- **範囲：** 公式サイトの公開ページ6件（下表）。実際の AI 呼び出しを伴う検証、提供元への問い合わせ、アカウント設定の確認は行っていない。
- **方法：** 検索で公式ページを特定し、ページの読み取りは補助の読み取り担当（サブエージェント）に依頼して引用を受け取った。**設計担当AI は原文を直接は読んでいない。引用は短く切られ、人間による原文との照合は未実施。** 独立レビュー担当（Haiku）は、検索の要約だけで副対象を確認しており、原文を照合していない。
- **読んでいないもの：** 利用ポリシー、Commercial Terms、Agent SDK の公式ドキュメント、Claude Code の認証・設定のドキュメント全体、プランの詳細ページ。
- **区別の方法：** この文書は、各事項を次の3つに分ける。
  - **【事実】** 読み取り担当が示した原文の引用で、ページに書かれていること（**読み取り担当の引用であり、人間による原文との照合は未実施**。以下の【事実】はすべてこの扱い）。
  - **【解釈】** 設計担当AI の読み取り。引用の意味の推測を含む。
  - **【未確認】** 原文を確かめていない、またはページに書かれていないこと。**確認できないことを許可と判断しない。**
- **版：** 規約は変わる。確認時点は 2026-12-14。

| ページ | 日付・版（ページの表示） |
| --- | --- |
| [Legal and compliance](https://code.claude.com/docs/en/legal-and-compliance) | 日付の表示なし |
| [Use the Claude Agent SDK with your Claude plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan) | 「October 30, 2026」（公開日か更新日か不明）。本文に 2026-10-07 と 2026-06-15 の更新 |
| [Use Claude Code with your Pro, Max, or Ultra plan](https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-max-or-ultra-plan) | 絶対日付なし |
| [Consumer Terms of Service](https://www.anthropic.com/legal/consumer-terms) | Effective 2025-10-08（版履歴は未確認） |
| [headless](https://code.claude.com/docs/en/headless) | 日付の表示なし（バージョン番号の言及あり） |
| [overview](https://code.claude.com/docs/en/overview) | 日付・版の表示なし |

## 1. 結論

**Consumer Terms に、自動化・スクリプトによるアクセスを禁じる規定がある（API キー経由、または Anthropic が明示的に許可した場合を除く。§2.2）。Claude Code の無人・定期実行がこの規定に当たるか、例外に当たるかは確認できなかった。サブスクリプション認証での無人・定期実行の許可は確認できず、Claude Code の無人・定期実行に限った禁止の明記も確認できなかった。判断できない（人間の判断保留：HD-3）。** 以下の引用は読み取り担当の報告で、原文照合は未実施。

製品開発（設計と、AI を呼び出さない機能の開発）は、この結論を待たずに進められる。提供元への問い合わせは、製品開発の必須条件にしない（人間の指示 2026-12-14）。

## 2. 整理（事実・解釈・未確認）

### 2.1 サブスクリプション認証と「通常の利用」

| 区分 | 内容 |
| --- | --- |
| 【事実】 | 「OAuth authentication is intended exclusively for purchasers of Claude Free, Pro, Max, Ultra, Team, and Enterprise subscription plans and is designed to support ordinary use of Claude Code and other native Anthropic applications.」（Legal and compliance、「Authentication and credential use」） |
| 【事実】 | 「Advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of Claude Code and the Agent SDK.」（同、「Acceptable use」） |
| 【解釈】 | 認証方式は「通常の利用」のためのものと書かれている。無人・定期・常時の実行が「通常の利用」に含まれるかは、書かれていない |
| 【未確認】 | 「通常の個人利用」の範囲の定義（量・時間帯・自動化の程度） |

### 2.2 自動化・スクリプトによるアクセス

| 区分 | 内容 |
| --- | --- |
| 【事実】 | 「Except when you are accessing our Services via an Anthropic API Key or where we otherwise explicitly permit it,」「to access the Services through automated or non-human means, whether through a bot, script, or otherwise.」（Consumer Terms、§3 の項目 7。直前の語は禁止事項の列挙） |
| 【解釈】 | Consumer Terms の文面では、API キー経由か、Anthropic が明示的に許可した場合を除き、スクリプトによるアクセスは禁止の側に読める |
| 【事実】 | headless に「Add the `-p` (or `--print`) flag to any `claude` command to run it non-interactively.」、「Pass `--permission-prompts none` when nobody is available to answer permission prompts, for example in a scheduled job.」がある。overview に定期実行（Cloud / Desktop scheduled tasks、`/loop`）と CI（GitHub Actions、GitLab CI/CD）の記載がある |
| 【解釈】 | 非対話実行・定期実行が**機能として存在する**ことは確認できた。ただし、それらの記載が Consumer Terms の「explicitly permit」に当たるかは、書かれていない |
| 【未確認】 | headless・overview に、認証方式（`--bare` 以外）、利用規約、legal-and-compliance へのリンク、利用枠の条件の記載は**ない**（読み取り担当の報告）。cron や無人の夜間・常時実行そのものについての許可・禁止も記載がない。**これらは人間の原文確認が済むまで確定しない** |

### 2.3 製品・サービスを作る開発者と、資格情報

| 区分 | 内容 |
| --- | --- |
| 【事実】 | 「Developers building products or services that interact with Claude's capabilities, including those using the Agent SDK, should use API key authentication through Claude Console or a supported cloud provider.」（Legal and compliance） |
| 【解釈】（原文の引用ではない要約） | 第三者の開発者が、利用者のプラン資格情報を通して要求を送ること、Claude.ai の資格情報やセッショントークンを収集・保管・仲介することは許されない、という趣旨の記述（同ページ） |
| 【事実】 | 「You may not share your Account login information, Anthropic API key, or Account credentials with anyone else.」（Consumer Terms、§2） |
| 【解釈】 | 「should」であり禁止の語ではない。個人が自分用に作る自動化ツールが「製品・サービス」に当たるかは書かれていない。AI夜勤を第三者へ配布する場合は別の論点（各利用者が自分の契約で認証する形かどうか） |
| 【事実】 | 「Anthropic reserves the right to take measures to enforce these restrictions and may do so without prior notice.」（Legal and compliance） |
| 【未確認】 | 自分の API キーの発行・管理を妨げない趣旨の記述（検索の要約で見たもので、原文の引用は得ていない。**許可の根拠としては使わない**） |
| 【未確認】 | 改変していない Claude Code に自分のサブスクリプションでサインインすることを妨げない趣旨の記述。読み取り担当は引用の形で報告したが、人間による原文の照合はない。**許可の根拠としては使わない** |
| 【未確認】 | 認証方式の制限（remove / disable / restrict）に関する条項（Legal and compliance の「Can customers offer Claude Code in their products?」節）が、個人の自動化ツールに及ぶか。条項は製品・ホスティングの文脈で書かれているが、適用範囲は未確認。また、独立レビューは、検索の要約をもとに「use case ごとの許可された認証方式は sales へ問い合わせる」という趣旨の記述に言及したが、**読み取り担当の引用には含まれておらず、未確認** |

### 2.4 利用枠・課金

| 区分 | 内容 |
| --- | --- |
| 【事実】 | Pro と Max には5時間の上限と週間の上限があり、Claude と Claude Code で共有される。「meaning all activity in both tools counts against the same limits.」（サポート記事） |
| 【事実】 | Max・Ultra には、別に特定のモデル（記事では Fable）の週間上限がある（サポート記事） |
| 【事実】 | プランでサインインしている場合、Agent SDK と `claude -p` は「still draw from your subscription limits」。2026-10-07 の更新の本文と、2026-06-15 の更新（「We've paused the previously-announced changes to Claude Agent SDK usage」「For now, nothing has changed」）に同じ趣旨の記載がある（Agent SDK のサポート記事。読み取り担当の引用で、原文照合は未実施）。一時停止された変更が再開するかは書かれていない。**版による記述の違い（独立レビューが検索の要約で指摘した Ultra の記載を含む）は【未確認】で、原文の確認が要る** |
| 【事実】 | 上限に達すると、Claude Code は API クレジットの使用などを選ぶ案内を出す。API クレジットは標準の API 料金で請求される。「Decline the API credit option when presented.」。プラン認証のみにする手順（`claude auth logout` のあと `claude auth login`）が記載されている。環境変数 `ANTHROPIC_API_KEY` があると、サブスクリプションではなく API キーが使われ、API 課金になる（サポート記事） |
| 【事実】 | `--bare` は「doesn't use your subscription login」で、API キーが要る。`--bare` は「the recommended mode for scripted and SDK calls」で、将来 `-p` の既定になる予定（headless） |
| 【事実】 | `--bare` なしの `claude -p` は、作業フォルダの設定にあるフックと MCP サーバを、信頼の確認なしに実行する（headless の警告） |
| 【事実】 | `--output-format json` の結果に `total_cost_usd` が含まれる（クライアント側の見積りで、実際の請求と異なりうる）。`--max-budget-usd` で上限を設けられる（headless）。**課金・費用の記録と上限の仕組みは、headless に書かれている。** 利用規約・認証方式・利用枠の条件の記載がないという意味ではない（§2.2 の【未確認】を参照） |
| 【未確認】 | Haiku がどの枠に数えられるか。サブスクリプションの枠を使い切った後の挙動の全体（案内に従わない限り課金されない、という読みは【解釈】）。Consumer Terms の後の版の有無 |

## 3. 判断できない事項（HD-3：保留）

- 無人・定期・夜間・常時の実行が、サブスクリプション認証で許されるか。
- `claude -p`・スクリプトからの呼び出しが、Consumer Terms の自動化の禁止にどう関わるか。headless・overview の機能の説明が、「explicitly permit」に当たるか。
- 個人が自分用に作る自動化ツールが「製品・サービスを作る開発者」に当たるか。
- 「通常の個人利用」の範囲。
- 利用ポリシー・Commercial Terms は未読。

**人間の決定（2026-12-14）：** HD-3 は判断保留。上の記載だけでは、サブスクリプション認証による継続的な無人実行が許可されているとは判断しない。**利用条件を確認できていない実行方式での無人の実運用は承認しない。API 利用や追加課金への自動切り替えも承認しない**（HR-32、SC-13）。製品の設計と、AI を呼び出さない機能の開発は止めない。提供元への問い合わせは、必要に応じて検討し、製品開発の必須条件にはしない。

## 4. 設計への含意（提案。決定ではない）

1. コアは、認証方式と AI サービスを差し替えられる構造にする（HR-11、HR-29）。
2. 規約に関わる動作（無人実行の有無、認証方式、利用量の記録）を、設定として明示し、記録する。**無人実行の有効化は、利用条件の確認の記録と人間の承認を条件にする**（有効化の仕組みは設計で扱う）。判断できない状態を、設計が「許可」として固定しない。
3. **追加課金の防止（SC-04）に使える事実：** `ANTHROPIC_API_KEY` の有無を実行前に確認できる。上限到達時の API クレジットの案内を拒否する手順がある。実機では未確認。
4. **`--bare` を使う設計は、API キー認証になり従量課金になりうるため、HR-10・SC-13 に反する。** 採用するかは人間の判断が要る。自動で切り替えない。
5. **`--bare` なしの `claude -p` は、作業フォルダの設定のフック・MCP を信頼確認なしに実行する：** 対象プロジェクトの設定の読み込みを、実行環境・起動方式の設計で扱う（SC-01・SC-08）。
6. **プラン認証のみにする設定について：** サポート記事は利用者自身の設定として手順を示している。一方、Legal and compliance は、製品・ホスティングの文脈で認証方式を remove・disable・restrict してはならないと述べる**（読み取り担当の引用。個人の自動化ツールへの適用範囲は未確認：CK-01-3）**。AI夜勤が認証設定をどう扱うか（例：利用者の設定の確認のみ、書き換えない）は、**設計前に原文で確かめる**（§5 の CK-01-3）。
7. **利用枠：** 人間の通常の AI 利用と同じ枠を使う。枠の使い切り時の費用は、案内に従わなければ生じない見込みだが**【未確認】**（追加費用なしと断定しない）。
8. **選択肢（段階2で扱う）：**

| 案 | 内容 | 利点 | 課題 |
| --- | --- | --- | --- |
| A | サブスクリプション認証で、人間が規約の判断を引き受けて運用する（HD-3 の後） | 追加の課金は生じない見込み（**未確認**。枠の使い切り時の案内を拒否する設定が前提） | 規約上の判断不能が残る。強制措置が通知なしでありうる |
| B | API キーで運用 | 自動化・製品用途の規約に合う側 | 従量の費用。HR-10・R-09-01・SC-13 と合わない。**自動で切り替えない** |
| C | 人間が起動し、在席して監督する半自動 | 通常利用に近い | 「寝ている間に進める」という目的と合わない。**どこまでを有人とみなすかは人間が決める（HD-3 の後）。承認していない** |
| D | 提供元へ問い合わせて確認する（利用ケースごとの認証方式の確認先は未確認） | 判断不能を解ける可能性 | 外部への送信は人間の承認が要る。回答の期限は不明。**必須にしない** |

## 5. 残る確認事項（別管理。製品開発を止めない）

| ID | 確認事項 | 状態 |
| --- | --- | --- |
| CK-01-1 | §2 の【未確認】の原文確認（人間が公式ページを読む、または次の調査で扱う） | 未実施 |
| CK-01-2 | 利用ポリシー・Commercial Terms・Agent SDK のドキュメントの確認 | 未実施 |
| CK-01-3 | 認証方式の制限に関する条項の適用範囲（§4 の 6） | 未実施 |
| CK-01-4 | 提供元への問い合わせの要否（必要に応じて人間が判断。必須にしない） | 保留 |
| CK-01-5 | 利用条件の定期的な再確認（規約は変わる）の時期と方法 | 設計課題（段階2） |

**追加調査は現時点で不要**（人間の指示 2026-12-14）。上の項目は未確認として別管理し、実運用の開始の判断（HD-3）が近づくか、人間が指示するまで、追加調査を行わない。

## 6. 出典の一覧

- <https://code.claude.com/docs/en/legal-and-compliance>
- <https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan>
- <https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-max-or-ultra-plan>
- <https://www.anthropic.com/legal/consumer-terms>
- <https://code.claude.com/docs/en/headless>
- <https://code.claude.com/docs/en/overview>
