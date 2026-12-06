# Claude Code用VMの構築準備レビュー 指摘対応記録

2026-12-06の最終独立レビューでは、P-1〜P-4はすべて解消し、独立試験92件が合格、PowerShell構文エラーは0件。構築準備ベースラインは**条件付きGO**。Hyper-Vの有効化はR-1・R-2の解消まで保留する。

前回と最終の独立レビューは、人間から受領した判定の要約と、前回レビュー原文から転記された修正前3ファイルのSHA-256を記録した。レビュー原文全文の入手・非公開保全と、公開候補がある場合の原文との照合は未了。全文の入手後はGit管理外に保全し、公開候補を別途点検する。

## 指摘と変更箇所

| ID | 修正 | 差分レビューの対象 |
| --- | --- | --- |
| P-1 | `Inspect` にCBS・Windows Update・ファイル名変更の再起動待ちとC:の空きを表示。有効化は待ちがある場合と判定不能の場合に停止する。Windows Updateの再起動を別工程にした。 | 指標の読み取りと判定不能の扱い、`Enable-WindowsOptionalFeature` 直前の停止条件、再起動前チェックリスト。 |
| P-2 | 管理者専用領域で3ファイルを照合する手順と、プロセス単位の `RemoteSigned` を候補として記録。両エントリースクリプトで `Common.ps1` の固定ハッシュを実行前に確認する。 | 管理者による初回の信頼確立、依存ファイルのハッシュ、LF固定、通常ユーザーによる差し替えができない配布先。 |
| P-3 | 一般ユーザー用の取得領域とVM保管領域を分離。既存パス・ローカルNTFS・ボリューム別名・親子関係・リパースポイントとACLを確認し、検証不能なら停止する。ISO・署名・チェックサムの保護コピーを再検証し、VM作成時は保護コピーのダイジェストを照合する。 | 所有者・許可ACE・祖先の置換権限の判定、保護コピーの署名確認とVMへの接続、運用でのACL・実効アクセス確認。 |
| P-4 | 復旧は登録済み実験資産を人間が特定して実施する。Hyper-V無効化の対象から `VirtualMachinePlatform` を除外し、再起動後にWSL 2、Docker Desktop、ネットワークを確認する手順を明記。 | 復旧対象、承認、再起動後の確認。自動削除・ロールバックの追加はなし。 |

[構築手順と復旧手順](../design/POC_PHASE1_ISOLATION_PREPARATION.md) [L-1〜L-5の開始条件](../../BACKLOG.md#claude-vm-next-gates) [スクリプトの修正前後のGit差分](phase1-claude-vm-preparation-scripts.patch)

<a id="approved-script-hashes"></a>

## 修正前と最終レビュー承認版のSHA-256

修正前の期待値は、人間が前回の独立レビュー原文から転記した完全なSHA-256。承認版の3ファイルを作業用コピーに取り、`core.autocrlf=false` を指定して保存済み差分を逆適用した。復元した全3ファイルの実バイトのSHA-256は修正前の期待値と一致した。現行の3ファイルと、復元ファイルに同じ差分を正適用した3ファイルも、最終レビュー承認版の期待値と一致した。照合はシステム標準の Windows PowerShell をプロファイルなしで起動し、モジュール探索経路をシステム領域に限定して自動読み込みを無効にした上で、.NETのSHA-256で行った。これにより前回のレビュー対象からP-1〜P-4の修正、最終差分レビューまでの追跡性を確認した。

| ファイル | 修正前 | 最終レビュー承認版 |
| --- | --- | --- |
| `Common.ps1` | `73152D19A7E4A86E17295634744BF5B64A356C457C8878AC325BBC9F9B65C076` | `E31B04B34EDD0E5328F0DED472E9E7B9A3587E42ED8EE5903693007689FE45F6` |
| `Prepare-HyperV.ps1` | `8C99A165A6E1D04748DF6C7A306C425F4D382D43A28470B332A342BD2DCECDBA` | `02A57B90D2904EB3D570F6DE6438D8394644D966A3BEBF6F811597C008C659A4` |
| `UbuntuMedia.ps1` | `E1D234208820C49B996A9434A0D5D03DBBE37125E2A8BFC5920ED9AF156980AC` | `0AB90432AF74EBF7960F898ABB51DF7D47B82A59A21E71D24C3FA462CDF5A504` |

Git差分は作業開始時の3ファイルと修正後の3ファイルを `git diff --no-index` で比較したもの。その他のレビュー対象は、LFを固定する `.gitattributes`、追加試験、構築準備文書、BACKLOGの差分。管理者は実作業で使う保護コピーを実行直前にも照合する。 [管理者用スクリプトの実行手順](../design/POC_PHASE1_ISOLATION_PREPARATION.md#admin-powershell)

<a id="restart-readiness"></a>

## R-1・R-2の実行前条件

**R-1**。管理者のPowerShellモジュール探索経路とハッシュ照合の保護を構築手順に反映した。管理者による保護領域の実効アクセス、モジュールとコマンドの出所、実行方法の現地確認は有効化前に残る。 [管理者用実行環境](../design/POC_PHASE1_ISOLATION_PREPARATION.md#admin-powershell)

**R-2**。人間によるWindows Updateの再起動は実施済み。以下は2026-12-06の比較。今回の読み取り専用確認ではレジストリを照会し、非昇格の `Inspect` でも同じ再起動待ちの判定を得た。

| 項目 | 独立レビュー時点 | 今回の再確認 |
| --- | --- | --- |
| CBSの再起動待ち | 解消 | なし |
| Windows Updateの再起動待ち | 解消 | なし |
| `PendingFileRenameOperations` | 削除予約7件 | 削除予約7件。全件で移動先は空。対象は全件現存し、リパースポイントは検出されなかった。 |
| Cドライブの空き | 約16.1 GiB | 約18.9 GiB |

削除予約の内訳は Gaming Services のシステム領域にある旧DLL系ファイル1件、Edgeの一時領域にある旧実行ファイル1件とディレクトリ2件、Copilotの一時領域にある旧実行ファイル1件とディレクトリ2件。製品の更新・後処理に関連する可能性がある。再起動で削除できなかったか、起動後に更新側が登録したか、ファイル使用中だったかは未確認。Hyper-Vの有効化は保留し、管理者の判断を待つ。複数回の再起動後も残る場合は、各製品の更新・インストーラーログと予約の変化を照合し、公式の更新完了・修復手順の要否を報告する。予約の削除・書き換え・停止判定の無効化は行わない。

## 確認結果と公開対象

- 確定時の回帰試験は92件合格。内訳はコア56件、Claude Codeインターフェースの技術スパイク7件、ダミー通信設定3件、PowerShell 26件。PowerShellの回帰試験はGit作業ツリー外の一時領域を使い、非昇格で実施した。PowerShell 4ファイルの構文エラーは0件。ゲストのシェルスクリプトは `bash -n` を通過した。 [PowerShellの回帰試験](../../ops/phase1-isolation/tests/test_preflight.ps1)
- 保護領域の本番ACLと実効アクセス、保護ISOの再検証、Hyper-Vの有効化・復旧・再起動後の既存環境は未検証。`gpgv` 本体と依存DLLの探索経路の保護を、ISO署名検証を始める前の確認事項として登録した。 [後続工程の開始条件](../../BACKLOG.md#claude-vm-next-gates)
- 公開対象のGit差分を点検し、確定済み模擬実装は `milestone/poc-phase1-mock` と一致した。Markdown 29ファイルの内部リンク358件を照合した。差分証跡の空行を表す文脈記号11箇所は、逆適用で使う元の形式を保った。AI実験室の参照2ファイルは、2026-12-06に匿名HTTPSで個別にHTTP 200を再確認した。 [Docker試験ファイル](https://raw.githubusercontent.com/arimoto1-beep/ai-experiment-lab/main/tests/test_agentic_docker.py) [Docker検証記録](https://raw.githubusercontent.com/arimoto1-beep/ai-experiment-lab/main/analysis/agentic_docker_validation_20261018.md)
