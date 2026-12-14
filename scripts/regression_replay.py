"""Generate a standalone unittest from a registered JSON input/output example."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Sequence

from benchmark_runner import BenchmarkError, _load_object, validate_case


# Input is a JSON literal, never Python, shell text, an entry point or a file name.
_TEST = '''
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CASE = json.loads(%r)


class RegisteredRegression(unittest.TestCase):
    def test_replay(self):
        entry = Path(os.environ.get("AEF_REPLAY_ENTRY", ""))
        if not entry.is_absolute() or not entry.is_file() or entry.suffix != ".py":
            self.fail("set AEF_REPLAY_ENTRY to an absolute trusted Python adapter path")
        with tempfile.TemporaryDirectory() as work:
            result = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", "-B", str(entry)],
                input=json.dumps(CASE["stdin"], ensure_ascii=False),
                cwd=work, env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                capture_output=True, encoding="utf-8", timeout=CASE["timeout_seconds"],
            )
        self.assertEqual(0, result.returncode, result.stderr[:400])
        actual = json.loads(result.stdout)
        self.assertEqual(
            json.dumps(CASE["expected"], sort_keys=True),
            json.dumps(actual, sort_keys=True, allow_nan=False),
            CASE["task_id"],
        )


if __name__ == "__main__":
    unittest.main()
'''


def generate(
    case_dir: Path, replay_file: str, output_dir: Path, timeout_seconds: int = 15,
) -> Path:
    """Recheck evidence and snapshot only declarative values. Never invoke the SUT."""
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 300:
        raise BenchmarkError("timeout must be 1..300 seconds")
    case = _load_object(case_dir / "case.json")
    outcome = _load_object(case_dir / "outcome.json")
    validate_case(case, outcome, case_dir)
    events = outcome["follow_up"].get("regressions", [])
    event = next((e for e in events if e["replay_file"] == replay_file), None)
    if event is None or not replay_file.endswith(".json"):
        raise BenchmarkError("select a registered JSON replay_file")
    path = case_dir / replay_file
    if path.resolve().parent != case_dir.resolve():
        raise BenchmarkError("replay file must stay in its case directory")
    replay = _load_object(path)
    if (set(replay) != {"schema_version", "stdin", "expected"}
            or type(replay["schema_version"]) is not int or replay["schema_version"] != 1):
        raise BenchmarkError("expected schema_version 1, stdin and expected only")
    try:
        data = json.dumps({
            **replay, "task_id": case["task_id"], "replay_file": replay_file,
            "introduced_by": event["introduced_by"], "timeout_seconds": timeout_seconds,
        }, sort_keys=True, allow_nan=False)
    except ValueError as error:
        raise BenchmarkError("invalid JSON value in replay") from error
    name = hashlib.sha256(data.encode("utf-8")).hexdigest()[:16]
    output_dir.mkdir(parents=True, exist_ok=True)
    test = output_dir / f"test_replay_{name}.py"
    with test.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_TEST.lstrip() % data)
    return test


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-dir", type=Path, required=True)
    parser.add_argument("--replay-file", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=int, default=15)
    args = parser.parse_args(argv)
    try:
        print(generate(args.case_dir, args.replay_file, args.output_dir, args.timeout_seconds))
        return 0
    except (OSError, BenchmarkError) as error:
        print(f"cannot generate regression: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
