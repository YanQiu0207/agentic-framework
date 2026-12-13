"""Deterministic control-flow decisions for workflow tasks."""

from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import json
import math
import os
import re
import stat
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import lint_task_deps
import governance_guards

_FRAMEWORK_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(_FRAMEWORK_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_FRAMEWORK_SCRIPTS))
import governance_profile
import native_delivery
import framework_packs
import runtime_workflow
import vcs

_LOCK_POLL_INTERVAL_SECONDS = 0.05
_TASK_DOCUMENT_NAME = "tasks.md"
_VERIFY_CONFIG_NAME = "verify.config.json"
_VERIFY_CONFIG_DECISION_FIELD = "verify_config_decision"

# —— 升级与批准词表（change 2039）——
# 逐项抄录自 scripts/validate_change.py:40-113，不自行增删；两侧集合相等、
# 字段形式一致由 scripts/test_workflow_control.py 的断言保证。这些字段只在
# 命中升级条件时生效：未声明的执行路径不经过本段任何分支（零触发等价）。
ESCALATION_CONDITIONS = frozenset(
    {
        "scope-change",
        "irreversible",
        "gate-failure",
        "assumption-broken",
        "user-requested",
        "per-task-mode",
    }
)
NO_ESCALATION_VALUES = {"无", "none"}
APPROVAL_MODES = {"risk-triggered", "per-task"}
ESCALATION_RE = re.compile(
    r"^-\s*Escalation\s*[:：]\s*(\S.*?)\s*$", re.IGNORECASE | re.MULTILINE
)
APPROVAL_RE = re.compile(
    r"^-\s*Approval\s*[:：]\s*(?P<status>\S.*?)\s*$", re.IGNORECASE | re.MULTILINE
)
APPROVAL_MODE_RE = re.compile(
    r"^\s*>\s*批准模式\s*[:：]\s*(?P<value>\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
# 失败关闭探测：缩进、列表标记或错位会让可选门无声消失（与 OPSX053 对齐）。
LOOSE_ESCALATION_RE = re.compile(
    r"^\s*[-*]\s*Escalation\s*[:：]", re.IGNORECASE | re.MULTILINE
)
LOOSE_APPROVAL_RE = re.compile(
    r"^\s*[-*]\s*Approval\s*[:：]", re.IGNORECASE | re.MULTILINE
)
LOOSE_APPROVAL_MODE_RE = re.compile(
    r"^\s*(?:[>*-]\s*)*批准模式\s*[:：]\s*(?P<mode>\S+)",
    re.IGNORECASE | re.MULTILINE,
)


def _condition_set(value: str) -> set[str] | None:
    """Parse a comma-separated condition set, or ``None`` when malformed."""
    normalized = value.strip().casefold()
    if normalized in NO_ESCALATION_VALUES:
        return set()
    conditions = {
        item.strip().casefold() for item in re.split(r"[,，、]", value) if item.strip()
    }
    if not conditions or any(
        not re.fullmatch(r"[a-z][a-z0-9-]*", item) for item in conditions
    ):
        return None
    return conditions


def _approval_conditions(value: str) -> tuple[str, set[str] | None] | None:
    """Parse an Approval value into its status and declared condition set."""
    match = re.fullmatch(
        r"(?P<status>granted|pending)\s*\((?P<conditions>[^)]*)\)",
        value.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    return match.group("status").casefold(), _condition_set(match.group("conditions"))


@dataclass(frozen=True)
class TaskDecision:
    """A validated task transition decision."""

    task_id: int
    state: str
    action: str
    reason: str = ""
    attempts: int = 0
    control_stage: str = ""


@dataclass(frozen=True)
class RecoveryAction:
    """An action required to recover one task after interruption."""

    task_id: int
    action: str
    reason: str = ""


@dataclass(frozen=True)
class ExecutionRoute:
    """The selected delivery path and the conditions that require Runtime."""

    path: str
    runtime_upgrade_reasons: tuple[str, ...]


def select_execution_route(
    review_profile: str,
    *,
    execution_mode: str | None = None,
    parallel_worktree_write: bool = False,
    long_task_recovery: bool = False,
    cross_host_capability_verification: bool = False,
    audit_required: bool = False,
    vcs: str | None = None,
) -> ExecutionRoute:
    """Select the execution path from an explicit mode plus hard requirements.

    未指定 execution_mode 时默认 Native：strict 风险、并行 Worktree 写入与
    普通恢复不再自动升级 Runtime（change 2048）。显式 runtime、项目硬性
    审计要求（audit_required）与跨宿主验证要求是明确的 Runtime 需求；它们
    与显式 native 冲突、或当前 VCS/能力不支持时失败关闭，不静默降级。
    旧 parallel_worktree_write/long_task_recovery 只表示执行需求，由调用
    方解释隔离与恢复语义，不影响路径选择。
    """
    if review_profile not in {"lightweight", "standard", "strict"}:
        raise ValueError(f"非法 review_profile: {review_profile!r}")
    if execution_mode is not None and execution_mode not in {"native", "runtime"}:
        raise ValueError(
            f"非法 execution_mode: {execution_mode!r}，必须为 native 或 runtime"
        )
    requirements: list[str] = []
    if audit_required:
        requirements.append("audit-required")
    if cross_host_capability_verification:
        requirements.append("cross-host-capability-verification")
    if execution_mode == "runtime":
        requirements.insert(0, "explicit-execution-mode")
    if execution_mode == "native" and requirements:
        raise ValueError(
            "execution_mode=native 与明确 Runtime 需求冲突（"
            + "、".join(requirements)
            + "）；须先变更其来源约束再路由，不能在此静默放宽"
        )
    if requirements:
        if vcs not in {"git"}:
            raise ValueError(
                "明确 Runtime 需求（"
                + "、".join(requirements)
                + f"）在当前 VCS（{vcs!r}）下不受支持：完整 Runtime 仅支持 Git；"
                "由用户决定改用不带这些要求的 Native，或更换环境"
            )
        return ExecutionRoute("runtime-run", tuple(requirements))
    return ExecutionRoute("native-delivery", ())


def _states(tasks: dict[int, dict]) -> dict[int, str]:
    states = {}
    for task_id, task in tasks.items():
        state = lint_task_deps.parse_state(lint_task_deps.field(task["body"], "状态"))
        if state is None:
            raise ValueError(f"任务 {task_id} 缺少合法状态")
        states[task_id] = state
    return states


def _attempts(task: dict) -> int:
    value = lint_task_deps.field(task["body"], "attempts")
    if not value:
        return 0
    if not value.isdecimal():
        raise ValueError(f"非法 attempts: {value}")
    return int(value)


def _control_stage(task: dict, state: str) -> str:
    value = lint_task_deps.field(task["body"], "control_stage")
    if value:
        return value
    return {
        "未开始": "pending",
        "进行中": "running",
        "完成": "completed",
        "需人工": "manual",
        "阻塞": "blocked",
    }[state]


def _kahn_waves(tasks: dict[int, dict]) -> list[list[int]]:
    """Layer tasks via Kahn topological sort; raise on cyclic dependencies."""
    remaining = set(tasks)
    completed: set[int] = set()
    waves = []
    while remaining:
        wave = sorted(
            task_id for task_id in remaining if tasks[task_id]["deps"] <= completed
        )
        if not wave:
            raise ValueError("任务依赖存在循环")
        waves.append(wave)
        completed.update(wave)
        remaining.difference_update(wave)
    return waves


def _validate_dependencies(tasks: dict[int, dict]) -> list[list[int]]:
    """Validate dependency fields; reject cycles; return the waves."""
    for task_id, task in tasks.items():
        if not task["has_dep_field"]:
            raise ValueError(f"任务 {task_id} 缺少 depends_on 字段")
        if task.get("dep_error"):
            raise ValueError(task["dep_error"])
        missing = task["deps"] - tasks.keys()
        if missing:
            raise ValueError(f"任务 {task_id} 依赖不存在的任务 {min(missing)}")
    return _kahn_waves(tasks)


def _validate_reason(reason: str) -> None:
    if "\r" in reason or "\n" in reason:
        raise ValueError("原因不能包含换行符")


_VERIFY_RESULT_FIELDS = {
    "name",
    "type",
    "status",
    "detail",
    "value",
    "new_items",
}


def _validate_verify_result(result: object, label: str) -> None:
    """Validate one CheckResult serialized by workflow-verification."""
    if not isinstance(result, dict):
        raise ValueError(f"verify 报告 {label} 必须为对象")
    missing = sorted(_VERIFY_RESULT_FIELDS - set(result))
    if missing:
        raise ValueError(
            f"verify 报告 {label} 缺少必填字段：" + ", ".join(missing)
        )
    unexpected = sorted(set(result) - _VERIFY_RESULT_FIELDS)
    if unexpected:
        raise ValueError(
            f"verify 报告 {label} 包含合同外字段：" + ", ".join(unexpected)
        )
    for field in ("name", "type", "detail"):
        if not isinstance(result[field], str):
            raise ValueError(f"verify 报告 {label}.{field} 必须为字符串")
    if result["status"] != "pass":
        raise ValueError(f"verify 报告 {label}.status 必须为 pass")
    if not isinstance(result["new_items"], list) or any(
        not isinstance(item, str) for item in result["new_items"]
    ):
        raise ValueError(f"verify 报告 {label}.new_items 必须为字符串数组")


def _validate_verify_report(report: object) -> None:
    """Reject a standalone verify report that is not a passing v2 contract.

    The completion gate consumes versioned, subject-bound Native evidence
    (change 2048). Legacy v1 reports stay readable through their historical
    readers only and never upgrade into new completion evidence. Pure
    validation: `report` must already be a parsed dict.
    """
    if not isinstance(report, dict):
        raise ValueError("verify 报告顶层结构必须是 JSON 对象")
    version = report.get("schema_version")
    if version != 2:
        raise ValueError(
            "verify 报告必须是 schema_version 2 的 Native 报告，实际为 "
            f"{version!r}；旧 v1 报告只按旧合同展示历史，不能作为新完成证据"
        )
    subject_id = report.get("subject_id")
    if not isinstance(subject_id, str):
        raise ValueError(f"verify 报告 subject_id 必须为字符串：{subject_id!r}")
    try:
        native_delivery.validate_verify_report(report)
    except native_delivery.NativeDeliveryError as error:
        raise ValueError(f"verify 报告未通过 Native v2 合同：{error}") from error
    if report.get("verdict") != "PASS":
        raise ValueError("verify 报告 verdict 不是 PASS：" f"{report.get('verdict')!r}")
    for field in ("errors", "violations"):
        value = report.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value != 0:
            raise ValueError(f"verify 报告 {field} 必须为整数 0：{value!r}")
    total = report.get("total")
    results = report.get("results")
    if not isinstance(total, int) or isinstance(total, bool) or total < 1:
        raise ValueError(f"verify 报告 total 必须为正整数：{total!r}")
    if not isinstance(results, list) or len(results) != total:
        raise ValueError("verify 报告 results 必须与 total 一致")
    for index, result in enumerate(results):
        _validate_verify_result(result, f"results[{index}]")
    spec_drift = report.get("spec_drift")
    _validate_verify_result(spec_drift, "spec_drift")


def build_waves(tasks: dict[int, dict]) -> list[list[int]]:
    """Build stable topological waves from parsed tasks."""
    return _validate_dependencies(tasks)


def _task_preamble(text: str) -> str:
    """Return the document portion before the first task section."""
    first_task = lint_task_deps.TASK_HEADER.search(text)
    return text[: first_task.start()] if first_task else text


def _dispatch_budget(text: str) -> dict[str, int]:
    """Read optional shared limits from the authoritative task document."""
    limits = {}
    header_end = len(_task_preamble(text))
    for match in re.finditer(
        r"^[ \t]*(?:[-*>][ \t]*)?dispatch_(max_in_flight|deadline_unix|max_cost_cents)\b[^\r\n]*",
        text, re.MULTILINE | re.IGNORECASE,
    ):
        name = match[1].lower()
        field = re.fullmatch(r"-[ \t]*\w+[ \t]*[:：][ \t]*([0-9]+)", match[0].strip())
        if match.start() >= header_end or name in limits or not field or int(field[1]) < 1:
            raise ValueError(f"dispatch_{name} 必须在 tasks.md 头部唯一声明为正整数")
        limits[name] = int(field[1])
    return limits


def _dispatch_slots(
    tasks: dict[int, dict], limits: dict[str, int], spent_cents: int | None,
    *, retry: bool = False,
) -> tuple[int, str]:
    """Return available slots and the reason to wait once they are consumed."""
    if "max_cost_cents" in limits:
        if spent_cents is None or spent_cents < 0:
            raise ValueError("费用预算需要宿主提供非负累计费用 --spent-cents")
        if spent_cents >= limits["max_cost_cents"]:
            return 0, "派发费用预算已耗尽"
    if "deadline_unix" in limits and time.time() >= limits["deadline_unix"]:
        return 0, "已到派发截止时间"
    if "max_in_flight" not in limits:
        return len(tasks), ""
    running = sum(state == "进行中" for state in _states(tasks).values())
    # A retry keeps the current task's slot, not a second slot.
    slots = limits["max_in_flight"] - running + int(retry)
    return max(0, slots), "在途任务已达上限"


def _verify_config_path(tasks_path: Path) -> Path:
    """Return the Verify configuration path for a task document's repository."""
    return _repository_root(tasks_path) / _VERIFY_CONFIG_NAME


def _record_verify_config_decision(
    tasks_path: Path, text: str, choice: str
) -> tuple[str, str]:
    """Validate and persist a user's initialization or skip decision."""
    config_path = _verify_config_path(tasks_path)
    if choice == "initialize":
        if not config_path.is_file():
            raise ValueError(
                f"不能记录「初始化」：{config_path} 尚不存在。"
                "请先运行 /verify-config。"
            )
        decision = "初始化"
    else:
        if config_path.is_file():
            raise ValueError(
                f"不能记录「跳过」：{config_path} 已存在，无需跳过配置验证。"
            )
        decision = "跳过"
    return _update_verify_config_decision(text, decision), decision


def _update_verify_config_decision(text: str, decision: str) -> str:
    """Replace or insert the global Verify configuration decision in ``tasks.md``."""
    preamble = _task_preamble(text)
    pattern = _field_pattern(_VERIFY_CONFIG_DECISION_FIELD)
    matches = list(pattern.finditer(preamble))
    if len(matches) > 1:
        raise ValueError("verify_config_decision 只能记录一次")
    newline = "\r\n" if "\r\n" in text else "\n"
    line = f"- {_VERIFY_CONFIG_DECISION_FIELD}: {decision}"
    if matches:
        match = matches[0]
        replacement = f"{match.group(1)}{line}"
        return text[: match.start()] + replacement + text[match.end() :]
    first_task = lint_task_deps.TASK_HEADER.search(text)
    if first_task is None:
        raise ValueError("未解析到任何任务")
    prefix = text[: first_task.start()].rstrip("\r\n")
    suffix = text[first_task.start() :]
    return f"{prefix}{newline}{newline}{line}{newline}{newline}{suffix}"


def dispatchable_tasks(tasks: dict[int, dict]) -> list[int]:
    """Return pending tasks whose dependencies are complete."""
    _validate_dependencies(tasks)
    states = _states(tasks)
    return [
        task_id
        for task_id in sorted(tasks)
        if states[task_id] == "未开始"
        and all(states[dependency] == "完成" for dependency in tasks[task_id]["deps"])
    ]


_VALID_TRANSITIONS = {
    ("未开始", "pending", "start"),
    ("进行中", "running", "failure"),
    ("进行中", "running", "quality_passed"),
    ("进行中", "running", "manual"),
    ("进行中", "running", "escalate"),
    ("进行中", "quality_passed", "merge_success"),
    ("进行中", "quality_passed", "merge_failure"),
    ("需人工", "manual", "manual_resolved"),
    ("需人工", "awaiting_approval", "approval_granted"),
    ("阻塞", "blocked", "unblock"),
}


def _require_completed_dependencies(
    tasks: dict[int, dict], task_id: int, state: str, event: str
) -> None:
    """Raise unless every dependency of task_id is already 完成."""
    states = _states(tasks)
    if any(states[dependency] != "完成" for dependency in tasks[task_id]["deps"]):
        raise ValueError(
            f"任务 {task_id} 的前置依赖尚未全部完成，无法从 {state} 执行 {event}"
        )


def _handle_start(
    tasks: dict[int, dict],
    task_id: int,
    state: str,
    reason: str,
    attempts: int,
) -> TaskDecision:
    _require_completed_dependencies(tasks, task_id, state, "start")
    return TaskDecision(task_id, "进行中", "dispatch", reason, attempts, "running")


def _handle_quality_passed(task_id: int, reason: str, attempts: int) -> TaskDecision:
    return TaskDecision(task_id, "进行中", "merge", reason, attempts, "quality_passed")


def _handle_merge_success(task_id: int, reason: str, attempts: int) -> TaskDecision:
    return TaskDecision(task_id, "完成", "complete", reason, attempts, "completed")


def _handle_merge_failure(task_id: int, reason: str, attempts: int) -> TaskDecision:
    return TaskDecision(task_id, "需人工", "manual", reason, attempts, "manual")


def _handle_manual(task_id: int, reason: str, attempts: int) -> TaskDecision:
    if not reason:
        raise ValueError(f"任务 {task_id} 的 manual 事件必须提供原因")
    return TaskDecision(task_id, "需人工", "manual", reason, attempts, "manual")


def _handle_manual_resolved(task_id: int, reason: str, attempts: int) -> TaskDecision:
    return TaskDecision(task_id, "完成", "complete", reason, attempts, "completed")


def _handle_unblock(
    tasks: dict[int, dict],
    task_id: int,
    state: str,
    reason: str,
    attempts: int,
) -> TaskDecision:
    _require_completed_dependencies(tasks, task_id, state, "unblock")
    return TaskDecision(task_id, "未开始", "unblock", reason, attempts, "pending")


def _escalation_declaration_errors(task_id: int, body: str) -> list[str]:
    """校验任务块内的 Escalation 声明形式，返回错误列表（空为合规）。

    缩进、列表标记或重复声明都失败关闭——升级门写错位置的默认后果是
    静默消失（与 OPSX053 的方向对齐）。
    """
    strict = list(ESCALATION_RE.finditer(body))
    loose = list(LOOSE_ESCALATION_RE.finditer(body))
    if len(loose) > len(strict):
        return [f"任务 {task_id} 的 Escalation 声明格式错位（缩进或列表式）"]
    if len(strict) > 1:
        return [f"任务 {task_id} 的 Escalation 声明重复"]
    if not strict:
        return []
    conditions = _condition_set(strict[0].group(1))
    if conditions is None:
        return [f"任务 {task_id} 的 Escalation 条件格式非法"]
    unknown = conditions - ESCALATION_CONDITIONS
    if unknown:
        return [f"任务 {task_id} 的 Escalation 包含非法条件：{', '.join(sorted(unknown))}"]
    return []


def _declared_conditions(body: str) -> set[str]:
    """取任务块内已声明且合规的升级条件集合（无声明或「无」为空集）。"""
    match = ESCALATION_RE.search(body)
    if match is None:
        return set()
    return _condition_set(match.group(1)) or set()


def _approval_evidence_errors(task_id: int, body: str, mode: str) -> list[str]:
    """校验批准证据，语义镜像 Production 的 OPSX052/053/054 逐条判定。

    expected_conditions = 声明的 Escalation 条件（per-task 模式下缺省为
    {per-task-mode}）；缺失、pending、条件非法、条件不一致、未升级却挂
    批准记录，全部失败关闭。
    """
    strict = list(APPROVAL_RE.finditer(body))
    loose = list(LOOSE_APPROVAL_RE.finditer(body))
    if len(loose) > len(strict):
        return [f"任务 {task_id} 的 Approval 声明格式错位（缩进或列表式）"]
    escalation = _declared_conditions(body)
    requires_approval = bool(escalation) or mode == "per-task"
    expected_conditions = escalation or (
        {"per-task-mode"} if mode == "per-task" else set()
    )
    if not strict:
        if requires_approval:
            missing = ", ".join(sorted(expected_conditions))
            return [f"任务 {task_id} 缺少已批准的 Approval 记录：{missing}"]
        return []
    if len(strict) != 1:
        return [f"任务 {task_id} 的 Approval 声明重复"]
    approval = _approval_conditions(strict[0].group("status"))
    if approval is None:
        return [f"任务 {task_id} 的 Approval 必须为 granted 或 pending 并携带条件 ID"]
    status, approval_conditions = approval
    if approval_conditions is None:
        return [f"任务 {task_id} 的 Approval 条件格式非法"]
    unknown = approval_conditions - ESCALATION_CONDITIONS
    if unknown:
        return [f"任务 {task_id} 的 Approval 包含非法条件：{', '.join(sorted(unknown))}"]
    if approval_conditions != expected_conditions:
        expected = ", ".join(sorted(expected_conditions)) or "无"
        actual = ", ".join(sorted(approval_conditions)) or "无"
        return [f"任务 {task_id} 的 Approval 条件与 Escalation 不一致：期望 {expected}，实际 {actual}"]
    if requires_approval and status != "granted":
        missing = ", ".join(sorted(expected_conditions))
        return [f"任务 {task_id} 的 Approval 尚未获批准：{missing}"]
    if not requires_approval:
        return [f"任务 {task_id} 未声明 Escalation，却存在 Approval 记录"]
    return []


def approval_mode(text: str) -> str:
    """读取 tasks.md 头部的批准模式声明；错位或非法时抛 ValueError。"""
    first_task = lint_task_deps.TASK_HEADER.search(text)
    header = text[: first_task.start()] if first_task else text
    matches = list(APPROVAL_MODE_RE.finditer(header))
    if len(matches) > 1:
        raise ValueError("批准模式只能声明一次")
    if matches:
        mode = matches[0].group("value").casefold()
        if mode not in APPROVAL_MODES:
            raise ValueError(f"非法批准模式: {mode}")
        return mode
    # 头部未命中：全文有任何形式的命中说明声明错位，不得静默退回默认值。
    if APPROVAL_MODE_RE.search(text) or LOOSE_APPROVAL_MODE_RE.search(text):
        raise ValueError("批准模式声明格式不合法或不在 tasks.md 头部")
    return "risk-triggered"


def approval_gate_errors(text: str, tasks: dict[int, dict], task_id: int) -> list[str]:
    """merge_success 前的批准门：命中升级条件或 per-task 模式时要求批准证据。

    未声明 Escalation 且默认 risk-triggered 时立即返回空列表——默认路径
    不经过任何新增分支（零触发等价）。
    """
    mode = approval_mode(text)
    body = tasks[task_id]["body"]
    declaration_errors = _escalation_declaration_errors(task_id, body)
    if declaration_errors:
        return declaration_errors
    if mode == "risk-triggered" and not _declared_conditions(body):
        approval_strict = list(APPROVAL_RE.finditer(body))
        approval_loose = list(LOOSE_APPROVAL_RE.finditer(body))
        if not approval_strict and not approval_loose:
            return []  # 零触发：无任何升级与批准声明
    return _approval_evidence_errors(task_id, body, mode)


def _handle_escalate(tasks: dict[int, dict], task_id: int, reason: str, attempts: int) -> TaskDecision:
    errors = _escalation_declaration_errors(task_id, tasks[task_id]["body"])
    if errors:
        raise ValueError(errors[0])
    conditions = _declared_conditions(tasks[task_id]["body"])
    if not conditions:
        raise ValueError(f"任务 {task_id} 未声明升级条件，不能进入待批准")
    cause = f"待批准 {', '.join(sorted(conditions))}"
    if reason:
        cause = f"{cause}—{reason}"
    return TaskDecision(task_id, "需人工", "awaiting_approval", cause, attempts, "awaiting_approval")


def _handle_approval_granted(tasks: dict[int, dict], task_id: int, reason: str, attempts: int) -> TaskDecision:
    errors = _escalation_declaration_errors(task_id, tasks[task_id]["body"])
    if errors:
        raise ValueError(errors[0])
    errors = _approval_evidence_errors(task_id, tasks[task_id]["body"], "risk-triggered")
    if errors:
        raise ValueError(errors[0])
    return TaskDecision(
        task_id, "进行中", "resume", reason or "批准证据齐备，恢复执行", attempts, "running"
    )


def _handle_failure(
    task_id: int, reason: str, attempts: int, max_attempts: int
) -> TaskDecision:
    attempts += 1
    if attempts <= max_attempts:
        return TaskDecision(task_id, "进行中", "retry", reason, attempts, "running")
    exhausted = reason or f"修复次数已耗尽（{attempts - 1}/{max_attempts}）"
    return TaskDecision(task_id, "需人工", "manual", exhausted, attempts, "manual")


def apply_event(
    tasks: dict[int, dict],
    task_id: int,
    event: str,
    reason: str = "",
    max_attempts: int = 2,
) -> TaskDecision:
    """Validate one orchestration event against persisted task state."""
    if task_id not in tasks:
        raise ValueError(f"找不到任务 {task_id}")
    _validate_dependencies(tasks)
    if max_attempts < 0:
        raise ValueError("最大修复次数不能为负数")
    _validate_reason(reason)
    state = _states(tasks)[task_id]
    attempts = _attempts(tasks[task_id])
    stage = _control_stage(tasks[task_id], state)
    if (state, stage, event) not in _VALID_TRANSITIONS:
        raise ValueError(f"任务 {task_id} 不允许从 {state}/{stage} 执行 {event}")
    if event == "start":
        return _handle_start(tasks, task_id, state, reason, attempts)
    if event == "quality_passed":
        return _handle_quality_passed(task_id, reason, attempts)
    if event == "merge_success":
        return _handle_merge_success(task_id, reason, attempts)
    if event == "merge_failure":
        return _handle_merge_failure(task_id, reason, attempts)
    if event == "manual":
        return _handle_manual(task_id, reason, attempts)
    if event == "manual_resolved":
        return _handle_manual_resolved(task_id, reason, attempts)
    if event == "unblock":
        return _handle_unblock(tasks, task_id, state, reason, attempts)
    if event == "escalate":
        return _handle_escalate(tasks, task_id, reason, attempts)
    if event == "approval_granted":
        return _handle_approval_granted(tasks, task_id, reason, attempts)
    if event == "failure":
        return _handle_failure(task_id, reason, attempts, max_attempts)
    raise ValueError(f"未知事件: {event}")


def propagate_blocked(tasks: dict[int, dict]) -> list[TaskDecision]:
    """Return decisions that recursively block descendants of failed tasks."""
    _validate_dependencies(tasks)
    states = _states(tasks)
    decisions = []
    changed = True
    while changed:
        changed = False
        for task_id in sorted(tasks):
            if states[task_id] in {"完成", "需人工", "阻塞"}:
                continue
            blockers = sorted(
                dependency
                for dependency in tasks[task_id]["deps"]
                if states[dependency] in {"需人工", "阻塞"}
            )
            if not blockers:
                continue
            states[task_id] = "阻塞"
            decisions.append(
                TaskDecision(
                    task_id,
                    "阻塞",
                    "block",
                    f"上游 Task {blockers[0]} 未合并",
                    _attempts(tasks[task_id]),
                    "blocked",
                )
            )
            changed = True
    return decisions


def _check_merge_state_conflict(
    task_id: int, state: str, merged_task_ids: set[int]
) -> None:
    """Reject external merge facts that contradict persisted state."""
    if state in {"未开始", "阻塞"} and task_id in merged_task_ids:
        raise ValueError(
            f"任务 {task_id} 状态为 {state} 但出现在已合并集合中，"
            "外部合并事实与持久化状态矛盾"
        )


def _recovery_action_for(
    task_id: int,
    state: str,
    stage: str,
    merged_task_ids: set[int],
    deps_complete: bool,
) -> RecoveryAction:
    """Decide one task's recovery action by its own state, in priority order."""
    if state == "完成":
        return RecoveryAction(task_id, "skip", "任务已完成")
    if state == "需人工" and stage == "awaiting_approval":
        return RecoveryAction(
            task_id,
            "await_approval",
            "等待批准证据，批准后执行 event approval_granted 恢复",
        )
    if state == "需人工" and task_id in merged_task_ids:
        return RecoveryAction(task_id, "complete", "任务已人工解决并合并")
    if state == "需人工":
        return RecoveryAction(
            task_id, "manual", "等待人工处理，处理并合并后重跑 recover"
        )
    if state == "进行中" and task_id in merged_task_ids:
        return RecoveryAction(task_id, "complete", "任务分支已合并")
    if state == "进行中":
        return RecoveryAction(
            task_id,
            "inspect",
            "任务未合并，需核对：以实际产物、验证报告与集成内容为准，"
            "不依赖对话中的完成声明；无副作用的验证可重跑",
        )
    if state == "阻塞" and deps_complete:
        return RecoveryAction(task_id, "unblock", "全部上游已完成")
    if state == "未开始" and deps_complete:
        return RecoveryAction(task_id, "dispatch", "前置依赖已完成")
    return RecoveryAction(task_id, "wait", "前置依赖未完成")


def plan_recovery(
    tasks: dict[int, dict], merged_task_ids: set[int]
) -> list[RecoveryAction]:
    """Plan recovery using task state and externally supplied merge facts."""
    _validate_dependencies(tasks)
    unknown = merged_task_ids - tasks.keys()
    if unknown:
        raise ValueError(f"已合并集合包含未知任务 {min(unknown)}")
    states = _states(tasks)
    stages = {
        task_id: _control_stage(tasks[task_id], states[task_id]) for task_id in tasks
    }
    for task_id in sorted(tasks):
        _check_merge_state_conflict(task_id, states[task_id], merged_task_ids)
    effective = {**states, **{task_id: "完成" for task_id in merged_task_ids}}
    actions = []
    for task_id in sorted(tasks):
        deps_complete = all(
            effective[dependency] == "完成" for dependency in tasks[task_id]["deps"]
        )
        actions.append(
            _recovery_action_for(
                task_id, states[task_id], stages[task_id], merged_task_ids, deps_complete
            )
        )
    return actions


def _task_bounds(text: str, task_id: int) -> tuple[int, int]:
    headers = list(lint_task_deps.TASK_HEADER.finditer(text))
    index = next(
        (
            index
            for index, header in enumerate(headers)
            if int(header.group(1)) == task_id
        ),
        None,
    )
    if index is None:
        raise ValueError(f"找不到任务 {task_id}")
    start = headers[index].end()
    end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
    return start, end


def _field_pattern(name: str) -> re.Pattern[str]:
    """Build a MULTILINE pattern that captures a field line's indent."""
    return re.compile(r"^([ \t]*)-[ \t]*" + name + r"[ \t]*[:：][^\r\n]*", re.MULTILINE)


def _replace_or_insert_after(
    body: str,
    pattern: re.Pattern[str],
    anchor: re.Pattern[str],
    line_text: str,
    newline: str,
) -> str:
    """Replace a field line in place, or insert it right after an anchor line.

    Both branches pass a callable to `re.sub` so `line_text` (which may embed
    caller-supplied text such as a failure reason) is never parsed as a
    backreference template.
    """
    if pattern.search(body):
        return pattern.sub(lambda match: f"{match.group(1)}{line_text}", body, count=1)
    return anchor.sub(
        lambda match: (f"{match.group(0)}{newline}{match.group(1)}{line_text}"),
        body,
        count=1,
    )


def update_task_state(text: str, decision: TaskDecision) -> str:
    """Precisely persist one validated decision without reserializing Markdown.

    写回 `状态`／`attempts`／`control_stage` 三字段，并同步任务头完成标记
    （change 2044）：状态机是任务状态与任务头标记的唯一写者，消除手改。
    """
    _validate_reason(decision.reason)
    start, end = _task_bounds(text, decision.task_id)
    body = text[start:end]
    newline = "\r\n" if "\r\n" in text else "\n"

    status_pattern = _field_pattern("状态")
    if not status_pattern.search(body):
        raise ValueError(f"任务 {decision.task_id} 缺少状态字段")
    status_line = f"- 状态：{decision.state}"
    if decision.reason:
        status_line += f"（{decision.reason}）"
    body = status_pattern.sub(
        lambda match: f"{match.group(1)}{status_line}", body, count=1
    )

    attempts_pattern = _field_pattern("attempts")
    attempts_line = f"- attempts：{decision.attempts}"
    body = _replace_or_insert_after(
        body, attempts_pattern, status_pattern, attempts_line, newline
    )

    stage_pattern = _field_pattern("control_stage")
    stage_line = f"- control_stage：{decision.control_stage}"
    body = _replace_or_insert_after(
        body, stage_pattern, attempts_pattern, stage_line, newline
    )

    # 同步任务头完成标记：状态机是标记的唯一写者（消除手改）。
    mark = "[x]" if decision.state == "完成" else "[ ]"
    header_pattern = re.compile(
        rf"^(###\s*任务\s*{decision.task_id}\s*[:：]\s*)(?:\[[^]]*\])?(.*)$",
        re.MULTILINE,
    )

    def _header_repl(match: re.Match[str]) -> str:
        description = match.group(2)
        suffix = f" {description.lstrip()}" if description.strip() else ""
        return f"{match.group(1)}{mark}{suffix}"

    new_text = text[:start] + body + text[end:]
    return header_pattern.sub(_header_repl, new_text, count=1)


def _load(path: Path) -> tuple[str, dict[int, dict]]:
    if path.name != _TASK_DOCUMENT_NAME:
        raise ValueError(f"任务文档必须命名为 {_TASK_DOCUMENT_NAME}")
    text = path.read_bytes().decode("utf-8-sig")
    tasks = lint_task_deps.parse_tasks(text)
    if not tasks:
        raise ValueError("未解析到任何任务")
    return text, tasks


def _load_verify_report(
    path: Path | None, run_dir: Path | None, task_id: int, attempt: int
) -> dict:
    """Validate a PASS verify report for Native Delivery or a Runtime Run.

    A supplied ``run_dir`` selects the existing Runtime contract: the report
    must be an envelope bound to that Run, Task, and Attempt. Without a Run,
    the controller only validates the standalone verify verdict and never
    creates or records a Runtime artifact.
    """
    if path is None:
        raise ValueError("quality_passed 事件必须提供 --verify-report")
    if run_dir is not None:
        try:
            return runtime_workflow.validate_verify_artifact(
                run_dir, path, str(task_id), attempt
            )
        except runtime_workflow.RuntimeWorkflowError as error:
            raise ValueError(str(error)) from error
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"verify 报告解析失败：{error}") from error
    _validate_verify_report(report)
    return report


def _atomic_write(path: Path, text: str) -> None:
    original_mode = stat.S_IMODE(path.stat().st_mode)
    descriptor, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_name, original_mode)
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def _try_lock(stream) -> bool:
    """Try to acquire an exclusive OS lock without blocking."""
    stream.seek(0)
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno in {errno.EACCES, errno.EAGAIN}:
                return False
            raise
        return True

    import fcntl

    try:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in {errno.EACCES, errno.EAGAIN}:
            return False
        raise
    return True


def _unlock(stream) -> None:
    """Release an exclusive OS lock."""
    stream.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        return

    import fcntl

    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _repository_root(path: Path) -> Path:
    """Find the logical Git/SVN root before following a knowledge link."""
    logical = _task_project_directory(path)
    for candidate in (logical, *logical.parents):
        if (candidate / ".git").exists() or (
            candidate / ".svn" / "wc.db"
        ).is_file():
            return candidate
    resolved = path.resolve(strict=False)
    for candidate in resolved.parents:
        if (candidate / ".git").exists() or (
            candidate / ".svn" / "wc.db"
        ).is_file():
            return candidate
    return resolved.parent


def _task_project_directory(path: Path) -> Path:
    """Keep nested project boundaries outside a linked knowledge directory."""
    logical = Path(os.path.abspath(path)).parent
    ancestors = (logical, *logical.parents)
    knowledge_index = next(
        (index for index, candidate in enumerate(ancestors)
         if candidate.name.casefold() == "openspec"),
        None,
    )
    if knowledge_index is None:
        return logical
    # Only knowledge links change scope; a whole-project alias stays inside it.
    scope = logical
    for candidate in ancestors[:knowledge_index + 1]:
        # Compare one component at a time; Python 3.10/3.11 lack is_junction().
        if candidate.resolve(strict=False) != (
            candidate.parent.resolve(strict=False) / candidate.name
        ):
            scope = candidate.parent
    return scope


def _detect_vcs(directory: Path, backend: str | None = None) -> str | None:
    """经公共 VCS 接口探测目录的后端：'git' / 'svn' / None。

    双 VCS 工作副本不再隐式 Git 优先（change 2048 Task 11）：未显式指定
    backend 时抛 ValueError，由 CLI 以非零退出拒绝。非仓库目录与工具缺失按
    旧行为返回 None——临时目录等场景不干预 route 结果；其余查询失败显式报错。
    """
    cwd = directory.resolve(strict=False)
    try:
        facts = vcs.inspect_workspace(cwd, backend)
    except vcs.VcsError as error:
        if error.code in ("not_working_copy", "tool_missing", "invalid_path"):
            return None
        raise ValueError(
            "无法判定版本控制后端"
            f"（{error.code}: {error.operation}）；"
            "双 VCS 工作副本需用 --vcs-backend git|svn 显式选择"
        ) from error
    return facts["backend"]


def _task_lock_path(path: Path) -> Path:
    """Build a collision-resistant runtime lock path for one tasks.md."""
    resolved = path.resolve(strict=False)
    normalized = os.path.normcase(str(resolved))
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return (
        _repository_root(path)
        / ".agentic-framework"
        / "locks"
        / f"{digest}.lock"
    )


def _task_identity_lock_path(path: Path) -> Path:
    """Coordinate aliases of one real task in the same system temp directory."""
    resolved = path.resolve(strict=False)
    normalized = os.path.normcase(str(resolved))
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return (
        Path(tempfile.gettempdir())
        / "agentic-framework"
        / "workflow-locks"
        / f"{digest}.lock"
    )


@contextlib.contextmanager
def _file_lock(lock_path: Path, deadline: float, timeout: float, create: bool):
    """Acquire one existing or newly created lock without deleting it."""
    if create:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a+b" if create else "r+b"
    with lock_path.open(mode) as stream:
        if create and lock_path.stat().st_size == 0:
            stream.write(b"\0")
            stream.flush()
        while not _try_lock(stream):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"等待写锁 {lock_path} 超时（{timeout:g} 秒）")
            time.sleep(min(_LOCK_POLL_INTERVAL_SECONDS, remaining))
        try:
            yield
        finally:
            _unlock(stream)


@contextlib.contextmanager
def _task_write_lock(path: Path, timeout: float):
    """Acquire the task file's cross-process write lock within timeout."""
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("锁超时必须是大于等于 0 的有限数")
    legacy_path = path.parent / f".{path.name}.lock"
    identity_lock_path = _task_identity_lock_path(path)
    lock_path = _task_lock_path(path)
    deadline = time.monotonic() + timeout
    with contextlib.ExitStack() as stack:
        if legacy_path.exists():
            print(
                f"[workflow-control] 检测到旧任务锁 {legacy_path}；"
                f"仅兼容加锁读取，新锁使用 {lock_path}。",
                file=sys.stderr,
            )
            stack.enter_context(_file_lock(legacy_path, deadline, timeout, False))
        stack.enter_context(
            _file_lock(identity_lock_path, deadline, timeout, True)
        )
        stack.enter_context(_file_lock(lock_path, deadline, timeout, True))
        yield


def _write_decisions(path: Path, text: str, decisions: list[TaskDecision]) -> None:
    for decision in decisions:
        text = update_task_state(text, decision)
    _atomic_write(path, text)


def _build_arg_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for all workflow_control subcommands."""
    parser = argparse.ArgumentParser(description="确定性工作流控制流")
    parser.add_argument("tasks_md", type=Path, help="tasks.md 路径")
    parser.add_argument(
        "--governance-profile",
        choices=("production", "tooling"),
        help="显式指定治理 Profile（覆盖 manifest 读取；change 2041 接入，"
        "门层合并后消费）",
    )
    parser.add_argument(
        "--vcs-backend",
        choices=("git", "svn"),
        help="显式选择版本控制后端；Git 与 SVN 并存时必须指定，"
        "否则 route/recover 拒绝隐式 Git 优先（change 2048）",
    )
    parser.add_argument("--spent-cents", type=int, help="宿主观测的全部任务累计费用（分）")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("waves", help="输出稳定拓扑波次")
    subparsers.add_parser("dispatchable", help="输出当前可调度任务")
    route_parser = subparsers.add_parser("route", help="选择 Native Delivery 或 Runtime Run")
    route_parser.add_argument(
        "--review-profile",
        choices=("lightweight", "standard", "strict"),
        required=True,
    )
    route_parser.add_argument(
        "--execution-mode",
        choices=("native", "runtime"),
        help="显式执行模式；未指定时默认 native（change 2048）",
    )
    route_parser.add_argument("--parallel-worktree-write", action="store_true")
    route_parser.add_argument("--long-task-recovery", action="store_true")
    route_parser.add_argument(
        "--cross-host-capability-verification", action="store_true"
    )
    route_parser.add_argument("--audit-required", action="store_true")
    event_parser = subparsers.add_parser("event", help="应用任务控制流事件")
    event_parser.add_argument("task_id", type=int)
    event_parser.add_argument(
        "event",
        choices=(
            "start",
            "failure",
            "quality_passed",
            "merge_success",
            "merge_failure",
            "manual",
            "manual_resolved",
            "unblock",
            "escalate",
            "approval_granted",
        ),
    )
    event_parser.add_argument("--max-attempts", type=int, default=2)
    event_parser.add_argument("--reason", default="")
    event_parser.add_argument("--write", action="store_true")
    event_parser.add_argument("--lock-timeout", type=float, default=10.0)
    event_parser.add_argument("--verify-report", type=Path, default=None)
    event_parser.add_argument(
        "--require-verify", action="store_true",
        help="用户明确要求 Verify 时强制验证报告",
    )
    event_parser.add_argument("--run-dir", type=Path)
    init_parser = subparsers.add_parser("init-run", help="初始化并探测 Runtime Run")
    init_parser.add_argument("--run-dir", type=Path, required=True)
    init_parser.add_argument("--run-id", required=True)
    init_parser.add_argument(
        "--profile", choices=("production", "tooling"), required=True
    )
    init_parser.add_argument("--harness", required=True)
    init_parser.add_argument("--commit-sha", required=True)
    init_parser.add_argument("--base-commit-sha", required=True)
    init_parser.add_argument("--max-attempts", type=int, default=2)
    init_parser.add_argument("--verify-config", type=Path)
    init_parser.add_argument("--spec", type=Path, required=True)
    init_parser.add_argument("--agents-file", type=Path, required=True)
    init_parser.add_argument("--skill-file", type=Path, required=True)
    init_parser.add_argument("--harness-declaration", type=Path, required=True)
    init_parser.add_argument("--adapter-command", nargs="+", required=True)
    init_parser.add_argument("--required-capability", action="append", default=[])
    init_parser.add_argument("--optional-capability", action="append", default=[])
    decision_parser = subparsers.add_parser(
        "verify-config-decision", help="记录用户的 Verify 配置选择"
    )
    decision_parser.add_argument(
        "--choice", choices=("initialize", "skip"), required=True
    )
    decision_parser.add_argument("--write", action="store_true", required=True)
    decision_parser.add_argument("--lock-timeout", type=float, default=10.0)
    block_parser = subparsers.add_parser("block", help="传播下游阻塞")
    block_parser.add_argument("--write", action="store_true")
    block_parser.add_argument("--lock-timeout", type=float, default=10.0)
    recovery_parser = subparsers.add_parser("recover", help="输出中断恢复计划")
    recovery_parser.add_argument("--merged", nargs="*", type=int, default=[])
    return parser


def _event_governance_errors(
    args, text: str, tasks: dict[int, dict]
) -> list[str]:
    """start／merge_success 的治理守卫：先批准门（2039），再 Profile 守卫（2043）。

    Profile 无法取得时失败关闭——不能确认当前不是 production 就不能放行。
    守卫只增前置条件；`tooling` 下全部为空，与纯 Tooling 行为一致。
    """
    errors: list[str] = []
    if args.event == "merge_success":
        errors.extend(approval_gate_errors(text, tasks, args.task_id))
    if args.event in {"start", "merge_success"}:
        try:
            profile = governance_profile.read_profile(
                args.tasks_md.parent, args.governance_profile
            )
        except governance_profile.GovernanceProfileError as error:
            raise ValueError(f"无法取得治理 Profile：{error}") from error
        errors.extend(
            governance_guards.guard_errors(
                tasks,
                args.task_id,
                args.event,
                profile,
                _repository_root(args.tasks_md),
                args.tasks_md.parent,
            )
        )
    return errors


def _event_decision(args, text: str, tasks: dict[int, dict]) -> TaskDecision:
    """Use the same gates for previews and for decisions under the write lock."""
    guard_errors = _event_governance_errors(args, text, tasks)
    if guard_errors:
        raise ValueError(guard_errors[0])
    decision = apply_event(tasks, args.task_id, args.event, args.reason, args.max_attempts)
    if decision.action not in {"dispatch", "resume", "retry"}:
        return decision
    limits = _dispatch_budget(text)
    if not limits:
        return decision
    retry = decision.action == "retry"
    if retry and decision.attempts > 1:
        previous = lint_task_deps.field(tasks[args.task_id]["body"], "状态")
        if not args.reason.strip() or previous == f"进行中（{args.reason}）":
            return _handle_manual(
                args.task_id, f"连续失败无新证据：{args.reason}", decision.attempts
            )
    slots, reason = _dispatch_slots(tasks, limits, args.spent_cents, retry=retry)
    if not slots:
        raise ValueError(reason)
    return decision


def main(argv: list[str]) -> int:
    """Run the workflow control CLI."""
    args = _build_arg_parser().parse_args(argv)
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")  # 避免 Windows 控制台中文乱码
        if args.command == "init-run":
            repo = _repository_root(args.tasks_md)
            task_directory = _task_project_directory(args.tasks_md)
            framework_packs.require_pack(task_directory, "runtime")
            if _detect_vcs(task_directory, args.vcs_backend) == "svn":
                raise ValueError("完整 Runtime Run 仅支持 Git；SVN 不得降级为 Native Delivery")
            _, tasks = _load(args.tasks_md)
            context = runtime_workflow.initialize_run(
                repo,
                args.run_dir,
                run_id=args.run_id,
                profile=args.profile,
                harness=args.harness,
                commit_sha=args.commit_sha,
                base_commit_sha=args.base_commit_sha,
                max_attempts=args.max_attempts,
                verify_config=args.verify_config,
                tasks_path=args.tasks_md,
                task_ids=[str(task_id) for task_id in sorted(tasks)],
                spec_path=args.spec,
                agents_path=args.agents_file,
                skill_path=args.skill_file,
                declaration_path=args.harness_declaration,
                adapter_command=args.adapter_command,
                required_capabilities=args.required_capability,
                optional_capabilities=args.optional_capability,
            )
            print(json.dumps(context, ensure_ascii=False, indent=2))
            return 0
        is_write = (
            args.command
            in {
                "event",
                "block",
                "verify-config-decision",
            }
            and args.write
        )
        if is_write:
            with _task_write_lock(args.tasks_md, args.lock_timeout):
                text, tasks = _load(args.tasks_md)
                if args.command == "verify-config-decision":
                    updated, decision = _record_verify_config_decision(
                        args.tasks_md, text, args.choice
                    )
                    _atomic_write(args.tasks_md, updated)
                    output = {"verify_config_decision": decision}
                elif args.command == "event":
                    attempt = _attempts(tasks[args.task_id]) + 1
                    verify_requested = (
                        args.require_verify or args.verify_report is not None
                    )
                    if args.event == "quality_passed" and verify_requested:
                        _load_verify_report(
                            args.verify_report,
                            args.run_dir,
                            args.task_id,
                            attempt,
                        )
                    decision = _event_decision(args, text, tasks)
                    output = asdict(decision)
                    if (
                        args.event == "quality_passed" and verify_requested
                        and args.run_dir is not None
                    ):
                        runtime_workflow.record_quality_passed(
                            args.run_dir,
                            args.verify_report,
                            str(args.task_id),
                            attempt,
                        )
                    if args.event in {"start", "failure"} and args.run_dir is not None:
                        runtime_workflow.record_task_control(
                            args.run_dir, str(args.task_id), attempt, args.event,
                            args.reason, decision.control_stage,
                        )
                    _write_decisions(args.tasks_md, text, [decision])
                    if args.event == "quality_passed" and not verify_requested:
                        print(
                            "[workflow-control] SKIP Verify：用户未要求运行；"
                            "任务检查结果不代表 Verify PASS。", file=sys.stderr,
                        )
                    if args.event == "merge_success" and args.run_dir is None:
                        # change 2048：本地集成语义——正式交付由交付门另行核验。
                        print(
                            "[workflow-control] merge_success 仅表示任务结果已纳入"
                            "本地集成内容，不等于 SVN 远程提交；正式交付由交付门按"
                            "确切 revision 核验。",
                            file=sys.stderr,
                        )
                else:
                    decisions = propagate_blocked(tasks)
                    output = [asdict(decision) for decision in decisions]
                    _write_decisions(args.tasks_md, text, decisions)
        else:
            text, tasks = _load(args.tasks_md)
            if args.command == "waves":
                output = build_waves(tasks)
            elif args.command == "dispatchable":
                ready = dispatchable_tasks(tasks)
                slots, reason = _dispatch_slots(tasks, _dispatch_budget(text), args.spent_cents)
                output = ready[:slots]
                if len(ready) > slots:
                    print(f"[workflow-control] 后续任务等待：{reason}", file=sys.stderr)
            elif args.command == "route":
                detected_vcs = _detect_vcs(
                    _task_project_directory(args.tasks_md), args.vcs_backend
                )
                selected = select_execution_route(
                    args.review_profile,
                    execution_mode=args.execution_mode,
                    parallel_worktree_write=args.parallel_worktree_write,
                    long_task_recovery=args.long_task_recovery,
                    cross_host_capability_verification=(
                        args.cross_host_capability_verification
                    ),
                    audit_required=args.audit_required,
                    vcs=detected_vcs,
                )
                if selected.path == "runtime-run":
                    framework_packs.require_pack(
                        _task_project_directory(args.tasks_md), "runtime"
                    )
                # 旧并行/恢复 flags 保留为执行需求输入：不再自动升级 Runtime，
                # 由编排方按需使用 Worktree 隔离与恢复规划。
                if selected.path == "native-delivery" and (
                    args.parallel_worktree_write or args.long_task_recovery
                ):
                    legacy = []
                    if args.parallel_worktree_write:
                        legacy.append("--parallel-worktree-write")
                    if args.long_task_recovery:
                        legacy.append("--long-task-recovery")
                    print(
                        "[workflow-control] "
                        + "、".join(legacy)
                        + " 按执行需求记录（Worktree 隔离/恢复规划），"
                        "不再自动升级 Runtime；需要完整执行证据时显式传"
                        " --execution-mode runtime。",
                        file=sys.stderr,
                    )
                output = asdict(selected)
            elif args.command == "event":
                output = asdict(_event_decision(args, text, tasks))
            elif args.command == "block":
                decisions = propagate_blocked(tasks)
                output = [asdict(decision) for decision in decisions]
            elif args.command == "recover":
                detected_vcs = _detect_vcs(
                    _task_project_directory(args.tasks_md), args.vcs_backend
                )
                print(
                    "[workflow-control] recover 只读：核对 tasks 与调用方提供的集成"
                    "事实，不创建 Run、不补历史、不执行 update/commit。",
                    file=sys.stderr,
                )
                if detected_vcs == "svn":
                    print(
                        "[workflow-control] SVN 工作副本按串行写入恢复：计划中的"
                        "更新/提交只由明确的工作流步骤执行，恢复不代执行。",
                        file=sys.stderr,
                    )
                slots, reason = _dispatch_slots(tasks, _dispatch_budget(text), args.spent_cents)
                output = []
                for action in plan_recovery(tasks, set(args.merged)):
                    if action.action == "dispatch":
                        if slots:
                            slots -= 1
                        else:
                            action = RecoveryAction(action.task_id, "wait", reason)
                    output.append(asdict(action))
            else:
                raise ValueError(f"未知命令: {args.command}")
    except (OSError, ValueError, runtime_workflow.RuntimeWorkflowError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
