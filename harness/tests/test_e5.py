from collections import Counter

from harness import e5


def corpus():
    import json
    return [json.loads(line) for line in e5.CORPUS.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_draw_is_fixed_and_mixes_the_levels():
    chosen = e5.draw(corpus())
    assert Counter(d["level"] for d in chosen) == {1: 3, 2: 3, 3: 4}
    assert [d["id"] for d in chosen] == [d["id"] for d in e5.draw(corpus())]


def test_the_file_the_game_reads_matches_the_draw():
    rows = [line.split("\t") for line in e5.OUT.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    by_id = {d["id"]: d for d in corpus()}
    assert [r[0] for r in rows] == [d["id"] for d in e5.draw(corpus())]
    for spell_id, level, text in rows:
        assert int(level) == by_id[spell_id]["level"]
        assert text == by_id[spell_id]["description"]  # the same words E1 sent, so seeds are comparable


# --- the analysis of a run (a small synthetic run folder) ---------------------------------------------

import math

from harness import analysis

MODEL = "gemma-3-4b-it-Q4_K_M"
SPEED = {30: 40.0, 60: 9.0, 0: 4.0}  # tokens per second per cap


def _session(folder, label, kind, start, end, local):
    rows = [("label", label), ("kind", kind), ("measure_start_local", local), ("measure_start_s", start),
            ("end_s", end), ("end_reason", "baseline done" if kind == "idle" else "all spells done")]
    (folder / f"{label}-session.csv").write_text("key,value\n" + "".join(f'{k},"{v}"\n' for k, v in rows), encoding="utf-8")


def _frames(folder, label, start, end, ms):
    lines, t = ["t_s,frame_ms"], start
    while t < end:
        t += ms / 1000
        lines.append(f"{t:.4f},{ms:.3f}")
    (folder / f"{label}-frames.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_run(folder, shared=(636, 636)):
    header = ("label,description_id,level,repetition,seed,build_start_s,build_end_s,before_start_s,local_time,model,server_build,"
              "description,verdict,total_s,first_bytes_s,output_tokens,tokens_per_s,prompt_tokens,cached_tokens,finish,frame_cap,"
              "window_x,window_y,renders,frames,fps,p50_ms,p95_ms,p99_ms,max_ms,slow_frames,before_frames,before_fps,before_p50_ms,"
              "before_p95_ms,before_p99_ms,before_max_ms,before_slow_frames,output")
    t0 = 1000.0
    for i, cap in enumerate((30, 60, 0)):
        name = f"cap{cap}" if cap else "capnone"
        frame_ms = 1000 / cap if cap else 14.0
        _session(folder, f"game__{name}__idle", "idle", t0, t0 + 10, f"2026-12-12 00:0{i}:00.000")
        _frames(folder, f"game__{name}__idle", t0, t0 + 10, frame_ms)
        label = f"{MODEL}__{name}__spells"
        rows, t = [], t0 + 20
        for d, level in (("c1_a", 1), ("c2_b", 2), ("c3_c", 3)):
            for rep in range(3):
                total = 100 / SPEED[cap]
                rows.append(f'{label},{d},{level},{rep},{42 + rep},{t},{t + total},{t - 5},x,{MODEL},b,"words, with a comma",valid,'
                            f'{total},0.1,100,{SPEED[cap]},10,3200,stop,{cap},1920,1080,1,1,1,1,1,1,1,0,1,1,1,1,1,1,0,'
                            f'"{{""spell"": ""{d}""}}"')
                t += total + 10
        (folder / f"{label}-spells.csv").write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
        _session(folder, label, "spells", t0 + 20, t, f"2026-12-12 00:1{i}:00.000")
        _frames(folder, label, t0 + 15, t, frame_ms)
        t0 = t + 100
    lines = ["timestamp,llama_dedicated_mb,llama_shared_mb,game_dedicated_mb,game_shared_mb"]
    for minute in range(10, 20):
        for second in range(0, 60, 10):
            lines.append(f"2026-12-12 00:{minute}:{second:02d}.000,2900,{shared[minute % 2]},3200,190")
    (folder / "usage-x-shared.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "usage-x-gpu.csv").write_text("timestamp, memory.used [MiB], memory.total [MiB]\n2026/12/12 00:10:00.000, 6100, 12288\n", encoding="utf-8")


def test_load_run_reads_spells_baselines_and_memory(tmp_path):
    make_run(tmp_path)
    run = e5.load_run(tmp_path)
    assert len(run["spells"]) == 27 and {s["cap"] for s in run["spells"]} == {30, 60, 0}
    assert set(run["baselines"]) == {("game", 30), ("game", 60), ("game", 0)}
    spell = run["spells"][0]
    assert spell["output"] == '{"spell": "c1_a"}' and spell["building_ms"] and spell["before_ms"]
    assert run["memory"][MODEL]["llama_shared_max_mb"] == 636 and run["memory"][MODEL]["card_mb"] == 12288


def test_frame_figures():
    f = e5.frame_figures([1000 / 30] * 99 + [50.0])
    assert math.isclose(f["fps_median"], 30) and f["slow_share"] == 0.01


def test_thresholds_and_h5_on_a_run(tmp_path):
    make_run(tmp_path)
    run = e5.load_run(tmp_path)
    g = analysis.in_game(run, [])
    row = {(r["cap"], r["level"]): r for r in g["rows"]}
    assert row[(30, "all")]["T1_met"] and not row[(60, "all")]["T1_met"]  # 2.5 s against 11.1 s
    assert row[(60, 1)]["T2_met"] and "T2_met" not in row[(30, 1)]  # T2 only at cap 60
    assert g["same_across_caps"][MODEL] == {"spells": 9, "identical": 9}
    assert g["memory"][MODEL]["T5_met"] and not g["memory"][MODEL]["T5_literal_met"]
    assert not g["practical"]["Gemma 3 4B level 1"]["practical_without_T4"]  # T1 fails at cap 60
    h5 = analysis.h5_tests(run)["H5 Gemma 3 4B"]
    assert h5["direction_ok"] and h5["descriptions"] == 3


def test_growing_shared_memory_fails_t5(tmp_path):
    make_run(tmp_path, shared=(636, 900))
    g = analysis.in_game(e5.load_run(tmp_path), [])
    assert not g["memory"][MODEL]["T5_met"]
