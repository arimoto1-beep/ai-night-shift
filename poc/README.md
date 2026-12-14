# PoC（終了済み）

PoC の模擬実装とテストを置いている。PoC は正式に終了しており、終了時点の Git タグが保存されている。**内容は変更しない。**製品版はリポジトリ直下の `ai_night_shift/`（テストは `tests/`）にある。

PoC のテストは、このディレクトリを作業ディレクトリにして実行する（同名のパッケージがリポジトリ直下にあるため）：

    cd poc
    python -m unittest discover -s tests
