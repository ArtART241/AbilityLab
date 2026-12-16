"""Runs the experiments of experiments/matrix.json unattended, with monitoring and resume.

    python -m harness.experiment plan E1 E2          what would run, how many calls, what is done already
    python -m harness.experiment run E1 E2           run them (starts and stops llama-server per model)
    python -m harness.experiment run E1 --smoke      one description, one repetition per cell, into runs/smoke/
    python -m harness.experiment status              where a run stands, from experiments/runs/status.json

Every call is one JSONL line (harness.run's record), written and flushed right away, into
experiments/runs/<experiment>/<cell>.jsonl. A cell is one model x mode x temperature. Run the same
command again after a crash or Ctrl+C and it picks up where it stopped: calls already in the file
are skipped, a call that was cut off is done again.

Monitoring, for nights nobody watches:
- experiments/runs/status.json, rewritten after every call: experiment, cell, progress, failures,
  the last error, an estimated end.
- experiments/runs/runner.log: one line per event (server start and stop, errors, retries, a short
  summary per finished cell).
- experiments/runs/errors.jsonl: every failed call with its error.
- experiments/runs/<experiment>/server-<model>.log: llama-server's own output.
- experiments/runs/<experiment>/environment.json: commit, whether the tree was clean, the prereg tag,
  GPU and driver, hashes of the corpus and the matrix, once per session.

When a call fails, the runner checks the server, restarts it if it died (up to 3 times per model),
and tries the call twice more. After 5 failed calls in a row a cell is given up for this session and
the next one starts; the status and the log say so, and the next session tries it again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import requests

from harness.backends.llama_server import LlamaServerBackend
from harness.backends.openai_api import OpenAiApiBackend
from harness.run import FREE, CONSTRAINED, THINKING_MAX_TOKENS, load_descriptions, run_one
from harness.sampling import DEFAULT_SAMPLING

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "experiments" / "matrix.json"
RUNS = ROOT / "experiments" / "runs"

RETRIES = 2                # a failed call is tried this many more times
GIVE_UP_AFTER = 5          # failed calls in a row before a cell is given up for this session
SERVER_RESTARTS = 3        # per model and session
SERVER_START_TIMEOUT_S = 360
WARN_AFTER = 10            # calls into a cell: warn if none of them parsed as JSON


@dataclass(frozen=True)
class Cell:
    experiment: str
    model: str             # a file in models/, or an API entry's name
    mode: str
    temperature: float
    reps: int
    thinking: bool = False
    api: dict | None = None  # url, model, key_env, request, max_tokens for a hosted model

    @property
    def id(self) -> str:
        stem = self.model.removesuffix(".gguf")
        return f"{self.experiment}__{stem}__{self.mode}__t{self.temperature:g}" + ("__thinking" if self.thinking else "")

    def path(self, runs: Path) -> Path:
        return runs / self.experiment / f"{self.id}.jsonl"

    @property
    def server_key(self) -> tuple | None:
        """Cells with the same key share one llama-server; None for hosted models."""
        return None if self.api else (self.model, self.thinking)

    def sampling(self) -> dict:
        max_tokens = THINKING_MAX_TOKENS if self.thinking else DEFAULT_SAMPLING["max_tokens"]
        # O24: a hosted model that always reasons gets its own limit, since the reasoning counts against it
        max_tokens = (self.api or {}).get("max_tokens") or max_tokens
        return {"temperature": self.temperature, "top_p": DEFAULT_SAMPLING["top_p"], "max_tokens": max_tokens}


def load_matrix(path: Path = MATRIX) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cells_of(matrix: dict, experiment: str) -> list[Cell]:
    spec = matrix["experiments"][experiment]
    thinking = bool(spec.get("thinking"))
    cells = []
    for model in spec.get("models", []):
        for mode in spec["modes"]:
            for temperature in spec["temperatures"]:
                cells.append(Cell(experiment, model, mode, float(temperature), spec["reps"], thinking))
    for api in spec.get("api", []):
        for mode in spec["modes"]:
            for temperature in spec["temperatures"]:
                cells.append(Cell(experiment, api["name"], mode, float(temperature), spec["reps"], thinking, api))
    return cells


def done_calls(path: Path) -> set[tuple[str, int]]:
    """(description id, repetition) of every call already in a cell's file; a cut-off last line is ignored."""
    done = set()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            done.add((record["description_id"], record["repetition"]))
    return done


def cut_off_unfinished_line(path: Path) -> None:
    """A process that died while writing leaves half a line; drop it so the next record starts on its own line."""
    if not path.is_file():
        return
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        path.write_bytes(data[: data.rfind(b"\n") + 1])


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- monitoring -------------------------------------------------------------------------------

@dataclass
class Monitor:
    runs: Path
    total: int
    started: float = field(default_factory=time.time)
    done: int = 0
    failed: int = 0
    durations: list = field(default_factory=list)
    given_up: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    last_error: str | None = None
    state: str = "running"
    where: dict = field(default_factory=dict)

    def log(self, message: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
        print(line, flush=True)
        with (self.runs / "runner.log").open("a", encoding="utf-8") as out:
            out.write(line + "\n")

    def error(self, cell: Cell | None, description_id: str | None, repetition: int | None, error: Exception) -> None:
        self.last_error = f"{type(error).__name__}: {error}"[:500]
        with (self.runs / "errors.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"), "cell": cell.id if cell else None,
                                  "description_id": description_id, "repetition": repetition, "error": self.last_error},
                                 ensure_ascii=False) + "\n")

    def write(self) -> None:
        remaining = self.total - self.done
        recent = self.durations[-20:]
        eta = (datetime.fromtimestamp(time.time() + remaining * statistics.median(recent)).isoformat(timespec="minutes")
               if recent and remaining > 0 else None)
        status = {
            "state": self.state,
            "updated": datetime.now().isoformat(timespec="seconds"),
            "started": datetime.fromtimestamp(self.started).isoformat(timespec="seconds"),
            **self.where,
            "calls_done": self.done,
            "calls_to_do": self.total,
            "calls_failed": self.failed,
            "estimated_end": eta,  # without server starts; a rough guide
            "cells_given_up": self.given_up,
            "warnings": self.warnings,
            "last_error": self.last_error,
        }
        temporary = self.runs / "status.json.tmp"
        temporary.write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.runs / "status.json")


# ---- llama-server -----------------------------------------------------------------------------

class Server:
    """One llama-server process for one model, with its output in a log file."""

    def __init__(self, matrix: dict, model: str, thinking: bool, log_path: Path):
        settings = matrix["server"]
        self.url = f"http://127.0.0.1:{settings['port']}"
        self.command = [str(ROOT / "third_party" / "llama.cpp" / settings["build"] / "llama-server.exe"),
                        "--model", str(ROOT / "models" / model), "--ctx-size", str(settings["context"]),
                        "--port", str(settings["port"]), "--reasoning", "on" if thinking else "off", *settings["args"]]
        self.log_path = log_path
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = self.log_path.open("a", encoding="utf-8")
        log.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} {' '.join(self.command)}\n")
        log.flush()
        self.process = subprocess.Popen(self.command, stdout=log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.time() + SERVER_START_TIMEOUT_S
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"llama-server exited with code {self.process.returncode} while loading; see {self.log_path.name}")
            if self.healthy():
                return
            time.sleep(2)
        self.stop()
        raise RuntimeError(f"llama-server wasn't ready after {SERVER_START_TIMEOUT_S} s; see {self.log_path.name}")

    def healthy(self) -> bool:
        try:
            return requests.get(f"{self.url}/health", timeout=3).status_code == 200
        except requests.RequestException:
            return False

    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None and self.healthy()

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
        time.sleep(3)  # let the GPU memory go before the next model loads


# ---- running ----------------------------------------------------------------------------------

def run_cell(cell: Cell, descriptions: list[dict], make_backend, monitor: Monitor, runs: Path, base_seed: int,
             restart_server=None) -> bool:
    """All calls of one cell that aren't in its file yet. False if the cell was given up."""
    path = cell.path(runs)
    path.parent.mkdir(parents=True, exist_ok=True)
    cut_off_unfinished_line(path)
    done = done_calls(path)
    todo = [(d, r) for d in descriptions for r in range(cell.reps) if (d["id"], r) not in done]
    if not todo:
        return True
    monitor.log(f"cell {cell.id}: {len(todo)} calls to do, {len(done)} already done")
    backend = make_backend(cell)
    in_a_row = 0
    parsed = 0
    attempted = 0
    with path.open("a", encoding="utf-8") as out:
        for description, repetition in todo:
            monitor.where = {"experiment": cell.experiment, "cell": cell.id,
                             "cell_progress": f"{len(done_calls(path))}/{len(descriptions) * cell.reps}",
                             "description": description["id"], "repetition": repetition}
            monitor.write()
            sampling = {**cell.sampling(), "seed": base_seed + repetition}
            record = None
            for attempt in range(1 + RETRIES):
                try:
                    record = run_one(backend, description, cell.mode, repetition, sampling, cell.id, "reject", cell.thinking)
                    break
                except Exception as error:  # a failed call must not end the night
                    monitor.error(cell, description["id"], repetition, error)
                    monitor.log(f"  {description['id']} rep {repetition}: attempt {attempt + 1} failed: {monitor.last_error}")
                    if restart_server is not None:
                        backend = restart_server(cell) or backend
            if record is None:
                monitor.failed += 1
                in_a_row += 1
                if in_a_row >= GIVE_UP_AFTER:
                    monitor.given_up.append(cell.id)
                    monitor.log(f"cell {cell.id}: given up after {GIVE_UP_AFTER} failed calls in a row; the next session tries again")
                    monitor.write()
                    return False
                continue
            in_a_row = 0
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            monitor.done += 1
            monitor.durations.append(record["total_s"])
            attempted += 1
            parsed += bool(record["validity"]["levels"]["L0"])
            if attempted == WARN_AFTER and parsed == 0:
                warning = f"{cell.id}: none of the first {WARN_AFTER} outputs parsed as JSON; check the model and server"
                monitor.warnings.append(warning)
                monitor.log("WARNING " + warning)
            monitor.write()
    monitor.log(f"cell {cell.id}: done. {summary(path)}")
    return True


def summary(path: Path) -> str:
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if not records:
        return "no records"
    valid = sum(1 for r in records if r["validity"]["valid"]) / len(records)
    return f"{len(records)} calls, {valid:.0%} valid, median {statistics.median(r['total_s'] for r in records):.1f} s"


def environment(matrix_path: Path, descriptions_path: Path) -> dict:
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        except Exception:
            return None

    def gpu():
        try:
            return subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
                                  capture_output=True, text=True, timeout=20).stdout.strip()
        except Exception:
            return None

    return {
        "session_started": datetime.now().isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "tree_clean": git("status", "--porcelain") == "",
        "prereg_tag": git("tag", "--list", "prereg-v1") == "prereg-v1",
        "gpu": gpu(),
        "python": sys.version.split()[0],
        "matrix_sha256": sha256_of(matrix_path),
        "descriptions": str(descriptions_path.relative_to(ROOT)) if descriptions_path.is_relative_to(ROOT) else str(descriptions_path),
        "descriptions_sha256": sha256_of(descriptions_path),
    }


def run_experiments(names: list[str], matrix_path: Path, descriptions_path: Path | None, smoke: bool, use_server: bool) -> int:
    matrix = load_matrix(matrix_path)
    corpus = ROOT / matrix["descriptions"]
    trial = descriptions_path is not None and descriptions_path.resolve() != corpus.resolve()
    descriptions_path = descriptions_path or corpus
    descriptions = load_descriptions(descriptions_path)
    if not descriptions:
        print(f"no descriptions in {descriptions_path}", file=sys.stderr)
        return 2
    # other descriptions than the corpus never mix with the study's results
    runs = RUNS / "smoke" if smoke else RUNS / "trial" if trial else RUNS
    runs.mkdir(parents=True, exist_ok=True)

    cells = [cell for name in names for cell in cells_of(matrix, name)]
    if smoke:
        descriptions = descriptions[:1]
        cells = [Cell(c.experiment, c.model, c.mode, c.temperature, 1, c.thinking, c.api) for c in cells]
    unready = [c.id for c in cells if c.api and not (c.api.get("url") and c.api.get("model"))]
    if unready:
        print(f"hosted models without url or model in {matrix_path.name}: {', '.join(unready)}", file=sys.stderr)
        return 2

    total = sum(len(descriptions) * c.reps - len(done_calls(c.path(runs))) for c in cells)
    monitor = Monitor(runs, total)
    env = environment(matrix_path, descriptions_path)
    for name in names:
        env_path = runs / name / "environment.json"
        env_path.parent.mkdir(parents=True, exist_ok=True)
        sessions = json.loads(env_path.read_text(encoding="utf-8")) if env_path.is_file() else []
        changed = [key for key in ("descriptions_sha256", "matrix_sha256") if sessions and sessions[-1].get(key) != env[key]]
        if changed:
            warning = f"{name}: {' and '.join(k.split('_')[0] for k in changed)} changed since the last session; its results may mix two versions"
            monitor.warnings.append(warning)
            monitor.log("WARNING " + warning)
        env_path.write_text(json.dumps(sessions + [env], indent=2), encoding="utf-8")
    monitor.log(f"session: {' '.join(names)}{' (smoke)' if smoke else ''}, {total} calls to do, commit {str(env['commit'])[:7]}"
                f"{'' if env['tree_clean'] else ', uncommitted changes'}{'' if env['prereg_tag'] else ', no prereg-v1 tag yet'}")
    monitor.write()

    server: Server | None = None
    server_key = None
    failed_servers: set = set()
    restarts: dict = {}
    try:
        for cell in cells:
            if cell.api:
                make = lambda c: OpenAiApiBackend(c.api["url"], c.api["model"], c.api.get("key_env", "OPENAI_API_KEY"),
                                                  request=c.api.get("request") or {})
                run_cell(cell, descriptions, make, monitor, runs, matrix["base_seed"])
                continue
            if not use_server:
                run_cell(cell, descriptions, lambda c: LlamaServerBackend(), monitor, runs, matrix["base_seed"])
                continue
            if not (len(descriptions) * cell.reps - len(done_calls(cell.path(runs)))):
                continue
            if cell.server_key in failed_servers:
                monitor.given_up.append(cell.id)
                continue
            if server is None or server_key != cell.server_key:
                if server:
                    server.stop()
                    monitor.log(f"server stopped: {server_key[0]}")
                server_key = cell.server_key
                server = Server(matrix, cell.model, cell.thinking, runs / cell.experiment / f"server-{cell.model.removesuffix('.gguf')}.log")
                try:
                    server.start()
                    monitor.log(f"server ready: {cell.model}{' (reasoning on)' if cell.thinking else ''}")
                except RuntimeError as error:
                    monitor.error(cell, None, None, error)
                    monitor.log(f"server for {cell.model} didn't start: {error}; skipping its cells this session")
                    monitor.given_up.append(cell.id)
                    failed_servers.add(cell.server_key)
                    server = None
                    server_key = None
                    continue

            def restart(c, current=server):
                if current.alive():
                    return None
                count = restarts.get(c.model, 0)
                if count >= SERVER_RESTARTS:
                    return None
                restarts[c.model] = count + 1
                monitor.log(f"server for {c.model} is gone; restart {count + 1} of {SERVER_RESTARTS}")
                current.stop()
                try:
                    current.start()
                except RuntimeError as error:
                    monitor.error(c, None, None, error)
                    return None
                return LlamaServerBackend(current.url)

            run_cell(cell, descriptions, lambda c: LlamaServerBackend(server.url), monitor, runs, matrix["base_seed"], restart)
        monitor.state = "finished" + (" with cells given up" if monitor.given_up else "")
    except KeyboardInterrupt:
        monitor.state = "stopped by Ctrl+C; run the same command again to continue"
    finally:
        if server:
            server.stop()
        monitor.where = {}
        monitor.write()
        monitor.log(f"session ends: {monitor.state}. {monitor.done} calls done, {monitor.failed} failed")
    return 0 if not monitor.given_up else 1


def plan(names: list[str], matrix_path: Path, descriptions_path: Path | None) -> int:
    matrix = load_matrix(matrix_path)
    corpus = ROOT / matrix["descriptions"]
    runs = RUNS / "trial" if descriptions_path is not None and descriptions_path.resolve() != corpus.resolve() else RUNS
    descriptions_path = descriptions_path or corpus
    count = len(load_descriptions(descriptions_path)) if descriptions_path.is_file() else 0
    grand = 0
    for name in names:
        print(f"{name}: {matrix['experiments'][name].get('about', '')}")
        for cell in cells_of(matrix, name):
            calls = count * cell.reps
            done = len(done_calls(cell.path(runs)))
            ready = "" if not cell.api or (cell.api.get("url") and cell.api.get("model")) else "  (no url/model yet)"
            print(f"  {cell.id:<62} {done:>4}/{calls:<4}{ready}")
            grand += calls - done
    print(f"{count} descriptions in {descriptions_path.name}; {grand} calls to do")
    return 0


def status() -> int:
    path = RUNS / "status.json"
    if not path.is_file():
        print("no status yet: nothing has run")
        return 1
    print(path.read_text(encoding="utf-8"))
    log = RUNS / "runner.log"
    if log.is_file():
        print("\nlast lines of runner.log:")
        print("\n".join(log.read_text(encoding="utf-8").splitlines()[-10:]))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["plan", "run", "status"])
    parser.add_argument("experiments", nargs="*", help="names from the matrix, e.g. E1 E2; default: all")
    parser.add_argument("--matrix", type=Path, default=MATRIX)
    parser.add_argument("--descriptions", type=Path, default=None, help="instead of the matrix's corpus (for trying the runner)")
    parser.add_argument("--smoke", action="store_true", help="one description, one repetition per cell, into experiments/runs/smoke/")
    parser.add_argument("--no-server", action="store_true", help="use a llama-server that is already running instead of starting one")
    args = parser.parse_args(argv)

    if args.action == "status":
        return status()
    names = args.experiments or list(load_matrix(args.matrix)["experiments"])
    if args.action == "plan":
        return plan(names, args.matrix, args.descriptions)
    return run_experiments(names, args.matrix, args.descriptions, args.smoke, not args.no_server)


if __name__ == "__main__":
    sys.exit(main())
