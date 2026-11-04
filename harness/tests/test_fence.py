import io
import json
from pathlib import Path

import pytest

from harness.backends.base import Completion
from harness.dsl.fence import REJECT, STRIP, apply_policy, split_fence
from harness.dsl.validate import validate
from harness.prompt import compact_json
from harness.reevaluate import reevaluate
from harness.run import evaluate, load_descriptions, run

ROOT = Path(__file__).resolve().parents[2]
GLACIUS = (ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")
DEV = load_descriptions(ROOT / "data/dev/descriptions.jsonl")


@pytest.mark.parametrize("fenced", [
    "```json\n{}\n```",
    "```json\n{}\n```\n",
    "  \n```json\n{}\n```  \n",
    "```\n{}\n```",
    "```JSON\r\n{}\r\n```",
])
def test_one_enclosing_fence_is_removed(fenced):
    assert split_fence(fenced) == ("{}", True)


@pytest.mark.parametrize("text", [
    "{}",
    "Here is your spell:\n```json\n{}\n```",
    "```json\n{}\n```\nHope that helps!",
    "```json\n{}\n```\n```json\n{}\n```",
    "```json\n{}",
])
def test_anything_else_stays_as_it_is(text):
    # those are the job of L3 (salvage), not of this policy
    assert split_fence(text) == (text, False)


def test_stripping_keeps_the_content_byte_for_byte():
    assert split_fence(f"```json\n{GLACIUS}```")[0].strip() == GLACIUS.strip()


def test_reject_validates_the_output_as_it_is():
    fenced = f"```json\n{GLACIUS}```"
    assert apply_policy(fenced, REJECT) == (fenced, True)
    assert not validate(apply_policy(fenced, REJECT)[0]).valid


def test_strip_makes_a_fenced_program_valid():
    assert validate(apply_policy(f"```json\n{GLACIUS}```", STRIP)[0]).valid


def test_the_strict_validator_itself_does_not_change():
    # L0 stays strict; the policy is a step in the harness, in front of the validator
    assert validate(f"```json\n{GLACIUS}```").level == "L0"


def test_evaluate_logs_policy_and_fence_for_both_policies():
    fenced = f"```json\n{GLACIUS}```"
    rejected, stripped = evaluate(fenced, REJECT), evaluate(fenced, STRIP)
    assert rejected["fence_policy"] == REJECT and stripped["fence_policy"] == STRIP
    assert rejected["had_fence"] and stripped["had_fence"]
    assert rejected["validity"]["level"] == "L0" and rejected["canonical"] is None
    assert stripped["validity"]["valid"] and stripped["canonical"] is not None


class FencedBackend:
    name = "fake"

    def info(self):
        return {"model_file": "fake.gguf"}

    def generate(self, messages, schema, sampling):
        return Completion(f"```json\n{GLACIUS}```", "stop", 0.1, 1.0, 20, 2000, 50, 40.0, 5.0)


def test_run_keeps_the_raw_output_under_both_policies():
    for policy in (REJECT, STRIP):
        record = run(FencedBackend(), DEV[:1], ["free"], 1, {}, 1, "test", io.StringIO(), policy)[0]
        assert record["output"].startswith("```json")
        assert record["fence_policy"] == policy


def test_reevaluating_a_log_matches_a_fresh_run_and_keeps_the_measurements():
    original = run(FencedBackend(), DEV[:1], ["free"], 1, {}, 1, "test", io.StringIO(), REJECT)
    fresh = run(FencedBackend(), DEV[:1], ["free"], 1, {}, 1, "test", io.StringIO(), STRIP)
    again = reevaluate(original, STRIP)
    assert again[0]["validity"] == fresh[0]["validity"]
    assert again[0]["canonical"] == fresh[0]["canonical"]
    assert again[0]["total_s"] == original[0]["total_s"]
    assert not original[0]["validity"]["valid"]  # the input stays untouched


def test_single_formation_with_count_one_is_valid_and_equals_no_formation():
    from harness.dsl.canonical import canonical

    with_single = json.loads(GLACIUS)
    with_single["body"].update({"count": 1, "formation": {"kind": "single"}})
    result = validate(compact_json(with_single))
    assert result.valid, result.issues
    assert canonical(with_single) == canonical(json.loads(GLACIUS))
