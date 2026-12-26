# 試験用サンプルの再現方法（2026-12-18）

このフォルダのファイルは、[新しい形の報告書の実用性の検証](../../../docs/product/NEW_FORMAT_PRACTICALITY.md) の試験用サンプルである。正式な報告書・採用済みの記録ではない。

| ファイル | Git | 内容 |
| --- | --- | --- |
| `T013_report_new_format.md`・`T017_report_new_format.md` | 管理している | 実際の報告書の内容を、新しい形（決まった表）に写したもの |
| `T013_test.log`・`T017_test.log` | **管理していない**（`.gitignore` の `*.log` に当たる） | 実際の試験記録の写し。下の手順で作り直せる |

`.gitignore` は変えていない（`*.log` を管理しない決まりは、リポジトリ全体のもの）。

## 作り直し方

リポジトリの最上位で実行する。AI 0 回。元の資料は読むだけで、本体のデータには触れない。4 つのファイルすべてを上書きで作り直す。

```powershell
$env:PYTHONUTF8 = "1"
python experiments/review_exceptions/new_format_samples.py
```

比較の表（[COMPARISON.md](../COMPARISON.md)）も作り直すときは、出力先を付ける：`python experiments/review_exceptions/new_format_samples.py experiments/review_exceptions/COMPARISON.md`

## 元の資料（リポジトリの外。読み取りのみ）

作り直しには、次の 4 つのファイルが要る。**リポジトリの外にあるため、失われると試験記録の写しは作り直せない。**

| 元の資料 | 大きさ | SHA-256 | 使い方 |
| --- | --- | --- | --- |
| `D:\work\ans-delegation\T013\report.md` | 11,863 | `da6a29b08b8afbb41930738c775f5e6f10a930bf78d50ffbb3497685b6b9867f` | 条件ごとの評価と根拠の文 |
| `D:\work\ans-delegation\T013\test_record.md` | 17,661 | `b98ab3d0c2a41657b7006fe2e7309e3ae3f72c6063c85c1e419710aa98451f44` | 「## DL003 の試験」の節に貼られた `unittest -v` の出力を抜き出して `T013_test.log` にする |
| `D:\work\ans-delegation\T017\report.md` | 20,951 | `c7270b8a7a1853ad8e38d07fb203e3aecee5d0c0b32ef75466600839d2339ccf` | 条件ごとの評価と根拠の文 |
| `D:\work\ans-delegation\T017\systest_v.txt` | 4,103 | `47f52b86cff41c2eb707fb994ea0d008f7ff6f3edbfbf3ef7797dcde305461e8` | そのまま写して `T017_test.log` にする |

## 作り直した結果の確かめ方

| ファイル | 大きさ | SHA-256 | 中身の目安 |
| --- | --- | --- | --- |
| `T013_test.log` | 14,856 | `43dbd7e6829161fdf62ba0aa0902d0dc1af49cd786bf561ad03522e7ca49485f` | 試験ごとの結果 101 件・成功 |
| `T017_test.log` | 4,069 | `d7934201828ac96408ebbc0ba8daf79962ad63ff24ea9f7da9c01656c5d8387f` | 試験ごとの結果 26 件・成功 |

```powershell
Get-FileHash experiments\review_exceptions\samples\*.log -Algorithm SHA256
git status --short experiments/review_exceptions     # 管理している 2 つの .md と COMPARISON.md に差分が出ないこと
```

2026-12-18 に、作り直しを実際に行って確かめた：4 つのファイルとも作り直しの前後で同じ（SHA-256 が一致）、`git status` に差分なし、比較の表も `COMPARISON.md` と同じ内容。

管理している 2 つの `.md` の SHA-256 は、ここには書かない（Git の改行の設定によって、取り出したファイルのバイトが変わりうるため。`git status` で確かめる）。

## 評価・根拠の種類・試験名の付け方

元の報告書は以前の形なので、評価・根拠の種類・試験名は、開発 AI が規則に沿って付け直した（元の報告者が書いたものではない）。規則と条件ごとの対応は、`new_format_samples.py` の先頭の説明と `MAP` に書いてある。
