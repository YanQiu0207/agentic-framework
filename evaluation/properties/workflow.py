"""Check the real automatic task transitions against a small independent oracle."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/workflow-code-generation/scripts"))
import lint_task_deps
import workflow_control


ACTIONS = ("start", "quality_passed", "failure", "merge_success", "merge_failure")
INITIAL = (("未开始", "pending", 0),) * 2  # (implementation, specification)


def expected(state, event):
    """Two retries. Quality success alone is never a completed merge."""
    _, stage, attempts = state
    if stage == "pending" and event == "start":
        return "进行中", "running", 0
    if stage == "running" and event == "failure":
        if attempts == 2:
            return "需人工", "manual", 3
        return "进行中", "running", attempts + 1
    if stage == "running" and event == "quality_passed":
        return "进行中", "quality_passed", attempts
    if stage == "quality_passed" and event == "merge_success":
        return "完成", "completed", attempts
    if stage == "quality_passed" and event == "merge_failure":
        return "需人工", "manual", attempts
    return state


def step(pair, event):
    actual, specification = pair
    state, stage, attempts = actual
    tasks = lint_task_deps.parse_tasks(
        f"### 任务 1：验证\n- 状态：{state}\n- control_stage：{stage}\n"
        f"- attempts：{attempts}\n- depends_on：[]\n"
    )
    try:
        decision = workflow_control.apply_event(tasks, 1, event)
    except ValueError as error:
        if "不允许从" not in str(error):
            raise
        # Rejected events leave the saved state unchanged.
    else:
        actual = decision.state, decision.control_stage, decision.attempts
    return actual, expected(specification, event)


def early_completion(pair, event):
    actual, specification = step(pair, event)
    if event == "quality_passed" and actual[1] == "quality_passed":
        actual = "完成", "completed", actual[2]
    return actual, specification


def extra_retry(pair, event):
    actual, specification = step(pair, event)
    if event == "failure" and pair[0][1:] == ("running", 2):
        actual = "进行中", "running", 3
    return actual, specification


INVARIANTS = {
    "state_and_stage": lambda pair: pair[0][:2] == pair[1][:2],
    "attempts": lambda pair: pair[0][2] == pair[1][2],
}
MUTANTS = {"early_completion": early_completion, "extra_retry": extra_retry}
