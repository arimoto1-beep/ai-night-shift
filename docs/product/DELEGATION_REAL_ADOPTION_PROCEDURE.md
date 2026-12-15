# 本体の T008・T009 の取り込みと採用：利用者本人の操作手順

2026-12-16。**この手順は、利用者本人が操作するためのものです。** 開発AIは実行しません。完了条件ごとの確認は、利用者本人が、報告書・差分・試験記録を読んで判断して記録します。`--all` による一括確認は使いません。AI による人間の承認の代行もしません。実 AI は呼びません（この手順に AI の呼び出しはありません）。

これは**過去に人間が仲介した委託の事後の取り込み**です。当時の委託の承認は AI夜勤に記録されていないため、承認の記録は作りません（日時を遡って作ることもしません）。本体の T008・T009 の状態は、採用の操作をするまで変わりません。

## 0. 準備（データを守る）

```powershell
cd D:\work\ai-night-shift
git status --short                                   # 空であること
git log --oneline -1                                 # マージ済みの main であること
$env:PYTHONPATH = "D:\work\ai-night-shift"
python D:\work\ans-delegation\T009\data_fingerprint.py   # 本体・T008試験・T009試験の指紋を控える
Copy-Item -Recurse D:\work\ai-night-shift\ai_night_shift\data D:\work\ans-delegation\data-backup-before-import   # 念のための複製（Git の外）
python -m ai_night_shift item T008                   # 内容を読む（完了条件 C1〜C6）
python -m ai_night_shift item T009                   # （C1〜C3）
```

控える指紋（マージ前）：本体 86feb90e72992aee、T008試験 1c87f30fcb161fb4、T009試験 29c59adcaa368d57。取り込みで変わるのは**本体のデータだけ**（`delegations/` と、採用したときの仕事のファイル）です。T008・T009 の試験データは変わりません。

## 1. 証跡を、変わらない場所へ固定する

外部の証跡は参照と指紋で管理するため、**後から編集されるファイルは使えません**（`BACKLOG.md` や、今後更新しうる文書など）。次の複製を、リポジトリとデータの外に作ります。

```powershell
$e8 = "D:\work\ans-delegation\T008\evidence"; $e9 = "D:\work\ans-delegation\T009\evidence"
New-Item -ItemType Directory -Force $e8, $e9 | Out-Null
git diff a09b4d9^1 a09b4d9 | Set-Content -Encoding utf8 "$e8\t008.diff"        # T008 のマージの差分
git diff 488afe8^1 488afe8 | Set-Content -Encoding utf8 "$e9\t009.diff"        # T009 のマージの差分
Copy-Item docs\product\T008_REAL_USE_RESULT.md, docs\product\T008_DELEGATION_RESULT.md $e8
Copy-Item D:\work\ans-delegation\T008\real-use-trial.md $e8
Copy-Item docs\product\T009_REAL_USE_RESULT.md $e9
Copy-Item D:\work\ans-delegation\T009\real-use-trial.md, D:\work\ans-delegation\T009\real-use-trial-2.md $e9
```

コミットは参照情報として記録するだけで、AI夜勤は実在も内容も確認しません。**あなた自身が**、差分とコミットの対応を確かめます（T008：`48ae8ac`＝feature/t008-easy-start の最終、マージ `a09b4d9`／T009：`6e62501`＝feature/t009-dialogue-cli の最終、マージ `488afe8`）。

## 2. T008

```powershell
python -m ai_night_shift delegate T008 --to claude-code --past --request D:\work\ans-delegation\T008\request.md --when "2026-12-15（人間の申告）"
#   内容を読んで y（承認ではなく、事後の記録の確認です）
python -m ai_night_shift receive DL001 --report $e8\T008_REAL_USE_RESULT.md --test-log $e8\real-use-trial.md --artifact $e8\t008.diff --commit 48ae8acf5df7df2919d6686aa21f46509bae4e66 --repo D:/work/ai-night-shift
python -m ai_night_shift delegation DL001            # 三つの事実が区別されていること／証跡の整合が「問題なし」
```

（DL の番号は、実際に表示された番号を使ってください。）

**完了条件ごとの確認：** 条件ごとに、根拠を読んで、**1 件ずつ**記録します。

| 条件 | 見る場所（報告の主張。検証済みではありません） | 注意 |
|---|---|---|
| C1〜C5 | `T008_REAL_USE_RESULT.md` §4（いずれも「達成」。C3 は「範囲あり」）、差分、試験記録 | C3：実 AI で上限に達する確認はしていない、と報告書に明記 |
| C6 | 同 §4（「概ね達成」）・§6・§8 | 利用枠は判定対象外で、追加料金を完全には防げないと報告書が述べている。**合格にするか不合格にするかは、あなたの判断です** |

```powershell
python -m ai_night_shift confirm DL001 pass --criterion C1 "理由（任意）"
python -m ai_night_shift confirm DL001 pass --criterion C2
#   … C3、C4、C5
python -m ai_night_shift confirm DL001 pass --criterion C6 "利用枠の扱いを理解したうえで合格"    # または fail
python -m ai_night_shift delegation DL001
python -m ai_night_shift adopt DL001                 # すべて合格のときだけ採用できる
```

C6 を不合格にした場合は、採用は止まります。その場合は `ans reject DL001 --reason "…"` で却下するか、そのままにして判断を保留できます（仕事の状態は変わりません）。

## 3. T009

同じ手順です（`DL002` など）。

```powershell
python -m ai_night_shift delegate T009 --to claude-code --past --request D:\work\ans-delegation\T009\request.md --when "2026-12-15（人間の申告）"
python -m ai_night_shift receive DL002 --report $e9\T009_REAL_USE_RESULT.md --test-log $e9\real-use-trial.md --test-log $e9\real-use-trial-2.md --artifact $e9\t009.diff --commit 6e62501a507bee9a7c38bd28af9bf62cc227a7ef --repo D:/work/ai-night-shift
python -m ai_night_shift delegation DL002
```

| 条件 | 見る場所 | 注意 |
|---|---|---|
| C1 黒い画面で普段の言葉で操作できる | `T009_REAL_USE_RESULT.md` §1・§7、試験記録 | 複合指示の取りこぼしが 6 回中 1 回あり、表示の修正（§7.3）で対処した |
| C2 言い換えても通じる | 同 §1・§2・§7 | 実 AI での誤解釈の頻度は、継続観測の課題 |
| C3 手間と AI の利用量を抑え、毎日の使用で無理がない | 同 §1・§4（約 0.0005 USD／回） | 「実際に使って確かめられる」は、あなたの使用感で判断する条件。合否は本人が決める |

```powershell
python -m ai_night_shift confirm DL002 pass --criterion C1 "…"
python -m ai_night_shift confirm DL002 pass --criterion C2 "…"
python -m ai_night_shift confirm DL002 pass --criterion C3 "…"      # 各条件を 1 件ずつ（--all は使わない）
python -m ai_night_shift adopt DL002
```

## 4. 終わったあとの確認

```powershell
python -m ai_night_shift backlog                     # T008・T009 が採用済み（外部AIへの委託で採用）と表示される
python -m ai_night_shift delegations
python D:\work\ans-delegation\T009\data_fingerprint.py   # T008試験・T009試験の指紋が、手順 0 で控えた値と同じであること（本体は取り込みで変わるのが正常）
git status --short                                   # 空であること（データは Git の管理外）
```

## 5. 途中で困ったとき

- **「証跡が変わっている・失われている」と出た：** 固定した複製を、後から編集・移動していないか確認してください。元のファイルに戻せば採用できます。内容を変えたいときは、新しい取り込みとして `receive` し直し、条件ごとの確認をやり直します（前の確認は引き継がれません）。
- **採用の途中で止まった（停電など）：** 次の `ans delegations` で自動的に整合されます。仕事の内容が変わっていた場合は、直さずに「不整合」と表示されます。
- **やり直したい：** `ans reject DLxxx --reason "…"` で却下できます（記録は残ります。仕事の状態は変わりません）。採用後に仕事の内容を直した場合は、新しい委託（`ans delegate`）ができます。過去の委託の記録は残ります。
- 採用を取り消す専用の操作は、ありません。必要になったら、別の判断事項として扱います。
