"""Re-evaluates trial logs with capping, without running a model.

Run from the repo root: python drafts/dsl-v0.3/recheck.py
Step 1 logs are checked against step 1's schema, step 2 logs against the current one. Prints, per log
and mode: valid before → after capping, how many programs capping changed, and what still fails.
"""

import collections
import json
import sys
from pathlib import Path

import jsonschema

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from harness.dsl.fence import split_fence  # noqa: E402
from schema_prototype import build_schema  # noqa: E402
from try_models import verdict  # noqa: E402

VALIDATORS = {"step1": jsonschema.Draft202012Validator(build_schema(extended=False)),
              "step2": jsonschema.Draft202012Validator(build_schema())}


def main():
    for step, validator in VALIDATORS.items():
        for path in sorted((ROOT / "runs").glob(f"draft-v03-{step}-*.jsonl")):
            records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            for mode in ("constrained", "free"):
                part = [r for r in records if r["mode"] == mode]
                if not part:
                    continue
                before = sum(r["verdict"] == "valid" for r in part)
                after = 0
                touched = 0
                left = collections.Counter()
                for r in part:
                    capped = []
                    level, rules, _ = verdict(split_fence(r["output"])[0], validator, capped)
                    touched += bool(capped)
                    if level == "valid":
                        after += 1
                    else:
                        left.update(f"{level}:{rule}" for rule in rules)
                print(f"{path.stem.removeprefix('draft-v03-')}, {mode}: valid {before} -> {after} of {len(part)}, "
                      f"capped in {touched} programs, still failing {dict(left)}")


if __name__ == "__main__":
    main()
