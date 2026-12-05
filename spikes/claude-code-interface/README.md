# Claude Code 実行インターフェースの技術スパイク

Windows で既存の公式 Claude Code を Python から起動した技術スパイクの検証コード。成果と制約は [結果報告](../../docs/spikes/CLAUDE_CODE_INTERFACE.md) を参照。Python の外部パッケージは不要。

## モデルを呼ばずに確認する

リポジトリのルートから実行する。Windows のストア実行エイリアスが動かない場合は、`python` をインストール済みの Python 実行ファイルに置き換える。

```powershell
python -B spikes/claude-code-interface/probe.py preflight
python -B -m unittest discover -s spikes/claude-code-interface -v
```

`preflight` は Claude Code のバージョン、ヘルプ、認証種別、経路を変える環境変数の有無を確認する。認証コマンドの生出力は保存しない。テストはダミーの日本語 I/O、正常・異常終了、JSON とスキーマの検査、Windows の子プロセスの停止を確認する。[ダミーストリーム](samples/dummy-stream.jsonl) の値はテスト用である。

## 実機の再現

以下は現在のスパイク用ハーネスで検証ケースを再現する手順で、実測当時のハーネスの正確な版は保存していない。本人が公式 Claude Code にログイン済みで、Claude の **Settings → Usage** の Usage credits を無効と確認できた場合に `--usage-credits-off` を使用する。追加利用を許可された個別の技術スパイクでは、このオプションを `--allow-usage-credits-for-spike` に置き換えられる。今回の許可の範囲は技術スパイク01までで、Phase 1 に引き継がない。各コマンドは一つずつ実行する。

```powershell
python -B spikes/claude-code-interface/probe.py live --usage-credits-off
python -B spikes/claude-code-interface/probe.py live --case read-only --format json --usage-credits-off
python -B spikes/claude-code-interface/probe.py live --case files --usage-credits-off
```

1回目は整数の並べ替えとストリーミング出力、2回目は読み取り専用と単一 JSON、3回目はダミーファイルの作成・変更と書き込み拒否を確認する。モデルIDは `claude-haiku-5-5`、effort は `low`。1実行の待機上限は45秒で、停止処理は別に実行する。CLI が認識する場合にターン上限を渡す。予算フラグの 0.05 USD は CLI 上の予算であり、サブスクリプションの課金を無効にする機能ではない。

プロンプト、標準出力、標準エラー、ダミーファイルの一時保存先は、実行結果の `private_capture_dir` で確認できる。今回残っていた証跡は、別途 Git の外の永続領域へコピーしてハッシュ照合した。生ログにはセッションID、利用枠やローカルパスが含まれ得るため Git への登録は避ける。 [実測サンプル](samples/measured-summary.json) は公開用に項目を絞った集計である。
