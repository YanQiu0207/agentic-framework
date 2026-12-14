"""Exercise generated regression tests against subprocesses, not scoring helpers."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import benchmark_runner
import regression_replay


ROOT = Path(__file__).resolve().parents[1]
SCORER_ENTRY = '''
import json
import os
import subprocess
import sys
from pathlib import Path

repo = Path(os.environ["SCORER_ROOT"])
Path("answers.json").write_text(json.dumps(json.load(sys.stdin)), encoding="utf-8")
Path("meta.json").write_text("{}", encoding="utf-8")
Path("out").mkdir()
summary = Path("out/summary.json")
summary.write_text('{"verdict": "PASS"}', encoding="utf-8")
result = subprocess.run(
    [sys.executable, "-B", str(repo / "scripts/evaluation_runner.py"), "--repo-root", str(repo),
     "--observations", "answers.json", "--metadata", "meta.json", "--output-dir", "out"],
    capture_output=True, encoding="utf-8", timeout=8,
    env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
)
if result.returncode != 1 or "incomplete observations" not in result.stderr:
    raise RuntimeError("did not reach the missing-observations check")
print(json.dumps(json.loads(summary.read_text(encoding="utf-8"))["verdict"]))
'''


def write_fixture(root: Path) -> Path:
    """Synthetic tracking data; the scorer behavior exercised below is real."""
    task = root / "case-1"
    task.mkdir()
    case = {
        "schema_version": 1, "task_id": task.name, "route": "standard",
        "title": "缺题拒收", "risk_level": "low", "acceptance_criteria": ["旧报告失效"],
    }
    outcome = {
        "schema_version": 1, "task_id": task.name, "final_verdict": "accepted",
        "first_acceptance": False, "session_refs": [{"source": "demo", "session": "demo"}],
        "review": {"rounds": 1, "p0_count": 0, "p1_count": 0, "profile": "standard"},
        "follow_up": {
            "window_days": 7, "status": "reworked",
            "regressions": [{
                "kind": "fix-forward", "introduced_by": "a" * 40,
                "evidence": "simulated", "replay_file": "missing.json",
            }],
        },
    }
    replay = {"schema_version": 1, "stdin": [], "expected": "ERROR"}
    for name, data in (("case", case), ("outcome", outcome), ("missing", replay)):
        (task / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    return task


def run_generated(test: Path, entry: Path, repo: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(test)], cwd=test.parent,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
             "AEF_REPLAY_ENTRY": str(entry), "SCORER_ROOT": str(repo)},
        encoding="utf-8", capture_output=True, timeout=25,
    )


class ReplayTest(unittest.TestCase):
    def test_generated_unittest_checks_rejected_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = write_fixture(root)
            entry = root / "适配器.py"
            entry.write_text(SCORER_ENTRY, encoding="utf-8")
            args = ["--case-dir", str(task), "--replay-file", "missing.json",
                    "--output-dir", str(root / "generated")]
            self.assertEqual(0, regression_replay.main(args))
            test, = (root / "generated").glob("test_*.py")
            original = test.read_bytes()
            self.assertEqual(1, regression_replay.main(args))
            self.assertEqual(original, test.read_bytes())
            result = run_generated(test, entry)
            self.assertEqual(0, result.returncode, result.stderr)
            entry.write_text("import json; print(json.dumps('PASS'))", encoding="utf-8")
            self.assertNotEqual(0, run_generated(test, entry).returncode)

    def test_only_validated_data_can_be_compiled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = write_fixture(root)
            for name in ("../case-1/missing.json", "case.json", "other.json"):
                with self.assertRaises(benchmark_runner.BenchmarkError):
                    regression_replay.generate(task, name, root)
            for value in ("记录步骤", '{"schema_version":1,"stdin":[]}',
                          '{"schema_version":1,"stdin":[],"expected":0,"command":"x"}'):
                (task / "missing.json").write_text(value, encoding="utf-8")
                with self.assertRaises(benchmark_runner.BenchmarkError):
                    regression_replay.generate(task, "missing.json", root)
            self.assertEqual([], list(root.glob("test_*.py")))

    def test_adapter_timeout_and_inert_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = write_fixture(root)
            payload = "文本 '\"\\n); raise RuntimeError('not data')"
            (task / "missing.json").write_text(json.dumps({
                "schema_version": 1, "stdin": payload, "expected": payload,
            }), encoding="utf-8")
            test = regression_replay.generate(task, "missing.json", root, 1)
            entry = root / "echo.py"
            entry.write_text("import sys; print(sys.stdin.read())", encoding="utf-8")
            self.assertEqual(0, run_generated(test, entry).returncode)
            self.assertNotEqual(0, run_generated(test, Path("echo.py")).returncode)
            entry.write_text("import time; time.sleep(5)", encoding="utf-8")
            timeout = run_generated(test, entry)
            self.assertNotEqual(0, timeout.returncode)
            self.assertIn("TimeoutExpired", timeout.stderr)
