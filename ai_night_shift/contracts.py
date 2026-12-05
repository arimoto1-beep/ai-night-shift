"""Versioned wire checks and immutable, Python-owned task contracts."""

from dataclasses import dataclass
from enum import StrEnum
import hashlib
import json
from pathlib import PurePosixPath
import re

MODEL = "claude-haiku-5-5"
SCHEMA_VERSION = 3


class Invalid(ValueError):
    """An untrusted document failed schema or contract validation."""


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def load(raw):
    def pairs(entries):
        value = {}
        for key, item in entries:
            if key in value:
                raise Invalid(f"duplicate key: {key}")
            value[key] = item
        return value

    def invalid_constant(value):
        raise Invalid(f"invalid JSON number: {value}")

    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_constant)
        dump(value).encode("utf-8")
        return value
    except (ValueError, RecursionError, UnicodeError, TypeError) as exc:
        raise Invalid(str(exc)) from exc


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def path_name(value):
    """Accept only canonical, relative paths portable to the Windows target."""
    if not isinstance(value, str):
        raise Invalid("path must be text")
    path = PurePosixPath(value)
    if (
        path.is_absolute() or not path.parts or path.as_posix() != value
        or any(part in {".", ".."} or part.endswith((".", " "))
               or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
               or part.split(".")[0].upper() in WINDOWS_DEVICES for part in path.parts)
    ):
        raise Invalid(f"unsafe relative path: {value!r}")
    return value


WINDOWS_DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in "123456789¹²³"
}

STR = {"type": "string"}
TEXT = {"type": "string", "minLength": 1}
BOOL = {"type": "boolean"}
INT = {"type": "integer"}


def obj(required=None, optional=None):
    required = required or {}
    return {"type": "object", "properties": required | (optional or {}),
            "required": list(required), "additionalProperties": False}


def seq(items):
    return {"type": "array", "items": items}


def values(schema):
    return {"type": "object", "additionalProperties": schema}


def choice(*options):
    return {"enum": list(options)}


JSON_TYPES = {
    "object": (dict,), "array": (list,), "string": (str,), "boolean": (bool,),
    "integer": (int,), "number": (int, float), "null": (type(None),),
}
SCHEMA_KEYS = {"type", "properties", "required", "additionalProperties", "items", "enum", "minLength"}


def validate_schema(schema):
    if not isinstance(schema, dict) or schema.keys() - SCHEMA_KEYS:
        raise Invalid("unsupported registered schema")
    if "type" in schema and (not isinstance(schema["type"], str) or schema["type"] not in JSON_TYPES):
        raise Invalid("unsupported schema type")
    if "enum" in schema and (not isinstance(schema["enum"], list) or not schema["enum"]):
        raise Invalid("schema enum must be a nonempty array")
    if "minLength" in schema and (type(schema["minLength"]) is not int or schema["minLength"] < 0):
        raise Invalid("schema minimum length must be nonnegative")
    required = schema.get("required", [])
    if not isinstance(required, list) or any(not isinstance(name, str) for name in required):
        raise Invalid("schema required must be a string array")
    unique(required, "required schema property")
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise Invalid("schema properties must be an object")
    for child in properties.values():
        validate_schema(child)
    if "items" in schema:
        validate_schema(schema["items"])
    additional = schema.get("additionalProperties", True)
    if type(additional) is not bool:
        validate_schema(additional)


def validate(value, schema, location="$"):
    """Validate the supported JSON Schema subset; unsupported keywords fail closed."""
    if not isinstance(schema, dict) or schema.keys() - SCHEMA_KEYS:
        raise Invalid(f"{location}: unsupported schema")
    type_name = schema.get("type")
    if type_name is not None and type(value) not in JSON_TYPES.get(type_name, ()):
        raise Invalid(f"{location}: expected {type_name}")
    if "enum" in schema and not any(dump(value) == dump(item) for item in schema["enum"]):
        raise Invalid(f"{location}: value outside enum")
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        raise Invalid(f"{location}: text is empty")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        missing = set(schema.get("required", [])) - value.keys()
        if missing:
            raise Invalid(f"{location}: missing {sorted(missing)}")
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            spec = properties.get(key, additional)
            if spec is False:
                raise Invalid(f"{location}: unknown field {key}")
            if spec is not True:
                validate(item, spec, f"{location}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            validate(item, schema["items"], f"{location}[{index}]")


def unique(items, label):
    seen = set()
    for item in items:
        if item in seen:
            raise Invalid(f"duplicate {label}: {item}")
        seen.add(item)


class State(StrEnum):
    INTERPRET = "INTERPRET"
    DECIDE = "DECIDE"
    DECOMPOSING = "DECOMPOSING"
    INVESTIGATING = "INVESTIGATING"
    WAIT = "WAIT"
    READY = "READY"
    RUNNING = "RUNNING"
    VERIFY = "VERIFY"
    REPLAN = "REPLAN"
    DONE = "DONE"
    HELD = "HELD"
    FAILED = "FAILED"
    SUPERSEDED = "SUPERSEDED"


TRANSITIONS = {
    State.INTERPRET: {State.DECIDE, State.HELD, State.FAILED},
    State.DECIDE: {State.READY, State.WAIT, State.DECOMPOSING, State.INVESTIGATING, State.HELD, State.FAILED},
    State.DECOMPOSING: {State.WAIT, State.REPLAN, State.HELD, State.FAILED},
    State.INVESTIGATING: {State.WAIT, State.HELD, State.FAILED},
    State.WAIT: {State.DECIDE, State.READY, State.VERIFY, State.REPLAN, State.HELD, State.FAILED},
    State.READY: {State.RUNNING, State.HELD, State.FAILED},
    State.RUNNING: {State.VERIFY, State.READY, State.REPLAN, State.HELD, State.FAILED},
    State.VERIFY: {State.DONE, State.REPLAN, State.HELD, State.FAILED},
    State.REPLAN: {State.DECIDE, State.DECOMPOSING, State.HELD, State.FAILED},
}
for successors in TRANSITIONS.values():
    successors.add(State.SUPERSEDED)


@dataclass(frozen=True)
class Request:
    request_id: str
    text: str
    constraints: tuple[str, ...] = ()
    assets: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not isinstance(self.request_id, str) or not self.request_id.strip():
            raise Invalid("request ID required")
        if not isinstance(self.text, str) or not self.text.strip():
            raise Invalid("original request required")
        constraints = tuple(self.constraints)
        assets = tuple((path_name(name), body) for name, body in self.assets)
        unique((name.casefold() for name, _ in assets), "asset path")
        if any(not isinstance(x, str) or not x.strip() for x in constraints):
            raise Invalid("constraints must be nonempty strings")
        if any(not isinstance(body, str) for _, body in assets):
            raise Invalid("assets must be text")
        try:
            for value in (self.request_id, self.text, *constraints, *(s for entry in assets for s in entry)):
                value.encode("utf-8")
        except UnicodeError as exc:
            raise Invalid("request and assets must be UTF-8 text") from exc
        object.__setattr__(self, "constraints", constraints)
        object.__setattr__(self, "assets", assets)


@dataclass(frozen=True)
class Input:
    name: str
    source: str
    slot: str | None = None


@dataclass(frozen=True)
class Output:
    name: str
    path: str
    format: str = "text"


@dataclass(frozen=True)
class Criterion:
    id: str
    description: str
    kind: str


INPUT = obj({"name": TEXT, "source": TEXT}, {"slot": TEXT})
OUTPUT = obj({"name": TEXT, "path": TEXT}, {"format": choice("text", "json", "markdown", "python")})
CRITERION = obj({"id": TEXT, "description": TEXT, "kind": choice("mechanical", "semantic")})
CONTRACT = obj(
    {"objective": TEXT, "outputs": seq(OUTPUT), "criteria": seq(CRITERION)},
    {"inputs": seq(INPUT), "depends_on": seq(TEXT), "covers": seq(TEXT), "instruction": STR},
)
CHILD = obj({"key": TEXT, "contract": CONTRACT})
PLAN = obj({"children": seq(CHILD), "output_map": values(obj({"child": TEXT, "slot": TEXT}))})
CHECK = obj({"id": TEXT, "criterion_id": TEXT, "check_id": TEXT, "args": {"type": "object"}})
VERDICT = obj({"outcome": choice("pass", "fail", "blocked", "needs_checks"), "reason": TEXT,
               "criteria": values(choice("pass", "fail", "unknown"))},
              {"check_support": values(choice("supports", "partial", "insufficient", "unknown")),
               "mechanical_support": values(obj({"checks": seq(TEXT), "reason": TEXT}))})
ROLE_SCHEMAS = {
    "interpret": obj({"contract": CONTRACT}, {"reason": STR}),
    "decide": obj({"action": choice("execute", "split", "investigate", "blocked"), "reason": TEXT},
                  {"gap": TEXT, "sources": seq(TEXT)}),
    "investigate": obj({"contract": CONTRACT}),
    "split": PLAN, "revise_split": PLAN,
    "review_split": obj({"passed": BOOL, "reason": TEXT}),
    "checks": obj({"checks": seq(CHECK)}),
    "additional_checks": obj({"checks": seq(CHECK), "reason": TEXT}),
    "execute": obj({"outcome": choice("ok", "retry", "replan", "failed", "blocked"), "reason": TEXT},
                   {"outputs": values(STR)}),
    "verify": VERDICT, "verify_parent": VERDICT,
    "replan": obj({"action": choice("decide", "split", "failed"), "reason": TEXT},
                  {"retain": seq(TEXT), "inputs": seq(INPUT), "depends_on": seq(TEXT)}),
}


def read_response(role, raw):
    value = load(raw)
    validate(value, ROLE_SCHEMAS[role])
    if role == "decide":
        investigation = value["action"] == "investigate"
        has_metadata = "gap" in value or "sources" in value
        if investigation != has_metadata or investigation and (
            not value.get("gap", "").strip() or not value.get("sources")
        ):
            raise Invalid("investigation requires a gap and sources")
    return value


@dataclass(frozen=True)
class Contract:
    objective: str
    inputs: tuple[Input, ...]
    outputs: tuple[Output, ...]
    criteria: tuple[Criterion, ...]
    depends_on: tuple[str, ...]
    covers: tuple[str, ...]
    instruction: str

    @classmethod
    def from_proposal(cls, proposal, aliases=None):
        validate(proposal, CONTRACT)
        aliases = aliases or {}
        inputs = tuple(Input(item["name"], aliases.get(item["source"], item["source"]), item.get("slot"))
                       for item in proposal.get("inputs", ()))
        outputs = tuple(Output(item["name"], path_name(item["path"]), item.get("format", "text"))
                        for item in proposal["outputs"])
        criteria = tuple(Criterion(**item) for item in proposal["criteria"])
        depends = tuple(aliases.get(x, x) for x in proposal.get("depends_on", ()))
        for group, label in (([i.name for i in inputs], "input"), ([o.name for o in outputs], "output"),
                             ([o.path.casefold() for o in outputs], "output path"),
                             ([c.id for c in criteria], "criterion"), (depends, "dependency"),
                             (proposal.get("covers", ()), "covered criterion")):
            unique(group, label)
        if not outputs or not criteria or not proposal["objective"].strip():
            raise Invalid("objective, outputs and criteria are required")
        if any(not c.description.strip() for c in criteria):
            raise Invalid("criterion description is required")
        return cls(proposal["objective"], inputs, outputs, criteria, depends,
                   tuple(proposal.get("covers", ())), proposal.get("instruction", ""))


@dataclass(frozen=True)
class Artifact:
    producer: str
    slot: str
    path: str
    version: int
    call_id: int
    sha256: str
    content: str
