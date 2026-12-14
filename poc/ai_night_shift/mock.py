"""A scripted response source with no CLI, filesystem tool, or network access."""

from dataclasses import dataclass
from collections import deque
import math

from .contracts import MODEL, Invalid, dump


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost_microusd: int = 0

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in vars(self).values()):
            raise Invalid("usage fields must be nonnegative integers")


@dataclass(frozen=True)
class Step:
    task: str
    role: str
    raw: str
    models: tuple[str, ...] | None = (MODEL,)
    usage: Usage | None = Usage()
    seconds: float = 0
    timed_out: bool = False
    unsafe: bool = False

    def __post_init__(self):
        if not isinstance(self.raw, str):
            raise Invalid("mock response must be text")
        if type(self.seconds) not in (int, float) or not math.isfinite(self.seconds) or self.seconds < 0:
            raise Invalid("mock duration must be finite and nonnegative")
        if self.usage is not None and type(self.usage) is not Usage:
            raise Invalid("invalid mock usage")
        if self.models is not None:
            models = tuple(self.models)
            if any(not isinstance(model, str) for model in models):
                raise Invalid("invalid model evidence")
            object.__setattr__(self, "models", models)

    @classmethod
    def response(cls, task, role, payload, **evidence):
        return cls(task, role, dump(payload), **evidence)


class MockMismatch(RuntimeError):
    """A script doesn't describe the role currently requested by the engine."""


class ScriptedAdapter:
    def __init__(self, steps):
        self._steps = deque(steps)
        if any(type(step) is not Step for step in self._steps):
            raise Invalid("only fixed mock responses are supported")

    def reply(self, task, role):
        if not self._steps:
            raise MockMismatch(f"no mock response for {task} / {role}")
        step = self._steps[0]
        if (step.task, step.role) != (task, role):
            raise MockMismatch(f"expected {step.task} / {step.role}, got {task} / {role}")
        return self._steps.popleft()

    @property
    def remaining(self):
        return len(self._steps)
