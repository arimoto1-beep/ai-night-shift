# Phase 1 Docker検査環境の技術スパイク

2026-12-06に、Claude Code用VMを維持したままPython検査用VMを既存Docker Desktopで代替できるか、固定ダミーで調べた。**技術スパイクは終了。Hyper-V 2VMを基準案とし、両案に共通するClaude Code用VMを先行する。** Docker案は将来の候補としてPython検査環境の構築工程で再評価する。Claude Code呼び出しは0回で、実アカウントと実認証情報は使用していない。 [Claude Code用VMの構築準備](../../docs/design/POC_PHASE1_ISOLATION_PREPARATION.md#claude-vm-preexecution-review)

## 判定

| 項目 | 結果 |
| --- | --- |
| A　Dockerによる隔離能力 | ダミーの非特権実行、読み取り専用ルート、PID分離、ネットワーク無効化、別コンテナの偽の資格情報・評価資産の遮断を確認。共有WSL 2カーネル、運用時のホスト管理経路と隔離の同等性には評価が残る。 |
| B　既存開発環境への影響 | 2回とも検査前後のコンテナ、イメージ、ネットワーク、ボリューム一覧の件数とSHA-256が一致。既存資産と全体設定への変更操作は行っていない。 |
| C　停止・資源制限・回収 | 固定ダミーでCPU・メモリ・PID・書込容量の制限、両出力の超過判定、監視クライアント強制終了後の子プロセス停止、スロット回収を確認。実運用の監督サービス、出力制限、受領境界は未検証。 |
| D　導入・運用負荷 | 検査用VMの構築、ゲスト更新、専用転送路の準備を減らせる見込み。Windows側での権限仲介と回収の追加開発・反復試験は未実測。 |
| E　ハイブリッド案の採否 | 将来候補として保持。採用前の必須課題、独立レビュー、人間の構成変更承認はPython検査環境の構築工程で確認する。 |

## 実測

Docker Desktop 4.95.0（242831）、Docker Engine 29.8.2、WSL 2、Linux amd64。Claude Code入りイメージは使わず、Docker Official Imageの `python:3.12-slim` を取得し、作成時は取得済みダイジェストを指定した。実測のダイジェストは `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`。 [Python公式イメージ](https://hub.docker.com/_/python)

| 試験 | 最終実験 `ans-checker-4af1313035da` の結果 |
| --- | --- |
| A　ホスト・既存資産 | UID/GID 1000、特権なし、実効・上限capabilitiesとも0、`NoNewPrivs=1`、seccompフィルター有効。ルートと固定入力の書き込みを拒否。マウントは専用fixtureの読み取り専用bindと専用tmpfs。対照コンテナとの同時稼働を確認し、PID名前空間は異なった。 |
| B　ネットワーク | `--network=none`、インターフェースは `lo` のみ。IPv4・IPv6・LAN形式・ブリッジ形式・DNS宛ては経路なし。Docker管理API候補のループバックTCPポートは接続拒否。Docker Desktop固有の `host.docker.internal`・`gateway.docker.internal` は名前解決不可。Unixソケットは見えなかった。実家庭内端末への通信や全経路でのパケット捕捉は行っていない。 |
| C　認証・評価 | 対照側のみに置いた偽の資格情報と評価ファイル、環境変数は対照側で存在を確認。検査側からは参照できず、検査側のログと回収データに偽トークンの混入はなかった。 |
| D　資源・停止 | 0.5 CPUでは1.05秒の負荷に対してCPU時間0.489秒。96 MiB、スワップ0でメモリ超過の子をOOM終了。16 PID上限で追加生成を拒否。1 MiBの出力tmpfsで書き込み超過を拒否。stdout・stderrの各4 KiB超過を個別検出。Windowsの `docker wait` プロセスを強制終了した直後にコンテナは稼働していたが、固定PID 1の8秒タイマーが子を停止し、起動操作から9.80秒時点でEngineが `exited`・終了コード124を返した。 |
| E　回収 | 登録済み `result.json` は20バイト。事前に固定した内容のSHA-256と一致。パストラバーサル、絶対パス、UNC、予約名、ADS、末尾ドット、大文字小文字の衝突、未登録スロット、シンボリックリンク、ハードリンク、FIFO、サイズ超過、重複の13ケースは受領を拒否。ダミーの申告終了コード0と、Docker Engineが観測した7を区別した。 |
| F　管理権限 | Windows側の固定試験ハーネスだけが管理APIを利用。実験ID・コンテナID・所有ラベルで対象を限定し、検査側へ管理ソケットと認証情報を渡さなかった。進行制御と監督を別Windows主体にした場合のAPI認証・ACL、別資産への操作拒否は未検証。 |

最初の試験はコンテナを順番に起動したため、PID名前空間識別子が同じ値を取り、分離を判定できなかった。2回目は対照を追加し、同時稼働下で分離を確認した。両試験とも実験専用コンテナと今回取得したイメージを撤去した。一覧件数はコンテナ0、イメージ5行、ネットワーク3、ボリューム2で前後一致。 [実測証跡](evidence.json)

## 工数と残存条件

- 人間の今回の操作は、依頼時の実験許可の提示以降、ログイン・コマンド手入力・環境構築とも不要だった。操作の追加実績は0分。承認の判断時間は計測していない。継続運用での人間工数は未実測。
- AIが既存文書と試験条件を照合し、固定ダミー、実験ハーネス、受領検証を準備した。準備から初回実行付近までの観測区間は約3分。途中の待ち時間を含み、純作業時間は計測していない。2回の実行は35.76秒と25.79秒で、そのうちイメージ取得待ちは7.24秒と7.63秒。
- `ai-experiment-lab` の `tests/test_agentic_docker.py` と `analysis/agentic_docker_validation_20261018.md` を参照し、非特権・読み取り専用ルート・権限削除・ネットワーク無効化・cgroup制限の検査方法を再利用した。採用候補のネットワーク制御と資源上限は公式仕様にも照合した。 [Dockerのnoneネットワーク](https://docs.docker.com/engine/network/drivers/none/) [Dockerの資源制限](https://docs.docker.com/engine/containers/resource_constraints/) [Dockerのtmpfs](https://docs.docker.com/engine/storage/tmpfs/)
- Dockerでは検査用Linuxゲストとゲストへの転送サービスの構築を省ける可能性がある。二つの方式とも、停止の監督、回収、証跡保護の実装・保守が必要。Docker側は共有Engineに対する権限仲介、Engineとイメージ更新後の再確認が追加される。 [Hyper-V構築の見積もり](../../docs/design/POC_PHASE1_ISOLATION_PREPARATION.md#人間の実作業時間)
- 実運用では、権限を分けたWindowsアカウントで別コンテナや任意コマンドの操作を拒否すること、ホスト監督の異常やEngine再起動でも停止を確認できること、stdout・stderrの上限を任意の子プロセスにも強制し受領処理を保護することが残る。今回の4 KiB判定は固定ダミーの読取り部分で実測し、Dockerのログローテーションはコンテナ単位で設定した。Dockerログ全体の流量制限やローテーションの実効性は試験していない。 [Dockerのlocalログドライバー](https://docs.docker.com/engine/logging/drivers/local/)

実測結果の適用範囲は、記録したEngine・イメージ・起動条件で実行した固定ダミーまで。任意の生成コードに対する安全性の判定には、運用時の強制制御の検証が必要となる。`python.run` は保留を維持し、C-1〜C-7の実機確認も残る。 [Docker採用前の必須課題](../../BACKLOG.md#docker-checker-adoption) [D-09](../../docs/design/POC_PHASE1_ISOLATION.md) [C-1〜C-7](../../BACKLOG.md#phase-1-execution-conditions)

## 再現

承認済みのWindows環境でDocker Desktopが稼働している状態から、リポジトリのルートで `python -B spikes/docker-checker-isolation/run_spike.py` を実行する。ランナーは事前にLinux Engineを照会し、Docker CLI用の空設定と実験専用のダミーファイルだけを作る。必要な場合に限り公式Pythonイメージを取得し、既存資産と衝突する場合は保持する。標準出力のJSONにある `image.digest` を実測証跡と照合する。タグの参照先が変わっていた場合は、元の実測と区別して記録する。 [ランナー](run_spike.py) [固定ダミー](probe.py) [実測証跡](evidence.json)
