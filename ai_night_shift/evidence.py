"""Private, UTF-8 evidence for an offline experiment."""

from datetime import datetime, UTC
from hashlib import sha256
from pathlib import Path
import uuid

from .contracts import Invalid, dump


class Journal:
    def __init__(self, directory):
        base = Path(directory).resolve()
        checkout = Path(__file__).resolve().parents[1]
        if base == checkout or base.is_relative_to(checkout):
            raise Invalid("evidence directory must be outside the checkout")
        self.id = uuid.uuid4().hex
        self.path = base / self.id
        self.path.mkdir(mode=0o700, parents=True, exist_ok=False)
        (self.path / "calls").mkdir()
        (self.path / "artifacts").mkdir()
        self.sequence = 0

    def event(self, event, **data):
        self.sequence += 1
        record = {"run_id": self.id, "sequence": self.sequence, "event": event,
                  "utc": datetime.now(UTC).isoformat(), **data}
        with (self.path / "events.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(dump(record) + "\n")

    @staticmethod
    def source_hashes():
        package = Path(__file__).resolve().parent
        return {source.name: sha256(source.read_bytes()).hexdigest() for source in sorted(package.glob("*.py"))}

    def save(self, name, data):
        target = self.path / name
        temp = target.with_suffix(".tmp")
        temp.write_text(dump(data) + "\n", encoding="utf-8", newline="\n")
        temp.replace(target)

    def artifact(self, artifact):
        target = self.path / "artifacts" / artifact.sha256
        if not target.exists():
            target.write_bytes(artifact.content.encode("utf-8"))
