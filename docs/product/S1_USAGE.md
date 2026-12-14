# S1（MVP-0）即時登録の使い方

作成 2026-12-14。製品版はリポジトリ直下の `ai_night_shift/`、テストは `tests/`。PoC は `poc/` へ移した（内容は変更していない）。Python 3.11 以上、標準ライブラリのみ。AI・ネットワーク・Git の操作（`init` を除く）は使わない。

## 起動
- Windows：`ai_night_shift\ans.cmd ...`（PATH の通った場所へ `ans.cmd` のショートカットかコピーを置くと、どこからでも `ans` で呼べる。コピーする場合は、中の `%~dp0..` を `ai_night_shift` の1つ上のフォルダの絶対パスに直す）。
- Linux/macOS：`ai_night_shift/ans`（`chmod +x` が必要）。
- どこでも：リポジトリ直下で `python -m ai_night_shift ...`。

## 最初の1回
`ans init`：データの場所（`ai_night_shift/data/`）を作り、`.git/info/exclude` に `/ai_night_shift/data/` を1行追記する（既存の内容は維持、繰り返しても重複しない、`.gitignore` は変更しない、すでに追跡中のファイルがあれば報告だけ）。**この作業ツリーでは実行済み。**

## 日常の操作
| やりたいこと | コマンド |
| --- | --- |
| 思いついたことを登録 | `ans "新しい要望の文"`（または `ans add "..."`、標準入力 `... \| ans add`、`ans add --file メモ.txt`） |
| 一覧 | `ans list`（`-n 20` で直近20件、`--all` で削除済みも） |
| 1件を見る | `ans show <ID の先頭の数文字>`（`--raw` で本文だけ） |
| 置いたファイルの取り込み | `ai_night_shift/data/drop/` にファイルを置き、`ans import`（`list` でも取り込まれる。元のファイルは `drop/imported/` に残る） |
| 誤字などの訂正（前の版は残る） | `ans amend <ID> "新しい文"` |
| 機密の部分を消す（前の版も残さない） | `ans redact <ID> --match "消したい文字列"` |
| 誤登録の削除（墓標だけ残る） | `ans delete <ID> --reason 理由` |
| 異常終了の後・念のため | `ans doctor`（途中で落ちた登録の復元、不一致の検出。原文は消さない） |

- 登録は拒否されない（空の内容だけ除く）。同じ内容は重複の印が付くだけ。機密らしい表現は印と注意が出るが、保存は止まらない（外部へ送られることもない：S1 は外部通信をしない）。
- AI・自動処理は原文を変更しない。訂正・削除は人間が上のコマンドで行い、操作は `data/events/events.jsonl` に記録される（本文の値は記録しない）。
- データはすべて `ai_night_shift/data/`（Git 管理外）。バックアップはこのフォルダのコピー。保存先を変えるには環境変数 `ANS_DATA`。

## 試験
- 製品版：リポジトリ直下で `python -m unittest discover -s tests`。
- PoC：`cd poc` してから `python -m unittest discover -s tests`（同名パッケージがあるため）。

## 既知の制約（S1）
- 機密の検出は最善努力で、保証ではない。ロックと置換の再試行は Windows と Linux の両方を想定するが、**実機の Linux では未確認**（この環境は Windows のみ）。
- `ans` を PATH から呼ぶ導入は手作業（上記）。
- バックログ（`BACKLOG.md`）の取り込みは行っていない（人間が選ぶ）。

## S2（整理：平面バックログ分解）の操作 — Fake のみ・実 AI は未接続

実 AI は未接続（未承認）なので、`ans plan` は `--fake`（意味を理解しない簡易 Fake。試験用）でしか動かない。**実データに `--fake` を使わないこと**（1件の原文＝1つの仕事にするだけで、意味のある整理ではない）。

| 操作 | コマンド |
| --- | --- |
| 未整理の原文を仕事に整理 | `ans plan`（実 AI 接続後）／`ans plan --fake`（試験用） |
| バックログ（優先順） | `ans backlog`（`--all` で取り消し済みも） |
| 仕事の詳細と、完了の条件ごとの原文の対応 | `ans item <T001 または 1>` |
| 優先順を変える | `ans move T003 --top`（`--bottom`／`--before T001`／`--after T001`） |
| 仕事を取り消す | `ans cancel T002 --reason 理由` |
| ご回答待ちの質問／回答 | `ans questions`／`ans answer D001 "回答"` |
| 機密の疑いで送信保留になった原文を、送ってよいと記録 | `ans release <原文ID>` |
| AI 呼び出しの記録の要約 | `ans ledger` |

質問は、目的・使い方・期待する動作・守ってほしい条件・優先順位に限る。技術的な選択や、調べれば分かることは利用者に聞かず、調査の仕事になる。
