# AI夜勤（ai-night-shift）

**寝ても覚めても、開発をお安く。**

AI夜勤は、個人開発の仕事を自然言語で受け取り、AIが計画、分解、実行、検証を進める自律型AI作業基盤の構想です。要求を満たす品質を維持しながら、人間の作業時間と費用を抑えることを「MM思想」と呼びます。大きな仕事を必要なところだけ再帰的に分ける「クイック思考」により、安価なAIでも扱える粒度まで落とし込めるかを検証します。

既存プロジェクトに専用フォルダをコピーし、人間が自然言語でバックログに要求を登録する利用形態を想定しています。AIが成果を少しずつ積み上げ、人間は必要に応じて成果を確認し、次の要求を登録します。プログラム開発に加え、調査、文書整備、データ分析、実験などにも使えることを目指します。

## 開発状況

初回独立レビューは **CONDITIONAL GO** でした。F-01〜F-06 の全件解消を確認したレビューの判定は **GO** で、N-01 の軽微な文言修正を反映して要求ベースラインを確定しました。次工程は、Claude Code の実行インターフェースを事前検証する技術スパイクです。技術的な実現性は未検証です。

PoC の Phase 1 では、CLI に一つの要求を渡し、Claude Code の Haiku で分解から検証・統合まで進め、成果物と実行証跡を得られるかを確認します。Phase 1 の成立を確認した後、Phase 2 で方式を比較します。

## ドキュメント

| 文書 | 内容 |
| --- | --- |
| [構想](docs/CONCEPT.md) | 開発背景、MM思想、クイック思考、運用の全体像 |
| [要求仕様](docs/REQUIREMENTS.md) | 確定した要求ベースライン。要求IDと出典 |
| [設計判断](docs/DECISIONS.md) | 確定事項と理由、設計案、未検証の仮説、未決事項 |
| [PoC計画](docs/POC_PLAN.md) | Phase 1 の実現性検証と Phase 2 の比較実験 |
| [開発バックログ](BACKLOG.md) | AI夜勤自身の今後の開発課題 |
| [AI作業ルール](AGENTS.md) | AI夜勤自身のリポジトリで作業するときのルール |
| [原始要求](docs/sources/INITIAL_REQUIREMENTS.md) | 初回の立ち上げ指示全24節の原文 |
| [初回独立レビュー](docs/reviews/initial-requirements-review-01.md) | Claude Code のレビュー結果全文。判定は CONDITIONAL GO |
| [確認レビュー](docs/reviews/initial-requirements-review-02.md) | Claude Code の確認レビュー結果全文。判定は GO |

## リポジトリとライセンス

- [GitHubリポジトリ](https://github.com/arimoto1-beep/ai-night-shift)
- [MITライセンス](LICENSE)
