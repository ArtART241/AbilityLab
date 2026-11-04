"""Re-evaluates a run log without calling the model.

Everything that follows from the raw output (validity, canonical forms) is computed again
under the current rules and the chosen fence policy. That makes the fence policy comparable on
the very same outputs, and it keeps old logs usable when the validator changes.

Usage:
    python -m harness.reevaluate runs/<run id>.jsonl                 both policies, summary only
    python -m harness.reevaluate runs/<run id>.jsonl --fence strip --write
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from harness.dsl.fence import FENCE_POLICIES
from harness.run import evaluate, summarize


def reevaluate(records: list[dict], fence_policy: str) -> list[dict]:
    return [{**record, **evaluate(record["output"], fence_policy)} for record in records]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--fence", choices=FENCE_POLICIES, help="only this policy (default: both)")
    parser.add_argument("--write", action="store_true", help="write <log>.<policy>.jsonl next to the log; needs --fence")
    args = parser.parse_args(argv)
    if args.write and not args.fence:
        parser.error("--write needs --fence")

    records = [json.loads(line) for line in args.log.read_text(encoding="utf-8").splitlines() if line.strip()]
    for policy in [args.fence] if args.fence else FENCE_POLICIES:
        result = reevaluate(records, policy)
        print(summarize(result))
        if args.write:
            out_path = args.log.with_suffix(f".{policy}.jsonl")
            out_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in result), encoding="utf-8")
            print(f"written: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
