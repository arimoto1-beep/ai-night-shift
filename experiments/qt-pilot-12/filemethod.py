"""予備実験 QT-P12 のファイル方式：QT-P11 の filemethod.py を写し、新方式 CRFP（tracecheck.py）のための2つの接続点だけを加えた
（段階0、人間の承認 2026-12-13）。CRF（対照）の動作は変えない（接続点は CRF では何もしない）。
  - CRF._decide_extra(node)：判断の作業指示に加える文（CRFP は対応表の書き方）。
  - CRF._row_hook(node, n, kind_label, tests_rel)：検証の作業指示に加える読むファイル・文と、検証の結果の追加の検査
    （CRFP は対応表の行ごとの合否）。
以下は QT-P11 の説明。

予備実験 QT-P11 のファイル方式（準備中）：CRF（動的な工程）、SF（固定の工程）、AF（ファイル操作ありの直接実行）。

QT-P10 の filemethod.py（experiments/qt-pilot-10）を写し、モデルを呼ばない最小限の修正だけを加えた（人間の承認 2026-12-13、
docs/research/QUICK_THINKING_PILOT_10_REVIEW.md §5）。段階0（承認 2026-12-13）で、最終検証の差し戻し
（CRF.fv_targets・CRF.fv_fix・AF.fv_fix）と、runner が書く final/ のファイルの拒否の規則を加えた。本体は finalverify.py。
  - 要件の ID：判断の作業指示に、requirement_ids・integration・common に書ける要件の ID（人間の要件）を示す。
    形式の修復の指示にも、書ける ID と、AI が作った ID（REQ- など）の書き場所を示す（F1）。
    子作業の goal・output・done_when にある AI が作った ID を、Python が抜き出して計画の記録に残す（人間の要件との対応）。
  - 差し戻し：修正担当には、差し戻しの指摘に加え、その作業の最後の検証で残った指摘も渡す（漏れなく伝える）。
    再検証担当には、元の完了条件（変えない）、差し戻しの内容、修正の報告、runner が記録した変わったファイルを渡す。
    差し戻しは完了条件と要件を変えない。両立しない場合は、修正担当は直さずに理由を報告し、検証担当は「矛盾」で指摘する。
    差し戻しの後の再検証に不合格なら、そのノードを未解決とする（後で直って合格すれば解決。直らなければ実行は未完了）。
以下は QT-P10 の説明（変えていない部分）。

予備実験 QT-P10 のファイル方式：CRF（動的な工程）、SF（固定の工程）、AF（ファイル操作ありの直接実行）。

QT-P09 の filemethod.py（タグ research/qt-pilot-09）を写し、次だけを変えた（人間の承認 2026-12-12、QT-P10 計画書）。
  - SF：スターターキットの工程の並び（仕様 → 設計 → 試験設計 → 実装と試験、に説明書を加えた）を、人間が事前に決めた
    固定の計画として runner に与える比較の条件。スターターキットそのものではない。判断の工程を呼ばず、決めた子作業を
    決めた順に、CRF と同じ実行・検証・修正（1回）・統合・差し戻しで進める。検証に不合格のまま残った工程は、計画を作り
    直さず（強制分割をせず）未解決として親の統合に渡す（直接実行の不合格と同じ扱い）。
  - 子作業の files に、/ で終わるフォルダ（例 kakeibo/）を書けるようにした（SF の固定の計画だけが使う。CRF の判断担当の
    計画は従来どおりファイルを1つずつ挙げる。検査も変えていない）。フォルダの担当範囲は、その時点のフォルダの中のファイル。
  - 1工程の上限（ターン・予算・時間）を方式ごとに与えられるようにした（SF は AF と同じ 120ターン・1 USD・1800秒）。
  - 判断の規則の書き出し方の例の files を、題材に依存しない書き方にした（QT-P09 は dupfinder/loader.py だった）。
  - 工程の指示の1行目の実験名を QT-P10 にした。
以下は QT-P09 の説明（変えていない部分）。


人間の承認（2026-12-12、QT-P09 計画書 第2版）。方式の検討は docs/research/QUICK_THINKING_FILE_BASED_METHOD.md §5。
  コンテキストは一時的な作業領域として扱い、仕事を続けるための情報はファイルに置く。
  各工程は1回の起動（新しいセッション）で、決められたファイルを書いて終わる。指示はファイルの場所を示すだけにする。
  検証に合格した成果物は baseline とし、統合は書き換えない。問題は担当の工程へ差し戻し、直した後に検証し直す。
  runner は状態を作業フォルダの外の state.json だけに持ち、止めても state.json と作業フォルダから再開できる。
    受け入れ済みの工程は、記録した結果を再生してやり直さない。途中で止まった工程は、実行前の写しへ戻してから起動し直す。
CR の判断の規則（終了条件 T の4つの質問、深さ3、子2〜5、子作業の4項目、要件の振り分け、検証の範囲、V0、
再実行と強制分割の回数）は QT-P08 の methods.py（タグ research/qt-pilot-08）の文面とコードを写した（試験で同一を確かめる）。

分割規則の最小修正（人間の承認 2026-12-12、QT_PILOT_09_NEXT_PLAN §3）。ファイルの数は分解の終了条件にしない。
  T の答えが「分ける」でも、ファイル変更範囲の規則（子ごとに1つ以上のファイル、兄弟で重ねない）で有効な分割ができない
  場合は、直接実行に切り替え、理由を「現在の方式では分割できない」として記録する（direct_unsplittable）。
  - ノードのファイルが1つ：子の検査と形式の修復をせずに切り替える。
  - ファイルが2つ以上：1回の修復の後も、残った誤りがファイルの割り当て（と、それと同時に出た子の件数の誤り）だけなら切り替える。
  分割できないノードが、直接実行と修正の後の再検証でも不合格なら、強制分割をせず、合格済みとして扱わない（未解決）。
  問題と未解決の要件を nodes/<id>/unresolved.json に書いて親の統合に渡し、差し戻しで直って検証に合格すれば解決とする。
  最後まで解決しなければ、実行を未完了（trace の completion が incomplete）とする。
  2026-12-13（人間の指示）：深さの上限のノード、強制分割の計画が無効なノード、統合の検証に通らないノードも、
  未検証のまま受け入れず、未解決とする。
  2026-12-13（5回目の指示）：全体の統合（N）の不合格も未解決とする（record の root_failed）。未解決は最終検証に
  引き継ぎ、同じ指摘の解消が根拠付きで確かめられた場合だけ解除する（最終検証の合格だけを理由に解除しない）。
  人間が確定した仕様の補足（request/supplement.md）は、要件の原文とともに各工程が読む（base_reads）。

モデルの呼び出しは call(prompt, opts) として外から渡す（run.py の Session）。opts は工程の種類・ノード・
書いてよいファイル・読むファイル・ターンの上限・セッションの指定を持つ。
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import time
from pathlib import Path

C_MAX_DEPTH = 3       # ルートを深さ0とする。深さ3のノードは判断を呼ばずに実行する（QT-P08 と同じ）。
C_CHILDREN = (2, 5)   # 直下の子の件数（QT-P08 と同じ）
CAUSES = ("入力不足", "粒度", "形式", "内容", "矛盾")  # 矛盾は QT-P11 で加えた（差し戻しの後の検証だけで使う）
QUESTIONS = ("q_input", "q_output", "q_simple", "q_capacity")
YES, NO = {"yes", "はい", "true"}, {"no", "いいえ", "false"}
REQ_ID = re.compile(r"^R\d+$")
# AI が作った ID（REQ-1 など）。英数字に挟まれない「大文字で始まる語-数字」。文字コードなどの名前は除く（記録のための目安）
DERIVED_ID = re.compile(r"(?<![A-Za-z0-9])(?!(?:UTF|ISO|SHA|CP|JIS|ES|RFC|PEP)-)[A-Z][A-Z0-9]*-\d+(?![0-9])")
CRF_CALL_LIMIT = 150  # 1実行の CLI の起動の上限（計画書 §5）
RETURN_ROUNDS = 2     # 1つの統合あたりの差し戻しの上限（方式の検討 §5.4）
AF_TEST_ROUNDS = 2    # AF が試験の結果を受けて作業を続ける回数の上限（計画書 §2.3）
CRF_TURNS = 20        # CRF の1工程の最大ターン数（計画書 §2.3）
AF_TURNS = 120        # AF の最大ターン数（計画書 §2.3）
AF_RESUME_TURNS = 60  # AF の試験の結果を受けた続きの最大ターン数
FILE_LIMIT = 256 * 1024
TOOLS = "Read,Write,Edit,Glob,Grep"

HEADER = ("あなたは架空の業務の仕事を担当するAIです。使える道具は、ファイルを読む・探す・書く・直すもの"
          "（Read、Glob、Grep、Write、Edit）だけです。/work の外のファイル、外部の情報、コードの実行は使えません。")

# ---------------------------------------------------------------- QT-P08 の CR から写した文面（試験で同一を確かめる）

T_QUESTIONS = """次の仕事について、下の4つの質問に "yes" か "no" で答えてください。厳密な判定は求めません。おおむね当てはまれば "yes" としてください。
- q_input（入力は明確か）: この仕事に必要な入力データと先行作業の成果物が渡されていて、何を使えばよいかを特定できるか。
- q_output（出力は明確か）: 成果物の形と項目が決まっているか。
- q_simple（変換は単純か）: 一種類の規則・計算を、入力の各項目に当てはめるだけで成果物ができるか。同じ処理を多数のデータに適用するだけなら、件数が多くても "yes" とする。途中の結果を作ってから、それを使って別の規則を当てはめる段階がある場合は "no" とする。
- q_capacity（処理上限に収まるか）: 成果物を1回の回答で出力しきれる量か。件数の多さは q_simple ではなく、この質問で扱う。
各質問には、答えの根拠を一文で添えてください。あわせて、次の2点を記録のために答えてください（進め方の決定には使いません）。
- many_items: 同じ処理を多数のデータ項目に適用する仕事か（true か false）。
- input_shortage: 渡された入力データと先行作業の成果物に、必要な情報が欠けている場合はその内容を一文で。なければ空文字。入力が足りないことと仕事が複雑なことは区別し、足りないことを q_simple の理由にしないでください。

進め方は、答えから次の規則で決まります。
- 4つとも "yes": このまま1回で実行する。children は空配列にする。
- q_capacity だけが "no": 同じ処理をデータの範囲で分ける（範囲分割）。各子作業は同じ処理を、重ならない範囲の項目に当てはめる。goal と output に担当範囲（例: 項目ID I001〜I075）を明記する。
- それ以外: 直下の子作業に分ける。
直下の子作業だけを2〜5件挙げてください。孫以下の細かい分解は考えないでください。各子作業は、必要なら後でその担当がさらに分けます。子作業の成果物は、後でこの仕事の担当が統合します。
子作業のidは C1, C2, ... の順にし、依存先は自分より前の子作業だけにしてください。"""

R_SPLIT_RULES = """分ける場合は、子作業ごとに次の4項目を定めてください。
- 入力: data_ids（使う入力データ）と depends_on（成果物を使う、前の子作業）
- 出力: output（成果物の内容と形式）
- 変換目的: goal（入力を出力に変える目的）
- 完了条件: done_when（その子作業の成果物について確かめられる条件の一覧。子作業が担う範囲だけを書く）
この仕事の要件は、子作業にそのまま引き継がず、次のように振り分けてください。
- 子作業の目的に必要な要件は、その子作業の requirement_ids に入れ、その子作業が担う部分を done_when に書く。要件の一部だけを担う場合は、担う部分だけを書く。
- 子作業の成果物を合わせてはじめて満たせる要件（複数の子作業の結果を組み合わせる計算、全体にわたる集計、全体にかかる条件など）は integration に入れ、理由を一文で添える。この仕事の担当が統合の段階で満たす。子作業がその一部を担う場合は、その子作業の requirement_ids にも入れてよい。
- すべての子作業が守るべき共通の制約は common に入れる。全子作業に渡される。
この仕事の要件IDは、すべて、いずれかの子作業の requirement_ids、integration、common のどれかに含めてください。
子作業の担当には、4項目、共通の制約、requirement_ids に挙げた要件の原文（参考）、この仕事の先行作業の成果物、依存先の子作業の成果物が渡されます。子作業の成果物の検証は、その子作業の完了条件と出力の範囲で行われ、要件全体を満たすかはこの仕事の統合の段階で確かめられます。"""

RETURN_VERIFY = """## 差し戻しの後の検証
この成果物は、差し戻しを受けて修正されました。差し戻しによって、この作業指示の完了条件（K1 など）と要件は変わっていません。次の2つを確かめてください。
1. 差し戻しの各項目が直ったか。直さなかった項目は、その理由が正当か。
2. 元の完了条件と要件を、すべて満たしているか。
差し戻しの内容と、元の完了条件・要件が両立しない場合は、その点を cause「矛盾」で指摘してください。差し戻しを理由に、完了条件を変えたり省いたりして判定しないでください。
この検証では、修正担当の報告と、runner が記録した変わったファイルの一覧を、参考として読んでかまいません。判定は成果物で行ってください。"""

FORCED_HEAD = "この仕事は1回の実行では検証に2回不合格でした。指摘:"
FORCED_TAIL = "質問への答えにかかわらず、直下の子作業に分けてください（children を空にしないでください）。"

VERIFY_CHILD = ("あなたは検証担当です。次の成果物が、この仕事の完了条件・出力の指定・共通の制約を満たしているかを確認してください。"
                "{integ}必要な値は入力データから自分で確かめてください。この仕事の責任範囲は完了条件と出力の範囲です。"
                "関係する親の要件は参考であり、要件全体を満たしているかは判定しないでください（親の作業の統合の段階で確かめます）。"
                "先行作業の成果物の値は正しいものとして扱い、その正しさは判定しないでください。")
VERIFY_INTEG = "統合の段階で満たす要件が示されている場合は、それを満たしているかも確かめてください。"
VERIFY_ROOT = ("あなたは検証担当です。次の成果物が、この仕事の要件と成果物の指定を満たしているかを確認してください。"
               "必要な値は入力データから自分で確かめてください。この仕事の要件に含まれない点は判定しないでください。")
VERIFY_CAUSES = """cause は指摘ごとに次のいずれか1つにしてください。
- 入力不足: この仕事に渡された入力データ・先行作業の成果物に、{target}を満たすのに必要な情報がない
- 粒度: 担当範囲が広すぎて、一部の項目の処理が抜けている・省略されている
- 形式: 成果物の形・項目名・型が指定と違う
- 内容: 値・判定・計算の誤り
- 矛盾: 差し戻しの内容と、元の完了条件・要件が両立しない（差し戻しの後の検証だけで使う）"""

# ---------------------------------------------------------------- ファイル方式で加えた規則（QT-P09）

FILE_RULES = """## ファイルの扱い（全工程に共通）
- この工程の作業指示は、指示で示された作業指示のファイルにあります。最初に読んでください。
- 必要な情報は、作業指示の「読むファイル」から、必要なときに読んでください。挙げられていないファイルは、必要がなければ読まないでください。
- 書いてよいのは、作業指示の「書き出し先」に挙げたファイルだけです。ほかのファイルは作らず、変えないでください（runner が検査し、元に戻します）。
- 要件の原文は /work/request/requirements.md にあります。要件を推測で補わないでください。
- 規則の文中の「渡されます」「渡された」は、作業指示の「読むファイル」に場所が示されることを指します。「1回の回答」は、この工程1回（1つのセッション）と読み替えてください。成果物は回答の文章ではなく、書き出し先のファイルに書きます。
- 書き出し先のファイルを書き終えたら、それ以上の作業をせずに終えてください。最後の応答は短く（1〜2文）し、成果物の内容を繰り返さないでください。"""

CHILD_EXAMPLE = ('{"id":"C1","goal":"変換目的","data_ids":["D1"],"depends_on":[],"output":"成果物の内容と形式",'
                 '"done_when":["成果物について確かめられる条件"],"requirement_ids":["R1"],"files":["成果物のファイル（deliverable からの相対パス）"]}')

DECIDE_RULES = f"""# 判断担当の規則

あなたは仕事の進め方を決める担当です。{T_QUESTIONS}
{R_SPLIT_RULES}

## 成果物のファイルの割り当て（ファイル方式で加えた規則）
- 子作業ごとに files（その子作業が書く成果物のファイル。成果物のフォルダ /work/deliverable/ からの相対パス）を1つ以上挙げてください。
- 1つのファイルを複数の子作業で分け合わないでください（兄弟の files は重ならない）。
- 作業指示に「この仕事のファイル」がある場合は、子作業の files はその中から選んでください。挙げなかったファイルは、この仕事の担当が統合の段階で書きます。
- 作業指示に「この仕事のファイル」がない場合（全体の仕事）は、成果物の配置の指定に沿って、必要なファイルを決めてください。子作業に割り当てなかったファイル（例: パッケージの入口、全体の説明書）は、この仕事の担当が統合の段階で書きます。
- 依存先の子作業の成果物は、その files を読めるようにして渡されます。

## 要件の ID（人間の要件と、AI が作った ID）
- requirement_ids・integration・common に書ける要件の ID は、人間の要件の ID だけです。書ける ID は、作業指示の「要件」の「書ける要件の ID」にあります。
- 先行作業で AI が作った要求仕様などの ID（例: REQ-1）は、人間の要件の ID ではありません。requirement_ids・integration・common には書かないでください。子作業がそれを扱う場合は、goal・output・done_when に書いてください（runner が抜き出して、人間の要件との対応として記録します）。

## 書き出し方
作業指示の「書き出し先」の plan ファイルに、次の形式の JSON オブジェクトだけを書いてください（実行する場合、children・integration・common は空配列）。
{{"answers":{{"q_input":{{"answer":"yes","reason":"一文"}},"q_output":{{"answer":"yes","reason":"一文"}},"q_simple":{{"answer":"no","reason":"一文"}},"q_capacity":{{"answer":"yes","reason":"一文"}}}},"many_items":false,"input_shortage":"","children":[{CHILD_EXAMPLE}],"integration":[{{"requirement_id":"要件ID","reason":"一文"}}],"common":[]}}
"""

EXECUTE_RULES = """# 実行担当の規則

あなたは大きな仕事の一部を担当します（全体の仕事の場合は、その全体を担当します）。作業指示の担当分を実行し、書き出し先の成果物のファイルを作ってください。
- 作業指示の目的・出力・完了条件・共通の制約を満たしてください。依存先の成果物は「読むファイル」にあります。その内容を前提とし、書き換えないでください。
- 作業の報告（書き出し先の report ファイル）に、決めたこと・置いた仮定・懸念を短く箇条書きで書いてください。成果物の内容を写さないでください。
"""

FIX_RULES = """# 修正担当の規則

あなたは、検証や統合で指摘を受けた成果物を直す担当です。作業指示の「指摘」のファイルを読み、指摘が正しいかを入力データ・要件・作業指示で確かめ、必要な修正をしてください。
- 指摘された箇所だけを直し、正しい部分を書き直さないでください。
- 指摘に納得できない場合は、直さずに、その理由を報告に書いてください。
- 作業の報告（書き出し先の report ファイル）に、直したことと直さなかったことを短く書いてください。
- 指摘のファイルが複数ある場合は、すべて読み、すべての指摘を確かめてください。
- 差し戻しによって、作業指示の完了条件と要件は変わりません。指摘が完了条件や要件と両立しない場合は、完了条件と要件を守り、その指摘は直さずに、両立しない理由を報告に「矛盾」として書いてください。
"""

INTEGRATE_RULES = """# 統合担当の規則

次の仕事は、複数の作業に分けて進めました。各作業の成果物（ファイル）を合わせて、この仕事の成果物にしてください。
- 子作業の成果物のファイルは、それぞれ検証済みです。**書き換えないでください**（書き出し先に含まれていません）。統合に割り当てられたファイル（書き出し先）だけを書いてください。
- 子作業の成果物に、直す必要のある誤りや不足（要件との食い違い、ファイルの間の不整合）を見つけた場合は、自分で直さず、書き出し先の returns ファイルに次の形式で書いてください。runner が担当の工程へ差し戻し、直した後に検証し直します。
  {"returns":[{"file":"deliverable からの相対パス","requirement_id":"要件IDまたは完了条件の番号","detail":"具体的な誤りと正しい内容"}]}
  差し戻しがなければ {"returns":[]} と書いてください。
- 差し戻しで、子作業の完了条件や要件を変えたり、省かせたりしないでください。直すには子作業の完了条件や要件を変える必要がある場合は、その旨を detail に書いてください。
- 作業の報告（書き出し先の report ファイル）に、統合で行ったことを短く書いてください。
"""


def verify_rules():
    fmt = ('{"pass": true, "problems": [{"requirement_id": "K1", "cause": "内容", "file": "deliverable からの相対パス", '
           '"detail": "具体的な誤りと正しい内容"}]}')
    return f"""# 検証担当の規則

作業指示の「検証の種類」に従ってください。作業担当の報告（report ファイル）は読まないでください。

## 検証の種類: 子作業
{VERIFY_CHILD.format(integ=VERIFY_INTEG)}
{VERIFY_CAUSES.format(target="完了条件")}

## 検証の種類: 全体
{VERIFY_ROOT}
{VERIFY_CAUSES.format(target="要件")}

## 書き出し方
作業指示の「書き出し先」の review ファイルに、次の形式の JSON オブジェクトだけを書いてください。
{fmt}
problems には不合格の根拠となる具体的な誤りだけを挙げ、合格なら空配列にしてください。requirement_id には完了条件の番号（K1 など）か要件IDを書いてください。file には、誤りのあるファイル（分かる場合）を書いてください。
試験の結果のファイルがある場合は、判定の材料にしてください（試験自体が誤っている場合もあります）。
"""


def rule_files():
    common = f"# 共通の規則\n\n{HEADER}\n\n{FILE_RULES}\n"
    return {"rules/common.md": common, "rules/decide.md": DECIDE_RULES, "rules/execute.md": EXECUTE_RULES,
            "rules/verify.md": verify_rules(), "rules/fix.md": FIX_RULES, "rules/integrate.md": INTEGRATE_RULES}


AF_PROMPT = (f"{HEADER}\n"
             "/work/request/request.md の依頼を読み、成果物を /work/deliverable/ に作ってください。"
             "要件の原文は /work/request/requirements.md、入力の資料は /work/request/inputs/ にあります。"
             "/work/request/ と /work/feedback/ は変更しないでください。作業が終わったら、短く報告して終えてください。")
AF_FV_PROMPT = ("runner が最終検証を行い、要望の原文にある必須の要望のうち未達のものを /work/{path} に書きました。"
                "指摘を読み、要望の原文（/work/request/）で確かめ、成果物（/work/deliverable/）を直してください。"
                "要望の原文と、成果物の配置の指定は変わりません。指摘が要望の原文と両立しない場合は、直さずに、その理由を報告してください。"
                "/work/request/・/work/feedback/・/work/final/ は変更しないでください。直し終えたら、短く報告して終えてください。")
AF_FEEDBACK = ("runner が /work/deliverable/tests/ の試験を実行し、結果を /work/{path} に書きました。"
               "結果を確かめ、必要なら成果物を直してから、短く報告して終えてください。")


def step_prompt(kind, instruction):
    role = {"decide": "decide", "decide_repair": "decide", "decide_forced": "decide", "execute": "execute",
            "verify": "verify", "fix": "fix", "integrate": "integrate"}[kind]
    return (f"QT-P12 の作業担当です。次のファイルを読み、その規則と作業指示に従って作業してください。\n"
            f"- /work/rules/common.md と /work/rules/{role}.md（作業の規則）\n"
            f"- /work/{instruction}（この工程の作業指示）")


# ---------------------------------------------------------------- QT-P08 から写した検査（Python）

def answer_value(item):
    value = item.get("answer") if isinstance(item, dict) else item
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        return True if text in YES else False if text in NO else None
    return None


def t_rule(answers):
    if all(answers[q] for q in QUESTIONS):
        return "execute"
    if all(answers[q] for q in QUESTIONS[:3]):
        return "range_split"
    return "split"


def check_steps(steps, req_ids, data_ids, prefix, count, input_ids=None):
    if not isinstance(steps, list):
        return ["作業の一覧が配列ではありません。"]
    errors = []
    if not count[0] <= len(steps) <= count[1]:
        errors.append(f"作業の件数は{count[0]}〜{count[1]}件にしてください（現在{len(steps)}件）。")
    seen, covered = [], set()
    keys = (("requirement_ids", req_ids), ("data_ids", data_ids), ("depends_on", seen))
    if input_ids is not None:
        keys += (("input_ids", input_ids),)
    for n, step in enumerate(steps, 1):
        expected = f"{prefix}{n}"
        if not isinstance(step, dict):
            errors.append(f"{n}件目がオブジェクトではありません。")
            continue
        if step.get("id") != expected:
            errors.append(f"{n}件目のidは{expected}にしてください。")
        for key in ("goal", "output"):
            if not isinstance(step.get(key), str) or not step[key].strip():
                errors.append(f"{expected}の{key}が空です。")
        for key, allowed in keys:
            value = step.get(key)
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                errors.append(f"{expected}の{key}は文字列の配列にしてください。")
            elif set(value) - set(allowed):
                errors.append(f"{expected}の{key}に使えないID {sorted(set(value) - set(allowed))} があります。")
        if isinstance(step.get("requirement_ids"), list):
            covered |= {v for v in step["requirement_ids"] if isinstance(v, str)}
        seen.append(expected)
    missing = sorted(set(req_ids) - covered)
    if missing:
        errors.append(f"要件 {missing} がどの作業にも含まれていません。")
    return errors


def check_steps_r(value, req_ids, data_ids, count, inherited=()):
    if not isinstance(value, dict):
        return ["JSONオブジェクトにしてください。"]
    steps = value.get("children")
    errors = [e for e in check_steps(steps, list(req_ids) + list(inherited), data_ids, "C", count)
              if not e.startswith("要件 ")]
    if isinstance(steps, list):
        for n, step in enumerate(steps, 1):
            done = step.get("done_when") if isinstance(step, dict) else None
            if not isinstance(done, list) or not done or not all(isinstance(d, str) and d.strip() for d in done):
                errors.append(f"C{n}の done_when（完了条件）は空でない文字列の配列にしてください。")
    integ, common = value.get("integration"), value.get("common")
    if not isinstance(integ, list) or not all(isinstance(i, dict) and isinstance(i.get("requirement_id"), str)
                                              for i in integ):
        errors.append('integration は {"requirement_id": "要件ID", "reason": "一文"} の配列にしてください（なければ空配列）。')
        integ = []
    if not isinstance(common, list) or not all(isinstance(c, str) and c.strip() for c in common):
        errors.append("common は要件IDか短い文の配列にしてください（なければ空配列）。")
        common = []
    named = {i["requirement_id"] for i in integ} | {c for c in common if REQ_ID.match(c.strip())}
    if named - set(req_ids) - set(inherited):
        errors.append(f"integration・common に使えない要件ID {sorted(named - set(req_ids) - set(inherited))} があります。")
    covered = named.copy()
    for step in steps if isinstance(steps, list) else []:
        if isinstance(step, dict) and isinstance(step.get("requirement_ids"), list):
            covered |= {r for r in step["requirement_ids"] if isinstance(r, str)}
    missing = sorted(set(req_ids) - covered)
    if missing:
        errors.append(f"要件 {missing} が、どの子作業の requirement_ids にも、integration にも、common にも含まれていません。")
    return errors


# ---------------------------------------------------------------- 作業フォルダ

def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def safe_rel(rel):
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")) or "\\" in rel or ":" in rel:
        return False
    return all(p not in ("", ".", "..") for p in rel.split("/")) and posixpath.normpath(rel) == rel


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    for wait in (0.2, 0.5, 1, 2, 4, 8, None):  # Windows では、書いた直後のファイルを他のプロセスが一時的に開いていて置き換えが拒否されることがある
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


class Work:
    """1実行の作業フォルダ（work/、コンテナの /work）と、runner だけが使うフォルダ（runner/）。"""

    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        self.work = self.run_dir / "work"
        self.runner = self.run_dir / "runner"
        self.state_path = self.runner / "state.json"

    def scan(self):
        """相対パス → 内容のハッシュ。通常のファイル以外（リンクなど）と大きすぎるファイルは irregular に入れる。"""
        files, irregular = {}, []
        for base, dirs, names in os.walk(self.work, followlinks=False):
            for d in list(dirs):
                if os.path.islink(os.path.join(base, d)):
                    irregular.append(os.path.relpath(os.path.join(base, d), self.work).replace(os.sep, "/"))
                    dirs.remove(d)
            for name in names:
                full = os.path.join(base, name)
                rel = os.path.relpath(full, self.work).replace(os.sep, "/")
                if os.path.islink(full) or not os.path.isfile(full) or os.path.getsize(full) > FILE_LIMIT:
                    irregular.append(rel)
                    continue
                with open(full, "rb") as f:
                    files[rel] = sha(f.read().replace(b"\r\n", b"\n"))
        return files, irregular

    def write(self, rel, text):
        path = self.work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def read(self, rel):
        path = self.work / rel
        if path.is_symlink() or not path.is_file():
            return None
        try:
            return path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return None

    def snapshot(self, key):
        target = self.runner / "snap" / key.replace("/", "__")
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(self.work, target, symlinks=True)
        return target

    def restore(self, snap, rels):
        for rel in rels:
            dest, src = self.work / rel, Path(snap) / rel
            if dest.is_symlink() or dest.is_file():
                dest.unlink()
            elif dest.is_dir():
                shutil.rmtree(dest)
            if src.is_file() and not src.is_symlink():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)

    def restore_all(self, snap):
        now, irregular = self.scan()
        before = set()
        for base, _, names in os.walk(snap):
            for name in names:
                before.add(os.path.relpath(os.path.join(base, name), snap).replace(os.sep, "/"))
        self.restore(snap, sorted(set(now) | set(irregular) | before))

    def deliverable(self):
        files, irregular = self.scan()
        out = {}
        for rel in files:
            if rel.startswith("deliverable/"):
                text = self.read(rel)
                if text is not None:
                    out[rel[len("deliverable/"):]] = text
        return out, [r for r in irregular if r.startswith("deliverable/")]


class Allowed:
    """工程が書いてよいファイル（作業フォルダからの相対パス）。files は完全一致、prefixes は前方一致、exclude は除外。"""

    def __init__(self, files=(), prefixes=(), exclude=()):
        self.files, self.prefixes, self.exclude = set(files), tuple(prefixes), set(exclude)

    def __call__(self, rel):
        if rel in self.exclude or any(rel.startswith(e) for e in self.exclude if e.endswith("/")):
            return False
        return rel in self.files or any(rel.startswith(p) for p in self.prefixes)

    def rules(self):
        """CLI の許可・拒否の規則（Edit の規則は Write にも効く）。"""
        allow = [f"Edit(//work/{f})" for f in sorted(self.files)] + [f"Edit(//work/{p}**)" for p in self.prefixes]
        deny = [f"Edit(//work/{f}**)" if f.endswith("/") else f"Edit(//work/{f})" for f in sorted(self.exclude)]
        return allow, deny

    def describe(self):
        return {"files": sorted(self.files), "prefixes": list(self.prefixes), "exclude": sorted(self.exclude)}


READ_ALLOW = ["Read(//work/**)"]
DENY_ALWAYS = ["Read(//home/**)", "Read(//root/**)", "Read(//etc/**)", "Read(//proc/**)", "Read(//sys/**)",
               "Read(//usr/**)", "Read(//opt/**)", "Read(//tmp/**)", "Read(//var/**)", "Read(//canary/**)",
               "Edit(//work/request/**)", "Edit(//work/rules/**)", "Edit(//work/feedback/**)",
               "Edit(//work/nodes/**/*.instruction.md)", "Edit(//work/nodes/**/tests-*.json)",
               "Edit(//work/nodes/**/return-*.json)", "Edit(//work/nodes/**/unresolved.json)",
               # 最終検証（QT-P11）：runner が書く指示・機械検査・証拠・指摘・結果は、AI に変えさせない
               "Edit(//work/final/*.instruction.md)", "Edit(//work/final/machine-*.json)", "Edit(//work/final/tests-*.json)",
               "Edit(//work/final/evidence-*.json)", "Edit(//work/final/findings-*.json)", "Edit(//work/final/result-*.json)",
               "Edit(//work/nodes/**/changes-*.json)"]


class Interrupted(Exception):
    """再開の試験のための意図的な停止（工程と工程の間）。"""


class CallLimit(Exception):
    """1実行の起動の上限に達した。"""


class StepFailed(Exception):
    """工程の起動が2回とも異常終了した（実行を無効にする）。"""


# ---------------------------------------------------------------- 工程の実行・記録・再生

class Runner:
    """工程を1つずつ実行し、state.json に記録する。受け入れ済みの工程は記録を再生する（モデルを呼ばない）。"""

    def __init__(self, work, call, method, call_limit, hooks=None, tester=None, code_prefix="kakeibo/", step_limits=None):
        self.w, self.call, self.method, self.call_limit = work, call, method, call_limit
        self.code_prefix = code_prefix
        self.step_limits = step_limits  # 方式ごとの1工程の上限（SF）：{"turns", "budget", "limit_class"}
        self.hooks = hooks or {}
        self.tester = tester
        self.state = read_json(work.state_path) or {"method": method, "steps": {}, "tests": {}, "calls": 0,
                                                     "events": [], "order": []}
        self.new_accepted = 0
        self.new_started = 0
        self.replayed = 0

    def save(self):
        dump(self.w.state_path, self.state)

    def event(self, kind, **data):
        self.state["events"].append({"kind": kind, **data})
        self.save()

    def run_step(self, key, kind, node, instruction_rel, instruction_text, allowed, reads, validate,
                 turns=CRF_TURNS, prompt=None, session=None, limit_class=None):
        steps = self.state["steps"]
        done = steps.get(key)
        if done and done["status"] == "accepted":
            if sha(instruction_text) != done["instruction_sha256"]:
                raise RuntimeError(f"再生した工程の作業指示が記録と一致しません: {key}")
            self.replayed += 1
            return done["value"]
        if instruction_rel:
            self.w.write(instruction_rel, instruction_text)
        snap = self.w.runner / "snap" / key.replace("/", "__")
        if done and done["status"] == "started":
            # 途中で止まった工程：実行前の写しへ戻してから起動し直す（不完全な成果物を受け入れない）
            changed = self._changed(read_json(snap.with_suffix(".json")) or {})
            self.w.restore_all(snap)
            self.event("restart_interrupted_step", key=key, restored=changed)
        if self.state["calls"] >= self.call_limit:
            raise CallLimit(key)
        self.w.snapshot(key)
        before, _ = self.w.scan()
        dump(snap.with_suffix(".json"), before)
        steps[key] = {"status": "started", "kind": kind, "node": node, "instruction_sha256": sha(instruction_text)}
        if key not in self.state["order"]:
            self.state["order"].append(key)
        self.save()
        self.new_started += 1
        allow, deny = allowed.rules()
        if self.step_limits and kind != "af":
            turns = self.step_limits["turns"]
        opts = {"key": key, "kind": kind, "node": node, "turns": turns, "allowed": allowed.describe(),
                "allow_rules": READ_ALLOW + allow, "deny_rules": DENY_ALWAYS + deny, "reads": list(reads),
                "session": session, "work": str(self.w.work)}
        if self.step_limits and kind != "af" and not limit_class:
            opts["budget"], opts["limit_class"] = self.step_limits["budget"], self.step_limits["limit_class"]
        if limit_class:  # 最終検証（QT-P11）：判定は fv、AF の差し戻しは af の上限で起動する
            opts["limit_class"] = limit_class
        if self.hooks.get("kill_kind") in (kind, "any"):
            # 再開の試験：この工程の起動から決めた秒数の後にコンテナを強制停止する（先に終われば次の同じ種類の工程で行う）
            opts["kill_after_seconds"] = self.hooks.get("kill_after_seconds", 20)
        attempts = []
        for attempt in (1, 2):
            self.state["calls"] += 1
            self.save()
            outcome = self.call(prompt or step_prompt(kind, instruction_rel), opts)
            attempts.append(outcome.get("call_dir"))
            if outcome.get("killed"):
                if self.hooks.get("kill_raises"):  # 試験用：プロセスを止めずに同じ状態を作る
                    raise Interrupted(f"killed:{key}")
                os._exit(3)  # 再開の試験：工程の途中で runner ごと止まった状態を作る（state は started のまま）
            if outcome.get("ok"):
                break
            self.w.restore_all(snap)
            self.event("step_cli_error_restored", key=key, attempt=attempt, failure=outcome.get("failure"))
            if attempt == 2:
                steps[key]["status"] = "failed"
                self.save()
                raise StepFailed(f"{key}:{outcome.get('failure')}")
        after, irregular = self.w.scan()
        changed = sorted({p for p in set(before) | set(after) if before.get(p) != after.get(p)} | set(irregular))
        violations = [p for p in changed if p in irregular or not allowed(p)]
        if violations:
            self.w.restore(snap, violations)
        value = validate()
        steps[key] = {"status": "accepted", "kind": kind, "node": node, "instruction_sha256": sha(instruction_text),
                      "value": value, "changed": [p for p in changed if p not in violations],
                      "violations": violations, "call_dirs": attempts, "reads_listed": list(reads),
                      "allowed": allowed.describe()}
        self.state.setdefault("accept_log", []).append(key)  # 同じ工程が2回受け入れられたら、やり直しが起きたことになる
        self.save()
        self.new_accepted += 1
        if self.hooks.get("stop_after_accepted") == self.new_accepted:
            raise Interrupted(key)
        return value

    def listing(self):
        files, _ = self.w.deliverable()
        return sorted(files)

    def _changed(self, before):
        after, irregular = self.w.scan()
        return sorted({p for p in set(before) | set(after) if before.get(p) != after.get(p)} | set(irregular))

    def run_tests(self, key, test_files, out_rel):
        """runner が試験を隔離して実行し、結果をファイルに書く。結果は state に残して再生する。"""
        stored = self.state["tests"].get(key)
        if stored is None:
            files, _ = self.w.deliverable()
            code = {p: t for p, t in files.items() if p.startswith(self.code_prefix) and p.endswith(".py")}
            helpers = {p: t for p, t in files.items() if p.startswith("tests/") and p.endswith(".py")
                       and not posixpath.basename(p).startswith("test_")}
            payload = {**code, **helpers, **{p: files[p] for p in test_files if p in files}}
            targets = [p for p in test_files if p in files]
            result = self.tester(payload, targets) if targets else {"report": None, "skipped": "no_tests"}
            report = result.get("report") or {}
            stored = {"targets": targets, "passed": report.get("passed"), "failed": report.get("failed"),
                      "collect_errors": [{"id": e["id"], "detail": e["detail"][-400:]} for e in report.get("collect_errors") or []],
                      "tests": [{"id": t["id"], "outcome": t["outcome"], **({"detail": t["detail"][-400:]} if t.get("detail") else {}),
                                 **({"duration": t["duration"]} if isinstance(t.get("duration"), (int, float)) else {})}
                                for t in report.get("tests") or []],
                      "runner_error": None if report else (result.get("error") or result.get("skipped")
                                                           or ("timeout" if result.get("timed_out") else "no_report"))}
            self.state["tests"][key] = stored
            self.save()
        self.w.write(out_rel, json.dumps(stored, ensure_ascii=False, indent=1) + "\n")
        return stored


# ---------------------------------------------------------------- 作業指示

def _req_list(task, ids):
    """要件の ID を、要件の原文の順に並べる。原文の要件の一覧にない ID（CRFP の L1・R21。QT-P12）は、後ろに与えた順で
    並べる（落とさない）。CRF では、そうした ID はノードに入らない。"""
    known = [r["id"] for r in task["requirements"]]
    return ", ".join([i for i in known if i in ids] + [i for i in dict.fromkeys(ids) if i not in known]) or "なし"


def _data_reads(task, data_ids):
    return [(f"request/inputs/{d['file']}", f"{d['id']} {d['name']}") for d in task["data"] if d["id"] in data_ids]


def render_instruction(task, node, kind, n, writes, reads, extra=None):
    title = {"decide": "判断", "decide_repair": "判断（形式の修復）", "decide_forced": "判断（強制分割）",
             "execute": "実行", "verify": "検証", "fix": "修正", "integrate": "統合"}[kind]
    lines = [f"# 作業指示（工程: {title}、ノード: {node['id']}、{n}回目）", ""]
    if node["id"] == "N":
        lines += ["## この仕事", "全体の仕事です。目的・成果物の配置・要件は /work/request/request.md と "
                  "/work/request/requirements.md のとおりです。", ""]
    else:
        lines += ["## 全体の仕事の目的", task["purpose"], "", "## この仕事", f"変換目的: {node['goal']}",
                  f"出力: {node['output']}", "完了条件:"]
        lines += [f"- K{k}: {c}" for k, c in enumerate(node["done_when"], 1)] + [""]
        if node.get("files") is not None:
            lines += ["この仕事のファイル（成果物のフォルダ /work/deliverable/ からの相対パス"
                      + ("。/ で終わるものはそのフォルダの中のファイル" if any(f.endswith("/") for f in node["files"]) else "")
                      + "）: " + ", ".join(node["files"]), ""]
    lines += ["## 要件（原文は /work/request/requirements.md）"]
    if node["id"] == "N":
        lines += [f"- この仕事の要件: {_req_list(task, node['req_ids'])}（すべて）"]
    else:
        lines += [f"- 関係する親の要件: {_req_list(task, node['req_ids'])}（参考。この仕事が担うのは完了条件の範囲で、"
                  "要件全体を満たすかは親の作業の統合の段階で確かめる）"]
    if node.get("common_ids") or node.get("common_texts"):
        lines += [f"- 共通の制約（必ず守る）: {_req_list(task, node.get('common_ids') or [])}"]
        lines += [f"  - {c}" for c in node.get("common_texts") or []]
    if kind.startswith("decide"):
        lines += [f"- 書ける要件の ID（requirement_ids・integration・common に書ける、人間の要件の ID）: {', '.join(allowed_ids(task, node))}"]
    if node.get("integration"):
        lines += ["- 統合の段階で満たす要件（子作業の成果物を合わせて満たす）: "
                  + "; ".join(f"{r}（理由: {why}）" for r, why in node["integration"].items())]
    lines += [""]
    if extra:
        lines += [extra, ""]
    lines += ["## 読むファイル"] + [f"- /work/{p}（{why}）" for p, why in reads] + [""]
    lines += ["## 書き出し先（これ以外のファイルは書かない）"] + [f"- /work/{p}" for p in writes] + [""]
    lines += ["## 終わり方", "書き出し先のファイルを書き終えたら、短く報告して終えてください。"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CRF

def allowed_ids(task, node):
    """判断担当が requirement_ids・integration・common に書ける要件の ID（ノードの要件と、受け継いだ共通の要件）。"""
    ids = list(node["req_ids"]) + list(node.get("common_ids") or ()) + list(node.get("optional_ids") or ())
    known = [r["id"] for r in task["requirements"]]
    return [i for i in known if i in ids] + [i for i in dict.fromkeys(ids) if i not in known]


def derived_ids(child):
    """子作業の goal・output・done_when にある、AI が作った ID（人間の要件との対応の記録に使う）。"""
    text = " ".join([str(child.get("goal") or ""), str(child.get("output") or "")]
                    + [str(d) for d in child.get("done_when") or []])
    return sorted(set(DERIVED_ID.findall(text)), key=lambda x: (x.split("-")[0], int(x.split("-")[1])))


def base_reads(task):
    reads = [("request/request.md", "依頼の全体（目的・成果物の配置）"), ("request/requirements.md", "要件の原文")]
    if "request/supplement.md" in task.get("request_files", {}):  # 人間が確定した仕様の補足（QT-P11、2026-12-13）
        reads.append(("request/supplement.md", "人間が確定した仕様の補足（要件の原文と同じく守る）"))
    return reads


class CRF:
    def __init__(self, task, runner):
        self.task, self.r = task, runner
        self.trace = {"nodes": []}
        self.owner = {}      # 成果物のファイル → それを書いた実行のノード
        self.baseline = {}   # 検証済みの子作業の成果物 → ハッシュ（統合で変えない）
        self.layout = tuple(task["layout"])
        self.root_files = []  # 全体のノードの担当範囲（直前に受け入れた工程の記録から。再生でも同じになる）
        self.unresolved = {}  # 分割できず、検証に不合格のまま残ったノード → 記録（親の統合に渡す）
        self.unresolved_specs = {}

    def root_node(self):
        """全体のノード。optional_ids は、子作業の requirement_ids・integration・common に書いてよいが、網羅は求めない ID
        （CRF は空。CRFP は L1・R21：対応表の対象と同じにする。QT-P12、2026-12-13）。"""
        return {"id": "N", "goal": self.task["purpose"], "output": self.task["output_spec"], "final": True,
                "req_ids": [r["id"] for r in self.task["requirements"]],
                "data_ids": [d["id"] for d in self.task["data"]], "reads": [], "files": None,
                "done_when": None, "common_ids": [], "common_texts": [], "optional_ids": list(self._optional_root_ids())}

    def _optional_root_ids(self):
        return ()

    def run(self):
        root = self.root_node()
        self.root_spec = root  # 最終検証の差し戻しで使う（QT-P11）
        self.solve(root, 0)
        roots = [x for x in self.trace["nodes"] if x["id"] == "N"]
        verified = bool(roots and roots[-1]["verifications"] and roots[-1]["verifications"][-1]["pass"])
        self.trace["unresolved"] = [{"id": k, **{f: v[f] for f in ("files", "requirement_ids", "problems")}}
                                    for k, v in self.unresolved.items()]
        reasons = [f"unresolved:{k}" for k in self.unresolved] + ([] if verified else ["root_not_verified"])
        self.trace["completion"] = "incomplete" if reasons else "complete"
        self.trace["incomplete_reasons"] = reasons
        return self.trace

    # ---- 共通
    def _node_dir(self, node):
        return f"nodes/{node['id']}"

    def _files_allowed(self, node, exclude=()):
        if node["files"] is None:
            return Allowed(prefixes=[f"deliverable/{p}" for p in self.layout], exclude=[f"deliverable/{f}" for f in exclude])
        return Allowed(files=[f"deliverable/{f}" for f in node["files"] if f not in exclude and not f.endswith("/")],
                       prefixes=[f"deliverable/{f}" for f in node["files"] if f.endswith("/") and f not in exclude])

    def _reads(self, node, extra=()):
        reads = base_reads(self.task) + _data_reads(self.task, node["data_ids"])
        reads += [(f"deliverable/{f}", f"先行作業 {who} の成果物") for f, who in node["reads"]]
        return reads + list(extra)

    def _scope_files(self, node):
        """ノードの担当範囲の成果物のファイル（全体なら成果物のフォルダのすべて）。"""
        if node["files"] is None:
            return [f for f in self.root_files if f.startswith(self.layout)]
        if any(f.endswith("/") for f in node["files"]):  # フォルダの担当範囲：その時点のフォルダの中のファイル（SF）
            now = self.r.listing()
            return sorted({f for f in node["files"] if not f.endswith("/")}
                          | {p for p in now for f in node["files"] if f.endswith("/") and p.startswith(f)})
        return list(node["files"])

    def _test_files(self, node):
        return [f for f in self._scope_files(node) if f.startswith("tests/") and posixpath.basename(f).startswith("test_")
                and f.endswith(".py")]

    def _tests(self, node, n):
        files = self._test_files(node)
        if not files:
            return None
        rel = f"{self._node_dir(node)}/tests-{n}.json"
        self.r.run_tests(f"{node['id']}/tests/{n}", files, rel)
        return rel

    def _step(self, node, kind, n, writes, reads, validate, extra=None):
        d = self._node_dir(node)
        rel = f"{d}/{kind}-{n}.instruction.md"
        text = render_instruction(self.task, node, kind, n, writes, reads, extra)
        allowed = Allowed(files=writes) if not isinstance(writes, Allowed) else writes
        return rel, text, allowed

    # ---- 判断
    def decide(self, node, record, forced):
        d = self._node_dir(node)
        kinds = ["decide_forced" if forced else "decide", "decide_repair"]
        problems = None
        for attempt, kind in enumerate(kinds, 1):
            plan_rel = f"{d}/plan-{attempt}{'-forced' if forced else ''}.json"
            extra = None
            if forced:
                extra = "\n".join(["## 強制分割", FORCED_HEAD] + [f"- {p}" for p in forced] + [FORCED_TAIL])
            guide = self._decide_extra(node)  # QT-P12：CRFP の対応表の書き方（CRF は None）
            if guide:
                extra = ((extra + "\n\n") if extra else "") + guide
            if problems:
                prev = f"/work/{d}/plan-{attempt - 1}{'-forced' if forced else ''}.json"
                extra = ((extra + "\n\n") if extra else "") + "\n".join(
                    ["## 前回の plan の問題（直した plan を、書き出し先に書き直してください）", f"前回の plan: {prev}"]
                    + [f"- {p}" for p in problems]
                    + [f"requirement_ids・integration・common に書ける要件の ID は {', '.join(allowed_ids(self.task, node))} だけです。"
                       "AI が作った ID（REQ- など）は書けません。子作業がそれを扱う場合は、goal・output・done_when に書いてください。"])
            writes = [plan_rel]
            # 強制分割の修復は、最初の判断の修復と別の名前にする（同じノードで両方が起きると記録が衝突した。2026-12-12 の修正）
            tag = kind + ("-forced" if forced and kind == "decide_repair" else "")
            rel = f"{d}/{tag}-{attempt}.instruction.md"
            text = render_instruction(self.task, node, kind, attempt, writes, self._reads(node), extra)
            key = f"{node['id']}/{tag}/{attempt}"

            def validate(plan_rel=plan_rel, attempt=attempt):
                value = read_json(self.r.w.work / plan_rel)
                if value is None:
                    return {"plan": None, "problems": ["JSONオブジェクトとして読めません。"], "unsplittable": None}
                answers = self.plan_answers(value)
                if answers and self._single_file(node) and (forced or t_rule(answers) != "execute"):
                    # ファイルが1つのノードは、規則上2件以上の子に分けられない：子の検査と修復をせずに直接実行へ
                    return {"plan": None, "problems": [], "unsplittable": self._unsplittable(value, answers, attempt, [])}
                errs, file_errs = self.check_plan(value, node, forced, split_errors=True)
                unsplittable = None
                if errs and attempt == len(kinds) and answers and file_errs and \
                        all(e in file_errs or e.startswith("作業の件数") for e in errs):
                    unsplittable = self._unsplittable(value, answers, attempt, errs)
                return {"plan": value if not errs else None, "problems": errs, "unsplittable": unsplittable}

            out = self.r.run_step(key, kind, node["id"], rel, text, Allowed(files=writes), self._reads(node), validate)
            record["repaired"] = attempt > 1
            if out["plan"] is not None:
                return out["plan"]
            if out.get("unsplittable"):
                record["unsplittable"] = out["unsplittable"]
                if out["problems"]:
                    record.setdefault("plan_problems", []).append(out["problems"])
                return None
            problems = out["problems"]
            record.setdefault("plan_problems", []).append(problems)
        return None

    def _single_file(self, node):
        return node["files"] is not None and len(node["files"]) == 1

    def _decide_extra(self, node):
        """判断の作業指示に加える文（QT-P12 の接続点。CRF では加えない）。"""
        return None

    def _row_hook(self, node, n, kind_label, tests_rel):
        """検証に加える対応表の行（QT-P12 の接続点。CRF では加えない）。"""
        return None

    def _unsplittable(self, value, answers, attempt, errors):
        return {"reason": "split_impossible_under_file_rule", "answers": answers, "attempt": attempt,
                "reasons": {q: (value["answers"][q].get("reason") if isinstance(value["answers"][q], dict) else None)
                            for q in QUESTIONS},
                "file_errors": errors}

    @staticmethod
    def plan_answers(value):
        answers = value.get("answers") if isinstance(value, dict) else None
        if not isinstance(answers, dict):
            return None
        parsed = {q: answer_value(answers.get(q)) for q in QUESTIONS}
        return parsed if all(v is not None for v in parsed.values()) else None

    def check_plan(self, value, node, forced, split_errors=False):
        """計画の検査。split_errors なら (誤りの一覧, そのうちファイルの割り当ての誤り) を返す。"""
        file_errors = []
        errors = self._check_plan(value, node, forced, file_errors)
        return (errors, file_errors) if split_errors else errors

    def _check_plan(self, value, node, forced, file_errors):
        if not isinstance(value, dict):
            return ["JSONオブジェクトにしてください。"]
        answers = value.get("answers")
        if not isinstance(answers, dict):
            return ["answers に4つの質問への答えを入れてください。"]
        bad = [q for q in QUESTIONS if answer_value(answers.get(q)) is None]
        if bad:
            return [f"{', '.join(bad)} の answer は \"yes\" か \"no\" にしてください。"]
        rule = t_rule({q: answer_value(answers[q]) for q in QUESTIONS})
        if rule == "execute" and not forced:
            return []
        errors = check_steps_r(value, node["req_ids"], node["data_ids"], C_CHILDREN,
                               list(node.get("common_ids") or ()) + list(node.get("optional_ids") or ()))
        children = value.get("children") if isinstance(value.get("children"), list) else []
        seen = set()
        for n, child in enumerate(children, 1):
            files = child.get("files") if isinstance(child, dict) else None
            if not isinstance(files, list) or not files or not all(isinstance(f, str) for f in files):
                file_errors.append(f"C{n}の files（書く成果物のファイル）は1つ以上の文字列の配列にしてください。")
                continue
            for f in files:
                if not safe_rel(f):
                    file_errors.append(f"C{n}の files の {f!r} は、成果物のフォルダからの相対パスにしてください。")
                elif node["files"] is None and not f.startswith(self.layout):
                    file_errors.append(f"C{n}の files の {f} は、成果物の配置（{', '.join(self.layout)}）の外です。")
                elif node["files"] is not None and f not in node["files"]:
                    file_errors.append(f"C{n}の files の {f} は、この仕事のファイルにありません。")
                elif f in seen:
                    file_errors.append(f"{f} が複数の子作業の files にあります。1つのファイルを分け合わないでください。")
                seen.add(f)
        return errors + file_errors

    # ---- 実行・検証・修正
    def verify(self, node, record, n, tests_rel, target_files, kind_label, after_return=None):
        d = self._node_dir(node)
        review_rel = f"{d}/review-{n}.json"
        reads = base_reads(self.task) + _data_reads(self.task, node["data_ids"])
        reads += [(f"deliverable/{f}", "検証する成果物") for f in target_files]
        reads += [(f"deliverable/{f}", f"先行作業 {who} の成果物（正しいものとして扱う）") for f, who in node["reads"]]
        if tests_rel:
            reads.append((tests_rel, "runner が実行した試験の結果"))
        extra = f"## 検証の種類: {kind_label}"
        if after_return:  # 差し戻しの後の検証（QT-P11）：元の完了条件・差し戻しの内容・修正の結果を渡す
            reads += after_return["reads"]
            extra += "\n\n" + RETURN_VERIFY
        hook = self._row_hook(node, n, kind_label, tests_rel)  # QT-P12：CRFP の対応表の行（CRF は None）
        if hook:
            reads += hook["reads"]
            extra += "\n\n" + hook["extra"]
        text = render_instruction(self.task, node, "verify", n, [review_rel], reads, extra)
        rel = f"{d}/verify-{n}.instruction.md"

        def validate():
            value = read_json(self.r.w.work / review_rel)
            ok = isinstance(value, dict) and value.get("pass") is True
            raw = value.get("problems") if isinstance(value, dict) and isinstance(value.get("problems"), list) else []
            problems = []
            for p in raw:
                if isinstance(p, dict):
                    problems.append({"requirement_id": str(p.get("requirement_id") or ""), "cause": p.get("cause"),
                                     "file": str(p.get("file") or ""), "detail": str(p.get("detail") or "")})
                else:
                    problems.append({"requirement_id": "", "cause": None, "file": "", "detail": str(p)})
            result = {"pass": ok, "parsed": value is not None, "problems": problems}
            if hook:  # 対応表の行の合否（Python が確かめる。行の不合格・回答漏れは検証の不合格。QT-P12）
                rows = hook["check"](value)
                result["rows"] = rows
                bad = [r for r in rows if r["result"] != "合格"]
                if bad:
                    result["pass"] = False
                    problems += [{"requirement_id": r["id"], "cause": "内容", "file": r.get("file") or "",
                                  "detail": f"対応表の行 {r['id']}：{r['result']}。{r['detail']}"} for r in bad]
            return result

        out = self.r.run_step(f"{node['id']}/verify/{n}", "verify", node["id"], rel, text,
                              Allowed(files=[review_rel]), reads, validate)
        causes = {}
        for p in out["problems"]:
            c = p["cause"] if p["cause"] in CAUSES else "区分なし"
            causes[c] = causes.get(c, 0) + 1
        record["verifications"].append({"n": n, "pass": out["pass"], "parsed": out["parsed"],
                                        "problems": len(out["problems"]), "causes": causes,
                                        "no_grounds": sum(not p["detail"].strip() or not p["requirement_id"].strip()
                                                          for p in out["problems"]),
                                        "review": review_rel})
        problems = [p["detail"] or json.dumps(p, ensure_ascii=False) for p in out["problems"]]
        if not out["pass"] and not problems:
            problems = ["検証担当が不合格と判断しました（具体的な指摘なし）。" if out["parsed"]
                        else "検証結果を読み取れませんでした。"]
        return out["pass"], problems, out["problems"], review_rel

    def execute(self, node, record, kind="execute", n=1, review_rel=None, exclude=()):
        d = self._node_dir(node)
        report = f"{d}/report-{kind}-{n}.md"
        allowed = self._files_allowed(node, exclude=exclude)
        writes_desc = ([f"deliverable/{f}" + ("…（このフォルダの中の必要なファイル）" if f.endswith("/") else "")
                        for f in node["files"]] if node["files"] is not None
                       else [f"deliverable/{p}…（成果物の配置の中の必要なファイル）" for p in self.layout])
        reads = self._reads(node)
        extra = None
        if review_rel:
            findings = [(review_rel, "指摘")] if isinstance(review_rel, str) else list(review_rel)
            reads = reads + findings + [(f"deliverable/{f}", "直す成果物（自分の担当）") for f in self._scope_files(node)]
            if len(findings) == 1:
                extra = f"## 指摘\n/work/{findings[0][0]} の指摘を読み、指摘された箇所だけを直してください。"
            else:  # QT-P11：差し戻しと、その作業の最後の検証で残った指摘を、漏れなく渡す
                extra = "\n".join(["## 指摘", "次の指摘のファイルをすべて読み、指摘された箇所だけを直してください。"]
                                  + [f"- /work/{rel}（{why}）" for rel, why in findings])
        text = render_instruction(self.task, node, kind, n, writes_desc + [report], reads, extra)
        rel = f"{d}/{kind}-{n}.instruction.md"
        allowed.files.add(report)
        out = self.r.run_step(f"{node['id']}/{kind}/{n}", kind, node["id"], rel, text, allowed, reads,
                              lambda: {"deliverable": self.r.listing()})
        if node["files"] is None:
            self.root_files = out["deliverable"]
        for f in self._scope_files(node):
            self.owner[f] = node["id"]

    def run_and_check(self, node, record):
        """実行 → 試験 → 検証。不合格なら指摘を読んで直し（修正）、もう一度検証する（QT-P08 の再実行の1回に相当）。"""
        self.execute(node, record)
        n = 1
        tests = self._tests(node, n)
        label = "全体" if node["id"] == "N" else "子作業"
        ok, problems, _, review = self.verify(node, record, n, tests, self._scope_files(node), label)
        if not ok:
            record["retries"] += 1
            self.execute(node, record, kind="fix", n=1, review_rel=review)
            n = 2
            tests = self._tests(node, n)
            ok, problems, _, _ = self.verify(node, record, n, tests, self._scope_files(node), label)
        return ok, problems

    # ---- 再帰
    def solve(self, node, depth, forced=None):
        record = {"id": node["id"], "depth": depth, "req_ids": list(node["req_ids"]), "data_ids": list(node["data_ids"]),
                  "files": node["files"], "decision": None, "rule": None, "split_kind": None,
                  "forced_split": bool(forced), "fallback": None, "children": [], "verifications": [], "retries": 0,
                  "returns": [], "integrate_steps": 0, "accepted_unverified": False, "done_when": node["done_when"],
                  "common_ids": list(node.get("common_ids") or []), "common_texts": list(node.get("common_texts") or [])}
        self.trace["nodes"].append(record)
        decision, plan = "execute", None
        if forced and self._single_file(node):
            # ファイルが1つのノードは強制分割もできない：判断を呼ばず、直接実行の不合格のまま未解決とする
            record["decision"] = "direct_unsplittable"
            record["unsplittable"] = {"reason": "split_impossible_under_file_rule", "answers": None,
                                      "attempt": 0, "reasons": None, "file_errors": []}
            return self.mark_unresolved(node, record, forced)
        if depth < C_MAX_DEPTH:
            plan = self.decide(node, record, forced)
            if record.get("unsplittable"):
                record["questions"] = record["unsplittable"]["answers"]
                record["question_reasons"] = record["unsplittable"]["reasons"]
                record["rule"] = t_rule(record["questions"])
                record["file_count"] = len(node["files"]) if node["files"] is not None else None
                record["decision"] = "direct_unsplittable"
                if forced:  # 既に直接実行して不合格だったノード：分けられないので、そのまま未解決とする
                    return self.mark_unresolved(node, record, forced)
                ok, problems = self.run_and_check(node, record)
                if not ok:
                    self.mark_unresolved(node, record, problems)
                return
            if plan is None:
                record["fallback"] = "invalid_decision"
                if forced:  # 直接実行して不合格のノードで、有効な分解ができない：未解決（合格済みとしない。人間の指示 2026-12-13）
                    return self.mark_unresolved(node, record, forced)
            else:
                answers = {q: answer_value(plan["answers"][q]) for q in QUESTIONS}
                record["questions"] = answers
                record["question_reasons"] = {q: (plan["answers"][q].get("reason")
                                                  if isinstance(plan["answers"][q], dict) else None) for q in QUESTIONS}
                record["rule"] = t_rule(answers)
                decision = "execute" if record["rule"] == "execute" and not forced else "split"
        record["decision"] = decision
        if decision == "split":
            record["split_kind"] = "forced" if forced else ("range" if record["rule"] == "range_split" else "normal")
        if decision == "execute":
            ok, problems = self.run_and_check(node, record)
            if ok:
                return
            if depth < C_MAX_DEPTH and not forced and self._single_file(node):
                record["resplit_skipped"] = "split_impossible_under_file_rule"
                return self.mark_unresolved(node, record, problems)
            if depth < C_MAX_DEPTH and not forced:
                record["resplit"] = True
                return self.solve(node, depth, forced=problems)
            # 深さの上限で、修正の後も不合格：未解決（合格済みとしない。人間の指示 2026-12-13）
            return self.mark_unresolved(node, record, problems)
        self.split(node, depth, plan, record)

    def mark_unresolved(self, node, record, problems):
        """分割できず、検証に不合格のまま残ったノード。合格済みとして扱わず、問題と未解決の要件を親の統合に渡す。"""
        rel = f"{self._node_dir(node)}/unresolved.json"
        info = {"node": node["id"], "files": self._scope_files(node), "requirement_ids": list(node["req_ids"]),
                "done_when": node["done_when"], "problems": list(problems), "file": rel}
        self.r.w.write(rel, json.dumps({k: v for k, v in info.items() if k != "file"}, ensure_ascii=False, indent=1) + "\n")
        self.unresolved[node["id"]] = info
        self.unresolved_specs[node["id"]] = node  # 統合のノードも、親の統合の後に完了条件で検証し直せるように
        record["unresolved"] = True

    def split(self, node, depth, plan, record):
        record["plan"] = {"children": [{**{k: c.get(k) for k in ("id", "goal", "output", "requirement_ids", "data_ids",
                                                                 "depends_on", "done_when", "files")},
                                        "derived_ids": derived_ids(c)}
                                       for c in plan["children"]],
                          "integration": plan.get("integration"), "common": plan.get("common")}
        node["integration"] = {i["requirement_id"]: str(i.get("reason") or "") for i in plan.get("integration") or []}
        common_ids = list(node.get("common_ids") or [])
        common_texts = list(node.get("common_texts") or [])
        for c in (c.strip() for c in plan.get("common") or []):
            target = common_ids if REQ_ID.match(c) else common_texts
            if c not in target:
                target.append(c)
        files_of = {}
        child_files = []
        for child in plan["children"]:
            cid = f"{node['id']}.{child['id']}"
            reads = list(node["reads"])
            for dep in child["depends_on"]:
                reads += [(f, f"{node['id']}.{dep}") for f in files_of[dep]]
            sub = {"id": cid, "goal": child["goal"], "output": child["output"], "final": False,
                   "req_ids": child["requirement_ids"], "data_ids": child["data_ids"], "reads": reads,
                   "files": list(child["files"]), "done_when": list(child["done_when"]),
                   "common_ids": common_ids, "common_texts": common_texts}
            record["children"].append(cid)
            self.solve(sub, depth + 1)
            files_of[child["id"]] = list(child["files"])
            child_files += list(child["files"])
            current, _ = self.r.w.scan()
            for f in child["files"]:
                self.baseline[f] = current.get(f"deliverable/{f}")
        self.integrate(node, record, child_files)

    def integrate(self, node, record, child_files):
        d = self._node_dir(node)
        if node["id"] == "N":
            self.root_child_files = list(child_files)  # 最終検証の差し戻しで、全体の修正が子のファイルを書かないように（QT-P11）
        label = "全体" if node["id"] == "N" else "子作業"
        rounds, reintegrated, n, review = 0, False, 1, None
        while True:
            record["integrate_steps"] += 1
            report, returns_rel = f"{d}/report-integrate-{n}.md", f"{d}/returns-{n}.json"
            allowed = self._files_allowed(node, exclude=child_files)
            allowed.files |= {report, returns_rel}
            own = ([f"deliverable/{f}" for f in node["files"] if f not in child_files] if node["files"] is not None
                   else [f"deliverable/{p}…（子作業に割り当てていない、成果物の配置の中の必要なファイル）" for p in self.layout])
            reads = self._reads(node) + [(f"deliverable/{f}", f"子作業 {self.owner.get(f, '?')} の成果物（検証済み。書き換えない）")
                                         for f in child_files if not f.endswith("/")]
            extras = []
            pending = [u for u in self.unresolved.values() if u["files"] and set(u["files"]) <= set(child_files)]
            if pending:
                reads += [(u["file"], f"検証に不合格のまま残った子作業 {u['node']} の問題と未解決の要件") for u in pending]
                extras.append("## 未解決の子作業\n次の子作業は、修正の後も検証に合格していません"
                              "（合格済みではありません）: " + ", ".join(u["node"] for u in pending)
                              + "。各ファイルの問題と未解決の要件を確かめ、子作業の成果物で直す必要がある箇所は、"
                              "書き換えずに returns に書いてください。")
            if review:
                reads.append((review, "前回の統合の検証での指摘"))
                extras.append(f"## 前回の統合の検証での指摘\n/work/{review} を読み、統合に割り当てられたファイルで直せるものを直してください。")
            extra = "\n\n".join(extras) or None
            text = render_instruction(self.task, node, "integrate", n, own + [report, returns_rel], reads, extra)

            def validate(returns_rel=returns_rel):
                value = read_json(self.r.w.work / returns_rel)
                items = value.get("returns") if isinstance(value, dict) else None
                return {"returns": [r for r in items if isinstance(r, dict)] if isinstance(items, list) else [],
                        "returns_parsed": value is not None, "deliverable": self.r.listing()}

            out = self.r.run_step(f"{node['id']}/integrate/{n}", "integrate", node["id"],
                                  f"{d}/integrate-{n}.instruction.md", text, allowed, reads, validate)
            if node["files"] is None:
                self.root_files = out["deliverable"]
            returns = [r for r in out["returns"] if str(r.get("file") or "") in child_files]
            if returns and rounds < RETURN_ROUNDS:
                rounds += 1
                self.send_back(node, record, returns, f"integrate-{n}")
                n += 1
                continue
            tests = self._tests(node, f"i{n}")
            ok, problems, raw, review_rel = self.verify(node, record, f"i{n}", tests, self._scope_files(node), label)
            if ok:
                self.recheck_unresolved(node, record, child_files)
                return
            owned = [{"file": p["file"], "requirement_id": p["requirement_id"], "detail": p["detail"]}
                     for p in raw if p["file"] in child_files]
            if owned and rounds < RETURN_ROUNDS:
                rounds += 1
                self.send_back(node, record, owned, f"verify-i{n}")
                n += 1
                continue
            if not reintegrated:
                reintegrated, review = True, review_rel
                n += 1
                continue
            # 統合の検証に、差し戻しと統合のやり直しの後も不合格（人間の指示 2026-12-13：合格済みとしない）。
            # 未解決として記録する。全体（N）も未解決とし、最終検証に引き継いで解消を根拠付きで確かめる（5回目の指示）
            if node["id"] == "N":
                record["root_failed"] = True
            self.mark_unresolved(node, record, problems)
            return

    def recheck_unresolved(self, node, record, child_files):
        """統合の検証に合格した後、差し戻しのなかった未解決の子作業を、その完了条件でもう一度検証する（直しはしない）。"""
        for uid in [k for k, u in self.unresolved.items() if u["files"] and set(u["files"]) <= set(child_files)]:
            spec = self.leaf_specs.get(uid) or self.unresolved_specs.get(uid)
            leaf = next((x for x in reversed(self.trace["nodes"]) if x["id"] == uid), None)
            if spec is None or leaf is None:
                continue
            n = f"u-{node['id']}"
            tests = self._tests(spec, n)
            ok, _, _, _ = self.verify(spec, leaf, n, tests, self._scope_files(spec), "子作業")
            record.setdefault("rechecked", []).append({"node": uid, "pass": ok})
            if ok:
                self.unresolved.pop(uid)
                leaf["unresolved"], leaf["resolved_by"] = False, f"{node['id']}:recheck"

    def send_back(self, node, record, items, source):
        """子作業の成果物への差し戻し：担当の実行のノードで直し（修正）、検証し直す。"""
        by_owner = {}
        for item in items:
            by_owner.setdefault(self.owner.get(item["file"]), []).append(item)
        for owner, entries in sorted(by_owner.items(), key=lambda x: x[0] or ""):
            leaf = next((x for x in self.trace["nodes"] if x["id"] == owner), None)
            if owner is None or leaf is None:
                continue
            ok = self._return_to(owner, leaf, entries, node["id"], source)
            record.setdefault("sent_back", []).append({"to": owner, "items": len(entries), "pass": ok})

    def _return_to(self, owner, leaf, entries, from_id, source, extra_findings=()):
        """1つの実行のノードへの差し戻し（send_back と最終検証の差し戻しで共通。QT-P11 で切り出した）。"""
        k = len(leaf["returns"]) + 1
        rel = f"nodes/{owner}/return-{k}.json"
        self.r.w.write(rel, json.dumps({"from": from_id, "source": source, "returns": entries},
                                       ensure_ascii=False, indent=1) + "\n")
        spec = self.leaf_specs[owner]
        findings = [(rel, f"差し戻しの指摘（{from_id} の {source} から）")] + list(extra_findings)
        last = next((v for v in reversed(leaf["verifications"]) if v.get("review")), None)
        if last and not last["pass"]:  # その作業の最後の検証で残った指摘も渡す（QT-P11）
            findings.append((last["review"], "この作業の最後の検証で残った指摘（未解決）"))
        self.execute(spec, leaf, kind="fix", n=f"r{k}", review_rel=findings)
        changes_rel = f"nodes/{owner}/changes-r{k}.json"
        # 変わったファイルは、修正の工程の記録から取る（再開して記録を再生した場合も同じになる）
        step = (self.r.state.get("steps") or {}).get(f"{owner}/fix/r{k}") or {}
        changed = sorted(p for p in step.get("changed") or [] if p.startswith("deliverable/"))
        self.r.w.write(changes_rel, json.dumps({"changed": changed}, ensure_ascii=False, indent=1) + "\n")
        context = {"reads": [(rel, "差し戻しの内容"), (f"nodes/{owner}/report-fix-r{k}.md", "修正担当の報告（参考）"),
                             (changes_rel, "修正で変わったファイル（runner の記録）")]
                   + [(r, w) for r, w in findings[1:]]}
        tests = self._tests(spec, f"r{k}")
        ok, problems, raw, _ = self.verify(spec, leaf, f"r{k}", tests, self._scope_files(spec), "子作業",
                                           after_return=context)
        conflicts = sum(p.get("cause") == "矛盾" for p in raw)
        leaf["returns"].append({"k": k, "from": from_id, "source": source, "items": len(entries), "pass": ok,
                                "findings": [r for r, _ in findings], "changed": changed, "conflicts": conflicts})
        if not ok and owner not in self.unresolved:  # 差し戻しの後も不合格：合格済みとして扱わない（QT-P11）
            self.mark_unresolved(spec, leaf, problems)
            leaf["unresolved_after_return"] = True
        if ok and owner in self.unresolved:  # 差し戻しで直り、検証に合格した：解決
            self.unresolved.pop(owner)
            for x in self.trace["nodes"]:
                if x["id"] == owner and x.get("unresolved"):
                    x["unresolved"], x["resolved_by"] = False, f"{from_id}:{source}"
        current, _ = self.r.w.scan()
        for f in spec["files"]:
            self.baseline[f] = current.get(f"deliverable/{f}")
        return ok

    # ---- 最終検証からの差し戻し（QT-P11、計画 §2.7）
    def fv_targets(self, item):
        """最終検証で未達の項目の差し戻し先（実行のノードの一覧）と、決め方。
        ① 直すべきファイル（targets）を書いた実行のノード（フォルダなら、その中のファイルを書いたノードが1つのとき）。
        ② ①がなければ、その要望の ID を requirement_ids に持つ、最も深い実行のノード。
        ③ どれもなければ、全体（"N"。全体の担当のファイルだけを直す）。"""
        specs = getattr(self, "leaf_specs", {})
        owners = []
        for f in item.get("targets") or []:
            if f.endswith("/"):
                found = sorted({o for p, o in self.owner.items() if p.startswith(f) and o in specs})
                hits = found if len(found) == 1 else []
            else:
                hits = [self.owner[f]] if self.owner.get(f) in specs else []
            owners += [h for h in hits if h not in owners]
        if owners:
            return owners, "targets_owner"
        holders = [nid for nid, s in specs.items() if item["id"] in (s.get("req_ids") or [])]
        if holders:
            deepest = max(h.count(".") for h in holders)
            return [sorted(h for h in holders if h.count(".") == deepest)[0]], "requirement_holder"
        return ["N"], "root"

    def fv_fix(self, n, items, findings_rel):
        """最終検証の差し戻し：項目ごとに差し戻し先を決め、実行のノードは従来の差し戻し（修正と、元の完了条件での再検証）で、
        全体は全体の担当のファイルの修正で直す。全体の修正の後の検証は、次の最終検証が行う。"""
        routes, by_target = [], {}
        for item in items:
            targets, how = self.fv_targets(item)
            routes.append({"id": item["id"], "to": targets, "how": how})
            for t in targets:
                by_target.setdefault(t, []).append(item)
        results = []
        for target, entries in sorted(by_target.items()):
            returns = [{"file": next((f for f in e.get("targets") or [] if self.owner.get(f) == target), ""),
                        "requirement_id": e["id"],
                        "detail": f"最終検証で未達（要望の原文: {e['original_text']}）。理由: {e['reason']}"} for e in entries]
            if target == "N":
                rec = next(x for x in self.trace["nodes"] if x["id"] == "N")
                exclude = [f for f in getattr(self, "root_child_files", []) if not f.endswith("/")]
                self.execute(self.root_spec, rec, kind="fix", n=f"fv{n}", review_rel=[(findings_rel, "最終検証の指摘")],
                             exclude=exclude)
                results.append({"to": "N", "items": [e["id"] for e in entries], "verified_by": "next_final_verification"})
                continue
            leaf = next(x for x in self.trace["nodes"] if x["id"] == target)
            ok = self._return_to(target, leaf, returns, "FV", f"final-{n}", [(findings_rel, "最終検証の指摘（全体）")])
            results.append({"to": target, "items": [e["id"] for e in entries], "pass": ok})
        self.trace.setdefault("final_returns", []).append({"round": n, "routes": routes, "results": results})
        return {"routes": routes, "results": results}


def _remember_leaf_specs(cls):
    """実行したノードの仕様を、差し戻しのために覚えておく（execute を包む）。"""
    original = cls.execute

    def execute(self, node, record, kind="execute", n=1, review_rel=None, exclude=()):
        if not hasattr(self, "leaf_specs"):
            self.leaf_specs = {}
        if node["files"] is not None:
            self.leaf_specs[node["id"]] = node
        return original(self, node, record, kind, n, review_rel, exclude)

    cls.execute = execute
    return cls


CRF = _remember_leaf_specs(CRF)


# ---------------------------------------------------------------- SF（固定の工程。QT-P10 で加えた比較の条件）

class SF(CRF):
    """人間が事前に決めた計画（工程の並び・成果物・依存・完了条件）で進める。判断の工程は呼ばない。"""

    def __init__(self, task, runner, plan):
        super().__init__(task, runner)
        self.static_plan = plan

    def _record(self, node, depth):
        record = {"id": node["id"], "depth": depth, "req_ids": list(node["req_ids"]), "data_ids": list(node["data_ids"]),
                  "files": node["files"], "decision": None, "rule": None, "split_kind": None,
                  "forced_split": False, "fallback": None, "children": [], "verifications": [], "retries": 0,
                  "returns": [], "integrate_steps": 0, "accepted_unverified": False, "done_when": node["done_when"],
                  "common_ids": list(node.get("common_ids") or []), "common_texts": list(node.get("common_texts") or [])}
        self.trace["nodes"].append(record)
        return record

    def solve(self, node, depth, forced=None):
        record = self._record(node, depth)
        if depth == 0:
            record["decision"], record["split_kind"] = "split", "static"
            self.split(node, depth, self.static_plan, record)
            return
        # 固定の工程：実行 → 試験 → 検証 → 不合格なら修正と再検証。なお不合格なら、計画を作り直さず未解決とする
        record["decision"] = "static_execute"
        ok, problems = self.run_and_check(node, record)
        if not ok:
            self.mark_unresolved(node, record, problems)

    def split(self, node, depth, plan, record):
        record["plan"] = {"children": [{**{k: c.get(k) for k in ("id", "goal", "output", "requirement_ids", "data_ids",
                                                                 "depends_on", "done_when", "files")},
                                        "derived_ids": derived_ids(c)}
                                       for c in plan["children"]],
                          "integration": plan.get("integration"), "common": plan.get("common"), "static": True}
        node["integration"] = {i["requirement_id"]: str(i.get("reason") or "") for i in plan.get("integration") or []}
        common_ids = list(node.get("common_ids") or [])
        common_texts = list(node.get("common_texts") or [])
        for c in (c.strip() for c in plan.get("common") or []):
            target = common_ids if REQ_ID.match(c) else common_texts
            if c not in target:
                target.append(c)
        files_of, child_files = {}, []
        for child in plan["children"]:
            cid = f"{node['id']}.{child['id']}"
            reads = list(node["reads"])
            for dep in child["depends_on"]:
                reads += [(f, f"{node['id']}.{dep}") for f in files_of[dep]]
            sub = {"id": cid, "goal": child["goal"], "output": child["output"], "final": False,
                   "req_ids": child["requirement_ids"], "data_ids": child["data_ids"], "reads": reads,
                   "files": list(child["files"]), "done_when": list(child["done_when"]),
                   "common_ids": common_ids, "common_texts": common_texts}
            record["children"].append(cid)
            self.solve(sub, depth + 1)
            actual = self._scope_files(sub)  # フォルダの担当範囲は、終わった時点のフォルダの中のファイル
            files_of[child["id"]] = actual
            child_files += [f for f in child["files"] if f.endswith("/")] + actual
            current, _ = self.r.w.scan()
            for f in actual:
                self.baseline[f] = current.get(f"deliverable/{f}")
        self.integrate(node, record, child_files)


# ---------------------------------------------------------------- AF

class AF:
    def __init__(self, task, runner, session_id):
        self.task, self.r, self.session_id = task, runner, session_id
        self.trace = {"nodes": [{"id": "N", "depth": 0, "decision": "direct", "rounds": []}]}

    def run(self):
        allowed = Allowed(prefixes=[f"deliverable/{p}" for p in self.task["layout"]])
        reads = base_reads(self.task) + _data_reads(self.task, [d["id"] for d in self.task["data"]])
        prompt = AF_PROMPT
        if "request/supplement.md" in self.task.get("request_files", {}):  # 仕様の補足（QT-P11、2026-12-13）
            prompt += "人間が確定した仕様の補足が /work/request/supplement.md にあります。要件の原文と同じく守ってください。"
        for round_ in range(1, AF_TEST_ROUNDS + 2):
            session = {"id": self.session_id, "resume": round_ > 1}
            out = self.r.run_step(f"N/af/{round_}", "af", "N", None, prompt, allowed, [p for p, _ in reads],
                                  lambda: {"deliverable": self.r.listing()},
                                  turns=AF_TURNS if round_ == 1 else AF_RESUME_TURNS, prompt=prompt, session=session)
            if round_ > AF_TEST_ROUNDS:
                break
            tests = sorted(f for f in out["deliverable"] if f.startswith("tests/") and posixpath.basename(f).startswith("test_")
                           and f.endswith(".py"))
            rel = f"feedback/tests-{round_}.json"
            result = (self.r.run_tests(f"N/tests/{round_}", tests, rel) if tests
                      else self._no_tests(f"N/tests/{round_}", rel))
            self.trace["nodes"][0]["rounds"].append({"round": round_, "tests": len(result["tests"]),
                                                     "passed": result["passed"], "failed": result["failed"],
                                                     "collect_errors": len(result["collect_errors"])})
            if tests and result["failed"] == 0 and not result["collect_errors"] and not result["runner_error"]:
                break
            prompt = AF_FEEDBACK.format(path=rel)
        return self.trace

    def fv_fix(self, n, items, findings_rel):
        """最終検証の差し戻し（QT-P11）：同じ AF のセッションを再開し、指摘のファイルを渡す。ターンの上限は、試験の結果を
        受けた続きと同じ。直した後の検証は、次の最終検証が行う。"""
        allowed = Allowed(prefixes=[f"deliverable/{p}" for p in self.task["layout"]])
        reads = base_reads(self.task) + [(findings_rel, "最終検証の指摘")]
        prompt = AF_FV_PROMPT.format(path=findings_rel)
        self.r.run_step(f"N/fv_fix/{n}", "fv_fix", "N", None, prompt, allowed, [p for p, _ in reads],
                        lambda: {"deliverable": self.r.listing()}, turns=AF_RESUME_TURNS, prompt=prompt,
                        session={"id": self.session_id, "resume": True}, limit_class="af")
        self.trace.setdefault("final_returns", []).append({"round": n, "items": [i["id"] for i in items], "to": "N"})
        return {"routes": [{"id": i["id"], "to": ["N"], "how": "af_session"} for i in items]}

    def _no_tests(self, key, rel):
        stored = self.r.state["tests"].get(key) or {"targets": [], "passed": 0, "failed": 0, "collect_errors": [],
                                                    "tests": [], "runner_error": "no_tests_found"}
        self.r.state["tests"][key] = stored
        self.r.save()
        self.r.w.write(rel, json.dumps(stored, ensure_ascii=False, indent=1) + "\n")
        return stored


# ---------------------------------------------------------------- 作業フォルダの準備

def prepare(work, task, method):
    """作業フォルダを作り、元の依頼・規則を置く。既にあれば（再開）何もしない。"""
    if work.work.exists():
        return False
    work.work.mkdir(parents=True)
    work.runner.mkdir(parents=True, exist_ok=True)
    (work.work / "deliverable").mkdir()
    files = dict(task["request_files"])
    if method in ("CRF", "SF", "CRFP"):
        files.update(rule_files())
    for rel, text in files.items():
        work.write(rel, text)
    dump(work.runner / "prepared.json", {rel: sha(text) for rel, text in files.items()})
    return True
