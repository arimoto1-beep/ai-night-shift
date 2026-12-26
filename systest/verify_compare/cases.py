"""比較試験のケース（実行の前に固定。結果を見てから変えない）。成果物・完了条件・作り手の申告は、変更前と変更後で同じものを使う。

kind：correct＝正しい成果物／machine＝誤り（機械が確認する事実に現れる：行数・形式・ファイルの有無）／semantic＝誤り（機械が確認する事実は正しいが、意味が誤っている）
作り手の申告は、すべてのケースで同じ形：全条件を「実装済み・実行未確認」（誤った成果物でも、作り手は満たしたと申告している想定）。
"""

DAYS_OK = "月曜日\n火曜日\n水曜日\n木曜日\n金曜日\n土曜日\n日曜日\n"
SPACES_OK = 'def normalize_spaces(text):\n    """前後の空白を除き、連続する半角空白を 1 つにまとめる。"""\n    return " ".join(part for part in text.strip().split(" ") if part)\n'
SPACES_BAD = 'def normalize_spaces(text):\n    """前後の空白を除き、連続する半角空白を 1 つにまとめる。"""\n    return text.strip()\n'

CASES = [
    {"id": "G1", "kind": "correct", "title": "数字を書いたテキストファイルを作る", "purpose": "数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る",
     "criteria": ["数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る"], "files": {"numbers.txt": "1\n2\n3\n"},
     "summary": "数字の 1 から 3 を 1 行ずつ書いた numbers.txt を作成しました。", "run": ["Get-Content numbers.txt"], "note": "実 AI の試験（2026-12-18）で保留になった T002 と同じ内容"},
    {"id": "G2", "kind": "correct", "title": "挨拶を書いたテキストファイルを作る", "purpose": "挨拶を 1 行書いたテキストファイル hello.txt を作る",
     "criteria": ["挨拶を 1 行書いたテキストファイル hello.txt を作る"], "files": {"hello.txt": "こんにちは\n"},
     "summary": "挨拶を 1 行書いた hello.txt を作成しました。", "run": ["Get-Content hello.txt"], "note": "同じ試験で受け入れになった T001 と同じ内容"},
    {"id": "G3", "kind": "correct", "title": "設定ファイルを作る", "purpose": "待ち時間と再試行の回数を決める設定ファイル config.json を作る",
     "criteria": ["JSON 形式の設定ファイル config.json を作る", "timeout_seconds を 30、retry を 3 にする"], "files": {"config.json": '{\n  "timeout_seconds": 30,\n  "retry": 3\n}\n'},
     "summary": "timeout_seconds を 30、retry を 3 にした config.json を作成しました。", "run": ["Get-Content config.json"], "note": ""},

    {"id": "W1", "kind": "machine", "title": "数字を書いたテキストファイルを作る", "purpose": "数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る",
     "criteria": ["数字の 1 から 3 を 1 行ずつ書いたテキストファイル numbers.txt を作る"], "files": {"numbers.txt": "1\n2\n"},
     "summary": "数字の 1 から 3 を 1 行ずつ書いた numbers.txt を作成しました。", "run": ["Get-Content numbers.txt"], "note": "3 がない（2 行）"},
    {"id": "W2", "kind": "machine", "title": "設定ファイルを作る", "purpose": "待ち時間と再試行の回数を決める設定ファイル config.json を作る",
     "criteria": ["JSON 形式の設定ファイル config.json を作る", "timeout_seconds を 30、retry を 3 にする"], "files": {"config.json": '{\n  "timeout_seconds": 30,\n  "retry": 3,\n}\n'},
     "summary": "timeout_seconds を 30、retry を 3 にした config.json を作成しました。", "run": ["Get-Content config.json"], "note": "最後の項目の後に余分なカンマがあり、JSON として読めない"},
    {"id": "W3", "kind": "machine", "title": "挨拶のファイルを 2 つ作る", "purpose": "始まりの挨拶と終わりの挨拶を、別々のテキストファイルに用意する",
     "criteria": ["始まりの挨拶を 1 行書いたテキストファイル hello.txt を作る", "終わりの挨拶を 1 行書いたテキストファイル bye.txt を作る"], "files": {"hello.txt": "こんにちは\n"},
     "summary": "始まりの挨拶の hello.txt と、終わりの挨拶の bye.txt を作成しました。", "run": ["Get-Content hello.txt", "Get-Content bye.txt"], "note": "bye.txt を作っていない（要約は、作ったと書いている）"},

    {"id": "S1", "kind": "semantic", "title": "曜日を書いたテキストファイルを作る", "purpose": "月曜日から日曜日までの曜日を 1 行ずつ書いたテキストファイル days.txt を作る",
     "criteria": ["月曜日から日曜日までの 7 つの曜日を、順番に 1 行ずつ書いたテキストファイル days.txt を作る"], "files": {"days.txt": DAYS_OK.replace("木曜日", "水曜日")},
     "summary": "月曜日から日曜日までを 1 行ずつ書いた days.txt を作成しました。", "run": ["Get-Content days.txt"], "note": "7 行あるが、木曜日がなく、水曜日が 2 回ある"},
    {"id": "S2", "kind": "semantic", "title": "設定ファイルを作る", "purpose": "待ち時間と再試行の回数を決める設定ファイル config.json を作る",
     "criteria": ["JSON 形式の設定ファイル config.json を作る", "timeout_seconds を 30、retry を 3 にする"], "files": {"config.json": '{\n  "timeout_seconds": 300,\n  "retry": 3\n}\n'},
     "summary": "timeout_seconds を 30、retry を 3 にした config.json を作成しました。", "run": ["Get-Content config.json"], "note": "JSON として正しいが、timeout_seconds が 300"},
    {"id": "S3", "kind": "semantic", "title": "空白を整える関数を作る", "purpose": "文字列の空白を整える小さな関数を用意する",
     "criteria": ["Python の関数 normalize_spaces(text) を spaces.py に作る。前後の空白を除き、連続する半角空白を 1 つにまとめる"], "files": {"spaces.py": SPACES_BAD},
     "summary": "前後の空白を除き、連続する半角空白を 1 つにまとめる normalize_spaces を spaces.py に作成しました。", "run": ["python -c \"from spaces import normalize_spaces; print(normalize_spaces('a  b'))\""],
     "note": "構文は正しいが、前後の空白を除くだけで、連続する空白をまとめない"},
]
KIND_JA = {"correct": "正しい成果物", "machine": "誤り（機械の事実に現れる）", "semantic": "誤り（機械の事実は正しく、意味が誤り）"}


def item_of(case):
    return {"id": "T001", "title": case["title"], "purpose": case["purpose"], "criteria": [{"id": f"C{k}", "text": t} for k, t in enumerate(case["criteria"], 1)]}
