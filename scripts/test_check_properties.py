"""Exercise the model boundary through the CLI, not precomputed verdicts."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts/check_properties.py"
EXAMPLE = ROOT / "evaluation/properties/workflow.py"

COUNTER = """\
INITIAL = 0
ACTIONS = ["add", "double"]
INVARIANTS = {"limit": lambda count: count < 4}

def step(count, action):
    return count + 1 if action == 'add' else 2 * count
"""


def run(path, mode, *options, code=0):
    result = subprocess.run(
        [sys.executable, str(CHECK), "--trusted-model", str(path), mode, *options],
        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=30,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == code, (result.stdout, result.stderr)
    return json.loads(result.stdout)


def model(tmp_path, source):
    path = tmp_path / "模型.py"
    path.write_text(source, encoding="utf-8")
    return path


def test_breadth_first_finds_shortest_replay(tmp_path):
    report = run(model(tmp_path, COUNTER), "explore", code=1)
    assert report["verdict"] == "FAIL"
    assert report["counterexample"] == {
        "invariant": "limit", "actions": ["add", "add", "double"],
    }


def test_sample_seed_and_trace_reproduce_failure(tmp_path):
    path = model(tmp_path, COUNTER)
    a = run(path, "sample", "--seed", "9", code=1)
    assert a == run(path, "sample", "--seed", "9", code=1)
    count = 0
    for action in a["counterexample"]["actions"]:
        count = count + 1 if action == "add" else count * 2
    assert count >= 4
    assert run(path, "sample", "--steps", "1")["verdict"] == "SAMPLED"


def test_exploration_never_passes_an_incomplete_search(tmp_path):
    path = model(tmp_path, COUNTER)
    report = run(path, "explore", "--max-states", "2", code=2)
    assert report["verdict"] == "UNKNOWN"
    assert run(path, "explore", "--invariant", "absent", code=2)["verdict"] == "UNKNOWN"


@pytest.mark.parametrize("fault", [
    "INVARIANTS = {}", "ACTIONS = []", "raise SystemExit(0)", "INVARIANTS = {'broken': lambda n: None}",
    "def step(n, a): raise RuntimeError('failed')",
])
def test_no_valid_check_cannot_pass(tmp_path, fault):
    result = run(model(tmp_path, COUNTER + fault), "explore", code=2)
    assert result["verdict"] == "UNKNOWN"


def test_initial_violation_has_empty_trace_and_selection_is_explicit(tmp_path):
    path = model(tmp_path, COUNTER + """
INVARIANTS = {"starts_at_one": lambda n: n == 1, "positive": lambda n: n >= 0}
""")
    assert run(path, "explore", code=1)["counterexample"]["actions"] == []
    selected = run(path, "sample", "--steps", "1", "--invariant", "positive")
    assert selected["verdict"] == "SAMPLED"
    assert selected["invariants"] == ["positive"]


def test_mutation_requires_a_clean_baseline(tmp_path):
    path = model(tmp_path, COUNTER + "MUTANTS = {'bad': step}")
    result = run(path, "mutate", code=1)
    assert result["baseline"]["verdict"] == "FAIL"
    assert result["mutants"] == {}


def test_mutant_classification_and_source_preservation(tmp_path):
    path = model(tmp_path, COUNTER + """
def step(n, a): return 0
MUTANTS = {
    "same": step,
    "wrong": lambda n, a: 7,
    "different": lambda n, a: 1,
    "broken": lambda n, a: 1 / 0,
    "too_many": lambda n, a: n + 1,
}
""")
    before = path.read_bytes()
    result = run(path, "mutate", "--max-states", "2", code=1)
    assert path.read_bytes() == before
    assert {k: v["verdict"] for k, v in result["mutants"].items()} == {
        "same": "INVALID", "wrong": "KILLED", "different": "SURVIVED",
        "broken": "INVALID", "too_many": "UNKNOWN",
    }
    assert result["mutants"]["wrong"]["counterexample"]["actions"] == ["add"]


def test_nontermination_does_not_count_as_a_kill(tmp_path):
    path = model(tmp_path, COUNTER + """
def step(n, a): return 0
def spin(n, a):
    while True: pass
MUTANTS = {"hang": spin}
""")
    report = run(path, "mutate", "--timeout", "2", code=2)
    assert report["mutants"]["hang"]["verdict"] == "UNKNOWN"


def test_real_workflow_finite_product_and_injected_defects():
    result = run(EXAMPLE, "mutate")
    assert result["baseline"]["verdict"] == "PASS"
    assert result["baseline"]["states"] > 1
    assert result["baseline"]["transitions"] == 5 * result["baseline"]["states"]
    assert len(result["mutants"]) == 2
    assert all(m["verdict"] == "KILLED" for m in result["mutants"].values())
    assert {tuple(m["counterexample"]["actions"]) for m in result["mutants"].values()} == {
        ("start", "quality_passed"), ("start", "failure", "failure", "failure"),
    }
