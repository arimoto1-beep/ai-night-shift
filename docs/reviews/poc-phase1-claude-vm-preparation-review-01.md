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

<a id="restart-approval-review"></a>

## R-2個別承認の独立レビュー確定

2026-12-06。人間から受領した独立レビュー結果により、個別承認機能を確定した。独立試験136件はすべて合格し、確認事項11項目はすべて充足。重大・中程度の指摘はなく、追加のコード修正は行わない。実機の個別承認、有効化、再起動はそれぞれ別途判断する。

判定の要約と、レビュー原文のうち残存指摘1〜5の抜粋を人間から受領した。原文全文は未入手で、全文の非公開保存と照合は未実施。公開版には確認できた内容の要約を記録し、原文の転載やユーザー固有のパスは含めていない。差分レビューへ提出した3ファイルの完全なSHA-256を、現行ファイルの実バイトと照合し、全件の一致を確認した。

| ファイル | レビュー済みSHA-256 |
| --- | --- |
| `Common.ps1` | `8B37AF5BDD69EC7284041926D5B9D3256A433CBCD953053FABC8CCA5997645F4` |
| `Prepare-HyperV.ps1` | `EBEAE86BEA73D135F7BEDF87F24865FE93EA6F34222053F6B6312E671986D54B` |
| `UbuntuMedia.ps1` | `BBA1F997B30CA308907505C89F16F504249D3FE8A529AF49492E76EE564DE51A` |

- **変更根拠**。Windowsのファイル予約は起動時の移動・削除を表す。Hyper-Vの公式手順では予約一覧が空であることを事前要件としていないため、Windowsの更新・機能変更・再起動要求と、由来を調べたアプリの削除予約を区別する。 [ファイル予約の意味](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw#remarks) [Hyper-Vの導入手順](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/install-hyper-v#enable-hyper-v)
- **主な確認対象**。予約値2つの型、順序、移動先を含む完全一致、判定不能の停止、必須フラグへの例外不可、承認JSONの範囲、保護領域と実効権限、同一ディレクトリ内での使用済みへの改名、改名後の実行直前再取得、別操作への流用拒否、`-NoRestart`、両エントリーによる共通ファイルのハッシュ照合。 [判定と承認検査](../../ops/phase1-isolation/Common.ps1) [有効化の入口](../../ops/phase1-isolation/Prepare-HyperV.ps1) [試験](../../ops/phase1-isolation/tests/test_preflight.ps1)
- **ベースライン確定時の再検証**。既存92件と追加44件の計136件が合格。内訳はコア56件、CLIの技術スパイク7件、ダミー通信3件、PowerShell 70件。PowerShellは非昇格で実行し、改名と再利用拒否は一時領域のダミー承認で検証した。PowerShell 4ファイルと手順書のコマンド例12件は構文エラー0件。Markdown 29ファイルの内部リンク373件を確認した。公開差分に機密情報・ユーザー固有のパスがないことを点検し、AI夜勤コア、模擬実装、タスク契約は `milestone/poc-phase1-mock` との差分0件。本番の保護領域、有効化時の管理者実行、再起動後の動作は未検証。
- **残存指摘**。5件とも軽微。今回のコードは変更せず、将来の一般化で除外リストの不足と8.3形式の短縮名を扱う。指摘4は、今回の承認前に対象ファイルの親フォルダーの実効アクセスを確認する手順に反映した。 [残存指摘1〜5](../../BACKLOG.md#restart-approval-review-followups)
- **Gaming Servicesの候補**。再起動後、前回7件のうち `PendingFileRenameOperations` に送信元 `*1\??\C:\Windows\System32\gamingservicesproxy_17.dll.0`、移動先が空文字の削除1件が残った。12月5日17:03:10（JST）のWindows Update ID 19とAppX ID 478で `39.119.25001.0` の更新成功を確認した。予約対象、末尾に `.0` のないDLL、現行パッケージ内の `gamingservicesproxy.dll` のSHA-256はすべて `780D8ED1E659C7745BAF3C857BDA8655F9D8C44614D0C7C52C36A2A994A927C9`。AppX ID 471のアクセス拒否は旧パッケージ内の別ファイルに対するもの。対象DLLの起動時削除や再登録の記録は確認できず、Hyper-Vの機能変更との直接の関連を示す証拠は得られていない。今回の作業で承認ファイルは作成していない。
- **更新状況**。12月6日17:33と17:53（JST）にWindows Updateのプレビュー更新 `KB5132057` が `0x800F081F` で失敗した。試験中、一度CBSの再起動待ちが検出された。18:16（JST）の読み取り専用確認ではCBS・Windows Updateの再起動要求およびWUAのインストール中はいずれも偽で、Gaming Servicesの予約は1件。状態が変動したため、有効化直前に保護領域の `Inspect` と Windows Update 画面を再確認する。WUAのインストール中判定の範囲はインストールとアンインストール。 [WUAの判定範囲](https://learn.microsoft.com/en-us/windows/win32/api/wuapi/nf-wuapi-iupdateinstaller-get_isbusy)
- **プレビュー更新の扱い**。Microsoft Q&Aにも `KB5132057` の `0x800F081F` が複数報告されている。この端末の破損の有無は実機の診断結果で判断する。今回の方針は、任意のプレビュー更新の強制インストールやWindows Updateの修復を行わず、有効化前の更新進行・再起動待ち・コンポーネント健全性の確認をそれぞれ維持すること。実機のコンポーネントストア診断は未実施。 [KBの公開情報](https://support.microsoft.com/en-us/servicing/os/windows-11/2026/11/kb5132057-windows-11-25h2-26h2-update) [Q&Aの報告1](https://learn.microsoft.com/en-us/answers/questions/6081719/how-to-fix-2026-11-preview-update-kb5132057-26300) [Q&Aの報告2](https://learn.microsoft.com/en-us/answers/questions/6088872/trying-to-download-and-install-2026-11-preview-upd)
- **開始条件**。保護コピーの現地確認、R-1・R-2、コンポーネントの健全性、空き容量、既存環境への影響を管理者が確認する。今回の承認候補は調査済みのGaming Servicesの削除予約1件。予約の追加や対象ファイル、パッケージ、予約内容の変化があれば再調査する。承認ファイルの作成、有効化、再起動の各段階で人間が判断する。 [構築順序と開始条件](../../BACKLOG.md#claude-vm-next-gates) [管理者用コマンド](../design/POC_PHASE1_ISOLATION_PREPARATION.md#hyperv-host-handoff)

## 構築準備ベースラインの確認結果と公開対象

- 確定時の回帰試験は92件合格。内訳はコア56件、Claude Codeインターフェースの技術スパイク7件、ダミー通信設定3件、PowerShell 26件。PowerShellの回帰試験はGit作業ツリー外の一時領域を使い、非昇格で実施した。PowerShell 4ファイルの構文エラーは0件。ゲストのシェルスクリプトは `bash -n` を通過した。 [PowerShellの回帰試験](../../ops/phase1-isolation/tests/test_preflight.ps1)
- 保護領域の本番ACLと実効アクセス、保護ISOの再検証、Hyper-Vの有効化・復旧・再起動後の既存環境は未検証。`gpgv` 本体と依存DLLの探索経路の保護を、ISO署名検証を始める前の確認事項として登録した。 [後続工程の開始条件](../../BACKLOG.md#claude-vm-next-gates)
- 公開対象のGit差分を点検し、確定済み模擬実装は `milestone/poc-phase1-mock` と一致した。Markdown 29ファイルの内部リンク358件を照合した。差分証跡の空行を表す文脈記号11箇所は、逆適用で使う元の形式を保った。AI実験室の参照2ファイルは、2026-12-06に匿名HTTPSで個別にHTTP 200を再確認した。 [Docker試験ファイル](https://raw.githubusercontent.com/arimoto1-beep/ai-experiment-lab/main/tests/test_agentic_docker.py) [Docker検証記録](https://raw.githubusercontent.com/arimoto1-beep/ai-experiment-lab/main/analysis/agentic_docker_validation_20261018.md)
