"""録画ファイルの重複候補の検出ツール（QT-P09 U1 L1 の参照解）。"""

from .grouping import find_duplicates
from .loader import load_recordings
from .report import render_list
from .titles import normalize_title

__all__ = ["load_recordings", "normalize_title", "find_duplicates", "render_list"]
