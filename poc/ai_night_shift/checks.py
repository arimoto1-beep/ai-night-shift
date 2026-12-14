"""The Phase 1 allowlist. This module never starts a process."""

from dataclasses import dataclass
import re

from .contracts import (
    BOOL, CHECK, INT, STR, TEXT, Invalid, choice, digest, dump, load, obj, path_name,
    seq, validate, values,
)

TEXT_OR_JSON = obj({"format": choice("text", "json"), "value": {}})
CHECK_ARGS = {
    "file.exists": obj({"path": TEXT}, {"expected": BOOL}),
    "file.sha256": obj({"path": TEXT}, {"expected": TEXT}),
    "text.match": obj({"path": TEXT, "mode": choice("exact", "contains"), "expected": STR}),
    "json.validate": obj({"path": TEXT}, {"schema_id": TEXT, "expected": {}}),
    "markdown.extract": obj({"path": TEXT}, {"headings": seq(TEXT), "references": seq(TEXT)}),
    "python.run": obj(
        {"path": TEXT, "expected_exit": INT},
        {"argv": seq(STR), "stdin": STR, "input_files": values(STR),
         "expected_stdout": TEXT_OR_JSON, "expected_files": values(TEXT_OR_JSON)},
    ),
}
CHECK_VERSION = 1


@dataclass(frozen=True)
class Check:
    id: str
    criterion_id: str
    check_id: str
    args_json: str

    @classmethod
    def parse(cls, value):
        validate(value, CHECK)
        check_id = value["check_id"]
        if check_id not in CHECK_ARGS:
            raise Invalid(f"unknown check ID: {check_id}")
        args = value["args"]
        validate(args, CHECK_ARGS[check_id])
        path_name(args["path"])
        if check_id == "file.sha256" and "expected" in args and not re.fullmatch(r"[0-9a-fA-F]{64}", args["expected"]):
            raise Invalid("expected SHA-256 must be 64 hexadecimal digits")
        if check_id == "python.run":
            if not args["path"].endswith(".py"):
                raise Invalid("python.run needs a .py artifact")
            writable = [path_name(p) for p in (*args.get("input_files", {}), *args.get("expected_files", {}))]
            workspace_paths = [args["path"].casefold(), *(p.casefold() for p in writable)]
            if len(set(workspace_paths)) != len(workspace_paths):
                raise Invalid("python.run input, program and generated paths must be distinct")
            expected = list(args.get("expected_files", {}).values())
            if "expected_stdout" in args:
                expected.append(args["expected_stdout"])
            if any(item["format"] == "text" and not isinstance(item["value"], str) for item in expected):
                raise Invalid("text expectation must contain text")
        return cls(value["id"], value["criterion_id"], check_id, dump(args))

    @property
    def args(self):
        return load(self.args_json)


@dataclass(frozen=True)
class CheckResult:
    id: str
    criterion_id: str
    check_id: str
    status: str
    observed: object
    sha256: str | None = None
    version: int = CHECK_VERSION


def markdown_parts(content):
    headings = []
    references = []
    fence = None
    for line in content.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if marker:
            if fence is None:
                fence = marker[1]
            elif marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if fence:
            continue
        heading = re.match(r"^ {0,3}#{1,6}[ \t]+(.+?)\s*#*\s*$", line)
        if heading:
            headings.append(heading[1].rstrip())
        references.extend(re.findall(r"\[([A-Za-z][A-Za-z0-9_-]*)\]", line))
    return {"headings": headings, "references": references}


def run_check(check, files, permitted, schemas):
    """Compare immutable text artifacts. A path is a manifest key, never an OS read."""
    args = check.args
    name = args["path"]
    metadata = (check.id, check.criterion_id, check.check_id)
    if name not in permitted:
        return CheckResult(*metadata, "blocked", "path outside allowed manifest")
    content = files.get(name)
    sha = digest(content) if content is not None else None
    if check.check_id == "python.run":
        return CheckResult(*metadata, "blocked", "OS isolation not established; no executor", sha)
    if check.check_id == "file.exists":
        exists = content is not None
        return CheckResult(*metadata, "pass" if exists == args.get("expected", True) else "fail", exists, sha)
    if content is None:
        return CheckResult(*metadata, "fail", "required file missing")
    if check.check_id == "file.sha256":
        expected = args.get("expected")
        return CheckResult(*metadata, "pass" if expected is None or sha == expected.lower() else "fail", sha, sha)
    if check.check_id == "text.match":
        expected = args["expected"]
        passed = content == expected if args["mode"] == "exact" else expected in content
        return CheckResult(*metadata, "pass" if passed else "fail", {"matched": passed}, sha)
    if check.check_id == "markdown.extract":
        parts = markdown_parts(content)
        passed = all(set(args.get(key, [])) <= set(actual) for key, actual in parts.items())
        return CheckResult(*metadata, "pass" if passed else "fail", parts, sha)
    try:
        parsed = load(content)
    except Invalid as exc:
        return CheckResult(*metadata, "fail", str(exc), sha)
    schema_id = args.get("schema_id")
    if schema_id is not None:
        if schema_id not in schemas:
            return CheckResult(*metadata, "error", "unregistered schema", sha)
        try:
            validate(parsed, schemas[schema_id])
        except Invalid as exc:
            return CheckResult(*metadata, "fail", str(exc), sha)
    passed = "expected" not in args or dump(parsed) == dump(args["expected"])
    return CheckResult(*metadata, "pass" if passed else "fail", parsed, sha)
