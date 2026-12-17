"""Every L1 issue (harness/every_issue.py): a superset of the validator's, one per rule and place."""

import json

from harness.checklist import CORPUS
from harness.dsl.validate import validate
from harness.every_issue import every_l1_issue

LASER = json.loads((CORPUS / "references" / "c1_green_laser.json").read_text(encoding="utf-8"))


def failing(program: dict):
    result = validate(json.dumps(program))
    assert result.level == "L1"
    return result, every_l1_issue(result.program)


def test_a_valid_program_has_no_issues():
    assert validate(json.dumps(LASER)).valid and every_l1_issue(LASER) == []


def test_two_wrong_effects_are_two_issues_and_include_the_validators_one():
    program = json.loads(json.dumps(LASER))
    program["body"]["on_hit"] = [{"effect": "explode", "target": {"select": "subject"}},
                                 {"effect": "zap", "target": {"select": "subject"}}]
    result, issues = failing(program)
    assert len(result.issues) == 1
    assert [(i.rule, i.path) for i in issues] == [("unknown_variant", "$.body.on_hit[0].effect"),
                                                  ("unknown_variant", "$.body.on_hit[1].effect")]
    assert {(i.rule, i.path) for i in result.issues} <= {(i.rule, i.path) for i in issues}


def test_one_effect_missing_several_fields_is_one_required_there():
    program = json.loads(json.dumps(LASER))
    program["body"]["on_hit"] = [{"effect": "carry", "target": {"select": "subject"}, "direction": "down"}]
    _, issues = failing(program)
    rules = [(i.rule, i.path) for i in issues]
    assert rules.count(("required", "$.body.on_hit[0]")) == 1
    assert ("additionalProperties", "$.body.on_hit[0]") in rules


def test_a_wrong_body_and_a_wrong_effect_are_both_counted():
    program = json.loads(json.dumps(LASER))
    program["body"]["range"] = "far"
    program["body"]["on_hit"] = [{"effect": "zap", "target": {"select": "subject"}}]
    _, issues = failing(program)
    paths = {i.path for i in issues}
    assert "$.body.range" in paths and "$.body.on_hit[0].effect" in paths
