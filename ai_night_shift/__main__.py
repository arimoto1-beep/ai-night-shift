"""Run the fixed mock demonstration with `python -m ai_night_shift`."""

import argparse

from .contracts import dump
from .demo import example
from .engine import Engine


def main():
    parser = argparse.ArgumentParser(description="Run the AI Night Shift offline mock example.")
    parser.add_argument("--evidence-dir", required=True, help="private directory outside the checkout")
    args = parser.parse_args()
    request, adapter = example()
    engine = Engine(request, adapter, args.evidence_dir)
    result = engine.run()
    print(dump({"evidence_directory": str(engine.journal.path), **result}))
    return 0 if result["status"] == "mock_completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
