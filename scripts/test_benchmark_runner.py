"""Regression tests for real-task benchmark collection and reporting."""

import json
import tempfile
import unittest
from pathlib import Path

import benchmark_runner as runner


def case(task_id: str = "task-1", route: str = "fast-path") -> dict:
    return {
        "schema_version": 1,
        "task_id": task_id,
        "title": "测试任务",
        "route": route,
        "risk_level": "low",
        "acceptance_criteria": ["测试通过"],
    }


def outcome(task_id: str = "task-1", session: str = "s1") -> dict:
    return {
        "schema_version": 1,
        "task_id": task_id,
        "final_verdict": "accepted",
        "first_acceptance": True,
        "review": {"p0_count": 0, "p1_count": 1, "rounds": 2},
        "follow_up": {"window_days": 7, "status": "no-rework"},
        "session_refs": [{"source": "codex", "session": session}],
    }


class BenchmarkRunnerTest(unittest.TestCase):
    def test_validate_rejects_unknown_route(self) -> None:
        with self.assertRaises(runner.BenchmarkError):
            runner.validate_case(case(route="unknown"), outcome())

    def test_report_joins_outcome_to_telemetry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            task_dir = root / "cases" / "task-1"
            task_dir.mkdir(parents=True)
            (task_dir / "case.json").write_text(json.dumps(case()), encoding="utf-8")
            (task_dir / "outcome.json").write_text(json.dumps(outcome()), encoding="utf-8")
            history = root / "history.jsonl"
            history.write_text(
                json.dumps({"source": "codex", "session": "s1", "wall_seconds": 100,
                            "idle_seconds": 25, "model_tokens": {"model": {"input": 2, "output": 3}}}) + "\n",
                encoding="utf-8",
            )
            report = runner.build_report(runner.load_records(root / "cases"), runner.load_history(history))
        summary = report["routes"]["fast-path"]
        self.assertEqual(1, summary["tasks"])
        self.assertEqual(1.0, summary["acceptance_rate"])
        self.assertEqual(75, summary["active_seconds"])
        self.assertEqual(3, summary["tokens"]["output"])

    def test_report_rejects_duplicate_session_assignment(self) -> None:
        records = [(case("task-1"), outcome("task-1", "same"), Path("one")),
                   (case("task-2"), outcome("task-2", "same"), Path("two"))]
        history = {("codex", "same"): {"wall_seconds": 1, "idle_seconds": 0}}
        with self.assertRaises(runner.BenchmarkError):
            runner.build_report(records, history)

    def test_report_distinguishes_unobserved_and_zero_rework(self) -> None:
        pending = outcome()
        pending["follow_up"]["status"] = "pending"
        records = [
            (case(), pending, Path("one")),
            (case("two", "strict"), outcome("two", "s2"), Path("two")),
        ]
        history = {("codex", "s1"): {}, ("codex", "s2"): {}}
        report = runner.build_report(records, history)
        self.assertIsNone(report["routes"]["fast-path"]["rework_rate"])
        self.assertEqual(0, report["routes"]["strict"]["rework_rate"])
        self.assertEqual(1, report["total"]["follow_up_observed"])
        self.assertEqual([], report["regressions"])

    def test_report_links_regressions_without_inflating_rework(self) -> None:
        delivered = outcome()
        delivered["review"]["profile"] = "strict"
        follow_up = delivered["follow_up"]
        follow_up["status"] = "reworked"
        follow_up["regressions"] = [
            {
                "kind": kind,
                "introduced_by": "a" * 40,
                "evidence": "issue-" + kind,
                "replay_file": kind + ".md",
            }
            for kind in ("revert", "fix-forward", "review-miss")
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            task = root / "task-1"
            task.mkdir()
            for name, item in (("case", case()), ("outcome", delivered)):
                (task / f"{name}.json").write_text(json.dumps(item), encoding="utf-8")
            for entry in follow_up["regressions"]:
                (task / entry["replay_file"]).write_text("回归步骤", encoding="utf-8")
            report = runner.build_report(runner.load_records(root), {("codex", "s1"): {}})
        self.assertEqual(1, report["total"]["reworked"])
        self.assertEqual(1.0, report["total"]["rework_rate"])
        counts = {"revert": 1, "fix-forward": 1, "review-miss": 1}
        self.assertEqual(counts, report["total"]["regression_counts"])
        self.assertEqual(counts, report["routes"]["fast-path"]["regression_counts"])
        self.assertEqual(3, len(report["regressions"]))
        self.assertEqual(
            {
                "task_id": "task-1",
                "route": "fast-path",
                "review_profile": "strict",
                **follow_up["regressions"][0],
            },
            report["regressions"][0],
        )

    def test_regression_requires_confirmed_attribution_and_local_replay(self) -> None:
        delivered = outcome()
        delivered["follow_up"]["status"] = "reworked"
        runner.validate_case(case(), delivered)  # Legacy rework record.
        event = {
            "kind": "review-miss",
            "introduced_by": "a" * 40,
            "evidence": "issue-1",
            "replay_file": "replay.md",
        }
        follow_up = delivered["follow_up"]
        follow_up["regressions"] = [event]
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "task-1"
            root.mkdir()
            (root / "replay.md").write_text("回放", encoding="utf-8")
            (root / "empty.md").touch()
            with self.assertRaises(runner.BenchmarkError):
                runner.validate_case(case(), delivered, root)
            delivered["review"]["profile"] = "standard"
            runner.validate_case(case(), delivered, root)
            invalid = dict(delivered, task_id="../task-1")
            with self.assertRaises(runner.BenchmarkError):
                runner.validate_case(case("../task-1"), invalid, root)
            for data, key, bad in (
                (delivered["review"], "profile", "unknown"),
                (follow_up, "status", "pending"),
                (follow_up, "status", "no-rework"),
                (follow_up, "regressions", [event, event]),
                (event, "kind", "suspected"),
                (event, "introduced_by", "HEAD"),
                (event, "evidence", "  "),
                (event, "replay_file", "../replay.md"),
                (event, "replay_file", "missing.md"),
                (event, "replay_file", "empty.md"),
            ):
                with self.subTest(key=key, bad=bad):
                    previous = data[key]
                    data[key] = bad
                    with self.assertRaises(runner.BenchmarkError):
                        runner.validate_case(case(), delivered, root)
                    data[key] = previous

    def test_report_rejects_negative_token_count(self) -> None:
        records = [(case(), outcome(), Path("one"))]
        history = {
            ("codex", "s1"): {
                "wall_seconds": 1,
                "idle_seconds": 0,
                "model_tokens": {"model": {"output": -1}},
            }
        }
        with self.assertRaises(runner.BenchmarkError):
            runner.build_report(records, history)

    def test_paired_cli_reports_matched_observations_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            history = root / "history.jsonl"
            output = root / "paired.json"
            for arm, seconds, tokens, cost in (
                ("baseline", 60, 120, 0.75), ("framework", 45, 100, 0.50)
            ):
                task = root / arm / "task-1"
                task.mkdir(parents=True)
                delivered = outcome(session=arm)
                delivered["first_acceptance"] = arm == "framework"
                delivered["follow_up"]["regressions"] = []
                if arm == "baseline":
                    delivered["review"].update(profile="standard", rounds=3, p0_count=1, p1_count=4)
                    delivered["follow_up"].update(
                        status="reworked", regressions=[{
                            "kind": "review-miss", "introduced_by": "a" * 40,
                            "evidence": "issue-1", "replay_file": "steps.md",
                        }],
                    )
                    (task / "steps.md").write_text("复现步骤", encoding="utf-8")
                for name, data in (("case", case()), ("outcome", delivered)):
                    (task / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
                with history.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps({
                        "source": "codex", "session": arm, "cost_usd": cost,
                        "wall_seconds": seconds, "idle_seconds": 5,
                        "model_tokens": {"model": {
                            "input": tokens, "output": 4, "cache_read": 0, "cache_write": 0,
                        }},
                    }) + "\n")
            self.assertEqual(0, runner.main([
                "paired", "--baseline-root", str(root / "baseline"),
                "--framework-root", str(root / "framework"),
                "--history", str(history), "--output", str(output),
            ]))
            report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(["task-1"], list(report["pairs"]))
        self.assertEqual(
            [{"source": "codex", "session": "baseline"}],
            report["pairs"]["task-1"]["baseline"]["session_refs"],
        )
        for name, delta in (
            ("active_seconds", -15), ("tokens_total", -20), ("cost_usd", -0.25),
            ("first_acceptance_rate", 1), ("acceptance_rate", 0), ("rework_rate", -1),
            ("review_misses", -1), ("review_rounds", -1), ("review_p0", -1), ("review_p1", -3),
        ):
            self.assertEqual(delta, report["metrics"][name]["delta"], name)

    def test_pairs_use_metric_specific_denominators_and_preserve_zero(self) -> None:
        def records(arm: str, ids: str) -> list:
            return [(case(i), outcome(i, arm + i), Path(arm) / i) for i in ids]

        baseline = records("b", "123")
        framework = records("f", "12")
        baseline[0][1]["follow_up"]["status"] = "pending"
        framework[0][1]["final_verdict"] = "manual"
        framework[0][1]["review"].update(rounds=0, p1_count=0)
        framework[1][1]["session_refs"].append({"source": "codex", "session": "extra"})
        history = {
            ("codex", "b1"): {"cost_usd": 0, "model_tokens": {"m": {"input": 1}}},
            ("codex", "f1"): {"cost_usd": 0, "model_tokens": {"m": {"input": 0}}},
            ("codex", "b2"): {"cost_usd": 99, "wall_seconds": 123},
            ("codex", "f2"): {"cost_usd": 1},
        }
        report = runner.build_paired_report(baseline, framework, history)
        self.assertEqual(["3"], report["unmatched"]["baseline"])
        metrics = report["metrics"]
        self.assertEqual(2, metrics["first_acceptance_rate"]["n"])
        self.assertEqual(1, metrics["acceptance_rate"]["n"])
        self.assertEqual(2, metrics["review_rounds"]["n"])
        self.assertEqual(1, metrics["review_p1"]["n"])
        self.assertEqual(1, metrics["rework_rate"]["n"])
        self.assertEqual(0, metrics["rework_rate"]["delta"])
        self.assertEqual(1, metrics["cost_usd"]["n"])
        self.assertEqual(0, metrics["cost_usd"]["framework"])
        self.assertEqual(-1, metrics["tokens_input"]["delta"])
        for field in ("active_seconds", "tokens_total", "review_misses"):
            self.assertEqual(0, metrics[field]["n"])
            self.assertIsNone(metrics[field]["delta"])
        self.assertIsNone(report["pairs"]["2"]["framework"]["metrics"]["cost_usd"])

    def test_paired_rejects_ambiguous_pairs_and_invalid_measurements(self) -> None:
        target = (case(), outcome(), Path("one"))
        other = (case(), outcome(session="other"), Path("two"))
        different = (dict(case(), acceptance_criteria=["不同判据"]), *other[1:])
        unrelated = (case("two"), outcome("two", "other"), Path("two"))
        for left, right in (([target], [target]), ([target, target], [other]),
                            ([target], [different]), ([target], [unrelated])):
            with self.assertRaises(runner.BenchmarkError):
                runner.build_paired_report(left, right, {})
        for row in ({"cost_usd": float("nan")}, {"cost_usd": -1}, {"cost_usd": True},
                    {"model_tokens": {"m": {"input": -1}}}):
            with self.assertRaises(runner.BenchmarkError):
                runner.build_paired_report([target], [other], {("codex", "s1"): row})
