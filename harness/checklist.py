"""Checklist scoring: does a program fit its description? (experiments O1, O2)

A checklist belongs to one corpus description (`experiments/corpus/checklists.jsonl`):

    {"id": "c1_lift", "must": [rule, ...], "must_not": [rule, ...]}
    rule = {"id": "short_name", "text": "what it asks, in words", "match": pattern}

A program **fits** if every `must` rule matches and no `must_not` rule does. The share of `must`
rules met is reported next to it. Rules check meaning, never the exact numbers (O12): a factor's
side of 1 ("bigger", "lighter") is meaning, "for five seconds" isn't checked.

Patterns, each matching if *somewhere* in the program there is such a thing:

    {"element": ["fire", ...]}          the spell's element is one of these
    {"body": BODY}                      a body (the cast one or a spawned one)
    {"effect": EFFECT}                  an effect, in any body and event
    {"any": [pattern, ...]}             at least one of them
    {"all": [pattern, ...]}             each of them (each anywhere)

BODY, every key optional, all must hold:
    type        "zone" or ["zone", "orb"]
    depth       0 (the cast body), or "spawned" (depth 1 or 2)
    has, lacks  field paths that are present / absent: ["follows_anchor", "at.offset.forward"]
    eq          {path: value or [values]}: the value at the path is one of these
    contains    {path: value or [values]}: the list at the path holds one of these
    gt, lt, ne  {path: number}: greater than, less than, present and not equal
    event       ["on_after", ...]: the body has one of these events
    spawned_in  ["on_hit", ...]: the parent event this body was spawned from
    parent      BODY: the body that spawned this one
    effect      EFFECT: an effect directly in this body's events
    spawns      BODY: a body spawned directly from this body's events

EFFECT, every key optional, all must hold:
    effect      "damage" or ["damage", "kill"]
    target      "subject" or [...]: the target's `select`
    tags        [...]: the target's filter has one of these tags
    untagged    true: the target has no tag filter and no exclude_caster
    eq, contains, gt, lt, ne   as for BODY, on the effect's own fields ({"state": "rooted"})
    event       [...]: the event the effect is in
    body        BODY: the body the effect is in

CLI:  python -m harness.checklist           every reference: valid, fits its checklist, has its level
      python -m harness.checklist --review  write experiments/corpus/review.md for reading
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "experiments" / "corpus"
MISSING = object()


# --- walking a program ---------------------------------------------------------------

@dataclass
class Body:
    data: dict
    depth: int
    spawned_in: str | None = None
    parent: "Body | None" = None
    effects: list[tuple[str, dict]] = field(default_factory=list)   # (event, effect)
    children: list["Body"] = field(default_factory=list)


def _actions(value: Any) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return value.get("do", []) or []
    return []


def bodies(program: dict) -> list[Body]:
    """Every body of the program, the cast one first, with its effects and spawned children."""
    found: list[Body] = []

    def walk(data: dict, depth: int, spawned_in: str | None, parent: Body | None) -> Body:
        body = Body(data, depth, spawned_in, parent)
        found.append(body)
        for key, value in data.items():
            if not key.startswith("on_"):
                continue
            for action in _actions(value):
                if not isinstance(action, dict):
                    continue
                if "effect" in action:
                    body.effects.append((key, action))
                elif isinstance(action.get("spawn"), dict):
                    body.children.append(walk(action["spawn"], depth + 1, key, body))
        return body

    if isinstance(program, dict) and isinstance(program.get("body"), dict):
        walk(program["body"], 0, None, None)
    return found


def get(data: Any, path: str) -> Any:
    for part in path.split("."):
        if not isinstance(data, dict) or part not in data:
            return MISSING
        data = data[part]
    return data


def _one_of(value: Any, wanted: Any) -> bool:
    return value in (wanted if isinstance(wanted, list) else [wanted])


def _fields(data: dict, pattern: dict) -> bool:
    for path in pattern.get("has", []):
        if get(data, path) is MISSING:
            return False
    for path in pattern.get("lacks", []):
        if get(data, path) is not MISSING:
            return False
    for path, wanted in pattern.get("eq", {}).items():
        if not _one_of(get(data, path), wanted):
            return False
    for path, wanted in pattern.get("contains", {}).items():
        value = get(data, path)
        if not isinstance(value, list) or not any(_one_of(v, wanted) for v in value):
            return False
    for op, test in (("gt", lambda v, n: v > n), ("lt", lambda v, n: v < n), ("ne", lambda v, n: v != n)):
        for path, number in pattern.get(op, {}).items():
            value = get(data, path)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not test(value, number):
                return False
    return True


def body_matches(body: Body, pattern: dict) -> bool:
    if "type" in pattern and not _one_of(body.data.get("type"), pattern["type"]):
        return False
    if "depth" in pattern:
        if pattern["depth"] == "spawned":
            if body.depth < 1:
                return False
        elif body.depth != pattern["depth"]:
            return False
    if not _fields(body.data, pattern):
        return False
    if "event" in pattern and not any(e in body.data for e in pattern["event"]):
        return False
    if "spawned_in" in pattern and body.spawned_in not in pattern["spawned_in"]:
        return False
    if "parent" in pattern and (body.parent is None or not body_matches(body.parent, pattern["parent"])):
        return False
    if "effect" in pattern and not any(effect_matches(body, event, e, pattern["effect"]) for event, e in body.effects):
        return False
    if "spawns" in pattern and not any(body_matches(c, pattern["spawns"]) for c in body.children):
        return False
    return True


def effect_matches(body: Body, event: str, effect: dict, pattern: dict) -> bool:
    if "effect" in pattern and not _one_of(effect.get("effect"), pattern["effect"]):
        return False
    target = effect.get("target") if isinstance(effect.get("target"), dict) else {}
    if "target" in pattern and not _one_of(target.get("select"), pattern["target"]):
        return False
    filt = target.get("filter") if isinstance(target.get("filter"), dict) else {}
    tags = filt.get("tags") if isinstance(filt.get("tags"), list) else []
    if "tags" in pattern and not any(t in tags for t in pattern["tags"]):
        return False
    if pattern.get("untagged") and (tags or filt.get("exclude_caster")):
        return False
    if not _fields(effect, pattern):
        return False
    if "event" in pattern and event not in pattern["event"]:
        return False
    if "body" in pattern and not body_matches(body, pattern["body"]):
        return False
    return True


def matches(program: dict, pattern: dict) -> bool:
    if "any" in pattern:
        return any(matches(program, p) for p in pattern["any"])
    if "all" in pattern:
        return all(matches(program, p) for p in pattern["all"])
    if "element" in pattern:
        style = program.get("style") if isinstance(program, dict) else None
        element = style.get("element", "neutral") if isinstance(style, dict) else "neutral"
        return _one_of(element, pattern["element"])
    if "body" in pattern:
        return any(body_matches(b, pattern["body"]) for b in bodies(program))
    if "effect" in pattern:
        return any(effect_matches(b, ev, e, pattern["effect"]) for b in bodies(program) for ev, e in b.effects)
    raise ValueError(f"unknown pattern: {sorted(pattern)}")


# --- complexity level (O11) ------------------------------------------------------------

LASTING = ("zone", "orb", "barrier")


def level_of(program: dict) -> int:
    """The complexity level of a program, by its structure (decisions.md, O11).

    3: a body spawns another, or something happens a set time after the cast (on_after, or
       on_expire of a timed body).
    2: more than two effects, a filter, or a body that lasts (zone, orb, barrier, or a projectile
       that stays: stuck, waiting for a recast, or acting every few seconds).
    1: everything else.
    """
    found = bodies(program)
    if any(b.children for b in found) or any(
            _actions(b.data.get(key)) for b in found for key in ("on_after", "on_expire")):
        return 3
    effects = [e for b in found for _, e in b.effects]
    filtered = any(isinstance(e.get("target"), dict) and e["target"].get("filter") for e in effects) or any(
        get(b.data, "motion.filter") is not MISSING or get(b.data, "at.filter") is not MISSING
        or any(isinstance(v, dict) and v.get("filter") for k, v in b.data.items() if k.startswith("on_"))
        for b in found)
    lasting = any(b.data.get("type") in LASTING or (b.data.get("type") == "projectile" and (
        b.data.get("stick_on_impact") or "on_recast" in b.data or "on_every" in b.data)) for b in found)
    return 2 if len(effects) > 2 or filtered or lasting else 1


# --- scoring ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Score:
    fits: bool
    must_met: int
    must_total: int
    missed: tuple[str, ...]      # ids of `must` rules not met
    violated: tuple[str, ...]    # ids of `must_not` rules that matched

    @property
    def share(self) -> float:
        return self.must_met / self.must_total if self.must_total else 1.0

    def to_dict(self) -> dict:
        return {"fits": self.fits, "must_met": self.must_met, "must_total": self.must_total,
                "share": round(self.share, 4), "missed": list(self.missed), "violated": list(self.violated)}


def score(program: dict, checklist: dict) -> Score:
    missed = tuple(r["id"] for r in checklist["must"] if not matches(program, r["match"]))
    violated = tuple(r["id"] for r in checklist.get("must_not", []) if matches(program, r["match"]))
    total = len(checklist["must"])
    return Score(not missed and not violated, total - len(missed), total, missed, violated)


def load_checklists(path: Path = CORPUS / "checklists.jsonl") -> dict[str, dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {c["id"]: c for c in (json.loads(l) for l in lines if l.strip())}


def check_references(corpus: Path = CORPUS) -> Iterator[tuple[str, list[str]]]:
    """(id, problems) for every description: its reference must be valid and fit its checklist."""
    from harness.dsl.validate import validate_program

    descriptions = [json.loads(l) for l in (corpus / "descriptions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    checklists = load_checklists(corpus / "checklists.jsonl")
    for d in descriptions:
        problems: list[str] = []
        ref_path = corpus / "references" / f"{d['id']}.json"
        if d["id"] not in checklists:
            problems.append("no checklist")
        if not ref_path.exists():
            problems.append("no reference")
        if problems:
            yield d["id"], problems
            continue
        reference = json.loads(ref_path.read_text(encoding="utf-8"))
        result = validate_program(reference)
        if not result.valid:
            problems += [f"invalid: {i.rule} at {i.path}: {i.message}" for i in result.issues]
        if result.capped:
            problems += [f"capped: {c.path}" for c in result.capped]
        if level_of(reference) != d["level"]:
            problems.append(f"level: the reference is level {level_of(reference)}, the description says {d['level']}")
        s = score(reference, checklists[d["id"]])
        problems += [f"must not met: {m}" for m in s.missed] + [f"must_not matched: {v}" for v in s.violated]
        yield d["id"], problems


def render_review(corpus: Path = CORPUS) -> str:
    """One page per description for the review: the text, the intent, the rules and the reference."""
    descriptions = [json.loads(l) for l in (corpus / "descriptions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    checklists = load_checklists(corpus / "checklists.jsonl")
    out = ["# Corpus review: checklists and reference programs", "",
           "*Generated by `python -m harness.checklist --review`. Edit `descriptions.jsonl`, `checklists.jsonl` "
           "or `references/`, not this file.* For each description: does every **must** follow from the text, "
           "is every **must not** something the text rules out, and does the reference do what the player meant?", ""]
    for d in descriptions:
        c = checklists.get(d["id"], {"must": [], "must_not": []})
        out += [f"## {d['id']} (level {d['level']})", "", f"> {d['description']}", "", f"*Intent:* {d['intent']}", "",
                "**Must**", ""]
        out += [f"- `{r['id']}`: {r['text']}" for r in c["must"]] or ["- (none)"]
        out += ["", "**Must not**", ""]
        out += [f"- `{r['id']}`: {r['text']}" for r in c["must_not"]] or ["- (none)"]
        ref_path = corpus / "references" / f"{d['id']}.json"
        if ref_path.exists():
            out += ["", "<details><summary>Reference program</summary>", "", "```json",
                    ref_path.read_text(encoding="utf-8").strip(), "```", "", "</details>"]
        out.append("")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    if "--review" in argv:
        path = CORPUS / "review.md"
        path.write_text(render_review(), encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")
        return 0
    bad = 0
    for id_, problems in check_references():
        print(f"{'ok  ' if not problems else 'FAIL'} {id_}")
        for p in problems:
            print(f"       {p}")
        bad += bool(problems)
    print(f"\n{bad} of the references have problems" if bad else "\nevery reference is valid and fits its checklist")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
