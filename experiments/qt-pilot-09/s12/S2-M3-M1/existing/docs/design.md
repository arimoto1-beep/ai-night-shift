# cyclefee の設計

自転車の貸し出し料を計算するパッケージ。仕様の詳細は仕様書のとおり。

## モジュール

| モジュール | 責任 |
| --- | --- |
| `cyclefee/__init__.py` | 公開関数の入口 |
| `cyclefee/config.py` | 料金表（CATEGORIES）、設定の既定値（DEFAULTS）、validate_config、settings |
| `cyclefee/loader.py` | load_records（見出し行と無効な行の検査） |
| `cyclefee/pricing.py` | compute_fee（記録1件の料金） |
| `cyclefee/billing.py` | bill（行・顧客・統計の集計） |
| `cyclefee/report.py` | render_invoice（請求書の文章） |

## データの流れ

入力の文字列 → load_records → records → compute_fee（1件ずつ） → bill（lines・customers・stats） → render_invoice。
設定は settings で検査し、既定値を補ってから使う。

## 設定のキー

- `rates`（既定値 `{}`）
- `free_units`（既定値 `0`）
- `tier_discounts`（既定値 `{}`）
- `cap`（既定値 `None`）
- `volume_from`（既定値 `3`）
- `volume_percent`（既定値 `0`）
- `round_to`（既定値 `1`）
- `minimum_charge`（既定値 `0`）

## 無効な行の理由

column_count, duplicate_id, empty_customer, bad_category, bad_date, bad_units, bad_tier
