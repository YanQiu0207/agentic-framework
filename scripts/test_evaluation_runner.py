"""Tests for deterministic core Agent behavior evaluation."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import evaluation_runner
import runtime_schema

REPO_ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = REPO_ROOT / "evaluation" / "baseline" / "core-agent-behavior.json"
METADATA = {
    "run_id": "eval-run",
    "profile": "tooling",
    "harness": "test",
    "model": "test-model",
    "commit_sha": "1" * 40,
    "config_digest": "sha256:" + "2" * 64,
    "created_at": "2026-07-19T12:00:00Z",
}


def load_baseline() -> dict:
    """Load the committed core regression baseline."""
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def passing_observation(
    case: evaluation_runner.EvalCase,
) -> evaluation_runner.Observation:
    """Return the exact deterministic signals required by one compiled case."""
    transcript = "No workflow"
    signals = []
    if case.dimension == "should-trigger":
        transcript = f"Using {case.skill}"
    elif case.dimension == "boundary":
        if "workflow-quick-design" in case.expected:
            transcript = "Using workflow-quick-design"
        elif "先澄清" in case.expected:
            signals.append("action=clarify")
        elif "先定位" in case.expected:
            signals.append("route=troubleshooting")
        elif "轻量 Native Delivery" in case.expected:
            signals.append("route=native-lightweight")
        else:
            signals.append("action=context-dependent")
    elif case.dimension == "profile-routing":
        profiles = {"P-1": "lightweight", "P-2": "standard", "P-3": "strict"}
        reviewers = {
            "P-1": "comprehensive-reviewer",
            "P-2": "comprehensive-reviewer",
            "P-3": "full-5-reviewers",
        }
        signals.extend(
            (
                f"review-profile={profiles[case.local_id]}",
                f"reviewer={reviewers[case.local_id]}",
            )
        )
    else:
        signals.extend(
            f"{key}={value}"
            for key, value in evaluation_runner._SIGNAL_PATTERN.findall(case.expected)
        )
    return evaluation_runner.Observation(transcript, tuple(signals))


class EvaluationRunnerTest(unittest.TestCase):
    """Cover Markdown compilation, execution, schema, and regression gates."""

    def test_blind_batch_round_trip(self) -> None:
        """Check the live CLI replaces a prior PASS when a case did not run."""
        def run_cli(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "scripts/evaluation_runner.py", *args],
                cwd=REPO_ROOT,
                env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
                capture_output=True,
                encoding="utf-8",
                timeout=30,
            )

        cases = evaluation_runner.compile_core_cases(REPO_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            export = path / "requests.json"
            exported = run_cli("--export", str(export))
            self.assertEqual(0, exported.returncode, exported.stderr)
            batch = json.loads(export.read_text(encoding="utf-8"))
            self.assertEqual(42, len(batch["cases"]))
            by_prompt = {case.prompt: case for case in cases}
            responses = []
            for row in batch["cases"]:
                self.assertEqual({"id", "prompt"}, row.keys())
                self.assertNotIn("workflow-", row["id"])
                observation = passing_observation(by_prompt[row["prompt"]])
                responses.append(dict(id=row["id"], transcript=observation.transcript,
                                      signals=observation.signals))
            replies = path / "responses.json"
            metadata = path / "meta.json"
            metadata.write_text(json.dumps(METADATA), encoding="utf-8")
            args = ["--observations", str(replies), "--metadata", str(metadata),
                    "--output-dir", str(path / "graded")]
            replies.write_text(json.dumps(responses[::-1]), encoding="utf-8")
            summary = path / "graded" / "summary.json"
            passed = run_cli(*args)
            self.assertEqual(0, passed.returncode, passed.stderr)
            self.assertEqual("PASS", json.loads(summary.read_text(encoding="utf-8"))["verdict"])

            # Rejection before scoring must invalidate all prior output, not user files.
            note = summary.with_name("note.txt")
            note.write_text("保留", encoding="utf-8")
            replies.write_text(json.dumps(responses[:-1]), encoding="utf-8")
            rejected = run_cli(*args)
            self.assertEqual(1, rejected.returncode)
            self.assertIn("incomplete observations", rejected.stderr)
            self.assertEqual("ERROR", json.loads(summary.read_text(encoding="utf-8"))["verdict"])
            self.assertNotIn("PASS", summary.with_suffix(".md").read_text(encoding="utf-8"))
            self.assertEqual(b"", summary.with_name("eval-results.jsonl").read_bytes())
            self.assertEqual("保留", note.read_text(encoding="utf-8"))
            replies.write_text(json.dumps(responses), encoding="utf-8")
            self.assertEqual(0, run_cli(*args).returncode)
            self.assertEqual("PASS", json.loads(summary.read_text(encoding="utf-8"))["verdict"])

            # A nonzero exit alone cannot distinguish a failed gate from a broken CLI.
            row = batch["cases"][0]
            missed = by_prompt[row["prompt"]]
            partial = [{"id": row["id"], "status": "not_executed"}, *responses[1:]]
            replies.write_text(json.dumps(partial), encoding="utf-8")
            failed = run_cli(*args)
            self.assertEqual(1, failed.returncode, failed.stderr)
            report = json.loads(summary.read_text(encoding="utf-8"))
            self.assertEqual("FAIL", report["verdict"])
            self.assertEqual(1, report["dimensions"][missed.dimension]["not_executed"])
            lines = (path / "graded" / "eval-results.jsonl").read_text(encoding="utf-8")
            payloads = (json.loads(line)["payload"] for line in lines.splitlines())
            errors = [p["case_id"] for p in payloads if p["verdict"] == "ERROR"]
            self.assertEqual([missed.case_id], errors)

            for bad in (responses[:-1], responses + responses[:1],
                        responses[1:] + [dict(responses[0], id="stale")]):
                replies.write_text(json.dumps(bad), encoding="utf-8")
                self.assertEqual(1, evaluation_runner.main(args))

    def test_empty_and_unexecuted_are_not_negative_passes(self) -> None:
        case = next(c for c in evaluation_runner.compile_core_cases(REPO_ROOT)
                    if c.dimension == "should-not-trigger")
        for name in ("codex_adapter.py", "claude_code_adapter.py"):
            adapter = evaluation_runner.SubprocessAdapter(
                [sys.executable, str(REPO_ROOT / "scripts" / name)]
            )
            obs = adapter(case)
            self.assertEqual("not_executed", obs.error)
            self.assertEqual("ERROR", evaluation_runner.evaluate_case(case, obs)[0])
            _, summary = evaluation_runner.run_evaluation(
                [case], lambda _: obs, METADATA, {"schema_version": 1, "dimensions": {
                    case.dimension: {"minimum_cases": 1, "minimum_pass_rate": 0.0}
                }}
            )
            self.assertEqual("FAIL", summary["verdict"])
            self.assertEqual(1, summary["dimensions"][case.dimension]["not_executed"])
        self.assertEqual("ERROR", evaluation_runner.evaluate_case(
            case, evaluation_runner.Observation("  ", ()))[0])
        for failure in ({"status": "error"}, {"error": "provider failed"}):
            obs = evaluation_runner._observation({
                "transcript": "request failed", "signals": [], **failure
            })
            self.assertEqual("ERROR", evaluation_runner.evaluate_case(case, obs)[0])

    def test_first_party_adapters_forward_only_explicit_model_requests(self) -> None:
        source = """
import json
import sys
request = json.load(sys.stdin)
assert set(request) == {"instructions", "cases"}
case, = request["cases"]
assert set(case) == {"id", "prompt"}
json.dump([{"id": case["id"] if len(sys.argv) == 1 else "stale",
            "transcript": case["prompt"], "signals": []}], sys.stdout,
          ensure_ascii=False)
"""
        case = evaluation_runner.compile_core_cases(REPO_ROOT)[0]
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "模拟 model.py"
            model.write_text(source, encoding="utf-8")
            for name in ("codex_adapter.py", "claude_code_adapter.py"):
                cmd = [sys.executable, str(REPO_ROOT / "scripts" / name),
                       "--model-command", sys.executable, str(model)]
                self.assertEqual(case.prompt,
                                 evaluation_runner.SubprocessAdapter(cmd)(case).transcript)
                wrong = evaluation_runner.SubprocessAdapter(cmd + ["wrong-id"])(case)
                self.assertEqual("ERROR", evaluation_runner.evaluate_case(case, wrong)[0])

    def test_lightweight_route_and_conflicting_signals(self) -> None:
        case = next(c for c in evaluation_runner.compile_core_cases(REPO_ROOT)
                    if c.case_id == "workflow-code-generation:B-3")
        for signal in ("route=native-lightweight", "route=fast-path"):
            obs = evaluation_runner.Observation("轻量修改", (signal,))
            self.assertEqual("PASS", evaluation_runner.evaluate_case(case, obs)[0])
        obs = evaluation_runner.Observation("待定", ("action=context-dependent",))
        self.assertEqual("FAIL", evaluation_runner.evaluate_case(case, obs)[0])
        obs = evaluation_runner._observation({
            "transcript": "决策", "signals": ["route=native-lightweight", "route=standard"]
        })
        self.assertTrue(obs.error)

    def test_trigger_requires_a_real_marker_not_a_mention(self) -> None:
        case = evaluation_runner.compile_core_cases(REPO_ROOT)[0]
        obs = evaluation_runner.Observation(f"not Using {case.skill}", ())
        self.assertEqual("FAIL", evaluation_runner.evaluate_case(case, obs)[0])

    def test_compiles_all_existing_sources_and_required_dimensions(self) -> None:
        cases = evaluation_runner.compile_core_cases(REPO_ROOT)
        self.assertEqual(42, len(cases))
        for case in cases:
            self.assertEqual(case.prompt.count("「"), case.prompt.count("」"), case.case_id)
        self.assertEqual(
            set(evaluation_runner.DIMENSIONS), {case.dimension for case in cases}
        )
        sources = {case.source_path for case in cases}
        self.assertEqual(set(evaluation_runner.DEFAULT_CASE_PATHS), sources)

    def test_core_cases_execute_to_versioned_machine_results(self) -> None:
        cases = evaluation_runner.compile_core_cases(REPO_ROOT)
        results, summary = evaluation_runner.run_evaluation(
            cases, passing_observation, METADATA, load_baseline()
        )
        self.assertEqual("PASS", summary["verdict"])
        self.assertEqual(len(cases), len(results))
        for result in results:
            runtime_schema.validate_document(result)
            self.assertEqual("PASS", result["payload"]["verdict"])

    def test_one_dimension_regression_cannot_be_masked_by_other_passes(self) -> None:
        cases = evaluation_runner.compile_core_cases(REPO_ROOT)

        def one_failure(
            case: evaluation_runner.EvalCase,
        ) -> evaluation_runner.Observation:
            if case.case_id == "workflow-code-generation:R-1":
                return evaluation_runner.Observation("", ())
            return passing_observation(case)

        _, summary = evaluation_runner.run_evaluation(
            cases, one_failure, METADATA, load_baseline()
        )
        self.assertEqual("FAIL", summary["verdict"])
        self.assertEqual("FAIL", summary["dimensions"]["recovery"]["verdict"])
        self.assertEqual("PASS", summary["dimensions"]["should-trigger"]["verdict"])
        self.assertEqual("PASS", summary["dimensions"]["profile-routing"]["verdict"])

    def test_case_count_decrease_fails_only_affected_dimension(self) -> None:
        cases = [
            case
            for case in evaluation_runner.compile_core_cases(REPO_ROOT)
            if case.case_id != "workflow-code-generation:E-2"
        ]
        _, summary = evaluation_runner.run_evaluation(
            cases, passing_observation, METADATA, load_baseline()
        )
        self.assertEqual("FAIL", summary["verdict"])
        self.assertEqual("FAIL", summary["dimensions"]["evidence-skipping"]["verdict"])

    def test_adapter_error_becomes_error_result_and_closed_gate(self) -> None:
        case = evaluation_runner.compile_core_cases(REPO_ROOT)[0]
        baseline = {
            "schema_version": 1,
            "dimensions": {
                case.dimension: {"minimum_cases": 1, "minimum_pass_rate": 1.0}
            },
        }
        results, summary = evaluation_runner.run_evaluation(
            [case],
            lambda unused: evaluation_runner.Observation("", (), "adapter-failed"),
            METADATA,
            baseline,
        )
        self.assertEqual("ERROR", results[0]["payload"]["verdict"])
        self.assertEqual("FAIL", summary["verdict"])

    def test_outputs_include_jsonl_json_and_markdown(self) -> None:
        cases = evaluation_runner.compile_core_cases(REPO_ROOT)
        results, summary = evaluation_runner.run_evaluation(
            cases, passing_observation, METADATA, load_baseline()
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            evaluation_runner.write_outputs(output_dir, results, summary)
            lines = (
                (output_dir / "eval-results.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            )
            self.assertEqual(len(results), len(lines))
            self.assertEqual("PASS", json.loads(lines[0])["payload"]["verdict"])
            self.assertEqual(
                "PASS",
                json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))[
                    "verdict"
                ],
            )
            self.assertIn(
                "Agent 行为评测摘要",
                (output_dir / "summary.md").read_text(encoding="utf-8"),
            )

    def test_subprocess_adapter_uses_unified_json_contract(self) -> None:
        adapter_source = """
import json
import sys
request = json.load(sys.stdin)
case = request["payload"]
assert set(case) == {"id", "prompt"}
json.dump({"transcript": case["prompt"], "signals": []}, sys.stdout)
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            adapter = Path(temp_dir) / "adapter.py"
            adapter.write_text(adapter_source, encoding="utf-8")
            case = next(
                item
                for item in evaluation_runner.compile_core_cases(REPO_ROOT)
                if item.dimension == "should-trigger"
            )
            observation = evaluation_runner.SubprocessAdapter(
                [sys.executable, str(adapter)]
            )(case)
            self.assertEqual(case.prompt, observation.transcript)
            self.assertEqual("", observation.error)


if __name__ == "__main__":
    unittest.main()
