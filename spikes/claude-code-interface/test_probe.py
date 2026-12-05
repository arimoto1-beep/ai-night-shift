import ctypes
import os
from pathlib import Path
import sys
import tempfile
import unittest

from probe import HERE, MODEL, capture, load_object, summarize, valid_response


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.stream = (HERE / "samples" / "dummy-stream.jsonl").read_bytes()

    def test_stream_json(self):
        summary = summarize(self.stream, stream=True)
        self.assertTrue(summary["schema_and_answer_valid"])
        self.assertEqual(summary["observed_models"], [MODEL])
        self.assertEqual(summary["usage"]["input_tokens"], 12)
        self.assertIsNone(summary["usage"]["cache_read_input_tokens"])
        self.assertIsNone(summary["reported_total_cost_usd"])

    def test_single_json(self):
        summary = summarize(self.stream.splitlines()[-1], stream=False)
        self.assertTrue(summary["schema_and_answer_valid"])
        self.assertIsNone(summary["tool_use_events"])

    def test_invalid_duplicate_incomplete_or_non_json_values_are_errors(self):
        for invalid in (b'{"a":', b'{"a":1,"a":2}', b'{"a":NaN}', b'[]'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                load_object(invalid)
        with self.assertRaises(ValueError):
            summarize(self.stream.rsplit(b"\n", 2)[0], stream=True)

    def test_contract_rejects_boolean_missing_extra_and_unsorted_values(self):
        for invalid in (
            {"numbers": [True, 2, 3], "label": "昇順"},
            {"numbers": [1, 2, 3]},
            {"numbers": [1, 2, 3], "label": "昇順", "extra": "extra"},
            {"numbers": [3, 1, 2], "label": "昇順"},
        ):
            with self.subTest(invalid=invalid):
                self.assertFalse(valid_response(invalid))


class ProcessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="ai-night-shift-dummy-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cwd = self.root / "sandbox"
        self.cwd.mkdir()
        self.logs = self.root / "raw"

    def test_stdin_stdout_stderr_exit_and_working_directory(self):
        prompt = "昇順\n".encode()
        script = (
            "from pathlib import Path; import sys; "
            "data = sys.stdin.buffer.read(); "
            "Path('dummy.txt').write_bytes(data); "
            "sys.stdout.buffer.write(data); sys.stderr.buffer.write(b'dummy stderr')"
        )
        result = capture([sys.executable, "-c", script], self.cwd, self.logs, prompt, 5)
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse(result["timed_out"])
        self.assertEqual((self.cwd / "dummy.txt").read_bytes(), prompt)
        self.assertEqual((self.logs / "stdout").read_bytes(), prompt)
        self.assertEqual((self.logs / "stderr").read_bytes(), b"dummy stderr")

    def test_nonzero_exit_preserves_stderr(self):
        script = "import sys; sys.stderr.write('dummy failure'); sys.exit(7)"
        result = capture([sys.executable, "-c", script], self.cwd, self.logs, b"", 5)
        self.assertEqual(result["exit_code"], 7)
        self.assertEqual((self.logs / "stderr").read_bytes(), b"dummy failure")

    @unittest.skipUnless(os.name == "nt", "Windows process-tree observation")
    def test_timeout_stops_dummy_parent_and_child_and_preserves_partial_json(self):
        script = (
            "import subprocess, sys, time; "
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)']); "
            "print(child.pid, file=sys.stderr, flush=True); "
            "print('{\"type\":', end='', flush=True); time.sleep(8)"
        )
        result = capture([sys.executable, "-c", script], self.cwd, self.logs, b"", 1.5)
        self.assertTrue(result["timed_out"])
        self.assertIsNotNone(result["exit_code"])
        self.assertEqual((self.logs / "stdout").read_bytes(), b'{"type":')
        with self.assertRaises(ValueError):
            summarize((self.logs / "stdout").read_bytes(), stream=True)
        child_pid = int((self.logs / "stderr").read_bytes())
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        handle = kernel.OpenProcess(0x00100000, False, child_pid)
        if handle:
            try:
                self.assertEqual(kernel.WaitForSingleObject(handle, 1000), 0,
                                 "dummy child remains alive after timeout")
            finally:
                kernel.CloseHandle(handle)
        else:
            self.assertEqual(ctypes.get_last_error(), 87)  # The PID no longer exists.
        self.assertEqual(result["tree_stop_code"], 0)


if __name__ == "__main__":
    unittest.main()
