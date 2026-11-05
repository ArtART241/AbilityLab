"""Compares run logs per model and mode. Run from the repo root: python scripts/compare_runs.py "20261105*" """
import glob
import json
import os
import statistics as st
import sys
from collections import Counter

sys.path.insert(0, os.getcwd())
from harness.dsl.metrics import normalized_tree_edit_distance as ted
from harness.reevaluate import reevaluate

pattern = sys.argv[1] if len(sys.argv) > 1 else "*"
files = [p for p in sorted(glob.glob(f"runs/{pattern}.jsonl")) if p.count(".") == 1 and "181652" not in p]
for path in files:
    raw = [json.loads(line) for line in open(path, encoding="utf-8")]
    rs = reevaluate(raw, "strip")
    print("\n#####", os.path.basename(path), len(rs))
    for mode in ("constrained", "free"):
        s = [r for r in rs if r["mode"] == mode]
        if not s:
            continue
        share = lambda level: sum(bool(r["validity"]["levels"][level]) for r in s) / len(s)
        ttft = [r["ttft_s"] for r in s if r["ttft_s"] is not None and not r["cold"]]
        print(f" {mode}: L0 {share('L0'):.0%} L1 {share('L1'):.0%} L2 {share('L2'):.0%} L3 {share('L3'):.0%} | "
              f"median {st.median(r['total_s'] for r in s):.1f}s ttft {st.median(ttft) if ttft else 0:.2f}s "
              f"tok {st.median(r['output_tokens'] or 0 for r in s):.0f} visible chars {st.median(len(r['output']) for r in s):.0f} "
              f"tok/s {st.median(r['tokens_per_s'] or 0 for r in s):.0f} truncated {sum(r['finish_reason'] == 'length' for r in s)} "
              f"fenced {sum(bool(r.get('had_fence')) for r in s)} empty {sum(not r['output'].strip() for r in s)}")
        levels = [f"{sum(bool(r['validity']['valid']) for r in s if r['level'] == l) / sum(1 for r in s if r['level'] == l):.0%}" for l in (1, 2, 3)]
        print("   L2 by level:", levels, " top issues:", Counter(i["rule"] for r in s for i in r["validity"]["issues"]).most_common(5))
        groups = {}
        for r in s:
            if r["canonical"]:
                groups.setdefault(r["description_id"], []).append(json.loads(r["canonical"]["stripped"]))
        teds = [ted(a, b) for p in groups.values() for i, a in enumerate(p) for b in p[i + 1:]]
        words = {w: sum(f'"{w}"' in r["output"] for r in s) for w in ("spawn", "barrier", "every", "properties", "set_motion")}
        print(f"   mean pairwise TED {st.mean(teds) if teds else 0:.2f} over {len(groups)} descriptions; words {words}")
    sample = [r for r in rs if r["mode"] == "free"][0]
    print("   free sample:", repr(sample["output"][:170]))
