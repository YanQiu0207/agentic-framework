"""Sample properties or exhaust a trusted finite state machine and its mutants."""

from __future__ import annotations

import argparse
from collections import deque
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import random
import runpy
import subprocess
import sys


def _violated(checks, state):
    for name, predicate in checks.items():
        result = predicate(state)
        if type(result) is not bool:
            raise TypeError(f"{name} must return bool")
        if not result:
            return name
    return None


def _failure(name, trace):
    return {"verdict": "FAIL", "counterexample": {"invariant": name, "actions": trace}}


def _sample(args, model, checks):
    rng = random.Random(args.seed)
    for _ in range(args.samples):
        state = model["INITIAL"]
        trace = []
        for _ in range(args.steps):
            action = rng.choice(model["ACTIONS"])
            trace.append(action)
            state = model["step"](state, action)
            violation = _violated(checks, state)
            if violation:
                return _failure(violation, trace)
    return {"verdict": "SAMPLED", "transitions": args.samples * args.steps}


def _explore(args, model, checks, mutant):
    """Check the reachable closure, storing one shortest predecessor per state."""
    initial = model["INITIAL"]
    baseline = model["step"]
    step = baseline if mutant is None else model["MUTANTS"][mutant]
    parents = {initial: None}
    pending = deque([initial])
    transitions = 0
    changed = False
    while pending:
        source = pending.popleft()
        for action in model["ACTIONS"]:
            target = step(source, action)
            transitions += 1
            if mutant is not None and not changed:
                changed = target != baseline(source, action)
            if target in parents:
                continue
            violation = _violated(checks, target)
            if violation:
                trace = [action]
                while parents[source] is not None:
                    source, previous = parents[source]
                    trace.append(previous)
                return _failure(violation, trace[::-1])
            if len(parents) >= args.max_states:
                return {"verdict": "UNKNOWN", "reason": "state limit reached"}
            parents[target] = (source, action)
            pending.append(target)
    if mutant is not None and not changed:
        return {"verdict": "INVALID", "reason": "no reachable change"}
    return {"verdict": "PASS", "states": len(parents), "transitions": transitions}


def _load_and_check(args, mutant):
    path = args.trusted_model.resolve(strict=True)
    if path.suffix != ".py" or not path.is_file():
        raise ValueError("--trusted-model requires a Python file")
    model = runpy.run_path(str(path))
    actions = model["ACTIONS"]
    if not isinstance(actions, (list, tuple)) or not actions or not all(
        isinstance(action, str) and action for action in actions
    ):
        raise ValueError("ACTIONS must be a non-empty sequence of action names")
    available = model["INVARIANTS"]
    names = args.invariant or list(available)
    if not names or not all(isinstance(n, str) and n for n in names):
        raise ValueError("at least one named invariant is required")
    checks = {n: available[n] for n in names}
    violation = _violated(checks, model["INITIAL"])
    if violation:
        result = _failure(violation, [])
    elif args.mode == "sample":
        result = _sample(args, model, checks)
    else:
        result = _explore(args, model, checks, mutant)
    result["invariants"] = list(checks)
    if args.mode == "mutate" and mutant is None and result["verdict"] == "PASS":
        variants = model.get("MUTANTS")
        if not isinstance(variants, dict) or not variants or not all(
            isinstance(name, str) and name for name in variants
        ):
            raise ValueError("mutate requires named MUTANTS")
        result["variants"] = list(variants)
    return result


def _run(args, mutant=None):
    # Re-import from a clean interpreter for each variant; never rewrite sources.
    try:
        child = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", __file__, "--worker", *sys.argv[1:]],
            input=json.dumps(mutant), capture_output=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired:
        return {"verdict": "UNKNOWN", "reason": "timeout"}
    if child.returncode:
        return {"verdict": "UNKNOWN", "reason": f"worker exited {child.returncode}"}
    try:
        return json.loads(child.stdout)
    except json.JSONDecodeError:
        return {"verdict": "UNKNOWN", "reason": "invalid worker response"}


def _mutate(args):
    baseline = _run(args)
    rows = {}
    result = {"baseline": baseline, "mutants": rows, "verdict": baseline["verdict"]}
    if baseline["verdict"] != "PASS":
        return result
    for name in baseline.pop("variants"):
        row = _run(args, name)
        if row["verdict"] == "FAIL":
            row["verdict"] = "KILLED"
        elif row["verdict"] == "PASS":
            row["verdict"] = "SURVIVED"
            result["verdict"] = "FAIL"
        elif result["verdict"] != "FAIL":
            result["verdict"] = "UNKNOWN"
        rows[name] = row
    return result


def _positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trusted-model", type=Path, required=True,
                        help="audited Python model; the worker is NOT a sandbox")
    parser.add_argument("mode", choices=("sample", "explore", "mutate"))
    parser.add_argument("--invariant", action="append", help="select a check; default: all")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--samples", type=_positive, default=100)
    parser.add_argument("--steps", type=_positive, default=20)
    parser.add_argument("--max-states", type=_positive, default=10000)
    parser.add_argument("--timeout", type=_positive, default=30, help="seconds per worker")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        mutant = json.load(sys.stdin)
        try:
            with redirect_stdout(sys.stderr):
                report = _load_and_check(args, mutant)
        except (Exception, SystemExit) as error:
            report = {"verdict": "UNKNOWN" if mutant is None else "INVALID",
                      "reason": f"{type(error).__name__}: {error}"}
        print(json.dumps(report))
        return 0
    report = _mutate(args) if args.mode == "mutate" else _run(args)
    if args.mode == "sample":
        report.update(seed=args.seed, samples=args.samples, steps=args.steps)
    else:
        report["max_states"] = args.max_states
    print(json.dumps({"mode": args.mode, **report}, ensure_ascii=False, indent=4))
    return {"PASS": 0, "SAMPLED": 0, "FAIL": 1, "UNKNOWN": 2}[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
