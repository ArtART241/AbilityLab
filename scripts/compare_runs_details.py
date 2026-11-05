"""More detail per run log: same-seed identity, formatting, failure reasons. Run from the repo root: python scripts/compare_runs_details.py "20261105*" """
import glob
import json
import os
import re
import statistics as st
import sys
from collections import Counter

sys.path.insert(0, os.getcwd())
from harness.dsl.fence import split_fence
from harness.reevaluate import reevaluate

files = sorted(glob.glob(f"runs/{sys.argv[1] if len(sys.argv) > 1 else chr(42)}.jsonl"))
for path in files:
    rs = reevaluate([json.loads(line) for line in open(path, encoding="utf-8")], "strip")
    con = [r for r in rs if r["mode"] == "constrained"]
    fre = [r for r in rs if r["mode"] == "free"]
    print("\n#####", os.path.basename(path)[16:])

    # same seed, same program?
    total = same = 0
    for c in con:
        f = next(x for x in fre if x["description_id"] == c["description_id"] and x["repetition"] == c["repetition"])
        if c["canonical"] and f["canonical"]:
            total += 1
            same += c["canonical"]["stripped"] == f["canonical"]["stripped"]
    print(f" same seed, both L1-valid: {total} pairs, identical {same}")

    # formatting
    print(" pretty-printed: constrained", sum(r["output"].count("\n") > 3 for r in con), "free", sum(r["output"].count("\n") > 3 for r in fre), "of 36")

    # free failures at L0 after stripping
    why = Counter()
    for r in fre:
        if not r["validity"]["levels"]["L0"]:
            why[r["validity"]["issues"][0]["message"].split(" (")[0]] += 1
    print(" free L0 failures:", why.most_common(4))
    bad = [r for r in fre if not r["validity"]["levels"]["L0"]][:1]
    if bad:
        print("   example start/end:", repr(bad[0]["output"][:70]), "...", repr(bad[0]["output"][-50:]))

    # what salvage repaired that ended up valid
    gained = [r for r in rs if r["salvage"]["valid"] and not r["validity"]["valid"]]
    print(" valid only thanks to salvage:", Counter(r["mode"] for r in gained), Counter(k for r in gained for k in {x["kind"] for x in r["salvage"]["repairs"]}))

    # free L1 issues
    c = Counter()
    for r in fre:
        if r["validity"]["level"] == "L1":
            for i in r["validity"]["issues"]:
                c[(i["rule"], re.sub(r"\[\d+\]", "[]", i["path"])[-28:], i["message"][:44])] += 1
    print(" free L1:", c.most_common(4))

    # what does it do for three telling descriptions?
    for d in ("dev_wall", "dev_torch", "dev_split"):
        rows = []
        for r in con:
            if r["description_id"] == d and r["canonical"]:
                text = r["canonical"]["full"]
                body = json.loads(text)["body"]["type"]
                rows.append(body + ("+spawn" if '"spawn"' in text else "") + ("+light" if '"properties"' in text else "") + (" ok" if r["validity"]["valid"] else " x"))
        print(f"  {d}:", rows)

    level3 = [r for r in con if r["level"] == 3]
    print(" constrained level 3 median s:", round(st.median(r["total_s"] for r in level3), 1), "output tokens", st.median(r["output_tokens"] for r in level3))
