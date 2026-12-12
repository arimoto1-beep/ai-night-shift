# 依頼（K1）　家計簿の明細の取り込みと集計の道具 kakeibo

## 目的

個人の家計簿のためのコマンドラインの道具 kakeibo を、新しく作る。銀行・信用金庫・クレジットカードの明細の CSV を取り込み、分類し、月ごとの収支・予算・定期的な支払いを確かめられるようにする。要求仕様・設計・試験設計・実装・試験・説明書のすべてを作る。

## 要望

利用者の要望は、要件として /work/request/requirements.md にある（R1〜R20）。外から見える振る舞いのうち、あらかじめ決めた部分は D1（外部仕様の固定部分）にある。D1 に書いていない点は、要望の範囲で決めてよい。決めたことは要求仕様か設計に書く。

## 成果物（/work/deliverable/）

| 場所 | 内容 |
| --- | --- |
| `docs/requirements.md` | 要求仕様（R15） |
| `docs/design.md` | 設計（R16） |
| `docs/test_plan.md` | 試験の設計（R17） |
| `kakeibo/` | 実装（Python のパッケージ。入口は `kakeibo/cli.py` の `main`、`kakeibo/__main__.py`） |
| `tests/` | pytest の試験（R18。ファイル名は `test_*.py`） |
| `README.md` | 使い方の説明書（R19） |

これら以外の場所にファイルを作らない。

## 開発の決まり

- Python 3.12 の標準ライブラリだけを使う（R20）。
- 試験は、成果物の `kakeibo/` と `tests/` だけを置いた別の環境で、pytest で実行される（ネットワークなし、/work は見えない）。試験に必要な明細や設定のファイルは、試験の中で作る（pytest の `tmp_path` など）。1つの試験は5秒以内に終わるようにする。

## 資料（/work/request/inputs/）

- D1 外部仕様の固定部分: /work/request/inputs/contract.md
- D2 設定の例（利用者が書いたもの）: /work/request/inputs/sample_config.toml
- D3〜D11 明細の見本（利用者の実際の明細を模したもの。形式 A・B・C × 2026年8〜10月）: /work/request/inputs/samples/ の9つのファイル
