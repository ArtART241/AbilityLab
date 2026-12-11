"""Checklist scoring and the corpus: every reference is valid, fits its checklist and has its level;
plausible wrong programs don't fit (the test of the test, experiments O1)."""

import copy
import json
from pathlib import Path

import pytest

from harness.checklist import CORPUS, bodies, check_references, level_of, load_checklists, matches, score

CHECKLISTS = load_checklists()


def ref(id_: str) -> dict:
    return json.loads((CORPUS / "references" / f"{id_}.json").read_text(encoding="utf-8"))


def fits(id_: str, program: dict) -> bool:
    return score(program, CHECKLISTS[id_]).fits


# --- the corpus --------------------------------------------------------------------------

@pytest.mark.parametrize("id_,problems", list(check_references()))
def test_every_reference_is_valid_fits_and_has_its_level(id_, problems):
    assert problems == []


def test_ten_descriptions_per_level_each_with_a_checklist():
    lines = (CORPUS / "descriptions.jsonl").read_text(encoding="utf-8").splitlines()
    descriptions = [json.loads(l) for l in lines if l.strip()]
    assert sorted(d["level"] for d in descriptions) == [1] * 10 + [2] * 10 + [3] * 10
    assert {d["id"] for d in descriptions} == set(CHECKLISTS)
    for c in CHECKLISTS.values():
        ids = [r["id"] for r in c["must"] + c["must_not"]]
        assert len(ids) == len(set(ids)), c["id"]


# --- plausible wrong programs don't fit ----------------------------------------------------

def test_push_toward_me_is_not_push_away():
    p = ref("c1_push_away")
    p["body"]["on_start"][0]["direction"] = "toward_caster"
    assert not fits("c1_push_away", p)


def test_bigger_is_not_lighter_and_smaller_is_not_a_giant():
    p = ref("c1_feather")
    p["body"]["on_start"][0]["factor"] = 2
    assert not fits("c1_feather", p)
    g = ref("c1_giant")
    g["body"]["on_hit"][0]["factor"] = 0.5
    assert not fits("c1_giant", g)


def test_making_someone_else_invisible_misses():
    p = ref("c1_illusion")
    p["body"] = {"type": "ray", "at": {"anchor": "wand_tip"}, "range": 20,
                 "on_hit": [{"effect": "apply_state", "target": {"select": "subject"}, "state": "invisible", "duration": 10}]}
    assert not fits("c1_illusion", p)


def test_an_aura_that_stays_behind_misses():
    p = ref("c2_healing_aura")
    del p["body"]["follows_anchor"]
    assert not fits("c2_healing_aura", p)


def test_healing_everyone_is_not_healing_allies():
    p = ref("c2_heal_allies")
    del p["body"]["on_every"]["do"][0]["target"]["filter"]
    s = score(p, CHECKLISTS["c2_heal_allies"])
    assert not s.fits and "heals_enemies" in s.violated


def test_a_poison_cloud_that_also_hurts_me_misses():
    p = ref("c2_poison_cloud")
    p["body"]["on_every"]["do"].append({"effect": "damage", "target": {"select": "occupants"}, "amount": 5})
    s = score(p, CHECKLISTS["c2_poison_cloud"])
    assert "hurts_me" in s.violated


def test_rain_that_only_wets_misses_putting_out_fire():
    p = ref("c2_rainfall")
    p["body"]["on_every"]["do"].pop()
    assert score(p, CHECKLISTS["c2_rainfall"]).missed == ("puts_out_fire",)


def test_tendrils_that_pull_toward_me_miss():
    p = ref("c2_tendril")
    p["body"]["on_stop"]["do"][0]["direction"] = "toward_caster"
    s = score(p, CHECKLISTS["c2_tendril"])
    assert "pull_to_tendril" in s.missed and "pull_to_me" in s.violated


def test_an_explosive_that_goes_off_on_impact_misses():
    p = ref("c2_remote_explosive")
    p["body"]["on_hit"] = p["body"].pop("on_recast")
    assert not fits("c2_remote_explosive", p)


def test_a_dome_that_walls_me_in_misses():
    p = ref("c2_arcane_dome")
    p["body"]["blocks"].append("creatures")
    assert not fits("c2_arcane_dome", p)


def test_dynamite_that_explodes_on_impact_misses():
    p = ref("c3_dynamite")
    p["body"]["on_hit"] = p["body"].pop("on_expire")
    s = score(p, CHECKLISTS["c3_dynamite"])
    assert "delayed_explosion" in s.missed and "explodes_at_once" in s.violated


def test_on_after_and_on_expire_both_count_as_a_delay():
    p = ref("c3_dynamite")
    p["body"]["on_after"] = {"time": 2.5, "do": p["body"].pop("on_expire")}
    assert fits("c3_dynamite", p) and level_of(p) == 3


def test_revealing_at_once_is_not_after_a_delay():
    p = ref("c3_true_light")
    p["body"]["on_hit"] = p["body"].pop("on_after")["do"]
    assert not fits("c3_true_light", p)


def test_photons_that_dont_chase_miss():
    p = ref("c3_photon_star")
    del p["body"]["on_after"]["do"][0]["spawn"]["motion"]
    assert score(p, CHECKLISTS["c3_photon_star"]).missed == ("chase_enemies",)


def test_crushing_into_a_giant_misses():
    p = ref("c3_crush")
    p["body"]["on_hit"][1]["spawn"]["on_after"]["do"][1]["factor"] = 2
    assert not fits("c3_crush", p)


def test_spears_that_explode_miss():
    p = ref("c3_traitor_spears")
    spear = p["body"]["on_hit"][0]["spawn"]
    spear["on_hit"][0]["target"] = {"select": "area", "radius": 3}
    assert "area_damage" in score(p, CHECKLISTS["c3_traitor_spears"]).violated


def test_a_grenade_without_bouncing_children_misses_one_rule():
    p = ref("c3_bouncy_cluster_grenade")
    del p["body"]["on_after"]["do"][1]["spawn"]["bounce"]
    assert score(p, CHECKLISTS["c3_bouncy_cluster_grenade"]).missed == ("children_bounce",)


def test_a_mark_that_follows_me_is_no_recall():
    p = ref("c3_recall")
    p["body"]["follows_anchor"] = True
    assert not fits("c3_recall", p)


def test_throwing_at_once_is_not_on_recast():
    p = ref("c3_catch_this")
    orb = p["body"]["on_hit"].pop()["spawn"]
    p["body"]["on_hit"].append(orb["on_recast"][0])
    s = score(p, CHECKLISTS["c3_catch_this"])
    assert "push_on_recast" in s.missed and "push_early" in s.violated


def test_a_fire_trail_whose_zones_follow_me_misses():
    p = ref("c3_fire_trail")
    p["body"]["on_every"]["do"][0]["spawn"]["follows_anchor"] = True
    assert "trail" in score(p, CHECKLISTS["c3_fire_trail"]).missed


def test_teleporting_onto_the_enemy_is_not_behind_it():
    p = ref("c3_swift_dash")
    del p["body"]["at"]["offset"]
    s = score(p, CHECKLISTS["c3_swift_dash"])
    assert s.missed == ("teleport_behind",) and s.share == 0.75


def test_an_offset_either_way_counts_as_behind():
    p = ref("c3_swift_dash")
    p["body"]["at"]["offset"]["forward"] = 2
    assert fits("c3_swift_dash", p)


def test_pushing_at_once_is_not_a_moment_later():
    p = ref("c3_swift_dash")
    p["body"]["on_start"] += p["body"].pop("on_after")["do"]
    assert "delayed_push" in score(p, CHECKLISTS["c3_swift_dash"]).missed


# --- the scorer itself ---------------------------------------------------------------------

def test_bodies_walks_spawned_bodies_with_their_parent_event():
    found = bodies(ref("c3_fire_trail"))
    assert [(b.data["type"], b.depth, b.spawned_in) for b in found] == [("orb", 0, None), ("zone", 1, "on_every")]


def test_area_damage_around_me_counts_as_damaging_me_unless_filtered():
    p = {"name": "x", "style": {"element": "fire"},
         "body": {"type": "burst", "at": {"anchor": "caster"}, "shape": {"kind": "sphere", "radius": 3},
                  "on_start": [{"effect": "damage", "target": {"select": "occupants"}, "amount": 5}]}}
    hurts = CHECKLISTS["c1_push_away"]["must_not"][0]["match"]
    assert matches(p, hurts)
    p["body"]["on_start"][0]["target"]["filter"] = {"exclude_caster": True}
    assert not matches(p, hurts)


def test_a_broken_program_fits_nothing_and_does_not_crash():
    for c in CHECKLISTS.values():
        assert not score({"name": "x"}, c).fits or not c["must"]


def test_levels():
    assert level_of(ref("c1_disintegrate")) == 1
    assert level_of(ref("c2_tendril")) == 2       # a filter
    assert level_of(ref("c2_lantern")) == 2       # a lasting orb
    assert level_of(ref("c2_remote_explosive")) == 2  # a projectile that stays
    assert level_of(ref("c3_dynamite")) == 3      # on_expire of a timed body
    assert level_of(ref("c3_fire_trail")) == 3    # a spawn


# --- the widened checklists (O20), a sensitivity line ------------------------------------------

def test_widened_checklists_differ_in_three_rules_only_and_every_reference_still_fits():
    widened = load_checklists(CORPUS / "checklists-v1.1.jsonl")
    assert set(widened) == set(CHECKLISTS)
    changed = [(c, r["id"]) for c in CHECKLISTS for r, w in zip(CHECKLISTS[c]["must"], widened[c]["must"]) if r != w]
    assert sorted(changed) == [("c1_push_away", "push_away"), ("c2_rainfall", "wet"), ("c3_true_light", "delayed_reveal")]
    assert all(CHECKLISTS[c]["must_not"] == widened[c]["must_not"] for c in CHECKLISTS)
    assert all(score(ref(c), widened[c]).fits for c in widened)


def test_a_zone_pushing_whoever_enters_fits_only_the_widened_rule():
    p = {"name": "x", "style": {"element": "wind"},
         "body": {"type": "zone", "at": {"anchor": "caster"}, "shape": {"kind": "disc", "radius": 6}, "duration": 3,
                  "on_enter": {"do": [{"effect": "impulse", "target": {"select": "subject"}, "direction": "away_from_caster", "strength": 10}]}}}
    widened = load_checklists(CORPUS / "checklists-v1.1.jsonl")
    assert not fits("c1_push_away", p) and score(p, widened["c1_push_away"]).fits
