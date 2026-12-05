from dataclasses import FrozenInstanceError
import unittest

from ai_night_shift.checks import Check, run_check
from ai_night_shift.contracts import Invalid, Request, digest, load, obj, path_name, read_response


class CheckTests(unittest.TestCase):
    def perform(self, check_id, args, files, schemas=None, allowed=None):
        check = Check.parse({"id": "test", "criterion_id": "c", "check_id": check_id, "args": args})
        return run_check(check, files, set(files) if allowed is None else allowed, schemas or {})

    def test_exists_and_hash_use_manifest(self):
        files = {"item": "内容"}
        paths = {"item", "not-produced"}
        missing = self.perform("file.exists", {"path": "not-produced", "expected": False}, files, allowed=paths)
        denied = self.perform("file.exists", {"path": "outside"}, files)
        wrong = self.perform("file.sha256", {"path": "item", "expected": "0" * 64}, files)
        observed = self.perform("file.sha256", {"path": "item", "expected": digest("内容").upper()}, files)
        self.assertEqual(("pass", "blocked", "fail", "pass"), (missing.status, denied.status, wrong.status, observed.status))
        self.assertEqual(digest("内容"), observed.sha256)

    def test_text_comparison_modes(self):
        files = {"f": "first\nsecond"}
        self.assertEqual("pass", self.perform("text.match", {"path": "f", "mode": "contains", "expected": "second"}, files).status)
        self.assertEqual("fail", self.perform("text.match", {"path": "f", "mode": "exact", "expected": "second"}, files).status)

    def test_json_parse_schema_expectation_and_error(self):
        args = {"path": "f", "schema_id": "count", "expected": {"n": 2}}
        schemas = {"count": obj({"n": {"type": "integer"}})}
        for body, status in (('{"n":2}', "pass"), ('{"n":3}', "fail"), ('{"n":true}', "fail"),
                             ('{"n":1,"n":2}', "fail"), ('{"n":NaN}', "fail")):
            with self.subTest(body=body):
                self.assertEqual(status, self.perform("json.validate", args, {"f": body}, schemas).status)
        self.assertEqual("error", self.perform("json.validate", args, {"f": '{"n":2}'}).status)

    def test_markdown_headings_and_references_outside_fences(self):
        files = {"note.md": "# Title\n```python\n# Ignore [ref-0]\n```\nSee [ref-1].\n## Result"}
        args = {"path": "note.md", "headings": ["Title", "Result"], "references": ["ref-1"]}
        check = self.perform("markdown.extract", args, files)
        self.assertEqual("pass", check.status)
        self.assertEqual({"headings": ["Title", "Result"], "references": ["ref-1"]}, check.observed)

    def test_python_run_checks_args_without_executing(self):
        args = {"path": "task.py", "expected_exit": 0, "argv": ["fixed"], "stdin": "input",
                "input_files": {"fixture.txt": "x"}, "expected_stdout": {"format": "json", "value": {"ok": True}},
                "expected_files": {"out.txt": {"format": "text", "value": "ok"}}}
        files = {"task.py": "# inert fixture"}
        self.assertEqual("blocked", self.perform("python.run", args, files).status)
        for unexpected in ({"command": "python task.py"}, {"path": "task.txt"}, {"expected_exit": True},
                           {"expected_files": {"../out.txt": {"format": "text", "value": "ok"}}},
                           {"input_files": {"TASK.py": "replace"}}):
            with self.subTest(unexpected=unexpected), self.assertRaises(Invalid):
                self.perform("python.run", args | unexpected, files)

    def test_unsafe_paths_and_unknown_check_id_rejected(self):
        for path in ("../out", "C:/out", "a\\b", "dev/NUL.txt", "x/a. ", "./out", "a//b"):
            with self.subTest(path=path), self.assertRaises(Invalid):
                path_name(path)
        with self.assertRaisesRegex(Invalid, "unknown check ID"):
            self.perform("shell", {"path": "result.txt"}, {})

    def test_response_data_cannot_override_protected_fields(self):
        for raw in ('{"action":"execute","reason":"ok","task_id":"forged"}',
                    '{"action":"execute","reason":"ok","state":"DONE"}',
                    '{"action":"execute","reason":"ok","constraints":[]}',
                    '{"action":"other","reason":"ok"}'):
            with self.subTest(raw=raw), self.assertRaises(Invalid):
                read_response("decide", raw)
        with self.assertRaises(Invalid):
            load('{"n":1e999}')
        request = Request("fixed", "source", ["limit"], [("fixture", "x")])
        self.assertEqual(("limit",), request.constraints)
        with self.assertRaises(FrozenInstanceError):
            request.text = "replacement"
