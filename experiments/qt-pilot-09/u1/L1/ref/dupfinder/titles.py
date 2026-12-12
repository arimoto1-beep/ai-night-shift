"""番組名の正規化。"""

import re
import unicodedata

RERUN_MARKS = ("[再]", "(再)", "【再】")
EPISODE = re.compile(r"第(\d+)話|#(\d+)|[Ee][Pp]\.?(\d+)")
TAG = re.compile(r"\[[^\[\]]{1,2}\]|【[^【】]{1,2}】")


def normalize_title(title):
    text = unicodedata.normalize("NFKC", title)
    rerun = False
    for mark in RERUN_MARKS:
        if mark in text:
            rerun = True
            text = text.replace(mark, " ")
    episode = None
    match = EPISODE.search(text)
    if match:
        episode = int(next(g for g in match.groups() if g is not None))
        text = text[:match.start()] + " " + text[match.end():]
    text = TAG.sub(" ", text)
    return {"base": " ".join(text.split()).lower(), "episode": episode, "rerun": rerun}
