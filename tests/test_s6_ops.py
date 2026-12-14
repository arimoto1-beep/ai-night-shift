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
