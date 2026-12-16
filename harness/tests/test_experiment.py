"""The experiment runner: cells from the matrix, resume, retries, giving up, monitoring."""

import json
from pathlib import Path

from harness import experiment
from harness.backends.base import Completion
from harness.experiment import Cell, Monitor, cells_of, done_calls, load_matrix, run_cell

ROOT = Path(__file__).resolve().parents[2]
VALID = json.dumps(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")), separators=(",", ":"))
DESCRIPTIONS = [{"id": "a", "level": 1, "description": "Freeze it."}, {"id": "b", "level": 2, "description": "Burn them."}]


class Backend:
    """Answers valid programs; fails on the calls listed in `fail_on` (counted from 1)."""
    name = "fake"
    uses_grammar = True

    def __init__(self, fail_on=(), answer=VALID):
        self.calls = 0
        self.fail_on = set(fail_on)
        self.answer = answer

    def info(self):
        return {"model_file": "fake.gguf", "model_sha256": None, "quantisation": None, "context_size": 8192, "server_build": "x"}

    def generate(self, messages, schema, sampling, grammar=None, thinking=False):
        self.calls += 1
        if self.calls in self.fail_on:
            raise ConnectionError("server gone")
        return Completion(self.answer, "stop", 0.1, 1.0, 20, 2000, 50, 40.0, 5.0)


def cell(reps=3):
    return Cell("E1", "fake.gguf", "constrained", 0.7, reps)


def test_the_matrix_gives_the_planned_cells():
    matrix = load_matrix()
    assert len(cells_of(matrix, "E1")) == 10  # 5 models x 2 modes
    assert len(cells_of(matrix, "E2")) == 6   # 3 models x 2 temperatures
    assert all(c.thinking for c in cells_of(matrix, "E3"))
    assert [c.model for c in cells_of(matrix, "E4")] == ["gpt-6.2-sol", "gemini-4-neon"]
    # O24: the hosted models reason, so they get 4096 tokens; everything else keeps its limit
    assert {c.sampling()["max_tokens"] for c in cells_of(matrix, "E4")} == {4096}
    assert {c.sampling()["max_tokens"] for c in cells_of(matrix, "E1")} == {1024}
    assert all(c.api["request"]["reasoning"] == {"effort": "low"} for c in cells_of(matrix, "E4"))
    ids = [c.id for name in matrix["experiments"] for c in cells_of(matrix, name)]
    assert len(ids) == len(set(ids))


def test_a_cell_writes_every_call_and_a_second_session_does_nothing(tmp_path):
    monitor = Monitor(tmp_path, total=6)
    backend = Backend()
    assert run_cell(cell(), DESCRIPTIONS, lambda c: backend, monitor, tmp_path, 42)
    assert backend.calls == 6
    records = [json.loads(line) for line in cell().path(tmp_path).read_text(encoding="utf-8").splitlines()]
    assert [(r["description_id"], r["repetition"], r["sampling"]["seed"]) for r in records][:3] == [("a", 0, 42), ("a", 1, 43), ("a", 2, 44)]
    status = json.loads((tmp_path / "status.json").read_text(encoding="utf-8"))
    assert status["calls_done"] == 6

    again = Backend()
    assert run_cell(cell(), DESCRIPTIONS, lambda c: again, Monitor(tmp_path, total=0), tmp_path, 42)
    assert again.calls == 0


def test_resume_skips_done_calls_and_ignores_a_cut_off_line(tmp_path):
    path = cell().path(tmp_path)
    path.parent.mkdir(parents=True)
    run_cell(cell(reps=1), DESCRIPTIONS[:1], lambda c: Backend(), Monitor(tmp_path, 1), tmp_path, 42)  # writes a, rep 0
    with path.open("a", encoding="utf-8") as out:
        out.write('{"description_id": "b", "repe')  # the process died mid-line
    assert done_calls(path) == {("a", 0)}
    backend = Backend()
    run_cell(cell(), DESCRIPTIONS, lambda c: backend, Monitor(tmp_path, 5), tmp_path, 42)
    assert backend.calls == 5
    assert done_calls(path) == {(d, r) for d in "ab" for r in range(3)}


def test_a_failed_call_is_retried_and_logged(tmp_path):
    backend = Backend(fail_on={2})
    monitor = Monitor(tmp_path, total=6)
    assert run_cell(cell(), DESCRIPTIONS, lambda c: backend, monitor, tmp_path, 42)
    assert backend.calls == 7  # one extra attempt
    assert len(done_calls(cell().path(tmp_path))) == 6
    errors = (tmp_path / "errors.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(errors) == 1 and "server gone" in errors[0]


def test_a_cell_is_given_up_after_failed_calls_in_a_row(tmp_path):
    backend = Backend(fail_on=set(range(1, 100)))
    monitor = Monitor(tmp_path, total=6)
    assert not run_cell(cell(reps=10), DESCRIPTIONS, lambda c: backend, monitor, tmp_path, 42)
    assert monitor.given_up == [cell(reps=10).id]
    assert backend.calls == experiment.GIVE_UP_AFTER * (1 + experiment.RETRIES)
    assert "given up" in (tmp_path / "runner.log").read_text(encoding="utf-8")


def test_a_dead_server_is_restarted_and_the_call_goes_on(tmp_path):
    broken = Backend(fail_on={1, 2, 3, 4, 5})
    fixed = Backend()
    restarts = []
    run_cell(cell(reps=1), DESCRIPTIONS[:1], lambda c: broken, Monitor(tmp_path, 1), tmp_path, 42,
             restart_server=lambda c: restarts.append(c) or fixed)
    assert restarts and fixed.calls == 1
    assert len(done_calls(cell(reps=1).path(tmp_path))) == 1


def test_a_warning_when_nothing_parses(tmp_path):
    monitor = Monitor(tmp_path, total=20)
    run_cell(cell(reps=10), DESCRIPTIONS, lambda c: Backend(answer="Sure! Here is your spell"), monitor, tmp_path, 42)
    assert monitor.warnings and "parsed" in monitor.warnings[0]


def test_a_server_that_wont_start_skips_its_cells_once(tmp_path, monkeypatch):
    starts = []

    class NoServer:
        def __init__(self, matrix, model, thinking, log_path):
            self.model = model

        def start(self):
            starts.append(self.model)
            raise RuntimeError("llama-server exited with code 1 while loading")

        def stop(self):
            pass

    descriptions = tmp_path / "d.jsonl"
    descriptions.write_text("\n".join(json.dumps(d) for d in DESCRIPTIONS), encoding="utf-8")
    monkeypatch.setattr(experiment, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(experiment, "Server", NoServer)
    monkeypatch.setattr(experiment, "environment", lambda m, d: {"commit": "x", "tree_clean": True, "prereg_tag": True})
    code = experiment.run_experiments(["E1"], experiment.MATRIX, descriptions, smoke=False, use_server=True)
    assert code == 1
    assert len(starts) == 5  # one try per model, not one per cell
    status = json.loads((tmp_path / "runs" / "trial" / "status.json").read_text(encoding="utf-8"))  # not the corpus: a trial
    assert len(status["cells_given_up"]) == 10


def test_other_descriptions_go_to_a_trial_folder_and_a_changed_corpus_is_flagged(tmp_path, monkeypatch):
    descriptions = tmp_path / "d.jsonl"
    descriptions.write_text(json.dumps(DESCRIPTIONS[0]), encoding="utf-8")
    monkeypatch.setattr(experiment, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(experiment, "LlamaServerBackend", lambda *a: Backend())
    env = {"commit": "x", "tree_clean": True, "prereg_tag": True, "descriptions_sha256": "one", "matrix_sha256": "m"}
    monkeypatch.setattr(experiment, "environment", lambda m, d: dict(env))
    assert experiment.run_experiments(["E1-rerun"], experiment.MATRIX, descriptions, smoke=False, use_server=False) == 0
    assert (tmp_path / "runs" / "trial" / "E1-rerun").is_dir()
    assert not (tmp_path / "runs" / "E1-rerun").exists()

    env["descriptions_sha256"] = "two"
    experiment.run_experiments(["E1-rerun"], experiment.MATRIX, descriptions, smoke=False, use_server=False)
    status = json.loads((tmp_path / "runs" / "trial" / "status.json").read_text(encoding="utf-8"))
    assert any("descriptions changed" in w for w in status["warnings"])
