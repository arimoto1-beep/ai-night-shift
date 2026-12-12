"""録画ファイルの重複候補の検出ツール（QT-P09 U1 L2 の参照解）。"""

from .config import validate_config
from .grouping import find_duplicates
from .loader import load_recordings
from .report import render_summary
from .titles import normalize_title

__all__ = ["load_recordings", "normalize_title", "find_duplicates", "validate_config", "render_summary"]
