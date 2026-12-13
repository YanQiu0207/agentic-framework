"""Tests for deterministic workflow control."""

import errno
import io
import json
import locale
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1]
        / "skills"
        / "workflow-code-generation"
        / "scripts"
    ),
)

import lint_task_deps
import governance_guards
import workflow_control
from workflow_control import TaskDecision
import re

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import validate_change


def passing_verify_result() -> dict[str, object]:
    """Return the minimum CheckResult serialization accepted by the gate."""
    return {
        "name": "test",
        "type": "test",
        "status": "pass",
        "detail": "ok",
        "value": None,
        "new_items": [],
    }


def standalone_verify_report(**overrides) -> dict[str, object]:
    """Return a minimum Native v2 standalone verify report (change 2048)."""
    report: dict[str, object] = {
        "schema_version": 2,
        "subject_id": "sha256:" + "3" * 64,
        "verdict": "PASS",
        "errors": 0,
        "violations": 0,
        "total": 1,
        "results": [passing_verify_result()],
        "spec_drift": passing_verify_result(),
        "warnings": [],
    }
    report.update(overrides)
    return report


def runtime_verify_fixture(root: Path) -> tuple[Path, Path]:
    """Create the minimum initialized Run needed by the task quality gate."""
    run_dir = root / ".agentic-framework" / "runs" / "run-1"
    context = {
        "run_id": "run-1",
        "profile": "tooling",
        "harness": "codex",
        "commit_sha": "1" * 40,
        "base_commit_sha": "0" * 40,
        "config_digest": "sha256:" + "2" * 64,
        "created_at": "2026-07-19T12:00:00Z",
    }
    run_dir.mkdir(parents=True)
    (run_dir / "run-context.json").write_text(json.dumps(context), encoding="utf-8")
    report = workflow_control.runtime_workflow.envelope(
        context,
        "verify-report",
        "verify-1-1",
        {
            "verdict": "PASS",
            "total": 1,
            "errors": 0,
            "violations": 0,
            "spec_drift": passing_verify_result(),
            "warnings": [],
            "results": [passing_verify_result()],
        },
        "workflow-verification",
        task_id="1",
        attempt=1,
    )
    report_path = run_dir / "artifacts" / "verify-1-1.json"
    report_path.parent.mkdir()
    report_path.write_text(json.dumps(report), encoding="utf-8")
    journal = run_dir / "events.jsonl"
    workflow_control.runtime_workflow.run_journal.append_event(
        journal, workflow_control.runtime_workflow._event(context, 1, "run-started")
    )
    workflow_control.runtime_workflow.run_journal.write_checkpoint(run_dir, journal)
    return run_dir, report_path


def tasks_text(
    states: dict[int, str],
    dependencies: dict[int, list[int]],
    attempts: int = 0,
) -> str:
    """Build the minimum task document used by control-flow tests."""
    sections = []
    for task_id in states:
        deps = ", ".join(f"Task {dependency}" for dependency in dependencies[task_id])
        sections.append(
            f"### 任务 {task_id}：测试\n\n"
            f"- 状态：{states[task_id]}\n"
            f"- attempts：{attempts}\n"
            f"- depends_on：{deps or '[]'}\n"
        )
    return "\n".join(sections)


def link_directory(link: Path, target: Path) -> None:
    """Create a Junction on Windows, or a directory symlink elsewhere."""
    if os.name != "nt":
        link.symlink_to(target, target_is_directory=True)
        return
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise AssertionError(result.stderr.decode(locale.getencoding(), "replace"))


class DispatchBudgetTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "tasks.md"
        self.tasks = tasks_text(
            {1: "进行中", 2: "未开始", 3: "未开始"}, {1: [], 2: [], 3: []}
        )

    def command(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = workflow_control.main(
                [str(self.path), "--governance-profile", "tooling", *args]
            )
        self.assertEqual(expected, code, err.getvalue())
        return err.getvalue() if expected else json.loads(out.getvalue())

    def test_shared_slots_rechecked_on_write_and_recovery(self) -> None:
        self.path.write_text("- dispatch_max_in_flight: 2\n" + self.tasks, encoding="utf-8")
        self.assertEqual([2], self.command("dispatchable"))
        self.assertEqual(
            ["inspect", "dispatch", "wait"], [row["action"] for row in self.command("recover")]
        )
        self.command("event", "2", "start", "--write")
        before = self.path.read_bytes()
        self.assertEqual([], self.command("dispatchable"))
        self.assertEqual("wait", self.command("recover")[2]["action"])
        for args in ([], ["--write"]):
            self.assertIn("在途", self.command("event", "3", "start", *args, expected=2))
        self.assertEqual(before, self.path.read_bytes())
        self.command("event", "2", "quality_passed", "--write")
        self.assertEqual([], self.command("dispatchable"))
        self.command("event", "2", "merge_success", "--write")
        self.assertEqual([3], self.command("dispatchable"))

    def test_deadline_stops_starts_and_retry_not_completion(self) -> None:
        self.path.write_text("- dispatch_deadline_unix: 1\n" + self.tasks, encoding="utf-8")
        before = self.path.read_bytes()
        self.assertEqual([], self.command("dispatchable"))
        self.assertEqual(
            ["inspect", "wait", "wait"], [row["action"] for row in self.command("recover")]
        )
        with mock.patch.object(workflow_control.runtime_workflow, "record_task_control") as record:
            for task, event in (("1", "failure"), ("2", "start")):
                error = self.command(
                    "event", task, event, "--write", "--run-dir", "unused", expected=2
                )
                self.assertIn("截止", error)
            record.assert_not_called()
        self.assertEqual(before, self.path.read_bytes())
        self.command("event", "1", "quality_passed", "--write")

    def test_resume_requires_approval_and_budget(self) -> None:
        for status, reason in (("pending", "尚未获批准"), ("granted", "截止")):
            tasks = escalated_tasks_text(approval=f"- Approval: {status} (scope-change)")
            self.path.write_text("- dispatch_deadline_unix: 1\n" + tasks, encoding="utf-8")
            self.command("event", "2", "escalate", "--write")
            before = self.path.read_bytes()
            error = self.command("event", "2", "approval_granted", "--write", expected=2)
            self.assertIn(reason, error)
            self.assertEqual(before, self.path.read_bytes())

    def test_cost_requires_observation_and_stops_at_limit(self) -> None:
        self.path.write_text("- dispatch_max_cost_cents: 100\n" + self.tasks, encoding="utf-8")
        for args in ([], ["--spent-cents", "-1"]):
            self.assertIn("spent-cents", self.command(*args, "dispatchable", expected=2))
        self.assertEqual([2, 3], self.command("--spent-cents", "99", "dispatchable"))
        self.assertEqual([], self.command("--spent-cents", "100", "dispatchable"))
        error = self.command(
            "--spent-cents", "100", "event", "2", "start", "--write", expected=2
        )
        self.assertIn("费用", error)

    def test_budget_rejects_invalid_duplicate_and_misplaced_limits(self) -> None:
        field = "- dispatch_max_in_flight: 1\n"
        for text in (
            "- dispatch_deadline_unix: bad\n" + self.tasks,
            "- dispatch_max_cost_cents: 0\n" + self.tasks,
            field * 2 + self.tasks,
            self.tasks + field,
        ):
            self.path.write_text(text, encoding="utf-8")
            self.command("dispatchable", expected=2)

    def test_budgeted_retry_with_identical_evidence_stops_early(self) -> None:
        self.path.write_text("- dispatch_max_in_flight: 1\n" + self.tasks, encoding="utf-8")
        args = ("event", "1", "failure", "--write", "--reason", "case-1: unchanged")
        self.assertEqual("retry", self.command(*args)["action"])
        self.assertEqual("manual", self.command(*args)["action"])
        self.assertEqual([2], self.command("dispatchable"))

    def test_retry_still_allowed_for_new_evidence_or_without_budget(self) -> None:
        for header, evidence in (("- dispatch_max_in_flight: 1\n", "new"), ("", "same")):
            self.path.write_text(header + self.tasks, encoding="utf-8")
            args = ("event", "1", "failure", "--write", "--reason")
            self.assertEqual("retry", self.command(*args, "same")["action"])
            self.assertEqual("retry", self.command(*args, evidence)["action"])
            self.assertEqual("manual", self.command(*args, "other")["action"])


class WorkflowControlTest(unittest.TestCase):
    def test_runtime_retry_events_survive_task_write_interruption(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            (root / "verify.config.json").write_text("{}", encoding="utf-8")
            run_dir, report_path = runtime_verify_fixture(root)
            def command(event):
                return [str(path), "--governance-profile", "tooling", "event", "1",
                        event, "--write", "--run-dir", str(run_dir)]
            self.assertEqual(0, workflow_control.main(command("start")))
            with mock.patch.object(workflow_control, "_write_decisions", side_effect=OSError("stop")):
                self.assertEqual(2, workflow_control.main(command("failure")))
            self.assertEqual(0, workflow_control.main(command("failure")))
            self.assertEqual(0, workflow_control.main(command("failure")))
            runtime = workflow_control.runtime_workflow
            replay = runtime.run_journal.replay_journal(run_dir / "events.jsonl")
            self.assertEqual({"state": "running", "attempts": 2}, replay.tasks["1"])
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report.update(artifact_id="verify-1-3", attempt=3)
            third = report_path.with_name("verify-1-3.json")
            third.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(0, workflow_control.main(
                command("quality_passed") + ["--verify-report", str(third)]
            ))
            replay = runtime.run_journal.replay_journal(run_dir / "events.jsonl")
            self.assertEqual({"state": "quality_passed", "attempts": 2}, replay.tasks["1"])

    """Cover deterministic scheduling, transitions, persistence, and recovery."""

    def test_build_waves_is_stable(self) -> None:
        text = tasks_text(
            {3: "未开始", 1: "未开始", 2: "未开始"},
            {3: [1, 2], 1: [], 2: []},
        )
        tasks = lint_task_deps.parse_tasks(text)
        self.assertEqual([[1, 2], [3]], workflow_control.build_waves(tasks))

    def test_same_wave_failure_is_isolated_end_to_end(self) -> None:
        text = tasks_text({1: "进行中", 2: "进行中"}, {1: [], 2: []}, attempts=2)
        tasks = lint_task_deps.parse_tasks(text)
        failed = workflow_control.apply_event(tasks, 1, "failure")
        passed = workflow_control.apply_event(tasks, 2, "quality_passed")
        text = workflow_control.update_task_state(text, failed)
        text = workflow_control.update_task_state(text, passed)
        tasks = lint_task_deps.parse_tasks(text)
        merged = workflow_control.apply_event(tasks, 2, "merge_success")
        text = workflow_control.update_task_state(text, merged)
        states = workflow_control._states(lint_task_deps.parse_tasks(text))
        self.assertEqual({1: "需人工", 2: "完成"}, states)

    def test_quality_pass_does_not_complete_before_merge(self) -> None:
        text = tasks_text({1: "进行中"}, {1: []})
        tasks = lint_task_deps.parse_tasks(text)
        quality = workflow_control.apply_event(tasks, 1, "quality_passed")
        self.assertEqual(("进行中", "merge"), (quality.state, quality.action))
        text = workflow_control.update_task_state(text, quality)
        merged = workflow_control.apply_event(
            lint_task_deps.parse_tasks(text), 1, "merge_success"
        )
        self.assertEqual("完成", merged.state)

    def test_validate_verify_report_requires_passing_v2_contract(self) -> None:
        workflow_control._validate_verify_report(standalone_verify_report())
        # 旧 v1 形状（无 schema_version）不再是合法完成证据。
        with self.assertRaisesRegex(ValueError, "schema_version 2"):
            workflow_control._validate_verify_report(
                {
                    "verdict": "PASS",
                    "errors": 0,
                    "violations": 0,
                    "total": 1,
                    "results": [passing_verify_result()],
                    "spec_drift": passing_verify_result(),
                }
            )
        with self.assertRaisesRegex(ValueError, "schema_version 2"):
            workflow_control._validate_verify_report(
                standalone_verify_report(schema_version=1)
            )
        with self.assertRaisesRegex(ValueError, "schema_version 2"):
            workflow_control._validate_verify_report({"verdict": "NEEDS_CHANGES"})
        with self.assertRaisesRegex(ValueError, "JSON 对象"):
            workflow_control._validate_verify_report([])
        # 缺 subject → 显式拒绝；subject 格式非法 → Native v2 合同拒绝。
        with self.assertRaisesRegex(ValueError, "subject_id"):
            report = standalone_verify_report()
            del report["subject_id"]
            workflow_control._validate_verify_report(report)
        with self.assertRaisesRegex(ValueError, "Native v2 合同"):
            workflow_control._validate_verify_report(
                standalone_verify_report(subject_id="not-a-digest")
            )
        # 嵌套声明 Runtime/独立性字段 → 递归禁止集拒绝（spec_drift 须等于
        # results[0]，故两侧同步污染，确保命中的是禁止集而非一致性检查）。
        with self.assertRaisesRegex(ValueError, "Native v2 合同"):
            polluted = {
                **passing_verify_result(),
                "value": {"trust_gate": {"status": "pass"}},
            }
            workflow_control._validate_verify_report(
                standalone_verify_report(results=[polluted], spec_drift=polluted)
            )
        with self.assertRaisesRegex(ValueError, "PASS"):
            failing = {**passing_verify_result(), "status": "fail"}
            workflow_control._validate_verify_report(
                standalone_verify_report(
                    verdict="FAIL",
                    violations=1,
                    results=[failing],
                    spec_drift=failing,
                )
            )

    def test_select_execution_route_defaults_to_native_delivery(self) -> None:
        self.assertEqual(
            workflow_control.ExecutionRoute("native-delivery", ()),
            workflow_control.select_execution_route("standard"),
        )

    def test_select_execution_route_keeps_risk_and_needs_native(self) -> None:
        # change 2048：strict 风险、并行 Worktree 与普通恢复不再自动升级。
        for profile, kwargs in (
            ("strict", {}),
            ("standard", {"parallel_worktree_write": True}),
            ("standard", {"long_task_recovery": True}),
            (
                "strict",
                {"parallel_worktree_write": True, "long_task_recovery": True},
            ),
        ):
            with self.subTest(profile=profile, kwargs=kwargs):
                self.assertEqual(
                    workflow_control.ExecutionRoute("native-delivery", ()),
                    workflow_control.select_execution_route(profile, **kwargs),
                )

    def test_select_execution_route_honors_explicit_runtime_requirements(self) -> None:
        cases = (
            ({"execution_mode": "runtime"}, ("explicit-execution-mode",)),
            ({"audit_required": True}, ("audit-required",)),
            (
                {"cross_host_capability_verification": True},
                ("cross-host-capability-verification",),
            ),
            (
                {
                    "execution_mode": "runtime",
                    "parallel_worktree_write": True,
                },
                ("explicit-execution-mode",),
            ),
            (
                {"audit_required": True, "cross_host_capability_verification": True},
                ("audit-required", "cross-host-capability-verification"),
            ),
        )
        for kwargs, expected_reasons in cases:
            with self.subTest(kwargs=kwargs):
                route = workflow_control.select_execution_route(
                    "standard", vcs="git", **kwargs
                )
                self.assertEqual("runtime-run", route.path)
                self.assertEqual(expected_reasons, route.runtime_upgrade_reasons)

    def test_select_execution_route_fails_closed_on_conflicts(self) -> None:
        cases = (
            {"execution_mode": "native", "audit_required": True},
            {"execution_mode": "native", "cross_host_capability_verification": True},
            {"execution_mode": "runtime", "vcs": "svn"},
            {"audit_required": True, "vcs": "svn"},
            {"cross_host_capability_verification": True, "vcs": "svn"},
            {"execution_mode": "runtime", "vcs": None},
            {"execution_mode": "runtime", "vcs": "unknown-vcs"},
            {"execution_mode": "serverless"},
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(
                ValueError, "execution_mode|Runtime"
            ):
                workflow_control.select_execution_route("standard", **kwargs)

    def test_native_route_does_not_require_optional_packs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            with mock.patch.object(
                workflow_control.framework_packs, "require_pack"
            ) as require, mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ), mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [str(path), "route", "--review-profile", "strict"]
                    ),
                )
            require.assert_not_called()
            self.assertIn('"path": "native-delivery"', stdout.getvalue())

    def test_runtime_route_checks_enabled_pack_selection(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(
                tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
            )
            for packs, expected in ((set(), 2), ({"runtime"}, 0)):
                with self.subTest(packs=packs), mock.patch.object(
                    workflow_control, "_detect_vcs", return_value="git"
                ), mock.patch.object(
                    workflow_control.framework_packs,
                    "enabled_packs",
                    return_value=packs,
                ), mock.patch(
                    "sys.stdout", new_callable=io.StringIO
                ) as stdout, mock.patch(
                    "sys.stderr", new_callable=io.StringIO
                ) as stderr:
                    self.assertEqual(
                        expected,
                        workflow_control.main(
                            [
                                str(path), "route", "--review-profile", "strict",
                                "--execution-mode", "runtime",
                            ]
                        ),
                    )
                if expected:
                    self.assertEqual("", stdout.getvalue())
                    self.assertIn("--with runtime", stderr.getvalue())
                else:
                    self.assertIn('"path": "runtime-run"', stdout.getvalue())

    def test_init_run_checks_pack_before_runtime_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            path = repo / "tasks.md"
            manifest = Path(temp_dir) / ".agentic-framework" / "manifest.json"
            manifest.parent.mkdir()
            manifest.write_text("{}", encoding="utf-8")
            path.write_text(
                tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
            )
            args = [
                str(path),
                "init-run",
                "--run-dir",
                str(repo / "run"),
                "--run-id",
                "test",
                "--profile",
                "tooling",
                "--harness",
                "codex",
                "--commit-sha",
                "a" * 40,
                "--base-commit-sha",
                "a" * 40,
                "--spec",
                "proposal.md",
                "--agents-file",
                "AGENTS.md",
                "--skill-file",
                "SKILL.md",
                "--harness-declaration",
                "harness.json",
                "--adapter-command",
                "python",
                "adapter.py",
            ]
            with mock.patch.object(
                workflow_control.runtime_workflow, "initialize_run"
            ) as init, mock.patch(
                "sys.stderr", new_callable=io.StringIO
            ) as stderr:
                self.assertEqual(2, workflow_control.main(args))
            init.assert_not_called()
            self.assertFalse((repo / "run").exists())
            self.assertIn("manifest", stderr.getvalue())
            with mock.patch.object(
                workflow_control.framework_packs, "require_pack"
            ), mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ), mock.patch.object(
                workflow_control.runtime_workflow, "initialize_run"
            ) as init, mock.patch(
                "sys.stderr", new_callable=io.StringIO
            ) as stderr:
                self.assertEqual(2, workflow_control.main(args))
            init.assert_not_called()
            self.assertIn("SVN", stderr.getvalue())

    def test_nested_project_keeps_local_pack_and_vcs_boundaries(self) -> None:
        from scripts.test_framework_packs import write_manifest

        with tempfile.TemporaryDirectory() as temp_dir:
            outer = Path(temp_dir)
            subprocess.run(
                ["git", "init", str(outer)], check=True, capture_output=True
            )
            subprocess.run(
                [
                    "git", "-C", str(outer), "-c", "user.name=Test",
                    "-c", "user.email=test@example.com", "commit",
                    "--allow-empty", "-m", "base",
                ],
                check=True,
                capture_output=True,
            )
            inner = outer / "inner"
            inner.mkdir()
            path = inner / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            write_manifest(outer, packs=["runtime"])
            route = [
                str(path), "route", "--review-profile", "strict",
                "--execution-mode", "runtime",
            ]
            initialize = [
                str(path), "init-run", "--run-dir", str(inner / "run"),
                "--run-id", "nested", "--profile", "tooling",
                "--harness", "codex", "--commit-sha", "a" * 40,
                "--base-commit-sha", "a" * 40, "--spec", "proposal.md",
                "--agents-file", "AGENTS.md", "--skill-file", "SKILL.md",
                "--harness-declaration", "harness.json",
                "--adapter-command", "python", "adapter.py",
            ]
            for invalid in (False, True):
                manifest = write_manifest(inner)
                if invalid:
                    manifest.write_text("{}", encoding="utf-8")
                for command in (route, initialize):
                    with self.subTest(invalid=invalid, command=command[1]), mock.patch.object(
                        workflow_control.runtime_workflow, "initialize_run"
                    ) as init, mock.patch(
                        "sys.stderr", new_callable=io.StringIO
                    ) as stderr:
                        self.assertEqual(2, workflow_control.main(command))
                    init.assert_not_called()
                    self.assertFalse((inner / "run").exists())
                    self.assertIn(
                        "manifest" if invalid else "--with runtime",
                        stderr.getvalue(),
                    )

            write_manifest(inner, packs=["runtime"])
            (outer / "verify.config.json").write_text("{}", encoding="utf-8")
            (inner / ".svn").mkdir()
            # Marker ambiguity must fail before querying SVN or creating a Run.
            for command in (route, initialize, [str(path), "recover"]):
                with self.subTest(command=command[1]), mock.patch.object(
                    workflow_control.runtime_workflow, "initialize_run"
                ) as init, mock.patch(
                    "sys.stderr", new_callable=io.StringIO
                ) as stderr:
                    self.assertEqual(2, workflow_control.main(command))
                init.assert_not_called()
                self.assertFalse((inner / "run").exists())
                self.assertIn("ambiguous_backend", stderr.getvalue())

    def test_route_command_reports_native_and_runtime_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="git"
            ), mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [str(path), "route", "--review-profile", "strict"]
                    ),
                )
            self.assertIn('"path": "native-delivery"', stdout.getvalue())
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="git"
            ), mock.patch.object(
                workflow_control.framework_packs,
                "enabled_packs",
                return_value={"runtime"},
            ), mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [
                            str(path),
                            "route",
                            "--review-profile",
                            "standard",
                            "--audit-required",
                        ]
                    ),
                )
            self.assertIn('"path": "runtime-run"', stdout.getvalue())
            self.assertIn('"audit-required"', stdout.getvalue())

    def test_route_command_explains_legacy_need_flags_without_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="git"
            ), mock.patch("sys.stdout", new_callable=io.StringIO) as stdout, mock.patch(
                "sys.stderr", new_callable=io.StringIO
            ) as stderr:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [
                            str(path),
                            "route",
                            "--review-profile",
                            "standard",
                            "--parallel-worktree-write",
                            "--long-task-recovery",
                        ]
                    ),
                )
            self.assertIn('"path": "native-delivery"', stdout.getvalue())
            self.assertIn("不再自动升级 Runtime", stderr.getvalue())

    def test_route_command_rejects_runtime_on_svn_without_downgrade(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ), mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(
                    2,
                    workflow_control.main(
                        [
                            str(path),
                            "route",
                            "--review-profile",
                            "standard",
                            "--audit-required",
                        ]
                    ),
                )
            self.assertIn("仅支持 Git", stderr.getvalue())
            # 未指定 Runtime 需求时 SVN 正常走 Native。
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ), mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [str(path), "route", "--review-profile", "standard"]
                    ),
                )
            self.assertIn('"path": "native-delivery"', stdout.getvalue())

    def test_detect_vcs_routes_through_common_interface(self) -> None:
        """公共接口探测：单一后端直返；双 VCS 未显式选择时拒绝而非 Git 优先。"""
        with tempfile.TemporaryDirectory() as temp_dir:
            directory = Path(temp_dir)

            with mock.patch.object(
                workflow_control.vcs,
                "inspect_workspace",
                return_value={"backend": "git"},
            ):
                self.assertEqual("git", workflow_control._detect_vcs(directory))

            with mock.patch.object(
                workflow_control.vcs,
                "inspect_workspace",
                return_value={"backend": "svn"},
            ) as inspect_spy:
                self.assertEqual(
                    "svn", workflow_control._detect_vcs(directory, "svn")
                )
            inspect_spy.assert_called_once_with(
                directory.resolve(strict=False), "svn"
            )

            # 非仓库 / 工具缺失按旧行为返回 None，不干预 route 结果。
            for code in ("not_working_copy", "tool_missing", "invalid_path"):
                with mock.patch.object(
                    workflow_control.vcs,
                    "inspect_workspace",
                    side_effect=workflow_control.vcs.VcsError(
                        code, "inspect_workspace"
                    ),
                ):
                    self.assertIsNone(workflow_control._detect_vcs(directory))

            with mock.patch.object(
                workflow_control.vcs,
                "inspect_workspace",
                side_effect=workflow_control.vcs.VcsError(
                    "ambiguous_backend", "inspect_workspace"
                ),
            ):
                with self.assertRaisesRegex(ValueError, "--vcs-backend"):
                    workflow_control._detect_vcs(directory)

            with mock.patch.object(
                workflow_control.vcs,
                "inspect_workspace",
                side_effect=workflow_control.vcs.VcsError(
                    "query_timeout", "svn:status"
                ),
            ):
                with self.assertRaisesRegex(ValueError, "query_timeout"):
                    workflow_control._detect_vcs(directory)

    def test_route_command_rejects_dual_vcs_without_explicit_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            with mock.patch.object(
                workflow_control,
                "_detect_vcs",
                side_effect=ValueError(
                    "无法判定版本控制后端（ambiguous_backend: inspect_workspace）；"
                    "双 VCS 工作副本需用 --vcs-backend git|svn 显式选择"
                ),
            ), mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(
                    2,
                    workflow_control.main(
                        [str(path), "route", "--review-profile", "standard"]
                    ),
                )
            self.assertIn("ambiguous_backend", stderr.getvalue())
            # 显式后端解除歧义后正常路由到 Native。
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ) as detect_spy, mock.patch(
                "sys.stdout", new_callable=io.StringIO
            ) as stdout:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [
                            "--vcs-backend",
                            "svn",
                            str(path),
                            "route",
                            "--review-profile",
                            "standard",
                        ]
                    ),
                )
            detect_spy.assert_called_once_with(mock.ANY, "svn")
            self.assertIn('"path": "native-delivery"', stdout.getvalue())

    def test_quality_passed_without_verify_report_skips_verify(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                result = workflow_control.main(
                    [str(path), "event", "1", "quality_passed", "--write"]
                )
            self.assertEqual(0, result)
            self.assertIn("SKIP Verify", stderr.getvalue())
            self.assertIn("- control_stage：quality_passed", path.read_text(encoding="utf-8"))

    def test_runtime_quality_passed_without_verify_does_not_fabricate_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "tasks.md"
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            with mock.patch.object(workflow_control, "runtime_workflow") as runtime:
                result = workflow_control.main([
                    str(path), "event", "1", "quality_passed", "--write",
                    "--run-dir", str(root / "run"),
                ])
            self.assertEqual(0, result)
            runtime.validate_verify_artifact.assert_not_called()
            runtime.record_quality_passed.assert_not_called()
            self.assertFalse((root / "run").exists())

    def test_required_verify_without_report_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            result = workflow_control.main(
                [str(path), "event", "1", "quality_passed", "--require-verify", "--write"]
            )
            self.assertEqual(2, result)
            self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_quality_passed_with_missing_report_file_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            missing_report = Path(temp_dir) / "missing-report.json"
            result = workflow_control.main(
                [
                    str(path),
                    "event",
                    "1",
                    "quality_passed",
                    "--write",
                    "--verify-report",
                    str(missing_report),
                ]
            )
            self.assertEqual(2, result)
            self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_quality_passed_with_invalid_json_report_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            report_path = Path(temp_dir) / "report.json"
            report_path.write_text("{not valid json", encoding="utf-8")
            result = workflow_control.main(
                [
                    str(path),
                    "event",
                    "1",
                    "quality_passed",
                    "--write",
                    "--verify-report",
                    str(report_path),
                ]
            )
            self.assertEqual(2, result)
            self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_quality_passed_with_non_pass_verdict_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            report_path = Path(temp_dir) / "report.json"
            report_path.write_text(
                json.dumps({"verdict": "NEEDS_CHANGES"}), encoding="utf-8"
            )
            result = workflow_control.main(
                [
                    str(path),
                    "event",
                    "1",
                    "quality_passed",
                    "--write",
                    "--verify-report",
                    str(report_path),
                ]
            )
            self.assertEqual(2, result)
            self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_native_quality_passed_accepts_standalone_pass_without_run_artifact(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "tasks.md"
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            report_path = root / "verify-report.json"
            report_path.write_text(
                json.dumps(standalone_verify_report()), encoding="utf-8"
            )

            with mock.patch.object(
                workflow_control, "runtime_workflow"
            ) as runtime_spy:
                result = workflow_control.main(
                    [
                        str(path),
                        "event",
                        "1",
                        "quality_passed",
                        "--write",
                        "--verify-report",
                        str(report_path),
                    ]
                )

            self.assertEqual(0, result)
            self.assertIn(
                "- control_stage：quality_passed", path.read_text(encoding="utf-8")
            )
            self.assertFalse((root / ".agentic-framework" / "runs").exists())
            # Native 完成门不得触发 Run 初始化、能力探测或 Journal 写入。
            runtime_spy.initialize_run.assert_not_called()
            runtime_spy.record_quality_passed.assert_not_called()

    def test_native_quality_passed_rejects_legacy_v1_report_as_new_evidence(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            report_path = Path(temp_dir) / "verify-report.json"
            report_path.write_text(
                json.dumps(
                    {
                        "verdict": "PASS",
                        "errors": 0,
                        "violations": 0,
                        "total": 1,
                        "results": [passing_verify_result()],
                        "spec_drift": passing_verify_result(),
                    }
                ),
                encoding="utf-8",
            )
            result = workflow_control.main(
                [
                    str(path),
                    "event",
                    "1",
                    "quality_passed",
                    "--write",
                    "--verify-report",
                    str(report_path),
                ]
            )
            self.assertEqual(2, result)
            self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_quality_passed_with_pass_verdict_writes_state_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            run_dir, report_path = runtime_verify_fixture(Path(temp_dir))
            result = workflow_control.main(
                [
                    str(path),
                    "event",
                    "1",
                    "quality_passed",
                    "--write",
                    "--verify-report",
                    str(report_path),
                    "--run-dir",
                    str(run_dir),
                ]
            )
            self.assertEqual(0, result)
            persisted = path.read_text(encoding="utf-8")
            self.assertIn("- 状态：进行中", persisted)
            self.assertIn("- control_stage：quality_passed", persisted)

    def test_merge_requires_persisted_quality_passed_stage(self) -> None:
        running = lint_task_deps.parse_tasks(tasks_text({1: "进行中"}, {1: []}))
        with self.assertRaisesRegex(ValueError, "不允许"):
            workflow_control.apply_event(running, 1, "merge_success")

    def test_failure_recursively_blocks_descendants(self) -> None:
        text = tasks_text(
            {1: "需人工", 2: "未开始", 3: "未开始"},
            {1: [], 2: [1], 3: [2]},
        )
        decisions = workflow_control.propagate_blocked(lint_task_deps.parse_tasks(text))
        self.assertEqual([2, 3], [decision.task_id for decision in decisions])

    def test_retry_count_persists_and_survives_reload(self) -> None:
        text = tasks_text({1: "进行中"}, {1: []})
        for expected in (1, 2, 3):
            tasks = lint_task_deps.parse_tasks(text)
            decision = workflow_control.apply_event(tasks, 1, "failure")
            text = workflow_control.update_task_state(text, decision)
            self.assertEqual(
                expected,
                workflow_control._attempts(lint_task_deps.parse_tasks(text)[1]),
            )
        self.assertEqual("需人工", decision.state)

    def test_recovery_skips_completed_and_reconciles_merged(self) -> None:
        text = tasks_text(
            {1: "完成", 2: "进行中", 3: "阻塞"},
            {1: [], 2: [1], 3: [2]},
        )
        actions = workflow_control.plan_recovery(lint_task_deps.parse_tasks(text), {2})
        self.assertEqual(
            ["skip", "complete", "unblock"], [item.action for item in actions]
        )

    def test_self_dependency_and_missing_field_fail_closed(self) -> None:
        self_dep = lint_task_deps.parse_tasks(tasks_text({1: "未开始"}, {1: [1]}))
        with self.assertRaisesRegex(ValueError, "循环"):
            workflow_control.build_waves(self_dep)
        missing = lint_task_deps.parse_tasks("### 任务 1：测试\n- 状态：未开始\n")
        with self.assertRaisesRegex(ValueError, "缺少 depends_on"):
            workflow_control.build_waves(missing)
        with self.assertRaisesRegex(ValueError, "缺少 depends_on"):
            workflow_control.apply_event(missing, 1, "start")

    def test_malformed_dependency_fails_closed_instead_of_dropping_edge(self) -> None:
        """`[Task 1]` 不合规时解析得到空依赖，调度器不得把它当作无依赖并行派发。"""
        text = (
            "### 任务 1：甲\n- 状态：未开始\n- attempts：0\n- depends_on：[]\n"
            "### 任务 2：乙\n- 状态：未开始\n- attempts：0\n- depends_on：[Task 1]\n"
        )
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "depends_on `\\[Task 1\\]` 不合规"):
            workflow_control.build_waves(tasks)
        with self.assertRaisesRegex(ValueError, "不合规"):
            workflow_control.dispatchable_tasks(tasks)
        with self.assertRaisesRegex(ValueError, "不合规"):
            workflow_control.apply_event(tasks, 2, "start")
        empty = lint_task_deps.parse_tasks(
            "### 任务 1：甲\n- 状态：未开始\n- attempts：0\n- depends_on：\n"
        )
        with self.assertRaisesRegex(ValueError, "为空"):
            workflow_control.build_waves(empty)

    def test_illegal_transition_and_reason_injection_fail(self) -> None:
        completed = lint_task_deps.parse_tasks(tasks_text({1: "完成"}, {1: []}))
        with self.assertRaisesRegex(ValueError, "不允许"):
            workflow_control.apply_event(completed, 1, "merge_success")
        running = lint_task_deps.parse_tasks(tasks_text({1: "进行中"}, {1: []}))
        with self.assertRaisesRegex(ValueError, "换行"):
            workflow_control.apply_event(running, 1, "failure", "x\n- 状态：完成")

    def test_unblock_requires_completed_dependencies(self) -> None:
        ready = lint_task_deps.parse_tasks(
            tasks_text({1: "完成", 2: "阻塞"}, {1: [], 2: [1]})
        )
        self.assertEqual(
            "未开始", workflow_control.apply_event(ready, 2, "unblock").state
        )
        waiting = lint_task_deps.parse_tasks(
            tasks_text({1: "需人工", 2: "阻塞"}, {1: [], 2: [1]})
        )
        with self.assertRaisesRegex(ValueError, "尚未全部完成"):
            workflow_control.apply_event(waiting, 2, "unblock")

    def test_start_requires_completed_dependencies(self) -> None:
        tasks = lint_task_deps.parse_tasks(
            tasks_text({1: "进行中", 2: "未开始"}, {1: [], 2: [1]})
        )
        with self.assertRaisesRegex(ValueError, "尚未全部完成"):
            workflow_control.apply_event(tasks, 2, "start")

    def test_missing_verify_config_does_not_block_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            prefix = ["--governance-profile", "tooling", str(path)]
            self.assertEqual(0, workflow_control.main(prefix + ["dispatchable"]))
            self.assertEqual(0, workflow_control.main(prefix + ["event", "1", "start"]))
            self.assertEqual(0, workflow_control.main(prefix + ["event", "1", "start", "--write"]))
            with mock.patch.object(workflow_control, "_detect_vcs", return_value="git"):
                self.assertEqual(0, workflow_control.main(prefix + ["recover"]))
            self.assertNotIn("verify_config_decision", path.read_text(encoding="utf-8"))

    def test_skip_decision_allows_dispatch_without_verify_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")

            self.assertEqual(
                0,
                workflow_control.main(
                    [
                        str(path),
                        "verify-config-decision",
                        "--choice",
                        "skip",
                        "--write",
                    ]
                ),
            )
            self.assertIn(
                "- verify_config_decision: 跳过",
                path.read_text(encoding="utf-8"),
            )
            self.assertEqual(0, workflow_control.main([str(path), "dispatchable"]))
            self.assertEqual(
                0,
                workflow_control.main(
                    [
                        "--governance-profile",
                        "tooling",
                        str(path),
                        "event",
                        "1",
                        "start",
                        "--write",
                    ]
                ),
            )

    def test_initialize_decision_requires_existing_verify_config(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "tasks.md"
            original = tasks_text({1: "未开始"}, {1: []})
            path.write_text(original, encoding="utf-8")

            self.assertEqual(
                2,
                workflow_control.main(
                    [
                        str(path),
                        "verify-config-decision",
                        "--choice",
                        "initialize",
                        "--write",
                    ]
                ),
            )
            self.assertEqual(original, path.read_text(encoding="utf-8"))

            (root / "verify.config.json").write_text("{}", encoding="utf-8")
            self.assertEqual(
                0,
                workflow_control.main(
                    [
                        str(path),
                        "verify-config-decision",
                        "--choice",
                        "initialize",
                        "--write",
                    ]
                ),
            )
            self.assertIn(
                "- verify_config_decision: 初始化",
                path.read_text(encoding="utf-8"),
            )
            self.assertEqual(0, workflow_control.main([str(path), "dispatchable"]))

    def test_cli_uses_atomic_writer_and_persists_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            result = workflow_control.main(
                [str(path), "event", "1", "failure", "--write"]
            )
            self.assertEqual(0, result)
            persisted = path.read_text(encoding="utf-8")
            self.assertIn("- attempts：1", persisted)
            self.assertEqual([], list(path.parent.glob(".tasks.md.*")))

    def test_cli_writes_unified_change_tasks_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = (
                Path(temp_dir)
                / "openspec"
                / "changes"
                / "1-example-change"
                / "tasks.md"
            )
            path.parent.mkdir(parents=True)
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            run_dir, report_path = runtime_verify_fixture(Path(temp_dir))
            result = workflow_control.main(
                [
                    str(path),
                    "event",
                    "1",
                    "quality_passed",
                    "--write",
                    "--verify-report",
                    str(report_path),
                    "--run-dir",
                    str(run_dir),
                ]
            )
            self.assertEqual(0, result)
            self.assertIn(
                "- control_stage：quality_passed",
                path.read_text(encoding="utf-8"),
            )

    def test_legacy_tasks_path_remains_readable_for_migration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = (
                Path(temp_dir)
                / "docs"
                / "design-docs"
                / "module"
                / "legacy-change"
                / "tasks.md"
            )
            path.parent.mkdir(parents=True)
            path.write_text(
                tasks_text({1: "完成", 2: "未开始"}, {1: [], 2: [1]}),
                encoding="utf-8",
            )
            (path.parent / "verify.config.json").write_text("{}", encoding="utf-8")
            self.assertEqual(0, workflow_control.main([str(path), "waves"]))
            self.assertEqual(
                0,
                workflow_control.main([str(path), "recover", "--merged", "1"]),
            )

    def test_rejects_nonstandard_task_document_name(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "work-items.md"
            path.write_text(tasks_text({1: "未开始"}, {1: []}), encoding="utf-8")
            self.assertEqual(2, workflow_control.main([str(path), "waves"]))

    def test_knowledge_sync_task_uses_normal_dag_and_recovery(self) -> None:
        text = tasks_text(
            {1: "完成", 2: "未开始", 3: "未开始"},
            {1: [], 2: [1], 3: [2]},
        ).replace("任务 2：测试", "任务 2：同步长期知识")
        tasks = lint_task_deps.parse_tasks(text)
        self.assertEqual([2], workflow_control.dispatchable_tasks(tasks))
        actions = workflow_control.plan_recovery(tasks, set())
        self.assertEqual(
            ["skip", "dispatch", "wait"],
            [action.action for action in actions],
        )

    def test_atomic_write_preserves_permissions_and_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []}).replace("\n", "\r\n")
            path.write_bytes(original.encode("utf-8"))
            path.chmod(0o640)
            original_mode = path.stat().st_mode & 0o777
            workflow_control.main([str(path), "event", "1", "failure", "--write"])
            data = path.read_bytes()
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
            self.assertEqual(original_mode, path.stat().st_mode & 0o777)

    def test_contending_writer_times_out_without_changing_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            (Path(temp_dir) / ".git").mkdir()
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            with workflow_control._task_write_lock(path, 0):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(workflow_control.__file__)),
                        str(path),
                        "event",
                        "1",
                        "failure",
                        "--write",
                        "--lock-timeout",
                        "0.1",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                    env={
                        **os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"
                    },
                )
            self.assertEqual(2, result.returncode)
            self.assertIn(str(workflow_control._task_identity_lock_path(path)), result.stderr)
            self.assertIn("0.1 秒", result.stderr)
            self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_waiting_writer_succeeds_after_lock_release(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            (Path(temp_dir) / ".git").mkdir()
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            with workflow_control._task_write_lock(path, 0):
                helper = (
                    "import os, sys\n"
                    f"sys.path.insert(0, {str(Path(workflow_control.__file__).parent)!r})\n"
                    "import workflow_control\n"
                    "path = workflow_control.Path(sys.argv[1])\n"
                    "lock_path = workflow_control._task_lock_path(path)\n"
                    "with lock_path.open('a+b') as stream:\n"
                    "    stream.seek(0)\n"
                    "    if workflow_control._try_lock(stream):\n"
                    "        workflow_control._unlock(stream)\n"
                    "        raise SystemExit('parent lock was not held')\n"
                    "print('contended', flush=True)\n"
                    "raise SystemExit(workflow_control.main([\n"
                    "    str(path), 'event', '1', 'failure', '--write',\n"
                    "    '--lock-timeout', '2']))\n"
                )
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-c",
                        helper,
                        str(path),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    env={**os.environ, "PYTHONUTF8": "1"},
                )
                self.assertEqual("contended\n", process.stdout.readline())
                self.assertIsNone(process.poll())
            _, stderr = process.communicate(timeout=3)
            self.assertEqual(0, process.returncode, stderr)
            self.assertIn("- attempts：1", path.read_text(encoding="utf-8"))

    def test_lock_path_uses_repository_runtime_directory_and_target_digest(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            roots = [Path(first), Path(second)]
            paths = []
            for root in roots:
                (root / ".git").mkdir()
                path = root / "openspec" / "changes" / "same-name" / "tasks.md"
                path.parent.mkdir(parents=True)
                paths.append(path)

            first_lock = workflow_control._task_lock_path(paths[0])
            second_lock = workflow_control._task_lock_path(paths[1])
            self.assertEqual(
                roots[0] / ".agentic-framework" / "locks", first_lock.parent
            )
            self.assertRegex(first_lock.name, r"^[0-9a-f]{64}\.lock$")
            self.assertNotEqual(first_lock.name, second_lock.name)

            other_change = roots[0] / "openspec" / "changes" / "other" / "tasks.md"
            self.assertNotEqual(
                first_lock.name,
                workflow_control._task_lock_path(other_change).name,
            )

    def test_repository_root_supports_git_worktrees_svn_and_fallback(self) -> None:
        for marker in ("git-directory", "git-file", "svn", "none"):
            with self.subTest(marker=marker), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                path = root / "openspec" / "changes" / "2055-test" / "tasks.md"
                path.parent.mkdir(parents=True)
                if marker == "git-directory":
                    (root / ".git").mkdir()
                elif marker == "git-file":
                    (root / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
                elif marker == "svn":
                    (root / ".svn").mkdir()
                    (root / ".svn" / "wc.db").touch()
                expected = root if marker != "none" else path.parent
                self.assertEqual(expected, workflow_control._repository_root(path))
                original_cwd = Path.cwd()
                try:
                    os.chdir(root)
                    self.assertEqual(
                        expected,
                        workflow_control._repository_root(path.relative_to(root)),
                    )
                finally:
                    os.chdir(original_cwd)
                self.assertEqual(
                    expected / "verify.config.json",
                    workflow_control._verify_config_path(path),
                )
                self.assertEqual(
                    expected / ".agentic-framework" / "locks",
                    workflow_control._task_lock_path(path).parent,
                )

    def test_repository_root_falls_back_to_link_target_repository(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "repository"
            root.mkdir()
            (root / ".git").mkdir()
            target = root / "knowledge"
            target.mkdir()
            entry = base / "entry"
            entry.mkdir()
            link_directory(entry / "openspec", target)
            path = entry / "openspec" / "tasks.md"
            self.assertEqual(root, workflow_control._repository_root(path))

    def test_project_root_alias_retains_runtime_checks_inside_project(self) -> None:
        from scripts.test_framework_packs import write_manifest

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base / "project"
            subprocess.run(
                ["git", "init", str(root)], check=True, capture_output=True
            )
            subprocess.run(
                ["git", "-C", str(root), "-c", "user.name=Test",
                 "-c", "user.email=test@example.com", "commit",
                 "--allow-empty", "-m", "base"],
                check=True, capture_output=True,
            )
            write_manifest(root, packs=["runtime"])
            path = root / "openspec" / "changes" / "2055-test" / "tasks.md"
            path.parent.mkdir(parents=True)
            path.write_text(
                tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
            )
            alias = base / "project-alias"
            link_directory(alias, root)
            entry = alias / path.relative_to(root)
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [str(entry), "route", "--review-profile", "strict",
                         "--execution-mode", "runtime"]
                    ),
                )
            self.assertIn('"path": "runtime-run"', stdout.getvalue())

    def test_knowledge_repository_link_does_not_override_owner_root(self) -> None:
        for target_backend in ("git", "svn"):
            with tempfile.TemporaryDirectory() as temp:
                base = Path(temp)
                target = base / "knowledge"
                target.mkdir()
                marker = target / (
                    ".git" if target_backend == "git" else ".svn"
                )
                marker.mkdir()
                if target_backend == "svn":
                    (marker / "wc.db").touch()
                (target / "verify.config.json").write_text(
                    "knowledge-config", encoding="utf-8"
                )
                task = target / "changes" / "2055-test" / "tasks.md"
                task.parent.mkdir(parents=True)
                task.write_text(
                    tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
                )
                for owner_backend in ("git", "svn", "none"):
                    with self.subTest(
                        target=target_backend, owner=owner_backend
                    ):
                        owner = base / f"owner-{owner_backend}"
                        owner.mkdir()
                        if owner_backend != "none":
                            marker = owner / (
                                ".git" if owner_backend == "git" else ".svn"
                            )
                            marker.mkdir()
                            if owner_backend == "svn":
                                (marker / "wc.db").touch()
                        config = owner / "verify.config.json"
                        config.write_text(owner_backend, encoding="utf-8")
                        link_directory(owner / "openspec", target)
                        path = owner / "openspec" / task.relative_to(target)
                        expected = target if owner_backend == "none" else owner
                        self.assertEqual(
                            expected, workflow_control._repository_root(path)
                        )
                        self.assertEqual(
                            expected / "verify.config.json",
                            workflow_control._verify_config_path(path),
                        )
                        self.assertEqual(
                            expected / ".agentic-framework" / "locks",
                            workflow_control._task_lock_path(path).parent,
                        )
                        expected_text = (
                            "knowledge-config" if owner_backend == "none"
                            else owner_backend
                        )
                        self.assertEqual(
                            expected_text,
                            workflow_control._verify_config_path(path).read_text(
                                encoding="utf-8"
                            ),
                        )

    def test_nested_knowledge_links_keep_outer_owner_scope(self) -> None:
        for backend in ("git", "svn"):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as temp:
                base = Path(temp)
                owner = base / "owner"
                owner.mkdir()
                (owner / ".git").mkdir()
                knowledge = base / "knowledge"
                (knowledge / "changes").mkdir(parents=True)
                marker = knowledge / (".git" if backend == "git" else ".svn")
                marker.mkdir()
                if backend == "svn":
                    (marker / "wc.db").touch()
                body = base / "body"
                body.mkdir()
                (body / "tasks.md").write_text(
                    tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
                )
                link_directory(knowledge / "changes" / "case", body)
                link_directory(owner / "openspec", knowledge)
                path = owner / "openspec" / "changes" / "case" / "tasks.md"
                self.assertEqual(owner, workflow_control._repository_root(path))
                self.assertEqual(
                    owner, workflow_control._task_project_directory(path)
                )
                self.assertEqual(
                    owner / "verify.config.json",
                    workflow_control._verify_config_path(path),
                )
                self.assertEqual(
                    owner / ".agentic-framework" / "locks",
                    workflow_control._task_lock_path(path).parent,
                )

    def test_shared_openspec_link_keeps_project_roots_and_identity_lock(self) -> None:
        with tempfile.TemporaryDirectory(prefix="共享知识 ") as temp:
            base = Path(temp)
            target = base / "knowledge"
            change = target / "changes" / "2055-test"
            change.mkdir(parents=True)
            original = tasks_text({1: "进行中"}, {1: []})
            (change / "tasks.md").write_text(original, encoding="utf-8")
            paths = []
            roots = [base / "git project", base / "svn project"]
            for root in roots:
                root.mkdir()
                if root == roots[0]:
                    (root / ".git").mkdir()
                else:
                    (root / ".svn").mkdir()
                    (root / ".svn" / "wc.db").touch()
                (root / "verify.config.json").write_text("{}", encoding="utf-8")
                link_directory(root / "openspec", target)
                path = root / "openspec" / "changes" / "2055-test" / "tasks.md"
                paths.append(path)
                self.assertEqual(root, workflow_control._repository_root(path))
                self.assertEqual(
                    root / "verify.config.json",
                    workflow_control._verify_config_path(path),
                )
                self.assertEqual(
                    root / ".agentic-framework" / "locks",
                    workflow_control._task_lock_path(path).parent,
                )
            self.assertEqual(
                workflow_control._task_identity_lock_path(paths[0]),
                workflow_control._task_identity_lock_path(paths[1]),
            )
            self.assertNotEqual(
                workflow_control._task_identity_lock_path(paths[0]),
                workflow_control._task_identity_lock_path(change / "other-tasks.md"),
            )
            command = [
                sys.executable, str(Path(workflow_control.__file__)), str(paths[1]),
                "event", "1", "failure", "--write", "--lock-timeout", "0.1",
            ]
            env = {
                **os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            }
            with workflow_control._task_write_lock(paths[0], 0):
                result = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8",
                    check=False, env=env,
                )
            self.assertEqual(2, result.returncode)
            self.assertIn(
                str(workflow_control._task_identity_lock_path(paths[1])),
                result.stderr,
            )
            self.assertIn("0.1 秒", result.stderr)
            self.assertEqual(original, paths[1].read_text(encoding="utf-8"))
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8",
                check=False, env=env,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("- attempts：1", paths[0].read_text(encoding="utf-8"))

    def test_linked_cli_checks_use_logical_project_scope(self) -> None:
        for backend in ("git", "svn"):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as temp:
                base = Path(temp)
                root = base / "project"
                root.mkdir()
                marker = root / (".git" if backend == "git" else ".svn")
                marker.mkdir()
                if backend == "svn":
                    (marker / "wc.db").touch()
                (root / "verify.config.json").write_text("{}", encoding="utf-8")
                target = base / "knowledge" / "changes" / "2055-test"
                target.mkdir(parents=True)
                (target / "tasks.md").write_text(
                    tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
                )
                link_directory(root / "openspec", base / "knowledge")
                path = root / "openspec" / "changes" / "2055-test" / "tasks.md"
                commands = [
                    ["route", "--review-profile", "strict",
                     "--execution-mode", "runtime"],
                    ["recover"],
                    [
                        "init-run", "--run-dir", str(root / "run"),
                        "--run-id", "test", "--profile", "tooling",
                        "--harness", "codex", "--commit-sha", "a" * 40,
                        "--base-commit-sha", "a" * 40, "--spec", "proposal.md",
                        "--agents-file", "AGENTS.md", "--skill-file", "SKILL.md",
                        "--harness-declaration", "harness.json",
                        "--adapter-command", "python", "adapter.py",
                    ],
                ]
                for command in commands:
                    with self.subTest(command=command[0]), mock.patch.object(
                        workflow_control.vcs, "inspect_workspace",
                        return_value={"backend": backend},
                    ) as inspect, mock.patch.object(
                        workflow_control.framework_packs, "require_pack"
                    ) as require_pack, mock.patch.object(
                        workflow_control.runtime_workflow,
                        "initialize_run", return_value={},
                    ) as initialize, mock.patch(
                        "sys.stdout", new_callable=io.StringIO
                    ), mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                        result = workflow_control.main(
                            [str(path), "--vcs-backend", backend, *command]
                        )
                    rejected = backend == "svn" and command[0] != "recover"
                    self.assertEqual(2 if rejected else 0, result, stderr.getvalue())
                    inspect.assert_called_once_with(root, backend)
                    if command[0] == "init-run" or (
                        command[0] == "route" and backend == "git"
                    ):
                        require_pack.assert_called_once_with(root, "runtime")
                    else:
                        require_pack.assert_not_called()
                    if command[0] == "init-run" and not rejected:
                        self.assertEqual(root, initialize.call_args.args[0])
                    else:
                        initialize.assert_not_called()
                    if rejected:
                        self.assertIn("svn", stderr.getvalue().lower())

    def test_linked_cli_rejects_ambiguous_vcs_without_explicit_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            root.mkdir()
            (root / ".git").mkdir()
            target = Path(temp) / "knowledge"
            target.mkdir()
            (target / "tasks.md").write_text(
                tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
            )
            link_directory(root / "openspec", target)
            path = root / "openspec" / "tasks.md"
            error = workflow_control.vcs.VcsError(
                "ambiguous_backend", "inspect_workspace"
            )
            with mock.patch.object(
                workflow_control.vcs, "inspect_workspace", side_effect=error
            ) as inspect, mock.patch(
                "sys.stderr", new_callable=io.StringIO
            ) as stderr:
                self.assertEqual(
                    2,
                    workflow_control.main(
                        [str(path), "route", "--review-profile", "strict"]
                    ),
                )
            inspect.assert_called_once_with(root, None)
            self.assertIn("--vcs-backend git|svn", stderr.getvalue())

    def test_linked_nested_project_keeps_local_pack_and_vcs_boundaries(self) -> None:
        from scripts.test_framework_packs import write_manifest

        with tempfile.TemporaryDirectory() as temp:
            outer = Path(temp) / "outer"
            outer.mkdir()
            (outer / ".git").mkdir()
            inner = outer / "inner"
            inner.mkdir()
            target = Path(temp) / "knowledge"
            target.mkdir()
            (target / "tasks.md").write_text(
                tasks_text({1: "未开始"}, {1: []}), encoding="utf-8"
            )
            link_directory(inner / "openspec", target)
            path = inner / "openspec" / "tasks.md"
            write_manifest(outer, packs=["runtime"])
            write_manifest(inner)
            command = [str(path), "route", "--review-profile", "strict",
                       "--execution-mode", "runtime"]
            with mock.patch.object(
                workflow_control.vcs, "inspect_workspace",
                return_value={"backend": "git"},
            ) as inspect, mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(2, workflow_control.main(command))
            inspect.assert_called_once_with(inner, None)
            self.assertIn("--with runtime", stderr.getvalue())
            (inner / ".svn").mkdir()
            with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(2, workflow_control.main(command))
            self.assertIn("ambiguous_backend", stderr.getvalue())

    def test_identity_lock_is_released_if_project_lock_acquisition_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "tasks.md"
            lock = workflow_control._task_lock_path(path)
            with workflow_control._file_lock(lock, 0, 0, True):
                with self.assertRaises(TimeoutError):
                    with workflow_control._task_write_lock(path, 0):
                        self.fail("Contended project lock was acquired")
                identity = workflow_control._task_identity_lock_path(path)
                with workflow_control._file_lock(identity, 0, 0, True):
                    pass

    def test_cli_python_output_remains_utf8_under_cp936_parent(self) -> None:
        with tempfile.TemporaryDirectory(prefix="中文路径 ") as temp:
            path = Path(temp) / "tasks.md"
            path.write_text(tasks_text({1: "进行中"}, {1: []}), encoding="utf-8")
            script = (
                "import os, subprocess, sys\n"
                "assert sys.stdout.encoding.lower() in ('cp936', 'gbk')\n"
                "result = subprocess.run(sys.argv[1:], capture_output=True, "
                "text=True, encoding='utf-8', "
                "env={**os.environ, 'PYTHONUTF8': '1', "
                "'PYTHONIOENCODING': 'utf-8'})\n"
                "assert result.returncode == 0, result.stderr\n"
                "assert '\\u8fdb\\u884c\\u4e2d' in result.stdout, result.stdout\n"
            )
            result = subprocess.run(
                [sys.executable, "-c", script, sys.executable,
                 str(Path(workflow_control.__file__)), str(path),
                 "event", "1", "failure", "--write"],
                capture_output=True, text=True, encoding="cp936", check=False,
                env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "cp936"},
            )
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("- attempts：1", path.read_text(encoding="utf-8"))

    def test_existing_legacy_lock_is_read_only_compatibility_input(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / ".git").mkdir()
            path = root / "tasks.md"
            legacy = root / ".tasks.md.lock"
            legacy.write_bytes(b"legacy-lock")
            before = legacy.read_bytes()

            with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                with workflow_control._task_write_lock(path, 0):
                    pass

            self.assertEqual(before, legacy.read_bytes())
            self.assertIn("仅兼容加锁读取", stderr.getvalue())
            self.assertTrue(workflow_control._task_lock_path(path).is_file())

    def test_invalid_lock_timeout_fails_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            original = tasks_text({1: "进行中"}, {1: []})
            path.write_text(original, encoding="utf-8")
            for timeout in ("-1", "nan", "inf", "-inf"):
                with self.subTest(timeout=timeout):
                    result = workflow_control.main(
                        [
                            str(path),
                            "event",
                            "1",
                            "failure",
                            "--write",
                            f"--lock-timeout={timeout}",
                        ]
                    )
                    self.assertEqual(2, result)
                    self.assertEqual(original, path.read_text(encoding="utf-8"))

    def test_windows_try_lock_reraises_unexpected_os_error(self) -> None:
        stream = mock.Mock()
        locking = mock.Mock(side_effect=OSError(errno.EIO, "I/O error"))
        fake_msvcrt = types.SimpleNamespace(LK_NBLCK=1, LK_UNLCK=2, locking=locking)
        with mock.patch.object(workflow_control.os, "name", "nt"), mock.patch.dict(
            sys.modules, {"msvcrt": fake_msvcrt}
        ):
            with self.assertRaisesRegex(OSError, "I/O error"):
                workflow_control._try_lock(stream)

    def test_windows_try_lock_treats_access_denied_as_contention(self) -> None:
        stream = mock.Mock()
        locking = mock.Mock(side_effect=OSError(errno.EACCES, "lock violation"))
        fake_msvcrt = types.SimpleNamespace(LK_NBLCK=1, LK_UNLCK=2, locking=locking)
        with mock.patch.object(workflow_control.os, "name", "nt"), mock.patch.dict(
            sys.modules, {"msvcrt": fake_msvcrt}
        ):
            self.assertFalse(workflow_control._try_lock(stream))

    def test_reason_with_backslashes_does_not_corrupt_state_line(self) -> None:
        for reason in (r"C:\1foo", r"\g<0>", r"\1\2"):
            with self.subTest(reason=reason):
                text = tasks_text({1: "进行中"}, {1: []}, attempts=2)
                tasks = lint_task_deps.parse_tasks(text)
                decision = workflow_control.apply_event(tasks, 1, "failure", reason)
                updated = workflow_control.update_task_state(text, decision)
                self.assertIn(f"- 状态：需人工（{reason}）", updated)
                reparsed = lint_task_deps.parse_tasks(updated)
                self.assertEqual(
                    "需人工",
                    workflow_control._states(reparsed)[1],
                )

    def test_manual_event_requires_reason(self) -> None:
        tasks = lint_task_deps.parse_tasks(tasks_text({1: "进行中"}, {1: []}))
        with self.assertRaisesRegex(ValueError, "原因"):
            workflow_control.apply_event(tasks, 1, "manual", "")

    def test_manual_event_moves_to_manual_without_consuming_attempts(
        self,
    ) -> None:
        tasks = lint_task_deps.parse_tasks(
            tasks_text({1: "进行中"}, {1: []}, attempts=1)
        )
        decision = workflow_control.apply_event(
            tasks, 1, "manual", "verify 门禁自身出错"
        )
        self.assertEqual("需人工", decision.state)
        self.assertEqual("manual", decision.control_stage)
        self.assertEqual(1, decision.attempts)

    def test_manual_resolved_event_completes_manual_task(self) -> None:
        text = tasks_text({1: "需人工"}, {1: []})
        text = text.replace("- attempts：0", "- attempts：0\n- control_stage：manual")
        tasks = lint_task_deps.parse_tasks(text)
        decision = workflow_control.apply_event(
            tasks, 1, "manual_resolved", "已人工修复并合并"
        )
        self.assertEqual("完成", decision.state)
        self.assertEqual("completed", decision.control_stage)

    def test_plan_recovery_manual_and_merged_completes(self) -> None:
        tasks = lint_task_deps.parse_tasks(tasks_text({1: "需人工"}, {1: []}))
        actions = workflow_control.plan_recovery(tasks, {1})
        self.assertEqual(
            ("complete", "任务已人工解决并合并"),
            (actions[0].action, actions[0].reason),
        )

    def test_plan_recovery_manual_and_unmerged_returns_manual_action(
        self,
    ) -> None:
        tasks = lint_task_deps.parse_tasks(tasks_text({1: "需人工"}, {1: []}))
        actions = workflow_control.plan_recovery(tasks, set())
        self.assertEqual(
            ("manual", "等待人工处理，处理并合并后重跑 recover"),
            (actions[0].action, actions[0].reason),
        )

    def test_plan_recovery_rejects_contradicting_merge_facts(self) -> None:
        pending = lint_task_deps.parse_tasks(tasks_text({1: "未开始"}, {1: []}))
        with self.assertRaisesRegex(ValueError, "矛盾"):
            workflow_control.plan_recovery(pending, {1})
        blocked = lint_task_deps.parse_tasks(tasks_text({1: "阻塞"}, {1: []}))
        with self.assertRaisesRegex(ValueError, "矛盾"):
            workflow_control.plan_recovery(blocked, {1})

    def test_dispatchable_and_recovery_fail_closed_on_cycle(self) -> None:
        cyclic = lint_task_deps.parse_tasks(
            tasks_text({1: "未开始", 2: "未开始"}, {1: [2], 2: [1]})
        )
        with self.assertRaisesRegex(ValueError, "循环"):
            workflow_control.dispatchable_tasks(cyclic)
        with self.assertRaisesRegex(ValueError, "循环"):
            workflow_control.plan_recovery(cyclic, set())

    def test_missing_status_field_fails_closed(self) -> None:
        text = "### 任务 1：测试\n- depends_on：[]\n"
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "缺少合法状态"):
            workflow_control._states(tasks)

    def test_build_waves_scales_to_hundred_tasks(self) -> None:
        states = {task_id: "未开始" for task_id in range(1, 101)}
        dependencies = {1: []}
        for task_id in range(2, 101):
            dependencies[task_id] = [task_id - 1]
        tasks = lint_task_deps.parse_tasks(tasks_text(states, dependencies))
        waves = workflow_control.build_waves(tasks)
        self.assertEqual([[task_id] for task_id in range(1, 101)], waves)

    def test_update_task_state_preserves_existing_indentation(self) -> None:
        text = (
            "### 任务 1：测试\n\n"
            "  - 状态：进行中\n"
            "  - attempts：2\n"
            "  - depends_on：[]\n"
        )
        tasks = lint_task_deps.parse_tasks(text)
        decision = workflow_control.apply_event(tasks, 1, "failure")
        updated = workflow_control.update_task_state(text, decision)
        self.assertIn("  - 状态：需人工", updated)
        self.assertIn("  - attempts：3", updated)

    def test_update_task_state_preserves_existing_control_stage_indentation(
        self,
    ) -> None:
        text = (
            "### 任务 1：测试\n\n"
            "  - 状态：进行中\n"
            "  - attempts：2\n"
            "  - control_stage：running\n"
            "  - depends_on：[]\n"
        )
        tasks = lint_task_deps.parse_tasks(text)
        decision = workflow_control.apply_event(tasks, 1, "quality_passed")
        updated = workflow_control.update_task_state(text, decision)
        self.assertIn("  - control_stage：quality_passed", updated)

    def test_load_strips_bom_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "tasks.md"
            path.write_bytes(tasks_text({1: "未开始"}, {1: []}).encode("utf-8-sig"))
            text, tasks = workflow_control._load(path)
            self.assertFalse(text.startswith("﻿"))
            self.assertIn(1, tasks)

    def test_attempts_rejects_non_decimal_digit_characters(self) -> None:
        text = tasks_text({1: "进行中"}, {1: []}).replace(
            "- attempts：0", "- attempts：¹"
        )
        tasks = lint_task_deps.parse_tasks(text)
        self.assertTrue("¹".isdigit())
        self.assertFalse("¹".isdecimal())
        with self.assertRaisesRegex(ValueError, "非法 attempts"):
            workflow_control._attempts(tasks[1])


class ApprovalGateVocabularyTest(unittest.TestCase):
    """change 2039：词表与 Production 逐项一致，不新建第二套。"""

    def test_escalation_conditions_equal_production(self) -> None:
        self.assertEqual(
            validate_change.ESCALATION_CONDITIONS,
            workflow_control.ESCALATION_CONDITIONS,
        )

    def test_approval_modes_equal_production(self) -> None:
        self.assertEqual(
            validate_change.APPROVAL_MODES, workflow_control.APPROVAL_MODES
        )

    def test_field_regexes_match_identically(self) -> None:
        samples = [
            "- Escalation: scope-change, irreversible\n",
            "- Approval: granted (scope-change)\n",
            "> 批准模式: per-task\n",
        ]
        for tooling_re, production_re in (
            (workflow_control.ESCALATION_RE, validate_change.ESCALATION_RE),
            (workflow_control.APPROVAL_RE, validate_change.APPROVAL_RE),
            (workflow_control.APPROVAL_MODE_RE, validate_change.APPROVAL_MODE_RE),
        ):
            for sample in samples:
                self.assertEqual(
                    bool(production_re.search(sample)),
                    bool(tooling_re.search(sample)),
                    (production_re.pattern, sample),
                )


def escalated_tasks_text(
    escalation: str = "- Escalation: scope-change",
    approval: str = "",
    mode: str = "",
) -> str:
    """构造带升级声明的两任务文档：任务 1 完成，任务 2 进行中。"""
    header = "# 实施任务清单\n\n"
    if mode:
        header += f"> 批准模式: {mode}\n\n"
    return (
        header
        + "### 任务 1：甲\n- 状态：完成\n- attempts：0\n- depends_on：[]\n"
        + "### 任务 2：乙\n- 状态：进行中\n- attempts：0\n- depends_on：Task 1\n"
        + (escalation + "\n" if escalation else "")
        + (approval + "\n" if approval else "")
    )


class EscalateTransitionTest(unittest.TestCase):
    """进入与恢复转移：语义与 manual 系明确区分，读侧恒 5 态。"""

    def test_escalate_enters_awaiting_approval_via_canonical_state(self) -> None:
        tasks = lint_task_deps.parse_tasks(escalated_tasks_text())
        decision = workflow_control.apply_event(tasks, 2, "escalate")
        # 持久化映射：状态写回规范态「需人工」，待批准经 control_stage 区分
        self.assertEqual("需人工", decision.state)
        self.assertEqual("awaiting_approval", decision.control_stage)
        self.assertIn("待批准 scope-change", decision.reason)

    def test_escalate_requires_declared_condition(self) -> None:
        tasks = lint_task_deps.parse_tasks(escalated_tasks_text(escalation=""))
        with self.assertRaisesRegex(ValueError, "未声明升级条件"):
            workflow_control.apply_event(tasks, 2, "escalate")

    def test_escalate_rejects_illegal_condition(self) -> None:
        tasks = lint_task_deps.parse_tasks(
            escalated_tasks_text(escalation="- Escalation: bogus-id")
        )
        with self.assertRaisesRegex(ValueError, "非法条件"):
            workflow_control.apply_event(tasks, 2, "escalate")

    def test_approval_granted_resumes_with_consistent_evidence(self) -> None:
        text = escalated_tasks_text(approval="- Approval: granted (scope-change)")
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        decision = workflow_control.apply_event(tasks, 2, "approval_granted")
        self.assertEqual("进行中", decision.state)
        self.assertEqual("running", decision.control_stage)

    def test_approval_granted_fails_closed_on_pending(self) -> None:
        text = escalated_tasks_text(approval="- Approval: pending (scope-change)")
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "尚未获批准"):
            workflow_control.apply_event(tasks, 2, "approval_granted")

    def test_approval_granted_fails_closed_on_missing_evidence(self) -> None:
        text = escalated_tasks_text()
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "缺少已批准的 Approval"):
            workflow_control.apply_event(tasks, 2, "approval_granted")

    def test_approval_granted_fails_closed_on_condition_mismatch(self) -> None:
        text = escalated_tasks_text(approval="- Approval: granted (irreversible)")
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "不一致"):
            workflow_control.apply_event(tasks, 2, "approval_granted")

    def test_approval_granted_fails_closed_on_misplaced_declaration(self) -> None:
        text = escalated_tasks_text(approval="  - Approval: granted (scope-change)")
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "格式错位"):
            workflow_control.apply_event(tasks, 2, "approval_granted")

    def test_recovery_distinguishes_awaiting_approval_from_manual(self) -> None:
        text = escalated_tasks_text()
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        actions = {a.task_id: a for a in workflow_control.plan_recovery(tasks, set())}
        self.assertEqual("await_approval", actions[2].action)

    def test_awaiting_approval_blocks_descendants(self) -> None:
        text = escalated_tasks_text() + "### 任务 3：丙\n- 状态：未开始\n- attempts：0\n- depends_on：Task 2\n"
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        decisions = workflow_control.propagate_blocked(tasks)
        self.assertIn(3, [d.task_id for d in decisions])

    def test_awaiting_approval_is_not_dispatchable(self) -> None:
        text = escalated_tasks_text()
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        tasks = lint_task_deps.parse_tasks(text)
        self.assertEqual([], workflow_control.dispatchable_tasks(tasks))

    def test_read_side_states_stay_five(self) -> None:
        self.assertEqual(5, len(lint_task_deps.TASK_STATES))
        self.assertNotIn("待批准", lint_task_deps.TASK_STATES)
        self.assertIsNone(lint_task_deps.parse_state("待批准"))
        # 持久化后的文本读侧仍解析为「需人工」
        text = escalated_tasks_text()
        tasks = lint_task_deps.parse_tasks(text)
        paused = workflow_control.apply_event(tasks, 2, "escalate")
        text = workflow_control.update_task_state(text, paused)
        self.assertEqual("需人工", lint_task_deps.parse_state(
            lint_task_deps.field(lint_task_deps.parse_tasks(text)[2]["body"], "状态")
        ))


class ApprovalGateTest(unittest.TestCase):
    """merge_success 批准门：零触发、risk-triggered 与 per-task 的失败关闭。"""

    def test_zero_trigger_merge_success_unchanged(self) -> None:
        text = escalated_tasks_text(escalation="")
        tasks = lint_task_deps.parse_tasks(text)
        self.assertEqual([], workflow_control.approval_gate_errors(text, tasks, 2))

    def test_escalated_task_requires_approval_to_merge(self) -> None:
        text = escalated_tasks_text()
        tasks = lint_task_deps.parse_tasks(text)
        self.assertTrue(workflow_control.approval_gate_errors(text, tasks, 2))

    def test_escalated_task_merges_with_granted_approval(self) -> None:
        text = escalated_tasks_text(approval="- Approval: granted (scope-change)")
        tasks = lint_task_deps.parse_tasks(text)
        self.assertEqual([], workflow_control.approval_gate_errors(text, tasks, 2))

    def test_per_task_mode_requires_approval_without_escalation(self) -> None:
        text = escalated_tasks_text(escalation="", mode="per-task")
        tasks = lint_task_deps.parse_tasks(text)
        errors = workflow_control.approval_gate_errors(text, tasks, 2)
        self.assertTrue(any("per-task-mode" in e for e in errors), errors)

    def test_per_task_mode_passes_with_per_task_approval(self) -> None:
        text = escalated_tasks_text(
            escalation="",
            approval="- Approval: granted (per-task-mode)",
            mode="per-task",
        )
        tasks = lint_task_deps.parse_tasks(text)
        self.assertEqual([], workflow_control.approval_gate_errors(text, tasks, 2))

    def test_orphan_approval_record_fails_closed(self) -> None:
        text = escalated_tasks_text(
            escalation="", approval="- Approval: granted (无)"
        )
        tasks = lint_task_deps.parse_tasks(text)
        errors = workflow_control.approval_gate_errors(text, tasks, 2)
        self.assertTrue(any("未声明 Escalation" in e for e in errors), errors)

    def test_misplaced_mode_declaration_fails_closed(self) -> None:
        text = escalated_tasks_text(escalation="").replace(
            "### 任务 1", "- 批准模式: per-task\n\n### 任务 1"
        )
        tasks = lint_task_deps.parse_tasks(text)
        with self.assertRaisesRegex(ValueError, "批准模式"):
            workflow_control.approval_gate_errors(text, tasks, 2)

    def test_cross_track_read_consistency(self) -> None:
        """同一份 tasks.md，两轨对升级与批准字段的读取结果一致。"""
        cases = [
            escalated_tasks_text(),
            escalated_tasks_text(approval="- Approval: granted (scope-change)"),
            escalated_tasks_text(approval="- Approval: pending (scope-change)"),
            escalated_tasks_text(approval="- Approval: granted (irreversible)"),
        ]
        for text in cases:
            body = lint_task_deps.parse_tasks(text)[2]["body"]
            # 字段命中数一致
            self.assertEqual(
                len(list(validate_change.ESCALATION_RE.finditer(body))),
                len(list(workflow_control.ESCALATION_RE.finditer(body))),
                text,
            )
            self.assertEqual(
                len(list(validate_change.APPROVAL_RE.finditer(body))),
                len(list(workflow_control.APPROVAL_RE.finditer(body))),
                text,
            )
            # 条件集合解析一致
            production_esc_match = validate_change.ESCALATION_RE.search(body)
            tooling_esc_match = workflow_control.ESCALATION_RE.search(body)
            self.assertEqual(
                production_esc_match is None, tooling_esc_match is None, text
            )
            if production_esc_match is not None:
                self.assertEqual(
                    validate_change._condition_set(production_esc_match.group(1)),
                    workflow_control._condition_set(tooling_esc_match.group(1)),
                    text,
                )
            production_app_match = validate_change.APPROVAL_RE.search(body)
            tooling_app_match = workflow_control.APPROVAL_RE.search(body)
            self.assertEqual(
                production_app_match is None, tooling_app_match is None, text
            )
            if production_app_match is not None:
                self.assertEqual(
                    validate_change._approval_conditions(
                        production_app_match.group("status")
                    ),
                    workflow_control._approval_conditions(
                        tooling_app_match.group("status")
                    ),
                    text,
                )


class GovernanceGuardTest(unittest.TestCase):
    """change 2043：production 守卫挂载，tooling 下全部关闭（降级等价）。"""

    def _repo_with_change(self, body_extra: str = "", review_profile: str = "standard"):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        repo = Path(temp_dir.name)
        change = repo / "openspec" / "changes" / "2099-x"
        change.mkdir(parents=True)
        (change / "tasks.md").write_text(
            "# 实施任务清单\n\n### 任务 1：[completed] 实现\n"
            f"- 依赖: 无\n- review_profile: {review_profile}\n{body_extra}",
            encoding="utf-8",
        )
        return repo, change

    def _body(self, repo: Path, change: Path) -> str:
        return lint_task_deps.parse_tasks(
            (change / "tasks.md").read_text(encoding="utf-8")
        )[1]["body"]

    def test_tooling_disables_all_guards(self) -> None:
        repo, change = self._repo_with_change()
        body = self._body(repo, change)
        self.assertEqual(
            [], governance_guards.plan_gate_errors(repo, change, "tooling")
        )
        self.assertEqual(
            [], governance_guards.task_review_guard_errors(repo, body, 1, "tooling")
        )
        self.assertEqual(
            [], governance_guards.integration_review_guard_errors(
                {"review_profile": "standard"}, "tooling"
            )
        )

    def test_task_review_guard_fails_without_pass_evidence(self) -> None:
        repo, change = self._repo_with_change()
        errors = governance_guards.task_review_guard_errors(
            repo, self._body(repo, change), 1, "production"
        )
        self.assertTrue(any("Task Review 未 PASS" in e for e in errors), errors)

    def test_task_review_guard_fails_on_missing_report(self) -> None:
        repo, change = self._repo_with_change("- Task Review: PASS\n")
        errors = governance_guards.task_review_guard_errors(
            repo, self._body(repo, change), 1, "production"
        )
        self.assertTrue(any("Review Report" in e for e in errors), errors)

    def test_task_review_guard_fails_on_profile_mismatch(self) -> None:
        repo, change = self._repo_with_change(
            "- Task Review: PASS\n- Review Report: review-task-1.json\n",
            review_profile="strict",
        )
        (change.parent.parent.parent / "review-task-1.json").write_text(
            json.dumps({
                "verdict": "PASS", "p0_count": 0, "p1_count": 0,
                "scope": "task", "review_profile": "standard", "round": 0,
            }),
            encoding="utf-8",
        )
        errors = governance_guards.task_review_guard_errors(
            repo, self._body(repo, change), 1, "production"
        )
        self.assertTrue(any("粒度与声明不一致" in e for e in errors), errors)

    def test_task_review_guard_passes_with_consistent_evidence(self) -> None:
        repo, change = self._repo_with_change(
            "- Task Review: PASS\n- Review Report: review-task-1.json\n",
            review_profile="strict",
        )
        (change.parent.parent.parent / "review-task-1.json").write_text(
            json.dumps({
                "verdict": "PASS", "p0_count": 0, "p1_count": 0,
                "scope": "task", "review_profile": "strict", "round": 0,
            }),
            encoding="utf-8",
        )
        self.assertEqual(
            [],
            governance_guards.task_review_guard_errors(
                repo, self._body(repo, change), 1, "production"
            ),
        )

    def test_task_review_guard_rejects_lightweight_under_production(self) -> None:
        repo, change = self._repo_with_change(review_profile="lightweight")
        errors = governance_guards.task_review_guard_errors(
            repo, self._body(repo, change), 1, "production"
        )
        self.assertTrue(any("低于 production 下限" in e for e in errors), errors)

    def test_integration_review_guard_requires_strict(self) -> None:
        self.assertTrue(
            governance_guards.integration_review_guard_errors(
                {"review_profile": "standard"}, "production"
            )
        )
        self.assertEqual(
            [],
            governance_guards.integration_review_guard_errors(
                {"review_profile": "strict"}, "production"
            ),
        )

    def test_plan_gate_blocks_execution_on_plan_failure(self) -> None:
        repo, change = self._repo_with_change()
        # 不完整 Change（缺 proposal/spec/design）→ plan 总门必须失败关闭
        errors = governance_guards.plan_gate_errors(repo, change, "production")
        self.assertTrue(any("Plan 总门未通过" in e for e in errors), errors)


class WritePathUnificationTest(unittest.TestCase):
    """change 2044：状态机是状态字段与任务头标记的唯一写者。"""

    def _decision(self, state: str, task_id: int = 1) -> TaskDecision:
        return workflow_control.TaskDecision(task_id, state, "dispatch", "", 0, "running")

    def test_header_mark_syncs_to_completed(self) -> None:
        text = "### 任务 1：[ ] 实现\n- 状态：未开始\n- attempts：0\n"
        updated = workflow_control.update_task_state(
            text, workflow_control.TaskDecision(1, "完成", "complete", "", 0, "completed")
        )
        self.assertIn("### 任务 1：[x] 实现", updated)
        self.assertIn("- 状态：完成", updated)

    def test_header_mark_syncs_to_unfinished(self) -> None:
        text = "### 任务 1：[x] 实现\n- 状态：完成\n- attempts：0\n"
        updated = workflow_control.update_task_state(
            text, workflow_control.TaskDecision(1, "进行中", "dispatch", "", 0, "running")
        )
        self.assertIn("### 任务 1：[ ] 实现", updated)

    def test_unmarked_header_gets_mark(self) -> None:
        text = "### 任务 1：实现\n- 状态：未开始\n- attempts：0\n"
        updated = workflow_control.update_task_state(
            text, workflow_control.TaskDecision(1, "完成", "complete", "", 0, "completed")
        )
        self.assertIn("### 任务 1：[x] 实现", updated)

    def test_description_preserved_through_sync(self) -> None:
        text = "### 任务 1：[ ] 实现登录功能\n- 状态：未开始\n- attempts：0\n"
        updated = workflow_control.update_task_state(
            text, workflow_control.TaskDecision(1, "完成", "complete", "理由", 1, "completed")
        )
        self.assertIn("### 任务 1：[x] 实现登录功能", updated)
        self.assertIn("- 状态：完成（理由）", updated)
        self.assertIn("- attempts：1", updated)

    def test_update_is_the_only_state_and_mark_writer(self) -> None:
        """状态字段与任务头标记的代码写者只有 update_task_state。"""
        import inspect

        source = inspect.getsource(workflow_control)
        # 构造「- 状态：」写行的位置只有一处（update_task_state）
        self.assertEqual(1, source.count('f"- 状态：'))
        # 任务头标记的写回（[x]/[ ]）只在 update_task_state 内
        self.assertIn('mark = "[x]"', source)
        self.assertEqual(1, source.count('mark = "[x]"'))


if __name__ == "__main__":
    unittest.main()


class NativeRecoverySemanticsTest(unittest.TestCase):
    """change 2048 Task 8：本地集成语义与只读恢复。"""

    def _tasks_with_config(self, temp_dir: str) -> Path:
        path = Path(temp_dir) / "tasks.md"
        path.write_text(tasks_text({1: "进行中", 2: "未开始"}, {1: [], 2: [1]}), encoding="utf-8")
        (Path(temp_dir) / "verify.config.json").write_text("{}", encoding="utf-8")
        return path

    def test_merge_success_documented_as_local_integration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = self._tasks_with_config(temp_dir)
            report = root / "verify-report.json"
            report.write_text(json.dumps(standalone_verify_report()), encoding="utf-8")
            self.assertEqual(
                0,
                workflow_control.main(
                    [str(path), "event", "1", "quality_passed", "--write",
                     "--verify-report", str(report)]
                ),
            )
            with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(
                    0,
                    workflow_control.main(
                        [
                            "--governance-profile",
                            "tooling",
                            str(path),
                            "event",
                            "1",
                            "merge_success",
                            "--write",
                        ]
                    ),
                )
            self.assertIn("本地集成", stderr.getvalue())
            self.assertIn("不等于 SVN 远程提交", stderr.getvalue())

    def test_recover_is_read_only_and_repeatable_without_external_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._tasks_with_config(temp_dir)
            original = path.read_text(encoding="utf-8")
            commands: list[list[str]] = []
            real_run = subprocess.run

            def spy_run(args, *call_args, **kwargs):
                if isinstance(args, (list, tuple)) and args:
                    commands.append(list(args))
                kwargs.setdefault("capture_output", True)
                return real_run(args, *call_args, **kwargs)

            outputs = []
            with mock.patch("subprocess.run", side_effect=spy_run):
                for _ in range(2):
                    with mock.patch(
                        "sys.stdout", new_callable=io.StringIO
                    ) as stdout, mock.patch(
                        "sys.stderr", new_callable=io.StringIO
                    ):
                        self.assertEqual(0, workflow_control.main([str(path), "recover"]))
                    outputs.append(stdout.getvalue())
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(original, path.read_text(encoding="utf-8"))
            # 只读核验：允许探测/查询命令，不允许任何写命令。
            forbidden = {"commit", "update", "push", "revert", "merge", "checkout", "reset"}
            for command in commands:
                self.assertFalse(
                    forbidden.intersection(command),
                    f"recover 触发了外部写入命令：{command}",
                )

    def test_recover_reports_serial_write_limit_on_svn(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._tasks_with_config(temp_dir)
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ), mock.patch("sys.stderr", new_callable=io.StringIO) as stderr, mock.patch(
                "sys.stdout", new_callable=io.StringIO
            ):
                self.assertEqual(0, workflow_control.main([str(path), "recover"]))
            self.assertIn("串行写入", stderr.getvalue())
            self.assertIn("只读", stderr.getvalue())

    def test_recover_command_threads_explicit_vcs_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._tasks_with_config(temp_dir)
            with mock.patch.object(
                workflow_control, "_detect_vcs", return_value="svn"
            ) as detect_spy, mock.patch(
                "sys.stderr", new_callable=io.StringIO
            ), mock.patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(
                    0,
                    workflow_control.main(
                        ["--vcs-backend", "svn", str(path), "recover"]
                    ),
                )
            detect_spy.assert_called_once_with(mock.ANY, "svn")

    def test_recover_never_initializes_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = self._tasks_with_config(temp_dir)
            with mock.patch.object(
                workflow_control, "runtime_workflow"
            ) as runtime_spy, mock.patch("sys.stderr", new_callable=io.StringIO), mock.patch(
                "sys.stdout", new_callable=io.StringIO
            ):
                self.assertEqual(0, workflow_control.main([str(path), "recover"]))
            runtime_spy.initialize_run.assert_not_called()

    def test_inspect_action_names_evidence_to_verify(self) -> None:
        text = tasks_text({1: "进行中"}, {1: []})
        actions = workflow_control.plan_recovery(
            lint_task_deps.parse_tasks(text), set()
        )
        self.assertEqual("inspect", actions[0].action)
        self.assertIn("需核对", actions[0].reason)
        self.assertIn("不依赖对话中的完成声明", actions[0].reason)
