# 引き継ぎ資料：MVP-2 完成時点（2026-12-14）

新しいセッションから開発を再開するための資料。**最新の引き継ぎは [HANDOFF_AFTER_MVP3A.md](HANDOFF_AFTER_MVP3A.md)（MVP-3a 完成時点）。****次の開発段階には、人間の指示があるまで進まない。** 会話は日本語。認証情報・機密を文書・コミットに含めない。作業ルールは [AGENTS.md](../../AGENTS.md)。

## 1. 到達状況
- **MVP-0・MVP-1・MVP-2 が完成**（タグ `milestone/product-mvp0`・`-mvp1`・`-mvp2`）。MVP-2 は、**人間の監督下で使う `no_exec` 方式**が対象（完成の記録：[MVP2_STATUS.md §8](MVP2_STATUS.md)）。
- 流れ：`ans add`（要望）→ `plan`（整理）→ `allow [--review]`（実行許可。R2＝人間レビュー指定）→ `run`／`resume`（実行→独立した AI の確認）→ `result`／`review`／`morning`（確認）→ `revise`／`revert`（修正＝新しい版）→ コードは `export`（取り出し）→ `confirm`（人間の確認の登録）→ `adopt`（正式採用）。
- 実装：Python 3.11+ 標準ライブラリのみ（`ai_night_shift/`）。試験は `python -m unittest discover -s tests`（344 件）。通常のデータは `ai_night_shift/data/`（Git 管理外。**変更しない**）。環境変数 `ANS_DATA`・`ANS_POLICY` で別の場所・方針を使う。
- 主な文書：[MVP2_STATUS.md](MVP2_STATUS.md)（要素ごとの現在地・最終確認・設計変更の承認）、[MVP2_COMPLETION_PLAN.md](MVP2_COMPLETION_PLAN.md)（N-4・R2・中断再開の実施結果、HD-4 の整理）、[S1_USAGE.md](S1_USAGE.md)（使い方）、[ENV_NATIVE_DESIGN.md](ENV_NATIVE_DESIGN.md)・[ENV_DELEGATION_DESIGN.md](ENV_DELEGATION_DESIGN.md)（環境・委譲の設計）、[REAL_CODE_APPLICATION.md](REAL_CODE_APPLICATION.md)（コードの実 AI 試行）。

## 2. 守る制約（人間の方針）
- 仮想環境（VM・WSL2・Docker）は会社で禁止。**前提にしない**。管理者権限・専用アカウント・OS の隔離も前提にしない。AI夜勤専用の開発環境は作らない。WSL2/bwrap は任意の最小限のバックエンドのみ。
- 既定は `no_exec`（AI はツールなし。生成コードは AI夜勤が実行しない）。**`no_exec` の成功を、隔離能力を確認した証拠として扱わない。**
- 実 AI は Haiku のみ・上位モデルへの自動切り替えなし・追加課金なし。実 AI の呼び出し、生成コードの実行、データの変更、公開は、**その都度、人間の承認**。
- 安全の緩和は、実験の途中で勝手にしない（止めて報告）。後から基準を厳しくして過去の判定を変えない（再評価は別に追加）。品質に必要な検証を、費用のために削らない（Haiku の呼び出し増は許容）。
- 受け入れ基準・参照実装・確認データは、実行・検証する AI に渡さない（リポジトリ外の `d:\work\ans-trial-kakei-baseline\` など）。

## 3. 未確認のまま記録している事項（確認済みとして扱わない）
init の `skills`・`agents` の有効・無効／組み込みプラグイン（テレメトリ）の送信先・内容／設定類が読み込まれないこと／AI サービス側の利用枠への計上／シンボリックリンクの検査／他の OS・ファイルシステム／コードの自動実行に必要な隔離能力／質問の往復・上限到達・`ans stop`・安全停止の実 AI／コード成果物の `revise`・中断再開／`--anyway`／発見した仕事の出現／許可の失効の実データでの通し／実利用での不便（Inbox 登録の導線ほか）。**HD-3（利用条件）は保留。** 権限の拡大・無人運用の前に、必要な安全性を改めて確認する。

## 4. 今後の開発候補（維持。着手は人間の指示後）
- **N-3**（独自の隔離環境。保留）／**S6**（定期実行・無人運用・利用枠。MVP-3。**設計と実装計画は [S6_PLAN.md](S6_PLAN.md)（2026-12-15）。承認待ち**）／**クイック思考**（実装しない方針。人間の指示）。
- **既存開発手段への委譲**（Claude Code など。状態 A 利用できる／B 有人委譲許可／C 無人委譲許可。[ENV_DELEGATION_DESIGN.md](ENV_DELEGATION_DESIGN.md)。Claude Code の事実は未検証）。
- **受け入れ基準の作成支援**（重要な将来候補。[MVP2_STATUS.md §5](MVP2_STATUS.md)）。
- 自然言語の指示による新しい要望の、少ない操作での登録／コード全文を人間が読むことを必須にしない安全確認／採用記録への R2 の明記（人間の判断で当面不要）。

## 5. 参照用の試行データ（リポジトリ外・変更しない）
`d:\work\ans-trial-data`（家計集計の採用済み成果物。16 ファイル、SHA-256 `c972b00e…4903`）、`d:\work\ans-trial-data2`（献立案。R2 で採用）、`d:\work\ans-trial-data3`（`ai-check` の証跡）、`d:\work\ans-trial-data-n4`（N-4 実利用の複製）。通常のデータ（41 ファイル、`d11accaa…998d`）は不変。

## 6. 再開時の最初の手順
1. `git status`・`git log` で状態を確認（完成時点は `milestone/product-mvp2`）。2. 全テストを実行。3. 人間に、次の段階（上の候補のどれか、または別の指示）と承認の範囲を確認する。4. 承認前に、実 AI・生成コードの実行・実装をしない。
