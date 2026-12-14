# AI夜勤（ai-night-shift）

**寝ても覚めても、開発をお安く。**

AI夜勤は、個人開発の仕事を自然言語で受け取り、AIが計画、分解、実行、検証を進める自律型AI作業基盤の構想です。要求を満たす品質を維持しながら、人間の作業時間と費用を抑えることを「MM思想」と呼びます。大きな仕事を必要なところだけ再帰的に分ける「クイック思考」により、安価なAIでも扱える粒度まで落とし込めるかを検証します。

既存プロジェクトに専用フォルダをコピーし、人間が自然言語でバックログに要求を登録する利用形態を想定しています。AIが成果を少しずつ積み上げ、人間は必要に応じて成果を確認し、次の要求を登録します。プログラム開発に加え、調査、文書整備、データ分析、実験などにも使えることを目指します。

## 開発状況

初回独立レビューは **CONDITIONAL GO** でした。F-01〜F-06 の全件解消を確認したレビューの判定は **GO** で、N-01 の軽微な文言修正を反映して要求ベースラインを確定しました。

技術スパイク01では、Python から Claude Code を逐次起動し、Haiku 5.5 の構造化応答とモデル・使用量の証跡を取得しました。独立レビューの判定は **GO** でした。[検証報告書](docs/spikes/CLAUDE_CODE_INTERFACE.md)

Phase 1 の模擬実装は最終独立レビューで **GO** となり、ベースライン `milestone/poc-phase1-mock` を確定しました。隔離環境の構築準備は **条件付きGO** となり、`milestone/poc-phase1-isolation-preparation` で記録しました。Hyper-V の有効化は、管理者の実行環境の保護と再起動待ちの解消を確認するまで保留です。Claude Code アダプターの実装開始は保留です。Haiku の実機実行には、残課題への対応と C-1〜C-7 の確認が必要です。 [構築準備](docs/design/POC_PHASE1_ISOLATION_PREPARATION.md) [次工程](BACKLOG.md#phase-1-handoff)

2026-12-09 に方針を転換し、実行基盤の開発を一旦凍結して、クイック思考そのものの研究を先行しています。これまでの設計・実装・構築準備の資産は維持します。最初の予備実験 QT-P01 では、同じ仕事を Haiku に3方式（通常、一括分解、クイック思考）で行わせて比較します。12実行を完了し、全方式が両題材で完全正答でした（題材が易しすぎた）。途中では分解が原因の失敗が起きていました。 [予備実験の計画](docs/research/QUICK_THINKING_PILOT_01.md) [結果](docs/research/QUICK_THINKING_PILOT_01_RESULTS.md)

PoC の Phase 1 では、CLI に一つの要求を渡し、Claude Code の Haiku で分解から検証・統合まで進め、成果物と実行証跡を得られるかを確認します。Phase 1 の成立を確認した後、Phase 2 で方式を比較します。

## ドキュメント

| 文書 | 内容 |
| --- | --- |
| [構想](docs/CONCEPT.md) | 開発背景、MM思想、クイック思考、運用の全体像 |
| [要求仕様](docs/REQUIREMENTS.md) | 確定した要求ベースライン。要求IDと出典 |
| [追加要求](docs/REQUIREMENTS_ADDENDUM.md) | 実行環境への依存を減らす ENV-01〜ENV-05 と出典 |
| [設計判断](docs/DECISIONS.md) | 確定事項と理由、設計案、未検証の仮説、未決事項 |
| [PoC計画](docs/POC_PLAN.md) | Phase 1 の実現性検証と Phase 2 の比較実験 |
| [開発バックログ](BACKLOG.md) | AI夜勤自身の今後の開発課題 |
| [AI作業ルール](AGENTS.md) | AI夜勤自身のリポジトリで作業するときのルール |
| [原始要求](docs/sources/INITIAL_REQUIREMENTS.md) | 初回の立ち上げ指示全24節の原文 |
| [初回独立レビュー](docs/reviews/initial-requirements-review-01.md) | Claude Code のレビュー結果全文。判定は CONDITIONAL GO |
| [確認レビュー](docs/reviews/initial-requirements-review-02.md) | Claude Code の確認レビュー結果全文。判定は GO |
| [技術スパイク01](docs/spikes/CLAUDE_CODE_INTERFACE.md) | Claude Code の実測結果と Phase 1 への引き継ぎ |
| [技術スパイク01の独立レビュー](docs/reviews/claude-code-interface-spike-review-01.md) | Phase 1 設計の判定は GO。実行開始前条件 C-1〜C-7 を提示 |
| [Phase 1 模擬実装](docs/design/POC_PHASE1_MOCK.md) | 模擬実装の設計、確認結果、再現手順 |
| [予備実験 QT-P01](docs/research/QUICK_THINKING_PILOT_01.md) | クイック思考の研究の最初の比較実験の計画。仮説、題材、3方式、評価、上限 |
| [予備実験 QT-P01 の結果](docs/research/QUICK_THINKING_PILOT_01_RESULTS.md) | 12実行の結果、分解・検証の事例、仮説の考察、改善候補 |
| [PoC の成果の整理](docs/POC_OUTCOMES.md) | QT-P01〜QT-P12 の目的・結果、有効だった方式・確認できなかった方式、知見、原則、未解決の問題、製品版の条件、研究候補 |
| [PoC の実装の調査](docs/POC_IMPLEMENTATION_SURVEY.md) | 現在のコードの構造の静的な調査。改修と新規の利点・課題 |
| [製品版の要求整理の引き継ぎ資料](docs/PRODUCT_REQUIREMENTS_HANDOFF.md) | 新規設計の担当AI向け。人間の要求・PoC の事実・知見・安全条件・未解決・研究候補・要判断を区別 |
| [製品版の実行環境の整理（ENV-01〜05）](docs/PRODUCT_ENVIRONMENT_OPTIONS.md) | 各要求の選択肢・利点・課題・推奨案。実行環境は未決定 |
| [設計担当AIへの初回指示文](docs/PRODUCT_DESIGN_KICKOFF_PROMPT.md) | 新しいセッションで製品版を新規設計する担当AI に最初に渡す指示 |

## リポジトリとライセンス

- [GitHubリポジトリ](https://github.com/arimoto1-beep/ai-night-shift)
- [MITライセンス](LICENSE)
