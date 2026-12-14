"""機密の疑いの印づけ（最善努力。安全の保証ではない）。値は返さず、種類だけ返す。"""
import re

PATTERNS = [
    ("private_key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("aws_access_key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("api_key_sk", r"\bsk-[A-Za-z0-9_\-]{20,}"),
    ("github_token", r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    ("slack_token", r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),
    ("google_api_key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("jwt", r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    ("credential_assignment", r"(?i)\b(password|passwd|secret|token|api[_\-]?key)\b\s*[:=]\s*\S{8,}"),
]


def scan(text, extra_patterns=()):
    kinds = []
    for kind, pat in list(PATTERNS) + [("custom", p) for p in extra_patterns]:
        try:
            if re.search(pat, text):
                kinds.append(kind)
        except re.error:
            continue
    return kinds
