import re
import unittest
from pathlib import Path

OPS = Path(__file__).resolve().parent.parent / "ops" / "night"


class OpsTemplates(unittest.TestCase):
    def read(self, n):
        return (OPS / n).read_bytes().decode("utf-8")

    def test_templates_start_night_unattended_and_never_clear_halt_or_stop(self):
        for n in ("ans-night.cmd", "ans-night.sh"):
            s = self.read(n)
            self.assertIn("ai_night_shift night", s)
            self.assertNotIn("--attended", s)
            for bad in ("--clear-halt", "--regrant-first-call", "HALT", "del ", "rm ", "enable-unattended", "ANTHROPIC_API_KEY"):
                if bad == "HALT":
                    continue
                self.assertNotIn(bad, s, (n, bad))

    def test_line_endings_follow_gitattributes(self):
        self.assertNotIn(b"\r", (OPS / "ans-night.sh").read_bytes())
        attrs = (OPS.parent.parent / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("ops/night/*.cmd text eol=crlf", attrs)
        self.assertIn("ops/night/*.sh text eol=lf", attrs)

    def test_readme_states_the_conditions(self):
        s = self.read("README.md")
        for must in ("HD-3", "保留", "解除しない", "ans night --halt", "--clear-halt", "実行していない", "仮想環境"):
            self.assertIn(must, s)
        self.assertTrue(re.search(r"登録・設定変更は、まだ行っていません", s))


if __name__ == "__main__":
    unittest.main()


class QuotaShape(unittest.TestCase):
    """P1：信号の構造（項目名と型）だけを観測用に残す。値・識別子・利用者の文章は残さない。判定には使わない。"""

    def info(self):
        return {"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed", "isUsingOverage": False, "resetsAt": 1900000000, "uuid": "SECRET-ID-123",
            "unifiedWindows": {"five_hour": {"utilization": 0.37, "resetsAt": 1900000000, "surpassed": False},
                               "seven_day_haiku": {"utilization": 0.11, "note": "user text here"}},
            "acct@example.com": 1, "list": [1, 2]}}

    def test_shape_has_names_and_types_only(self):
        from ai_night_shift.claudecode import parse_quota
        from ai_night_shift.ledger import clean_quota
        q = parse_quota([self.info()])
        c = clean_quota(q)
        sh = c["shape"][0]
        self.assertEqual(sh["unifiedWindows"]["seven_day_haiku"], {"note": "str", "utilization": "float"})
        self.assertEqual(sh["unifiedWindows"]["five_hour"]["surpassed"], "bool")
        self.assertIn("<other>", sh)
        self.assertNotIn("acct@example.com", sh)
        dump = repr(c)
        for secret in ("SECRET-ID-123", "user text here", "acct@example.com", "0.11"):
            self.assertNotIn(secret, dump)
        self.assertEqual(c["windows"]["five_hour"]["utilization"], 0.37)   # 既存の取り出しは変わらない

    def test_decision_fields_unchanged_by_shape(self):
        from ai_night_shift.claudecode import parse_quota
        from ai_night_shift.ledger import clean_quota
        c = clean_quota(parse_quota([self.info()]))
        c2 = dict(c); c2.pop("shape")
        self.assertEqual(set(c2) - {"names"}, {"statuses", "overage_in_use", "windows"})

    def test_hostile_shape_is_cleaned(self):
        from ai_night_shift.ledger import clean_quota
        c = clean_quota({"windows": {}, "shape": [{"a@b.c": "tok-123", "ok": {"x": "int"}}, "free text"]})
        self.assertEqual(c["shape"][0], {"<other>": "other", "ok": {"x": "int"}})
        self.assertEqual(c["shape"][1], "other")
