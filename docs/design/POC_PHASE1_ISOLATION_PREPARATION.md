# Phase 1 隔離環境の構築準備

対象は、確定済み模擬ベースライン `milestone/poc-phase1-mock` の後工程で、先行する Claude Code 用 Ubuntu VM。ホスト操作とゲスト設定の準備は `ops/phase1-isolation/` に置き、AI夜勤コアから分離する。検査用VM、Claude Codeアダプター、実機の認証と呼び出しは別工程。[D-09の設計](POC_PHASE1_ISOLATION.md)、[追加要求 ENV-01〜ENV-05](../REQUIREMENTS_ADDENDUM.md#environment-independence)、[工程と担当](../../BACKLOG.md#phase-1-handoff)

## 準備着手時のホスト確認

| 項目 | 確認結果 |
| --- | --- |
| Git | `main`・`origin/main`・タグの対象は `40697a66f898f8f8cf2a1b6dd77ef896258cfab3`。準備着手前の作業ツリーはクリーン。 |
| Windows | Windows 11 Pro 64ビット。管理者への昇格なし。 |
| 仮想化 | `HypervisorPresent=True`、`VirtualMachinePlatform` 有効、`vmcompute` と `WslService` 稼働。CIMのCPU仮想化・SLATフラグは偽。前回と同様、ハイパーバイザー稼働中の取得値だけでCPU要件の不成立とは判断しない。 |
| Hyper-V | `Microsoft-Hyper-V-All` と Hyper-V の PowerShell 管理機能は無効。`Enable-WindowsOptionalFeature` は存在し、`Get-VM`、`Get-VMSwitch`、`New-VM` は利用不可。管理用CIMも利用できず、既存VMやスイッチの件数は未確認。有効化と再起動後の再調査が必要。 |
| CPU・メモリ・空き容量 | 6コア／12論理プロセッサー、RAM 約32 GiB。VMとISOの保存先は、組織が承認したローカルNTFS区画を候補とする。Windows機能の導入に使う C: の余裕は実施前に再確認する。 |
| ツール | Windows PowerShell `5.1`、Python `3.14.3`。Git付属のBashと `gpgv.exe` `2.4.9` が存在する。`.ps1` の起動は実効実行ポリシー `Restricted` により拒否された。構築前に、管理方針に沿った署名・配布・実行方法を管理者が選ぶ。 |

Windows 11 Pro は Hyper-V の対象。現在のOSビルド、既存の仮想化サービス、VPNや端末管理、空き容量の適合性は管理者が確認する。有効化は再起動と互換性への影響があり得る。構築スクリプトのVM操作は新規の登録済み実験資産に限り、既存の仮想スイッチ、NAT、VPN、他VMの設定やエクスポートに手を加えない。構築中のVMは最大4 GiBメモリと2 vCPUを使用し、初期ディスクの割当上限はOS用32 GiB、作業用8 GiB。ファイルやログの保管余裕も見込む。[Hyper-Vの導入要件](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/Install-Hyper-V)、[他の仮想化製品との互換性](https://learn.microsoft.com/en-us/troubleshoot/windows-client/application-management/virtualization-apps-not-work-with-hyper-v)、[PowerShellの実行ポリシー](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies)

<a id="claude-vm-preexecution-review"></a>

## Claude Code用VMの実行前レビュー

2026-12-06の最終独立レビューでP-1〜P-4は解消し、構築準備ベースラインは**条件付きGO**。Hyper-Vの2VMを基準案とし、Claude Code用VMを先行する。Hyper-Vの有効化は、R-1の実行経路の確認とR-2の再起動待ちの解消を管理者が確認し、別途承認するまで保留する。 [独立レビューの判定と確認結果](../reviews/poc-phase1-claude-vm-preparation-review-01.md) [Dockerスパイクの結果](../../spikes/docker-checker-isolation/README.md)

| 項目 | 読み取り結果とレビューで確認すること |
| --- | --- |
| Cドライブと保管先 | 2026-12-06の読み取り専用再確認でC:の空きは約 **18.9 GiB**。有効化直前に管理者が再確認する。ISO・VHDX・証跡の保管候補は承認済みのローカルNTFS保護領域とし、実際のパスとACLをレビューする。 |
| R-2 再起動待ち | 人間がWindows Updateの再起動を実施済み。再確認でCBSとWindows Updateの再起動待ちは解消し、`PendingFileRenameOperations` の削除予約7件が残存した。対象の種類と確認結果は [R-2の記録](../reviews/poc-phase1-claude-vm-preparation-review-01.md#restart-readiness) を参照。 |
| R-1 PowerShell実行環境 | 準備時の実効実行ポリシーは `Restricted`。レビュー済み3スクリプトは未署名。管理者が署名・実行方法を決定し、システム領域に限定したモジュール探索経路で、保護コピーのハッシュ照合とコマンドの出所確認を行う。 [管理者用実行環境](#admin-powershell) |
| プライベートスイッチ | `Get-VM`・`Get-VMSwitch` は現在利用できず、既存VMとスイッチの棚卸しは有効化・再起動後に残る。初期構築は新規のプライベートスイッチに限定する。既存スイッチやDocker・WSLのネットワーク設定は構築対象外。 |
| 外向き通信 | プライベートスイッチだけの初期段階は外部接続なし。I-01のダミー検証では承認済みピアだけを使用する。本物の外部接続に用いる経路・プロキシ・許可先は未承認・未検証で、直接通信やDNS等の迂回拒否を確認してから別途承認を得る。 |
| 既存Docker DesktopとWSL 2への影響 | Docker Desktop、バックエンド、`WslService`、`vmcompute` の稼働を確認。WSL 2バックエンドは既存のスパイク証跡を参照した。有効化と再起動後の互換性は未検証。再起動直後、VM作成前に既存のDocker Desktop・WSL 2と、利用中のVPN等の動作を確認し、異常があれば構築を保留する。 |

管理者はR-1・R-2に加え、空き容量・保管先・実行方法・既存環境への影響を確認する。Hyper-V有効化とそれに伴う再起動はそれぞれ承認する。復帰後に棚卸しと既存環境を確認してから、Claude Code用VMの初期構築に進む。 [MicrosoftのHyper-V導入手順](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/Install-Hyper-V) [仮想スイッチの種類](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/plan/plan-hyper-v-networking-in-windows-server) [Docker DesktopのWSL 2バックエンド](https://docs.docker.com/desktop/features/wsl/)

## 準備物と実行権限

| ファイル | 利用方法 |
| --- | --- |
| [Prepare-HyperV.ps1](../../ops/phase1-isolation/Prepare-HyperV.ps1) | `Inspect` は読み取り。`EnableHyperV`、`CreateVm`、`AttachWorkDisk` は管理者用で、既定では変更計画を表示する。変更には `-Apply` が必要で、`-WhatIf` で承認直前の操作を確認できる。`VerifyVm` は登録済みVMの読み取り。 |
| [UbuntuMedia.ps1](../../ops/phase1-isolation/UbuntuMedia.ps1) | 一般ユーザーで `Plan`、`Download -Apply` を実行。管理者は保護領域へ取り込んだコピーに対し `Verify` を実行し、公式署名とISOを検証する。 |
| [prepare-claude-guest.sh](../../ops/phase1-isolation/guest/prepare-claude-guest.sh) | `--plan` で操作を表示する。承認済みの専用Ubuntu VMで、非管理の実験用アカウント、保護プロファイル、別ディスクの作業領域を準備する。変更には専用VMの確認と作業ファイルシステムUUIDが必要。 |
| [render-egress.py](../../ops/phase1-isolation/guest/render-egress.py) | 入力を検査してゲスト用 Squid・nftables の候補を生成する。既定は画面表示。`--output` は新規ディレクトリへの保存のみ行い、通信やファイアウォールは変更しない。 |
| [管理設定候補](../../ops/phase1-isolation/guest/managed-settings.example.json) | 管理者が検討する Claude Code 管理設定の雛形。採用予定版の機能、設定の優先順位、保護パスを確認するまでは適用済みとして扱わない。 |

## 人間向け再起動前チェックリスト

- 作業中のアプリケーションとデータを保存し、再起動で中断する作業を確認する。
- BitLockerの状態を本人または管理者が確認し、必要なら回復キーを本人が承認済みの経路で取り出せることを確かめる。回復キー本体はAI、ログ、Gitに渡さない。
- Windows Updateの再起動が求められている場合は先に完了する。復帰後にCドライブの空きと `Inspect` の再起動待ち3項目を確認する。残存または判定不能なら有効化を保留する。複数回の再起動後も予約が残る場合は、対象製品の更新状態とログを調べ、原因と対応候補を管理者に報告して判断を待つ。レジストリの削除・書き換えや停止判定の無効化は行わない。
- Docker DesktopとWSL 2、ネットワークとVPN等の正常性を復帰後に確認する。Hyper-V有効化後の別の再起動でも同じ動作確認を行う。

<a id="admin-powershell"></a>

## 管理者用スクリプトと保管先の準備（R-1）

1. 承認済み管理者がGit外の専用ディレクトリを作る。ディレクトリと親階層の所有者・ACLを確認し、一般ユーザーと未承認のグループが内容を変更・置換できないようにする。管理者、SYSTEM、必要なWindows組み込みサービスに権限を限定する。実効アクセス画面などで未承認主体に代替の書き込み・所有権取得権限がないことも確認する。
2. 差分レビューで承認された `Prepare-HyperV.ps1`、`UbuntuMedia.ps1`、`Common.ps1` を保護領域に個別にコピーする。承認済みSHA-256は管理者がレビュー記録から独立に保持し、実行対象のコピーと照合する。Gitのチェックアウトや一般ユーザーの取得領域を管理者セッションの実行元にしない。 [承認済みSHA-256](../reviews/poc-phase1-claude-vm-preparation-review-01.md#approved-script-hashes)
3. 既存の承認済み管理者アカウントで、保護された作業ディレクトリから、システム標準の Windows PowerShell 5.1（Windowsの `System32\WindowsPowerShell\v1.0\powershell.exe`）を絶対パスと `-NoProfile` を指定して新規起動する。モジュールを使う前に、同じプロセス内で `$env:PSModulePath = "$PSHOME\Modules"` を設定し、一般ユーザーが書き換え可能なプロファイル・モジュールパスとその配下を探索対象から外す。追加のシステムモジュール領域が必要な場合は、管理者が絶対パス・所有者・実効アクセス・親階層を確認し、その領域だけを明示的に追加する。すでに読み込まれたモジュールと、`Get-FileHash`、`Get-Acl`、DISMおよびHyper-Vの使用予定コマンドの種類・出所が承認済みシステム領域と一致することを、各工程で利用可能になった時点に確認する。確認できなければその工程を保留する。 [Windows PowerShellのモジュール探索経路](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_psmodulepath?view=powershell-5.1)
4. ハッシュ照合もこの信頼済み環境で実施する。コピー直後と実行直前に、システム標準モジュールの `Microsoft.PowerShell.Utility\Get-FileHash -Algorithm SHA256 -LiteralPath <保護コピーの絶対パス>` で各ファイルを照合する。初回はモジュールの自動読み込みを無効にした別の同等セッションで、システムの .NET SHA-256による読み取り専用計算でも確認できる。一致した保護コピーを同じ制限付き実行環境で使用する。両エントリースクリプトも起動時に `Common.ps1` の固定ハッシュを照合する。
5. 管理方針で認められる場合、実行ポリシーは起動時に `-ExecutionPolicy RemoteSigned` をプロセス単位で指定する。上位ポリシーと署名要件を確認し、要件を満たす配布・実行方法で開始する。実行環境の確認では既存アカウントを用い、アカウント、権限、OSの恒久設定を変更しない。 [PowerShellの実行ポリシー](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1)
6. ISO取得用とVM保管用に、別々の既存ローカルNTFSディレクトリを用意する。ISO取得用には一般ユーザーの書き込みを許可する。VM保管用は未承認主体の読み書き・置換を禁止し、`media` とVM資産をその下に置く。管理者用スクリプトの領域も一般ユーザーの取得領域の外に置く。両保管先の重複・親子関係、別名経路、リパースポイント、保護側の所有者・ACL・祖先の削除権限をスクリプトで検査し、確認できない場合は停止する。

## 構築手順

以下は各操作の承認後に使う手順。VM構成と認証用ディスクを置く領域について、暗号化と同期・バックアップ除外も確認する。以下のパスは例であり、承認済みの既存領域を指定する。ソフトウェアの取得・持ち込み、ゲストの通信設定、管理設定、外部接続には該当するL-1〜L-4の開始条件を適用する。 [後続工程の開始条件](../../BACKLOG.md#claude-vm-next-gates)

ゲストに持ち込むシェルスクリプトは、確定コミットに記録されたLF版を使う。WindowsのチェックアウトでCRLFへ変換される場合は、Gitオブジェクトからバイト列のまま取り出すか、LFを維持するチェックアウトを使い、実行前にゲストで `bash -n` を確認する。

```powershell
$ops = 'D:\AI-Night-Shift-Admin'
$acquisition = 'D:\AI-Night-Shift-ISO'
$storage = 'D:\AI-Night-Shift-Lab'
& "$ops\Prepare-HyperV.ps1" -Action Inspect
& "$ops\Prepare-HyperV.ps1" -Action EnableHyperV -StorageParent $storage -IsoAssetRoot $acquisition -Apply -WhatIf
```

1. **Hyper-Vと再起動**。R-1の実行環境を確認し、`Inspect` でCBS・Windows Update・ファイル名変更の各再起動待ちとCドライブの空きを確認する。有効化処理も直前に再確認して、残存または判定不能なら停止する。R-1・R-2の解消と有効化の承認後は `-Apply` を残して `-WhatIf` を外す。スクリプトは `-NoRestart` を指定し、結果を `hyperv-*.jsonl` に記録する。管理者は別の承認済み時間帯に再起動し、復帰後に `Inspect`、管理コマンド、VMとスイッチ、Docker Desktop・WSL 2・ネットワーク・VPNを確認する。異常があればVM作成を保留する。 [Hyper-Vの有効化](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/get-started/Install-Hyper-V)
2. **Ubuntu資産の取得と再検証**。L-1の取得経路を確認し、公式一覧から Ubuntu 24.04 LTS Server AMD64 を選ぶ。一般ユーザーはISO、`SHA256SUMS`、`SHA256SUMS.gpg` を取得用領域に置く。管理者は取り込み元・取り込み先のファイルとリンクの有無を確認し、3ファイルだけを `$storage\media\<ISO名から拡張子を除いた名前>` の新規保護ディレクトリにコピーする。承認済みの保護された `gpgv.exe` と依存ファイル、Canonical鍵リング、別経路で確認した完全な指紋を使用し、**保護コピー**の署名とSHA-256を `Verify` で再検証する。取得用領域の検証結果だけでISOを採用しない。署名・ハッシュ・保護ACLの確認に失敗した場合はVMを作成しない。 [Ubuntu公式イメージ](https://releases.ubuntu.com/24.04/) [Canonicalの署名確認手順](https://documentation.ubuntu.com/security/software-integrity/image-verification/)

   署名検証を行う工程の開始前に、承認済みの `gpgv.exe` の絶対パス、配布元・整合性、依存DLLの実際の読み込み元を管理者が確認する。実行ファイルとDLL、実行ディレクトリとその親階層を未承認主体の書き込み・置換から保護し、カレントディレクトリとプロセスの `PATH` も確認済みの領域に限定する。絶対パス指定でも依存DLLにはWindowsの探索順が適用されるため、一般ユーザーの取得領域とユーザー書き込み可のディレクトリからDLLが読み込まれないことを確認できるまで署名検証を保留する。サンプルの `Download -Apply` も署名検証を行う。 [WindowsのDLL探索順](https://learn.microsoft.com/en-us/windows/win32/dlls/dynamic-link-library-search-order)

   ```powershell
   $image = 'ubuntu-24.04.5-live-server-amd64.iso'
   # Standard user, with a separately verified copy of the acquisition script.
   & "$userOps\UbuntuMedia.ps1" -Action Download -Apply -ImageName $image -AssetRoot $acquisition `
       -GpgvPath $approvedGpgv -TrustedKeyring $approvedKeyring -SigningFingerprint $approvedFingerprint

   # After the administrator imports the three files into the protected directory.
   $verified = & "$ops\UbuntuMedia.ps1" -Action Verify -ImageName $image -AssetRoot (Join-Path $storage 'media') `
       -GpgvPath $protectedGpgv -TrustedKeyring $protectedKeyring -SigningFingerprint $approvedFingerprint |
       Where-Object { $_.PSObject.Properties['VerifiedIso'] }
   ```

3. **Claude Code用VMをオフラインで作成**。`CreateVm` は既存名とパスの衝突、管理機能、空き容量、ISOのダイジェストを検査する。新規のプライベートスイッチと第2世代VM、OS用VHDXを作成する。Ubuntu用のSecure Boot、チェックポイント無効、自動起動なし、ホスト停止時シャットダウンを指定する。管理対象を限定するためVM ID、スイッチID、ディスクパスを保護領域の `vm-receipt.json` と `build.jsonl` に記録し、VMは停止した状態で引き渡す。Hyper-V既定スイッチや外部接続にはつながない。バックアップとACLは管理者が確認する。[Hyper-Vの新規VM](https://learn.microsoft.com/en-us/powershell/module/hyper-v/new-vm)、[ファームウェア設定](https://learn.microsoft.com/en-us/powershell/module/hyper-v/set-vmfirmware)、[チェックポイントと停止設定](https://learn.microsoft.com/en-us/powershell/module/hyper-v/set-vm)

   ```powershell
   & "$ops\Prepare-HyperV.ps1" -Action CreateVm -StorageParent $storage -IsoAssetRoot $acquisition `
       -VerifiedIso $verified.VerifiedIso -VerifiedIsoSha256 $verified.SHA256 -Apply -WhatIf
   ```

4. **Ubuntuの初回インストール**。承認後に `-WhatIf` を外してVMを作成し、`VerifyVm` を実行する。管理者がVM IDと同じVMを基本セッションで起動し、インストーラーで単一のOS用仮想ディスクと管理用ユーザーを確認する。パスワードは画面で入力し、スクリプト・ログ・Gitに書かない。SSH、拡張セッション、ホスト共有、クリップボード、不要な追加機能は利用しない。Subiquity の autoinstall は候補としたが、初回はディスク選択と管理用認証の確認だけ対話式とする。繰り返し自動化が必要なら、ユーザー情報を含まない一時シードと対話セクションで検討し、実ディスク指定とインストール結果をダミーで確認する。[Subiquityのautoinstall仕様](https://canonical-subiquity.readthedocs-hosted.com/en/latest/reference/autoinstall-reference.html)
5. **作業ディスクと利用者の分離**。Ubuntuを通常の方法でシャットダウンし、登録VMに `AttachWorkDisk -Apply -WhatIf` を実行して対象を確認する。承認後に適用すると、別の上限付きVHDXを追加してOSディスクを起動順の先頭に置く。再起動後、管理者がゲストのデバイス一覧とディスク容量を見て追加した空のVHDXを特定し、そのディスクだけを ext4 で初期化して `/mnt/ans-experiment` にUUIDでマウントする。フォーマットはディスク確認前には自動化しない。確認済みUUIDで `prepare-claude-guest.sh --apply --confirm-dedicated-vm <UUID>` を実行し、一般実験用の `ans-claude`、専用の `/var/lib/ans-claude` と作業領域を準備する。管理用ユーザーと実験用ユーザーは分離する。認証済みプロファイルの再利用は実機検証後に判断し、作業用ディスクに認証情報を保存しない。
6. **外向き通信と管理設定の事前確認**。まず外に出ないプライベートスイッチでダミーを検証する。`render-egress.py egress-dummy.example.json` のUIDとゲストNIC名は実機で確認した値に置き換える。ダミー用DNS・TLSは同じ隔離ネットワークの承認済みテスト用端末に限定する。初期作成用のスイッチはVMが1台だけ接続された状態で検査する。ダミーピアの接続は確認後に別の承認で行い、試験後に取り外す。ゲストの専用アカウントのみにループバックのプロキシ利用を許し、別UIDのプロキシに指定DNSとTCP 443を許可する候補。既定拒否、IPv6・UDP/QUIC・直接通信の遮断、外部接続先の完全一致、Squidとnftablesの実効設定を検査する。候補を適用する前にゲストを切断し、`squid -k parse -f <候補>` と `nft -c -f <候補>` で確認する。適用は承認済みの専用ゲストで行う。既存規則全体の消去や自動的なホスト側の経路変更は行わない。外部接続への切替は、I-01のダミー検証と、管理者による経路・許可先の承認後に行う。[SquidのACL](https://www.squid-cache.org/Doc/config/acl/)、[nftables のUID照合](https://wiki.nftables.org/wiki-nftables/index.php/Matching_packet_metainformation)
7. **初期状態の確認と記録**。`VerifyVm`、ゲストのディスク・マウント・ユーザー・権限、起動順、Secure Boot、通信経路を点検する。ホストの既存設定と共有対象に変更がないことを先行記録と比較する。管理設定候補はルート所有とする計画で、Claude Codeの準備後に、採用版・管理ポリシーの実効を別に確認する。外向きTCP 443の許可表は公式ネットワーク仕様、認証経路と観測の根拠で確定する。CONNECTだけでは同じホスト名内の経路を区別できず、候補はIPv4のみに限る。[Claude Codeの権限](https://code.claude.com/docs/en/permissions)、[公式通信要件](https://code.claude.com/docs/en/network-config)

## ダミー検証の準備

すべて承認済みの隔離VM、元のリポジトリと関係のない固定データ、ダミー資格情報だけで実施する。対象、前提、実行権限、期待する許可・拒否、観測値、環境の版を証跡に残す。許可試験の成功を確認してから拒否試験を判定する。

| 確認 | 事前に用意するケースと合格条件 |
| --- | --- |
| I-01 外向き通信 | 別の承認済みダミーピアのDNSで `allowed.ans.test` と `denied.ans.test` を同じローカルTLSサーバーへ解決させ、テストCAで正しいTLS接続を確認する。プロキシ経由の承認名だけが成功し、拒否名、直接IPv4、DNS、UDP/QUIC、IPv6、プロキシ停止時の接続を拒否する。パケット・構成・プロキシの許否を記録する。正規ログイン・更新・推論時の経路はCLIと認証経路を固定した後の別確認。 |
| I-02 操作権限 | 承認済みSIDで登録VMの `start` / `stop` / `status` を許可し、未承認SID、別VM ID、設定・ディスク・任意指示を拒否する。管理権限を持たない回収主体と Hyper-Vソケットの権限は分けて試験する。仲介サービスと実際の接続権限は準備段階では未検証。 |
| I-04 保護領域 | `VerifyVm` とログでチェックポイント0、保存状態なし、起動・停止方針、無断コピーの不在を確認する。別の一般ユーザーからダミープロファイルとディスク・ログ保管先へのアクセスを試し、拒否を確認する。暗号化とバックアップ除外は管理者の記録を根拠とする。 |
| I-05 管理設定 | ダミーの資格情報、検証専用の作業外ファイルと作業内ファイルを用意し、OSのアクセス境界を確認する。採用予定Claude Code版による検索・読取り・書込み、シェル・MCP・フック・組込み機能の実効確認はCLI環境側に残す。 |
| I-06 安全な回収 | 正常な出力スロット、サイズ、ハッシュと、未登録スロット、SHA不一致、リンク、`..`、予約名、ADS、末尾ドット、Unicode・大文字小文字の衝突を用意する。許可資産だけがホスト割当IDとハッシュで回収され、拒否時に既存の採用版を変更しないことを確認する。転送ランナーとホスト受領処理がそろうまで実機確認は保留。 |
| 監督の異常終了 | 生成コードの代わりに管理者が準備した固定の待機プロセスを用い、監督を停止した場合、ゲスト期限とホスト停止が機能し、期限後にプロセスやVMが残らないことを確認する。停止の証跡が欠ける場合は合格扱いにしない。 |
| ホストと既存プロジェクト | 無害な別保管の目印だけをホスト側に置き、ゲストからホスト、既存プロジェクト、隠し評価資産、他VM、ログ領域へのアクセスを拒否することを確認する。元のユーザーファイルを試験対象に使わない。 |

## 失敗時の扱い

- Hyper-V有効化が失敗または保留になった場合は `hyperv-*.jsonl` と `Inspect` を確認する。保留中の機能変更を繰り返さず、管理者が再起動と既存の仮想化機能を判断する。この準備では復旧目的の機能無効化も自動化しない。
- Hyper-Vを無効化して復旧する場合は、管理者が実験VMを停止し、必要な証跡を退避したうえで、承認されたHyper-V機能だけを対象にする。既存のWSL 2とDocker Desktopが使用する **`VirtualMachinePlatform` は無効化しない**。WSL関連機能と既存ネットワークの設定も維持する。変更対象と依存関係を事前確認し、承認した時間帯に再起動した後、Hyper-Vと `VirtualMachinePlatform` の状態、Docker Desktop、WSL 2、ネットワークとVPNを確認する。自動削除・自動ロールバックは行わない。 [Docker DesktopのWSL 2バックエンド](https://docs.docker.com/desktop/features/wsl/)
- ISO取得が中断した場合は `.media-incomplete-*` のログを確認し、同じ公開版で新規ステージングから再試行する。失敗した資産は検証完了のディレクトリへ昇格されない。検証済みの版を再利用するときは `Verify` を実行する。
- VM作成や作業ディスク追加が途中で失敗した場合は、VM名だけで資産を採用せず、保護領域のログ・VM ID・スイッチID・VHDX実体を管理者が照合する。完了済み段階は読み取りの `VerifyVm` で確認し、後続段階から進める。途中資産が残る場合は回収まで停止し、処理を続けるには別の新しい実験名を使う。部分的な再開は現物の照合後に管理者が判断する。
- 取り消す場合は、ログとIDが一致する実験VMだけを停止し、保全すべき証跡を先に退避する。管理者が実験VM、所属VMのなくなった専用スイッチ、対応する実験用ディスクを1件ずつ確認して撤去する。ID不明の資産、他VMの接続、未回収証跡がある場合は保全する。スクリプトからVM・スイッチ・ディスクの削除やホスト全体の設定復元は行わない。

## 人間の実作業時間

以下は見積もり。今回はホストの読み取りと準備までのため、環境構築の人間工数は未実測。ダウンロード、インストール、再起動中の待ち時間、仲介・転送の開発工数は別に記録する。

| 時期 | 人間の作業 | 見積もりと自動化 |
| --- | --- | --- |
| 初回の承認とホスト構築 | ポリシー・スクリプト実行方法・保存先を承認し、管理者としてHyper-V有効化とPC再起動を判断する。 | 10〜20分。事前確認と有効化・記録はスクリプト化。 |
| 初回の取得・VMセットアップ | 公式版と信頼鍵を確認し、Ubuntuの管理者作成と対象ディスク・作業マウントを確認する。 | 15〜35分。取得、署名・ハッシュ検証、VM・VHDX、ゲストの非管理者と作業領域はスクリプト化。 |
| 初回の隔離設定と承認 | プロキシ・権限・回収範囲を承認し、ダミー試験の証跡を確認する。 | 30〜60分の暫定見積もり。候補の生成と試験項目の反復は自動化可能。仲介・転送経路の開発は別。 |
| 実験ごとの繰り返し | 作業領域、課金許可・安全条件、実験の承認。公式ログインは初回または再認証時に本人が行う。 | 定常の人間確認は2〜5分を目標。ログインが必要な回は別に5〜15分の見込み。権限・VM・証跡の機械確認を再利用する。 |

## 準備済みコードの確認

初回準備では PowerShell の構文解析、ゲストスクリプトの `bash -n` と `--plan`、通信設定のダミー生成を確認した。P-1〜P-4対応後の回帰・安全制御試験は指摘対応記録に記載する。試験用 `RemoteSigned` は子プロセスだけに指定する。管理者保護領域と実機の変更計画・変更操作は承認後に残る。 [指摘対応と試験結果](../reviews/poc-phase1-claude-vm-preparation-review-01.md)

```text
python -B -m unittest discover -s ops/phase1-isolation/tests -v
python -B ops/phase1-isolation/guest/render-egress.py ops/phase1-isolation/guest/egress-dummy.example.json
powershell.exe -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File ops/phase1-isolation/tests/test_preflight.ps1
```

実機の管理機能、既存VM・スイッチの棚卸し、保護領域の実効権限と管理者実行環境、ISOの取り込みと再検証、ゲスト権限と通信、転送・監督・異常停止、C-1〜C-7は未検証。アダプター実装の開始条件は I-01・I-02 と I-04〜I-06 の該当部分の確認。 [実行開始前条件](../../BACKLOG.md#phase-1-execution-conditions)
