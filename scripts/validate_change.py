#!/usr/bin/env python3
"""Validate the deterministic structure of an OPSX change directory."""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import os
import re
import stat
import sys
from pathlib import Path

import knowledge_sync
import native_delivery
import task_ast
import workspace_residue
import governance_profile
from typing import Iterator, Sequence

PHASES = ("plan", "delivery", "archive")
DEPENDENCY_RE = re.compile(
    r"^-\s*(?:依赖|depends_on)\s*[:：]\s*(?P<value>.*)$", re.IGNORECASE
)
REVIEW_RE = re.compile(r"Code\s+Review\s*[:：]\s*(Pending|PASS)\b", re.IGNORECASE)
TASK_REVIEW_PROFILE_RE = re.compile(
    r"^-\s*(?P<field>Review[\s_]+Profile)\s*[:：]\s*(?P<value>\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
TASK_REVIEW_STATUS_RE = re.compile(
    r"^-\s*Task\s+Review\s*[:：]\s*(\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
TASK_REVIEW_REPORT_RE = re.compile(
    r"^-\s*Review\s+Report\s*[:：]\s*(\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
ESCALATION_RE = re.compile(
    r"^-\s*Escalation\s*[:：]\s*(\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
APPROVAL_RE = re.compile(
    r"^-\s*Approval\s*[:：]\s*(?P<status>\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
APPROVAL_MODE_RE = re.compile(
    r"^\s*>\s*批准模式\s*[:：]\s*(?P<value>\S.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
# 失败关闭正则：严格正则不匹配而宽松正则命中时，说明声明带缩进、列表标记或
# 错位——可选字段写错位置的默认后果是升级门无声消失（失败打开），与必填
# 字段的失效方向相反，因此必须报格式错误而非静默放行。探测在剔除围栏后的
# 文本上做，避免代码块里的示例被误报。
LOOSE_ESCALATION_RE = re.compile(
    r"^\s*[-*]\s*Escalation\s*[:：]", re.IGNORECASE | re.MULTILINE
)
LOOSE_APPROVAL_RE = re.compile(
    r"^\s*[-*]\s*Approval\s*[:：]", re.IGNORECASE | re.MULTILINE
)
# tasks.md 头部混用 `> 任务总数：` 与 `- Code Review:`，按类比写成
# `- 批准模式：` 是自然动作；前缀同时接受 `>` 与列表标记。
LOOSE_APPROVAL_MODE_RE = re.compile(
    r"^\s*(?:[>*-]\s*)*批准模式\s*[:：]\s*(?P<mode>\S+)",
    re.IGNORECASE | re.MULTILINE,
)
# 交付证据豁免：复用 Escalation 的「声明字段＋严格／宽松双正则＋失败关闭」
# 机制（change 2038 §6.4 裁决）。严格式要求非空原因；宽松式探测缩进或
# 列表标记错位——豁免字段写错位置会让门禁无声消失（失败打开），必须报
# 格式错误而非静默放行。豁免的记录就是 tasks.md 里这条声明本身（随版本
# 控制历史可审计），无记录的豁免不生效。
DELIVERY_EVIDENCE_WAIVER_RE = re.compile(
    r"^-\s*交付证据豁免\s*[:：]\s*(?P<reason>\S.*?)\s*$", re.MULTILINE
)
LOOSE_DELIVERY_EVIDENCE_WAIVER_RE = re.compile(
    r"^\s*[-*]\s*交付证据豁免\s*[:：]", re.MULTILINE
)
TASK_FILES_RE = re.compile(r"^\s*-\s*文件\s*[:：]\s*(?P<value>.*)$", re.MULTILINE)
BACKTICK_RE = re.compile(r"`([^`]+)`")
SECTION_RE = re.compile(r"^(?P<marks>#{1,6})\s+(?P<title>.+?)\s*$")
CHECKBOX_RE = re.compile(r"^\s*-\s*\[(?P<mark>[ xX])\]")
TICKETED_CHANGE_RE = re.compile(
    r"^(?P<ticket>[0-9]+)-(?P<change_name>" r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+)$"
)
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
GENERATED_KNOWLEDGE_NAMES = {
    "overview.md",
    "interfaces.md",
    "architecture.md",
    "dependencies.md",
    "storage.md",
    "config.md",
    "verification.md",
}
SOURCE_FIELDS = ("source_ref", "source_paths", "generated_at")
QUICK_STATUS_RE = re.compile(
    r"^\s*(?:\*\*)?状态(?:\*\*)?\s*[:：]\s*Quick\s+Draft\s*$",
    re.IGNORECASE,
)
# OPSX056 的 `- 状态:` 取值归类。按前缀匹配，长者优先，允许 `完成（附注）`
# 一类后缀；两个集合都不命中时失败关闭，不静默跳过。
STATE_FIELD_RE = re.compile(r"^\s*-\s*状态\s*[:：]\s*(?P<value>.*)$")
COMPLETED_STATE_PREFIXES = ("已完成", "完成", "completed", "complete", "done", "x")
OPEN_STATE_PREFIXES = (
    "未开始",
    "进行中",
    "需人工",
    "阻塞",
    "pending",
    "blocked",
    "in progress",
    "in-progress",
)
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

# 与 schemas/runtime/run-envelope.schema.json:6-20 的 required 字段列表对齐，
# 该 schema 在 :125 行声明 additionalProperties: false。
_ENVELOPE_TOP_KEYS = frozenset({
    "schema_version", "artifact_type", "artifact_id", "run_id",
    "task_id", "attempt", "profile", "harness", "producer",
    "commit_sha", "config_digest", "created_at", "payload",
})


@dataclasses.dataclass(frozen=True)
class Finding:
    """A deterministic validation finding."""

    rule_id: str
    path: str
    line: int
    message: str
    hint: str

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation of the finding."""
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class ValidationResult:
    """The result of validating one change for one workflow phase."""

    phase: str
    change_type: str
    findings: tuple[Finding, ...]
    waves: tuple[tuple[int, ...], ...] = ()

    @property
    def ok(self) -> bool:
        """Whether validation completed without deterministic violations."""
        return not self.findings

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation of the result."""
        return {
            "ok": self.ok,
            "phase": self.phase,
            "change_type": self.change_type,
            "errors": [finding.to_dict() for finding in self.findings],
            "waves": [list(wave) for wave in self.waves],
        }


@dataclasses.dataclass(frozen=True)
class Task:
    """A task parsed from tasks.md."""

    number: int
    status: str
    description: str
    line: int
    end_line: int
    dependencies: tuple[int, ...]


class InvocationError(Exception):
    """Raised when CLI paths or arguments cannot identify a valid change."""


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise InvocationError(f"无法读取 UTF-8 文件 {path}: {error}") from error


def _relative_path(path: Path, repo: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return path.as_posix()


def _finding(
    rule_id: str,
    path: Path,
    repo: Path,
    line: int,
    message: str,
    hint: str,
) -> Finding:
    return Finding(rule_id, _relative_path(path, repo), line, message, hint)


def _validate_review_report(
    path_text: str, repo: Path, expected_scope: str
) -> list[str]:
    """Validate a review-report.json referenced by a Review Report field.

    Returns a list of descriptive error messages; an empty list means the
    referenced report exists, parses as JSON, and records a passing verdict
    with zero P0/P1 findings. Both the legacy flat layout (verdict fields at
    the top level) and the Envelope layout (verdict fields inside ``payload``)
    are accepted. An Envelope that also carries verdict fields at the top
    level is rejected as a format conflict. A ``payload`` key whose value is
    not a JSON object is rejected with a directed error, and the remaining
    fields are still evaluated as a flat report.
    """
    path_value = path_text.strip()
    if not path_value or _is_placeholder(path_value):
        return ["Review Report 路径为空或为占位符。"]
    relative_path = Path(path_value)
    if relative_path.is_absolute() or ".." in relative_path.parts:
        return ["Review Report 路径必须是仓库根目录内的相对路径。"]
    repo_root = repo.resolve()
    report_path = repo_root / relative_path
    reparse_component = _find_reparse_path_component(repo_root, report_path)
    if reparse_component is not None:
        return [
            "Review Report 路径不得经过符号链接或重解析点："
            f"{_relative_path(reparse_component, repo_root)}。"
        ]
    try:
        report_path.resolve().relative_to(repo_root)
    except (OSError, ValueError):
        return ["Review Report 路径必须位于仓库根目录内。"]
    if not report_path.is_file():
        return [f"Review Report 文件不存在：{path_value}。"]
    try:
        raw = report_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        return [f"Review Report 文件无法读取：{path_value}（{error}）。"]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        return [f"Review Report 不是合法 JSON：{path_value}（{error}）。"]
    if not isinstance(data, dict):
        return [f"Review Report 顶层结构必须是 JSON 对象：{path_value}。"]

    errors: list[str] = []
    payload = data.get("payload")
    if isinstance(payload, dict):
        label = "Review Report（Envelope 格式）"
        fields = payload
        artifact_type = data.get("artifact_type")
        if artifact_type != "review-report":
            errors.append(
                f"{label}的 artifact_type 必须为 review-report，"
                f"当前为 {artifact_type!r}。"
            )
        verdict_fields = (
            "verdict",
            "p0_count",
            "p1_count",
            "scope",
            "review_profile",
            "round",
        )
        if any(key in data for key in verdict_fields):
            errors.append(
                f"{label}的顶层与 payload 同时携带裁决字段，格式冲突。"
            )
        extras = set(data) - _ENVELOPE_TOP_KEYS
        if extras:
            errors.append(
                f"{label}的顶层携带未知字段：{sorted(extras)}。"
            )
    else:
        if "payload" in data:
            # 键存在即表明生产者意图是 Envelope，定向报错后仍按扁平继续评估。
            json_type = {
                type(None): "null",
                bool: "boolean",
                int: "number",
                float: "number",
                str: "string",
                list: "array",
            }[type(payload)]
            errors.append(
                "Review Report 的 payload 必须为 JSON 对象，" f"当前为 {json_type}。"
            )
        label = "Review Report（扁平格式）"
        fields = data

    # 版本分派（change 2048）：v2 扁平报告按 Native 合同校验（档位独立性
    # 字段、subject 绑定与递归禁止集）；未知版本失败关闭。v1 六字段与
    # Runtime Envelope 继续按旧读路径评估，不推断独立 Judge 或内容绑定证据。
    if payload is None and isinstance(data.get("schema_version"), int):
        version = data["schema_version"]
        if version != 2:
            errors.append(
                f"{label}的 schema_version 非法，当前为 {version!r}，"
                "扁平报告仅支持 2（Native v2）。"
            )
        else:
            label = "Review Report（Native v2）"
            try:
                native_delivery.validate_review_report(data)
            except native_delivery.NativeDeliveryError as error:
                errors.append(f"{label}未通过 Native v2 合同：{error}。")

    verdict = fields.get("verdict")
    if verdict != "PASS":
        errors.append(f"{label}的 verdict 必须为 PASS，当前为 {verdict!r}。")
    for field in ("p0_count", "p1_count"):
        count = fields.get(field)
        if not isinstance(count, int) or isinstance(count, bool) or count != 0:
            errors.append(f"{label}的 {field} 必须为 0，当前为 {count!r}。")
    if fields.get("scope") != expected_scope:
        errors.append(
            f"{label}的 scope 必须为 {expected_scope}，"
            f"当前为 {fields.get('scope')!r}。"
        )
    if fields.get("review_profile") not in {"lightweight", "standard", "strict"}:
        errors.append(
            f"{label}的 review_profile 非法，当前为 "
            f"{fields.get('review_profile')!r}。"
        )
    round_number = fields.get("round")
    if (
        not isinstance(round_number, int)
        or isinstance(round_number, bool)
        or round_number < 0
    ):
        errors.append(f"{label}的 round 必须为非负整数，当前为 {round_number!r}。")
    return errors


def _nonempty_file(path: Path) -> bool:
    return (
        not _is_reparse_point(path)
        and path.is_file()
        and bool(_read_text(path).strip())
    )


def _is_reparse_point(path: Path) -> bool:
    """Return whether a path is a symlink, junction, or other reparse point."""
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if is_junction and is_junction():
        return True
    try:
        attributes = path.lstat().st_file_attributes
    except (AttributeError, OSError):
        return False
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _find_reparse_point(root: Path) -> Path | None:
    """Find a reparse point without descending through it."""
    if _is_reparse_point(root):
        return root
    try:
        children = list(root.iterdir())
    except OSError:
        return None
    for child in children:
        if _is_reparse_point(child):
            return child
        if child.is_dir():
            found = _find_reparse_point(child)
            if found is not None:
                return found
    return None


def _find_reparse_path_component(root: Path, path: Path) -> Path | None:
    """Find a reparse point between an existing root and a lexical child path."""
    try:
        relative = path.relative_to(root)
    except ValueError:
        return path
    current = root
    for part in relative.parts:
        current /= part
        if os.path.lexists(current) and _is_reparse_point(current):
            return current
    return None


def _normalized_section_title(title: str) -> str:
    title = re.sub(r"^\d+(?:\.\d+)*[.、]?\s*", "", title.strip())
    title = re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", title)
    return title.strip().casefold()


def _section_has_content(lines: Sequence[str], alternatives: Sequence[str]) -> bool:
    normalized = {_normalized_section_title(item) for item in alternatives}
    for index, line in enumerate(lines):
        match = SECTION_RE.match(line)
        if (
            not match
            or _normalized_section_title(match.group("title")) not in normalized
        ):
            continue
        level = len(match.group("marks"))
        for content_line in lines[index + 1 :]:
            next_heading = SECTION_RE.match(content_line)
            if next_heading:
                if len(next_heading.group("marks")) <= level:
                    break
                continue
            stripped = content_line.strip().lstrip("-* ").strip()
            if stripped and not _is_placeholder(stripped):
                return True
    return False


def _is_placeholder(value: str) -> bool:
    stripped = value.strip().strip("`*")
    return not stripped or stripped in {"-", "待填写", "TODO", "TBD"}


NO_KNOWLEDGE_IMPACT_RE = re.compile(r"无长期知识影响\s*[:：,，;；-]\s*\S")


def _declares_no_knowledge_impact(impact_text: str) -> bool:
    """Return whether a proposal's 知识影响 text declares no long-term impact."""
    return bool(NO_KNOWLEDGE_IMPACT_RE.search(impact_text))


def _parse_tasks(tasks_path: Path) -> tuple[list[Task], list[str]]:
    doc = task_ast.parse(_read_text(tasks_path))
    tasks: list[Task] = []
    for node in doc.tasks:
        # 收紧回 TASK_HEADER_RE 的既有严格度：`###` 与「任务」后必须有空白，
        # 且状态括号必须存在且非空（AST 宽松识别，此处分流）。
        if not node.strict_header or not node.status_raw:
            continue
        dependencies = tuple(
            dict.fromkeys(
                int(value)
                for value in task_ast.DEP_REFERENCE_RE.findall(node.dep_field_raw or "")
            )
        )
        tasks.append(
            Task(
                number=node.number,
                status=node.status_raw.strip(),
                description=node.description,
                line=node.line,
                end_line=node.end_line - 1,  # AST 半开区间转回本文件的闭区间
                dependencies=dependencies,
            )
        )
    return tasks, doc.lines


def _dependency_cycle(tasks: Sequence[Task]) -> list[int] | None:
    graph = {task.number: task.dependencies for task in tasks}
    state: dict[int, int] = {}

    for start in graph:
        if state.get(start, 0) != 0:
            continue
        state[start] = 1
        path = [start]
        frames = [(start, 0)]
        while frames:
            number, index = frames[-1]
            dependencies = graph[number]
            if index >= len(dependencies):
                state[number] = 2
                frames.pop()
                path.pop()
                continue
            dependency = dependencies[index]
            frames[-1] = (number, index + 1)
            if dependency not in graph or dependency == number:
                continue
            if state.get(dependency, 0) == 0:
                state[dependency] = 1
                path.append(dependency)
                frames.append((dependency, 0))
            elif state.get(dependency) == 1:
                cycle_start = path.index(dependency)
                return path[cycle_start:] + [dependency]
    return None


def _stable_waves(tasks: Sequence[Task]) -> tuple[tuple[int, ...], ...]:
    """Return stable topological waves, or an empty tuple when not a DAG."""
    dependencies = {task.number: set(task.dependencies) for task in tasks}
    if any(
        dependency not in dependencies
        for values in dependencies.values()
        for dependency in values
    ):
        return ()
    waves: list[tuple[int, ...]] = []
    completed: set[int] = set()
    while len(completed) < len(dependencies):
        wave = tuple(
            sorted(
                number
                for number, values in dependencies.items()
                if number not in completed and values <= completed
            )
        )
        if not wave:
            return ()
        waves.append(wave)
        completed.update(wave)
    return tuple(waves)


def _task_block(lines: Sequence[str], task: Task) -> list[str]:
    return list(lines[task.line - 1 : task.end_line])


def _metadata_text(lines: Sequence[str]) -> str:
    """Return task metadata with fenced code blocks removed."""
    result: list[str] = []
    fence: str | None = None
    for line in lines:
        stripped = line.lstrip()
        marker = stripped[:3]
        if marker in {"```", "~~~"}:
            fence = None if fence == marker else marker
            continue
        if fence is None:
            result.append(line)
    return "\n".join(result)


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


def _completed_status(status: str) -> bool:
    return status.casefold() in {"x", "completed", "complete", "done"}


def _state_field_kind(value: str) -> str | None:
    """Classify a ``- 状态:`` value as ``completed``/``other``, or ``None``.

    Prefix matching mirrors ``lint_task_deps.parse_state`` so annotated values
    such as ``完成（单 worktree）`` classify. Longest prefix wins so ``已完成``
    is not shadowed. ``None`` means unclassifiable — OPSX056 fails closed.
    """
    normalized = value.strip().casefold()
    for prefix in COMPLETED_STATE_PREFIXES:
        if normalized.startswith(prefix):
            return "completed"
    for prefix in OPEN_STATE_PREFIXES:
        if normalized.startswith(prefix):
            return "other"
    return None


def _header_review_status(
    lines: Sequence[str], header_end: int
) -> tuple[str | None, int]:
    """Return the unique Code Review status from unfenced header metadata."""
    matches: list[tuple[str, int]] = []
    fence: str | None = None
    for line_number, line in enumerate(lines[:header_end], start=1):
        marker = line.lstrip()[:3]
        if marker in {"```", "~~~"}:
            fence = None if fence == marker else marker
            continue
        if fence is not None:
            continue
        match = REVIEW_RE.search(line)
        if match:
            matches.append((match.group(1).upper(), line_number))
    if len(matches) != 1:
        return None, matches[0][1] if matches else 1
    return matches[0]


def _mapping_rows(lines: Sequence[str]) -> list[tuple[int, list[str]]]:
    in_mapping = False
    rows: list[tuple[int, list[str]]] = []
    for line_number, line in enumerate(lines, start=1):
        match = SECTION_RE.match(line)
        if match:
            if in_mapping:
                break
            in_mapping = (
                _normalized_section_title(match.group("title")) == "文档覆盖映射"
            )
            continue
        if in_mapping and line.strip().startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and not all(set(cell) <= {"-", ":"} for cell in cells):
                if cells[0] not in {"文档条目", ""} and cells[1] not in {"任务", ""}:
                    rows.append((line_number, cells))
    return rows


def _execution_record(lines: Sequence[str], kind: str) -> tuple[bool, int]:
    pattern = re.compile(
        rf"^\s*(?:[-*]\s*)?{kind}(?:命令|验证|执行记录)?\s*[:：]\s*(.+)$",
        re.IGNORECASE,
    )
    matched_line = 1
    for line_number, line in enumerate(lines, start=1):
        match = pattern.match(line)
        if not match:
            continue
        matched_line = line_number
        value = match.group(1).strip()
        failure = re.search(
            r"(?:失败|\bFAIL(?:ED)?\b|退出码\s*[1-9]\d*)", value, re.IGNORECASE
        )
        if failure:
            return False, line_number
        if re.search(r"(?:退出码\s*0\b|\bPASS(?:ED)?\b)", value, re.IGNORECASE):
            return True, line_number
        na_match = re.match(r"N/A\s*[,，:：;；-]\s*(\S.*)$", value, re.IGNORECASE)
        if na_match and not _is_placeholder(na_match.group(1)):
            return True, line_number
    return False, matched_line


def _validate_common(repo: Path, change: Path) -> list[Finding]:
    findings: list[Finding] = []
    reparse_point = _find_reparse_point(change)
    if reparse_point is not None:
        findings.append(
            _finding(
                "OPSX004",
                reparse_point,
                repo,
                1,
                "Change 目录不得包含符号链接、Junction 或其他重解析点。",
                "将重解析点替换为 Change 目录内的普通文件或目录。",
            )
        )

    expected_parent = (repo / "openspec" / "changes").resolve()
    if change.parent.resolve() != expected_parent:
        findings.append(
            _finding(
                "OPSX002",
                change,
                repo,
                1,
                "Change 目录必须直接位于 openspec/changes/。",
                "通过 --change openspec/changes/<ticket>-<change-name> 指定活跃变更。",
            )
        )
    if not TICKETED_CHANGE_RE.fullmatch(change.name):
        findings.append(
            _finding(
                "OPSX003",
                change,
                repo,
                1,
                "Change 名称不符合 <ticket>-<change-name> 格式。",
                "工单号必须是纯数字，Change 名称使用小写 kebab-case，例如 123-add-validation。",
            )
        )
    return findings


def _frontmatter_fields(path: Path) -> dict[str, str]:
    """Read simple top-level frontmatter fields from a Markdown file."""
    lines = _read_text(path).splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    active_key = ""
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        if line[:1].isspace():
            if active_key and line.strip().startswith("-"):
                item = line.strip()[1:].strip()
                if item:
                    fields[active_key] = " ".join(
                        value for value in (fields.get(active_key), item) if value
                    )
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        active_key = key.strip()
        fields[active_key] = value.strip()
    return {}


def _yaml_metadata_fields(path: Path, entity_name: str) -> dict[str, str]:
    """Extract source metadata for one module/service from a YAML registry."""
    lines = _read_text(path).splitlines()
    entity_pattern = re.compile(rf"^(?P<indent>\s*){re.escape(entity_name)}\s*:\s*$")
    start = -1
    entity_indent = 0
    for index, line in enumerate(lines):
        match = entity_pattern.match(line)
        if match:
            start = index + 1
            entity_indent = len(match.group("indent"))
            break
    if start < 0:
        return {}

    fields: dict[str, str] = {}
    active_key = ""
    for line in lines[start:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= entity_indent:
            break
        if stripped.startswith("-") and active_key:
            item = stripped[1:].strip()
            if item:
                fields[active_key] = " ".join(
                    value for value in (fields.get(active_key), item) if value
                )
            continue
        if ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        active_key = key.strip()
        if active_key in SOURCE_FIELDS:
            fields[active_key] = value.strip()
    return fields


def generated_knowledge_documents(root: Path) -> Iterator[Path]:
    """Share the same document scope for archive and freshness checks."""
    for document in root.rglob("*.md"):
        if document.name not in GENERATED_KNOWLEDGE_NAMES:
            continue
        parts = document.relative_to(root).parts
        if "custom" in parts:
            continue
        # A map belongs to <domain>/<module>, not to engineering guides.
        if document.name == "verification.md" and (
            len(parts) != 3 or parts[0] == "engineering"
        ):
            continue
        yield document


def _generated_metadata(document: Path, root: Path) -> dict[str, str]:
    """Return per-file metadata, falling back to the nearest domain meta.yaml."""
    fields = _frontmatter_fields(document)
    # Verification maps can track a different entry point than the module.
    if document.name == "verification.md" and any(key in fields for key in SOURCE_FIELDS):
        return fields
    current = document.parent
    while current == root or root in current.parents:
        registry = current / "meta.yaml"
        if registry.is_file():
            entity_name = document.parent.name
            for key, value in _yaml_metadata_fields(registry, entity_name).items():
                if not fields.get(key):
                    fields[key] = value
            break
        if current == root:
            break
        current = current.parent
    return fields


def _validate_project_knowledge(repo: Path) -> list[Finding]:
    """Validate the minimum project knowledge skeleton before archive."""
    findings: list[Finding] = []
    openspec = repo / "openspec"
    required_indexes = (
        openspec / "index.md",
        openspec / "specs" / "index.md",
        openspec / "issues" / "index.md",
    )
    for index in required_indexes:
        if not index.is_file():
            findings.append(
                _finding(
                    "OPSX049",
                    index,
                    repo,
                    1,
                    "项目知识库缺少必需索引。",
                    "创建 openspec/index.md、specs/index.md 和 issues/index.md。",
                )
            )

    for index in openspec.rglob("index.md") if openspec.is_dir() else ():
        for line_number, line in enumerate(_read_text(index).splitlines(), start=1):
            for raw_target in MARKDOWN_LINK_RE.findall(line):
                target = raw_target.strip().strip("<>").split("#", 1)[0]
                if not target or re.match(r"^(?:https?|mailto):", target):
                    continue
                linked = (index.parent / target).resolve()
                if not linked.exists():
                    findings.append(
                        _finding(
                            "OPSX050",
                            index,
                            repo,
                            line_number,
                            f"知识索引链接目标不存在：{raw_target}",
                            "修正索引链接或创建目标条目后再归档。",
                        )
                    )

    specs = openspec / "specs"
    generated_roots = (specs / "frontend", specs / "backend")
    for root in generated_roots:
        if not root.is_dir():
            continue
        for document in generated_knowledge_documents(root):
            fields = _generated_metadata(document, root)
            missing = [field for field in SOURCE_FIELDS if not fields.get(field)]
            if missing:
                findings.append(
                    _finding(
                        "OPSX051",
                        document,
                        repo,
                        1,
                        "自动生成知识缺少来源元数据：" + ", ".join(missing),
                        "补充 source_ref、source_paths 和 generated_at frontmatter。",
                    )
                )
    return findings


def _validate_artifacts(repo: Path, change: Path) -> tuple[list[Finding], str]:
    findings: list[Finding] = []
    proposal_path = change / "proposal.md"
    tasks_path = change / "tasks.md"
    proposal_text = _read_text(proposal_path) if proposal_path.is_file() else ""
    proposal_lines = proposal_text.splitlines()
    change_type = (
        "quick"
        if any(QUICK_STATUS_RE.match(line) for line in proposal_lines)
        else "standard"
    )

    for path, rule_id, label in (
        (proposal_path, "OPSX010", "proposal.md"),
        (tasks_path, "OPSX011", "tasks.md"),
    ):
        if not _nonempty_file(path):
            findings.append(
                _finding(
                    rule_id,
                    path,
                    repo,
                    1,
                    f"{label} 不存在或为空。",
                    f"创建非空的 {label}。",
                )
            )

    if proposal_text:
        required_sections = (
            ("OPSX012", ("背景", "问题"), "问题或背景"),
            ("OPSX013", ("目标", "Goals"), "目标"),
            ("OPSX014", ("非目标", "Non-Goals"), "非目标或范围边界"),
            ("OPSX015", ("验收标准", "成功标准"), "成功标准或验收标准"),
        )
        for rule_id, alternatives, label in required_sections:
            if not _section_has_content(proposal_lines, alternatives):
                findings.append(
                    _finding(
                        rule_id,
                        proposal_path,
                        repo,
                        1,
                        f"Proposal 缺少「{label}」章节。",
                        f"添加明确的「{label}」章节。",
                    )
                )

        if change_type == "quick":
            for rule_id, alternatives, label in (
                ("OPSX016", ("设计方案", "整体方案"), "核心方案"),
                ("OPSX017", ("关键权衡",), "关键权衡"),
            ):
                if not _section_has_content(proposal_lines, alternatives):
                    findings.append(
                        _finding(
                            rule_id,
                            proposal_path,
                            repo,
                            1,
                            f"Quick Proposal 缺少「{label}」章节。",
                            f"在 Proposal 中补充「{label}」。",
                        )
                    )
        else:
            impact_body, _ = knowledge_sync.section_lines(proposal_lines, "知识影响")
            if not _has_delta(change) and not _declares_no_knowledge_impact(
                "\n".join(impact_body)
            ):
                findings.append(
                    _finding(
                        "OPSX018",
                        change / "specs",
                        repo,
                        1,
                        "Standard 路径至少需要一个非空 specs/ 下的 Delta Markdown。",
                        "命中长期知识时创建镜像 Delta；无影响时在 Proposal「知识影响」"
                        "写明「无长期知识影响：<理由>」。",
                    )
                )
            design_path = change / "design.md"
            if not _nonempty_file(design_path):
                findings.append(
                    _finding(
                        "OPSX019",
                        design_path,
                        repo,
                        1,
                        "Standard 路径需要非空 design.md。",
                        "完成详细设计，或将低风险变更明确标记为 Quick Draft。",
                    )
                )
    return findings, change_type


def _has_delta(change: Path) -> bool:
    """Return whether the change carries at least one nonempty Delta Markdown."""
    return any(_nonempty_file(path) for path in (change / "specs").rglob("*.md"))


def _delta_targets(repo: Path, change: Path) -> tuple[list[Finding], dict[str, str]]:
    """Validate deterministic Delta paths and return source-to-target mappings."""
    mappings, invalid = knowledge_sync.delta_map(change)
    findings = [
        _finding(
            "OPSX042",
            delta,
            repo,
            1,
            "Delta 路径不能映射到受控长期 Specs。",
            "将 Delta 放到 specs/business、frontend、backend 或 common 下，并镜像长期目标路径。",
        )
        for delta in invalid
    ]
    return findings, mappings


def _validate_archive_knowledge(repo: Path, change: Path) -> list[Finding]:
    """Validate archive knowledge bookkeeping without doing semantic merges."""
    _, mappings = _delta_targets(repo, change)
    findings: list[Finding] = []
    proposal_path = change / "proposal.md"
    tasks_path = change / "tasks.md"
    proposal_lines = (
        _read_text(proposal_path).splitlines() if proposal_path.is_file() else []
    )
    impact_body, impact_line = knowledge_sync.section_lines(proposal_lines, "知识影响")
    impact_text = "\n".join(impact_body).strip()
    if not impact_text or _is_placeholder(impact_text):
        findings.append(
            _finding(
                "OPSX043",
                proposal_path,
                repo,
                impact_line,
                "Proposal 缺少明确的知识影响结论。",
                "添加「知识影响」章节，列出受影响长期知识，或写明无影响及理由。",
            )
        )
    no_impact = _declares_no_knowledge_impact(impact_text)
    if mappings and no_impact:
        findings.append(
            _finding(
                "OPSX043",
                proposal_path,
                repo,
                impact_line,
                "Proposal 声明无长期知识影响，但 Change 包含 Delta。",
                "修正知识影响结论，或移除不应长期同步的 Delta。",
            )
        )

    tasks_lines = _read_text(tasks_path).splitlines() if tasks_path.is_file() else []
    rows = knowledge_sync.sync_rows(tasks_lines)
    row_mappings: dict[str, tuple[str, str, str, int]] = {}
    for line_number, cells in rows:
        source, target, action, status, index_update = cells[:5]
        if source in row_mappings:
            findings.append(
                _finding(
                    "OPSX044",
                    tasks_path,
                    repo,
                    line_number,
                    f"知识同步源 {source} 存在重复映射。",
                    "每个 Delta 或知识产物只保留一条同步记录。",
                )
            )
        row_mappings[source] = (target, action, status, line_number)
        if action.casefold() not in {"added", "modified", "removed", "renamed"}:
            findings.append(
                _finding(
                    "OPSX044",
                    tasks_path,
                    repo,
                    line_number,
                    "知识同步动作不是 ADDED、MODIFIED、REMOVED 或 RENAMED。",
                    "记录标准知识同步动作。",
                )
            )
        if status.casefold() not in knowledge_sync.COMPLETED_SYNC_STATUSES:
            findings.append(
                _finding(
                    "OPSX045",
                    tasks_path,
                    repo,
                    line_number,
                    f"知识 {source} 的同步尚未完成。",
                    "人工核对并同步项目知识后，将状态更新为 Completed。",
                )
            )
        if _is_placeholder(index_update):
            findings.append(
                _finding(
                    "OPSX046",
                    tasks_path,
                    repo,
                    line_number,
                    "知识同步记录缺少索引更新结果或无需更新理由。",
                    "在「索引更新」列记录目标索引，或写明无需更新及理由。",
                )
            )
    for source, expected_target in mappings.items():
        row = row_mappings.get(source)
        if row is None or row[0] != expected_target:
            findings.append(
                _finding(
                    "OPSX044",
                    tasks_path,
                    repo,
                    1,
                    f"Delta {source} 缺少准确的长期目标映射。",
                    f"在「知识同步」表中映射到 {expected_target}。",
                )
            )
            continue
    if not mappings and not no_impact and not rows:
        findings.append(
            _finding(
                "OPSX044",
                tasks_path,
                repo,
                1,
                "知识影响非空，但没有可校验的 Delta 映射。",
                "补充镜像 Delta 和知识同步记录，或在 Proposal 中说明无影响及理由。",
            )
        )

    conflict_body, conflict_line = knowledge_sync.section_lines(tasks_lines, "知识冲突")
    conflict_text = "\n".join(conflict_body).strip()
    resolved = "无冲突" in conflict_text or bool(
        re.search(r"状态\s*[:：]\s*(?:Resolved|已解决)\b", conflict_text, re.IGNORECASE)
    )
    if not resolved:
        findings.append(
            _finding(
                "OPSX047",
                tasks_path,
                repo,
                conflict_line,
                "知识冲突检查缺失或仍未解决。",
                "记录「无冲突」，或记录双方证据并将已处理冲突标记为 Resolved。",
            )
        )
    diff_body, diff_line = knowledge_sync.section_lines(tasks_lines, "实际 Diff 核对")
    if not re.search(
        r"(?:PASS|退出码\s*0|已核对)", "\n".join(diff_body), re.IGNORECASE
    ):
        findings.append(
            _finding(
                "OPSX048",
                tasks_path,
                repo,
                diff_line,
                "缺少实际 Diff 与 Change/测试证据的核对记录。",
                "在「实际 Diff 核对」章节记录命令或证据及 PASS 结论。",
            )
        )
    return findings


def _validate_state_field_consistency(
    task: Task,
    lines: Sequence[str],
    tasks_path: Path,
    repo: Path,
) -> list[Finding]:
    """OPSX056: cross-check the ``- 状态:`` field against the task header mark.

    The field is optional — tasks without it are skipped so archived changes
    that never carried it keep passing. When present it must agree with the
    header mark in both directions; a header marked complete beside a
    ``阻塞`` field is the more dangerous direction, since readers trust the
    header. Unclassifiable or duplicated declarations fail closed.
    """
    # 元数据区终止沿用本侧历史规则：带标题字符的标题行（SECTION_RE 语义，
    # 孤立 `### ` 空标题行不终止区域）。`end_line` 闭区间转 AST 半开区间。
    region = task_ast.metadata_region(
        lines, task.line, task.end_line + 1, stop_re=task_ast.SECTION_HEADING_RE
    )
    declarations = [
        (offset, match.group("value").strip())
        for offset, line in enumerate(region)
        if (match := STATE_FIELD_RE.match(line))
    ]
    if not declarations:
        return []
    if len(declarations) != 1:
        return [
            _finding(
                "OPSX056",
                tasks_path,
                repo,
                task.line,
                f"Task {task.number} 声明了 {len(declarations)} 个「- 状态：」字段。",
                "每个 Task 只保留一个「- 状态：」声明。",
            )
        ]
    value = declarations[0][1]
    kind = _state_field_kind(value)
    if kind is None:
        return [
            _finding(
                "OPSX056",
                tasks_path,
                repo,
                task.line + 1 + declarations[0][0],
                f"Task {task.number} 的「- 状态：{value}」无法归类为完成或未完成。",
                "使用「完成」「已完成」或「未开始」「进行中」「需人工」「阻塞」等明确取值。",
            )
        ]
    header_completed = _completed_status(task.status)
    if kind == "completed" and not header_completed:
        return [
            _finding(
                "OPSX056",
                tasks_path,
                repo,
                task.line,
                f"Task {task.number} 的「- 状态：{value}」与任务头 "
                f"[{task.status}] 矛盾。",
                "任务头改为 [completed] 或 [x]，或按实际进度改状态字段。",
            )
        ]
    if kind == "other" and header_completed:
        return [
            _finding(
                "OPSX056",
                tasks_path,
                repo,
                task.line,
                f"Task {task.number} 任务头为 [{task.status}] 但「- 状态：{value}」"
                f"不是完成态。",
                "两处状态改到同向；未完成时任务头不得标 completed。",
            )
        ]
    return []


def _validate_tasks(
    repo: Path,
    change: Path,
    require_completed: bool,
    profile_override: str | None = None,
) -> list[Finding]:
    tasks_path = change / "tasks.md"
    if not _nonempty_file(tasks_path):
        return []

    findings: list[Finding] = []
    tasks, lines = _parse_tasks(tasks_path)
    if not tasks:
        return [
            _finding(
                "OPSX020",
                tasks_path,
                repo,
                1,
                "tasks.md 中没有可解析的任务。",
                "使用「### 任务 N：[pending] 描述」格式定义任务。",
            )
        ]

    # 畸形任务头不得静默丢弃（codex 审核 finding 1 + 第二轮/第三轮）：
    # 不仅检查 task_ast 能识别但被 strict 过滤掉的节点，还要检查连 task_ast
    # 核心正则都不匹配的更宽畸形头（如缺冒号 `### 任务 1 实现`）。
    raw_doc = task_ast.parse(_read_text(tasks_path))
    strict_lines = {task.line for task in tasks}
    for node in raw_doc.tasks:
        if node.line in strict_lines:
            continue
        reason = "格式不满足严格间距" if not node.strict_header else "状态括号缺失或为空"
        findings.append(
            _finding(
                "OPSX064",
                tasks_path,
                repo,
                node.line,
                f"任务 {node.number} 的标题头{reason}（行 {node.line}），已被解析器忽略，该任务未接受任何逐任务校验。",
                "使用「### 任务 N：[pending] 描述」格式，### 与「任务」后须有空白，状态括号非空。",
            )
        )
    # 更宽的候选扫描：任何 `### 任务 N` 行（允许前导空白，不要求冒号），
    # 若未被严格解析则报 OPSX064。跳过代码围栏内容，避免误报围栏内示例。
    candidate_re = re.compile(r"^\s*###\s*任务\s*(\d+)")
    ast_lines = {node.line for node in raw_doc.tasks}
    fence: str | None = None
    for line_number, line in enumerate(lines, start=1):
        marker = line.lstrip()[:3]
        if marker in {"```", "~~~"}:
            fence = None if fence == marker else marker
            continue
        if fence is not None:
            continue
        if line_number in strict_lines or line_number in ast_lines:
            continue
        match = candidate_re.match(line)
        if match:
            findings.append(
                _finding(
                    "OPSX064",
                    tasks_path,
                    repo,
                    line_number,
                    f"任务 {match.group(1)} 的标题头格式畸形（行 {line_number}），已被解析器忽略，该任务未接受任何逐任务校验。",
                    "使用「### 任务 N：[pending] 描述」格式，### 须顶格，编号后须有冒号，状态括号非空。",
                )
            )

    task_numbers = {task.number for task in tasks}
    if len(task_numbers) != len(tasks):
        findings.append(
            _finding(
                "OPSX021",
                tasks_path,
                repo,
                1,
                "任务编号存在重复。",
                "为每个任务分配唯一编号。",
            )
        )

    for task in tasks:
        block = _task_block(lines, task)
        if not task.description:
            findings.append(
                _finding(
                    "OPSX022",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 缺少说明。",
                    "在任务标题中添加简短说明。",
                )
            )
        dependency_lines = [
            (task.line + offset, DEPENDENCY_RE.match(line.strip()))
            for offset, line in enumerate(block)
            if DEPENDENCY_RE.match(line.strip())
        ]
        if not dependency_lines:
            findings.append(
                _finding(
                    "OPSX023",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 未声明依赖。",
                    "添加「- 依赖：无」或列出前置 Task。",
                )
            )
        else:
            dependency_value = dependency_lines[0][1].group("value").strip()
            valid_dependencies = task_ast.DEP_VALUE_RE.fullmatch(dependency_value)
            if len(dependency_lines) != 1 or valid_dependencies is None:
                findings.append(
                    _finding(
                        "OPSX023",
                        tasks_path,
                        repo,
                        dependency_lines[0][0],
                        f"Task {task.number} 的依赖声明为空或格式无效。",
                        "使用「- 依赖：无」或明确列出 Task 编号。",
                    )
                )
        for dependency in task.dependencies:
            dependency_line = next(
                (
                    line_number
                    for line_number, match in dependency_lines
                    if re.search(
                        rf"(?:Task|任务)\s*{dependency}\b",
                        match.group("value"),
                        re.IGNORECASE,
                    )
                ),
                task.line,
            )
            if dependency == task.number:
                findings.append(
                    _finding(
                        "OPSX024",
                        tasks_path,
                        repo,
                        dependency_line,
                        f"Task {task.number} 不能依赖自身。",
                        "删除自依赖并重新检查任务拆分。",
                    )
                )
            elif dependency not in task_numbers:
                findings.append(
                    _finding(
                        "OPSX025",
                        tasks_path,
                        repo,
                        dependency_line,
                        f"Task {task.number} 引用了不存在的 Task {dependency}。",
                        "修正依赖编号或补充缺失任务。",
                    )
                )

        block_text = "\n".join(block)
        acceptance_index = next(
            (
                offset
                for offset, line in enumerate(block)
                if re.match(r"^-\s*验收标准\s*[:：]", line)
            ),
            None,
        )
        if acceptance_index is None:
            findings.append(
                _finding(
                    "OPSX026",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 缺少验收标准。",
                    "添加可机械执行的「- 验收标准：」清单。",
                )
            )
        else:
            acceptance_lines: list[str] = []
            for line in block[acceptance_index + 1 :]:
                if re.match(r"^-\s*\S[^:：]*\s*[:：]", line):
                    break
                acceptance_lines.append(line)
            if not any(CHECKBOX_RE.match(line) for line in acceptance_lines):
                findings.append(
                    _finding(
                        "OPSX036",
                        tasks_path,
                        repo,
                        task.line + acceptance_index,
                        f"Task {task.number} 的验收标准没有复选项。",
                        "在验收标准下添加至少一个可机械执行的 checkbox。",
                    )
                )

        file_match = re.search(
            r"^-\s*(?:文件|无需修改代码)\s*[:：]\s*(.*)$",
            block_text,
            re.MULTILINE,
        )
        if file_match is None or _is_placeholder(file_match.group(1)):
            findings.append(
                _finding(
                    "OPSX027",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 未声明修改文件或无需修改代码。",
                    "添加「- 文件：...」或「- 无需修改代码：理由」。",
                )
            )
        mapping_match = re.search(
            r"^-\s*文档映射\s*[:：]\s*(.*)$", block_text, re.MULTILINE
        )
        if mapping_match is None or _is_placeholder(mapping_match.group(1)):
            findings.append(
                _finding(
                    "OPSX035",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 缺少非空文档映射。",
                    "添加「- 文档映射：<artifact 条目>」。",
                )
            )
        metadata_text = _metadata_text(block)
        declared_profile = _review_profile_value(metadata_text)
        if declared_profile == "lightweight":
            # 下限判定（change 2041）：只在触及下限时读取 Profile，读取失败
            # 失败关闭，不静默默认。
            try:
                current_profile = governance_profile.read_profile(repo, profile_override)
            except governance_profile.GovernanceProfileError as error:
                findings.append(
                    _finding(
                        "OPSX062",
                        tasks_path,
                        repo,
                        task.line,
                        f"Task {task.number} 声明 lightweight，但无法取得治理 Profile：{error}",
                        "安装框架生成 manifest，或显式传 --governance-profile。",
                    )
                )
            else:
                if governance_profile.below_floor(declared_profile, current_profile):
                    findings.append(
                        _finding(
                            "OPSX063",
                            tasks_path,
                            repo,
                            task.line,
                            f"Task {task.number} 的 Review Profile 为 lightweight，"
                            f"低于 {current_profile} 下限 "
                            f"{governance_profile.review_profile_floor(current_profile)}。",
                            "提升为 standard 或 strict。",
                        )
                    )
        elif declared_profile not in {"standard", "strict"}:
            findings.append(
                _finding(
                    "OPSX037",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 缺少合法的 Review Profile。",
                    "添加「- Review Profile: standard」或「strict」。",
                )
            )
        # 以下两项在 plan 阶段也生效：字段格式与档位耦合都是规划期产物，
        # 越早暴露越好，也避免后续门禁跳过一个从未被校验的声明。格式检查
        # 必须先于耦合，否则畸形字段会被耦合的 opt-in 门静默跳过。
        format_findings = _validate_escalation_field_format(
            task, metadata_text, tasks_path, repo
        )
        findings.extend(format_findings)
        if not format_findings:
            findings.extend(
                _validate_escalation_profile_coupling(
                    task, metadata_text, tasks_path, repo
                )
            )
        task_review_matches = list(TASK_REVIEW_STATUS_RE.finditer(metadata_text))
        if len(task_review_matches) != 1 or task_review_matches[0].group(
            1
        ).casefold() not in {"pending", "pass"}:
            findings.append(
                _finding(
                    "OPSX038",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 缺少合法的 Task Review 状态。",
                    "添加「- Task Review: Pending」；审核通过后更新为 PASS。",
                )
            )
        elif require_completed and task_review_matches[0].group(1).casefold() != "pass":
            findings.append(
                _finding(
                    "OPSX038",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Task Review 尚未 PASS。",
                    "完成 Task 级独立审核并将状态更新为 PASS。",
                )
            )
        elif require_completed:
            report_matches = list(TASK_REVIEW_REPORT_RE.finditer(metadata_text))
            if len(report_matches) != 1:
                findings.append(
                    _finding(
                        "OPSX038",
                        tasks_path,
                        repo,
                        task.line,
                        f"Task {task.number} 的 Task Review 为 PASS 但缺少合法的 Review Report 字段。",
                        "添加「- Review Report: <path>」指向 Task 级 review-report.json。",
                    )
                )
            else:
                for message in _validate_review_report(
                    report_matches[0].group(1), repo, "task"
                ):
                    findings.append(
                        _finding(
                            "OPSX038",
                            tasks_path,
                            repo,
                            task.line,
                            f"Task {task.number} 的 Review Report 无效：{message}",
                            "确认 review-report.json 存在且 verdict 为 PASS、P0/P1 计数为 0。",
                        )
                    )
        if require_completed:
            findings.extend(
                _validate_state_field_consistency(task, lines, tasks_path, repo)
            )
        if require_completed and not _completed_status(task.status):
            findings.append(
                _finding(
                    "OPSX030",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 状态不是 Completed。",
                    "完成任务并将状态更新为 [completed] 或 [x]。",
                )
            )
        if require_completed:
            for offset, line in enumerate(block):
                checkbox = CHECKBOX_RE.match(line)
                if checkbox and checkbox.group("mark") == " ":
                    findings.append(
                        _finding(
                            "OPSX031",
                            tasks_path,
                            repo,
                            task.line + offset,
                            f"Task {task.number} 仍有未完成复选框。",
                            "完成该子任务或验收项并勾选复选框。",
                        )
                    )

    cycle = _dependency_cycle(tasks)
    if cycle:
        first = next(task for task in tasks if task.number == cycle[0])
        findings.append(
            _finding(
                "OPSX028",
                tasks_path,
                repo,
                first.line,
                "任务依赖存在环："
                + " -> ".join(f"Task {number}" for number in cycle)
                + "。",
                "重新拆分或调整依赖，使依赖图成为 DAG。",
            )
        )

    return findings


def _validate_plan(
    repo: Path, change: Path, change_type: str, profile_override: str | None = None
) -> list[Finding]:
    findings = _validate_tasks(repo, change, require_completed=False, profile_override=profile_override)
    tasks_path = change / "tasks.md"
    if not _nonempty_file(tasks_path):
        return findings

    tasks, lines = _parse_tasks(tasks_path)
    task_numbers = {task.number for task in tasks}
    if change_type == "standard":
        rows = _mapping_rows(lines)
        mapped_artifacts: set[str] = set()
        invalid_reference_line = 1
        for line_number, cells in rows:
            artifact = cells[0].casefold()
            if "proposal.md" in artifact:
                mapped_artifacts.add("proposal")
            if "spec.md" in artifact or "specs/" in artifact:
                mapped_artifacts.add("spec")
            if "design.md" in artifact:
                mapped_artifacts.add("design")
            references = {
                int(value) for value in task_ast.DEP_REFERENCE_RE.findall(cells[1])
            }
            if not references or not references <= task_numbers:
                invalid_reference_line = line_number
        required = {"proposal", "design"}
        if _has_delta(change):
            required.add("spec")
        missing = required - mapped_artifacts
        if not rows or missing or invalid_reference_line != 1:
            detail = ", ".join(sorted(missing)) if missing else "Task 引用无效"
            findings.append(
                _finding(
                    "OPSX029",
                    tasks_path,
                    repo,
                    invalid_reference_line,
                    f"Standard 文档覆盖映射不完整：{detail}。",
                    "添加「文档覆盖映射」，映射 Proposal、Design，"
                    "有 Delta 时同时映射 Delta（specs/ 或 spec.md）。",
                )
            )
    else:
        acceptance_mapping = re.compile(
            r"^-\s*文档映射\s*[:：].*proposal\.md.*(?:验收标准|acceptance criteria)",
            re.IGNORECASE,
        )
        if not any(acceptance_mapping.search(line) for line in lines):
            findings.append(
                _finding(
                    "OPSX029",
                    tasks_path,
                    repo,
                    1,
                    "Quick Tasks 未映射 Proposal 验收标准。",
                    "至少一个任务须明确映射「proposal.md 验收标准」。",
                )
            )
    return findings


def _validate_escalation_field_format(
    task: Task, metadata_text: str, tasks_path: Path, repo: Path
) -> list[Finding]:
    """Reject Escalation/Approval fields that only the loose pattern matches.

    Runs at plan as well as delivery: a malformed field is a formatting mistake,
    not execution evidence, and both the escalation gate and the OPSX055 coupling
    silently skip an unparseable field — so catching it only at delivery would
    leave the earlier gate claiming to have checked something it never saw.
    """
    findings: list[Finding] = []
    for label, strict_re, loose_re in (
        ("Escalation", ESCALATION_RE, LOOSE_ESCALATION_RE),
        ("Approval", APPROVAL_RE, LOOSE_APPROVAL_RE),
    ):
        if len(loose_re.findall(metadata_text)) > len(
            strict_re.findall(metadata_text)
        ):
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 {label} 字段格式不合法，"
                    "可能带缩进或取值无法解析。",
                    f"改为顶层列表项「- {label}: ...」，取值使用规定格式。",
                )
            )
    return findings


def _review_profile_value(metadata_text: str) -> str | None:
    """Return the unique declared Review Profile value, or ``None``.

    两种写法（`Review Profile` / `review_profile`）归一为同一逻辑字段：
    取值相同则接受，取值不同则返回 None 报错（不静默取其一）。完全同形
    的重复声明维持原有的基数报错（按原始字段文本分桶判定）。
    """
    by_raw_name: dict[str, list[str]] = {}
    for match in TASK_REVIEW_PROFILE_RE.finditer(metadata_text):
        by_raw_name.setdefault(match.group("field"), []).append(match.group("value"))
    if not by_raw_name or any(len(values) > 1 for values in by_raw_name.values()):
        return None
    values = {
        value.strip().casefold()
        for values in by_raw_name.values()
        for value in values
    }
    if len(values) != 1:
        return None
    return values.pop()


def _validate_escalation_profile_coupling(
    task: Task, metadata_text: str, tasks_path: Path, repo: Path
) -> list[Finding]:
    """Enforce the two-way ``irreversible`` ⟺ ``strict`` coupling (OPSX055).

    ``irreversible`` and the strict review trigger cover the same risks, so the
    two fields must agree. The reverse direction matters most: a ``strict`` task
    that declares no ``irreversible`` is high-risk yet never pauses, which is the
    one way the risk-triggered gate could weaken the previous unconditional pause.

    Only tasks that carry an ``Escalation`` field opt into the coupling, so the
    two archived Changes using ``strict`` without ``Escalation`` keep passing.
    Must run after ``_validate_escalation_field_format`` so a malformed field is
    reported as a format error, not silently skipped here.
    """
    escalation_matches = list(ESCALATION_RE.finditer(metadata_text))
    if len(escalation_matches) != 1:
        return []
    profile = _review_profile_value(metadata_text)
    if profile is None:
        # 档位缺失、重复或两种写法取值冲突由 OPSX037 在 plan 阶段完整覆盖，
        # 此处不重复报。
        return []

    declared = _condition_set(escalation_matches[0].group(1))
    if declared is None:
        # 格式非法由 _validate_escalation_field_format 与 _condition_set 的
        # 调用方覆盖，此处不重复判定。
        return []
    irreversible = "irreversible" in declared

    if irreversible and profile != "strict":
        return [
            _finding(
                "OPSX055",
                tasks_path,
                repo,
                task.line,
                f"Task {task.number} 声明了 irreversible 但 Review Profile 为 "
                f"{profile!r}。",
                "将 Review Profile 改为 strict，两者共用同一组高风险定义。",
            )
        ]
    if profile == "strict" and not irreversible:
        return [
            _finding(
                "OPSX055",
                tasks_path,
                repo,
                task.line,
                f"Task {task.number} 的 Review Profile 为 strict 但未声明 "
                "irreversible，该高风险任务将不会触发暂停。",
                "在 Escalation 中补上 irreversible，或改用 standard 档。",
            )
        ]
    return []


def _validate_approval_evidence(repo: Path, change: Path) -> list[Finding]:
    """Require auditable approval records for completed escalated tasks."""
    tasks_path = change / "tasks.md"
    if not _nonempty_file(tasks_path):
        return []

    tasks, lines = _parse_tasks(tasks_path)
    findings: list[Finding] = []
    header_end = tasks[0].line - 1 if tasks else len(lines)
    mode_matches = list(APPROVAL_MODE_RE.finditer(_metadata_text(lines[:header_end])))
    approval_mode = "risk-triggered"
    if len(mode_matches) > 1:
        findings.append(
            _finding(
                "OPSX054",
                tasks_path,
                repo,
                1,
                "批准模式只能声明一次。",
                "删除重复声明，或保留单一的「> 批准模式：per-task」。",
            )
        )
    elif mode_matches:
        approval_mode = mode_matches[0].group("value").casefold()
        if approval_mode not in APPROVAL_MODES:
            findings.append(
                _finding(
                    "OPSX054",
                    tasks_path,
                    repo,
                    1,
                    f"批准模式非法：{approval_mode}。",
                    "使用「risk-triggered」或「per-task」，或删除该声明以使用默认值。",
                )
            )
            approval_mode = "risk-triggered"
    elif not mode_matches:
        # 头部严格扫描未命中：若全文（剔除围栏后）有任何形式的命中，说明
        # 声明带缩进、列表标记或写在头部之外。此时不得静默退回
        # risk-triggered——那会让用户显式要求的全量批准门无声消失。
        unfenced = _metadata_text(lines)
        if APPROVAL_MODE_RE.search(unfenced) or LOOSE_APPROVAL_MODE_RE.search(
            unfenced
        ):
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    1,
                    "批准模式声明格式不合法或不在 tasks.md 头部，"
                    "已静默退回 risk-triggered。",
                    "在首个任务标题之前写「> 批准模式：per-task」"
                    "或「risk-triggered」。",
                )
            )

    for task in tasks:
        if not _completed_status(task.status):
            continue
        metadata_text = _metadata_text(_task_block(lines, task))
        escalation_matches = list(ESCALATION_RE.finditer(metadata_text))
        approval_matches = list(APPROVAL_RE.finditer(metadata_text))
        escalation: set[str] = set()
        if len(escalation_matches) > 1:
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Escalation 声明重复。",
                    "每个 Task 只保留一个 Escalation 字段。",
                )
            )
        elif escalation_matches:
            parsed_escalation = _condition_set(escalation_matches[0].group(1))
            if parsed_escalation is None:
                findings.append(
                    _finding(
                        "OPSX053",
                        tasks_path,
                        repo,
                        task.line,
                        f"Task {task.number} 的 Escalation 条件格式非法。",
                        "使用逗号分隔的条件 ID，或写「无」。",
                    )
                )
            else:
                escalation = parsed_escalation

        if escalation - ESCALATION_CONDITIONS:
            unknown = ", ".join(sorted(escalation - ESCALATION_CONDITIONS))
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Escalation 包含非法条件：{unknown}。",
                    "使用批准证据条件白名单中的 ID。",
                )
            )

        requires_approval = bool(escalation) or approval_mode == "per-task"
        approval_rule = "OPSX054" if approval_mode == "per-task" else "OPSX052"
        expected_conditions = escalation or (
            {"per-task-mode"} if approval_mode == "per-task" else set()
        )
        if not approval_matches:
            if requires_approval:
                missing = ", ".join(sorted(expected_conditions))
                findings.append(
                    _finding(
                        approval_rule,
                        tasks_path,
                        repo,
                        task.line,
                        f"Task {task.number} 缺少已批准的 Approval 记录：{missing}。",
                        "添加「- Approval: granted (<条件 ID>)」。",
                    )
                )
            continue
        if len(approval_matches) != 1:
            findings.append(
                _finding(
                    approval_rule,
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Approval 声明重复。",
                    "每个 Task 只保留一个 Approval 字段。",
                )
            )
            continue

        approval = _approval_conditions(approval_matches[0].group("status"))
        if approval is None:
            findings.append(
                _finding(
                    approval_rule,
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Approval 必须为 granted 或 pending，并携带条件 ID。",
                    "使用「- Approval: granted (<条件 ID>)」。",
                )
            )
            continue
        status, approval_conditions = approval
        if approval_conditions is None:
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Approval 条件格式非法。",
                    "使用逗号分隔的条件 ID。",
                )
            )
            continue
        if approval_conditions - ESCALATION_CONDITIONS:
            unknown = ", ".join(sorted(approval_conditions - ESCALATION_CONDITIONS))
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Approval 包含非法条件：{unknown}。",
                    "使用批准证据条件白名单中的 ID。",
                )
            )
        if approval_conditions != expected_conditions:
            expected = ", ".join(sorted(expected_conditions)) or "无"
            actual = ", ".join(sorted(approval_conditions)) or "无"
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Approval 条件与 Escalation 不一致："
                    f"期望 {expected}，实际 {actual}。",
                    "使 Approval 条件集合与 Escalation 保持一致。",
                )
            )
        if requires_approval and status != "granted":
            missing = ", ".join(sorted(expected_conditions))
            findings.append(
                _finding(
                    approval_rule,
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 的 Approval 尚未获批准：{missing}。",
                    "在用户批准后更新为「Approval: granted (<条件 ID>)」。",
                )
            )
        elif not requires_approval:
            findings.append(
                _finding(
                    "OPSX053",
                    tasks_path,
                    repo,
                    task.line,
                    f"Task {task.number} 未声明 Escalation，却存在 Approval 记录。",
                    "删除 Approval，或添加对应的 Escalation 条件。",
                )
            )
    return findings


def _validate_delivery(
    repo: Path,
    change: Path,
    expected_review: str,
    enforce_approval: bool,
    profile_override: str | None = None,
) -> list[Finding]:
    findings = _validate_tasks(repo, change, require_completed=True, profile_override=profile_override)
    if enforce_approval:
        findings.extend(_validate_approval_evidence(repo, change))
    tasks_path = change / "tasks.md"
    if not _nonempty_file(tasks_path):
        return findings

    tasks, lines = _parse_tasks(tasks_path)
    header_end = tasks[0].line - 1 if tasks else len(lines)
    review_status, review_line = _header_review_status(lines, header_end)
    if review_status != expected_review:
        findings.append(
            _finding(
                "OPSX032",
                tasks_path,
                repo,
                review_line,
                f"Code Review 状态必须为 {expected_review}，当前为 {review_status or '缺失'}。",
                f"将文档头部的 Code Review 状态更新为 {expected_review}。",
            )
        )
    elif expected_review == "PASS":
        header_text = _metadata_text(lines[:header_end])
        report_matches = list(TASK_REVIEW_REPORT_RE.finditer(header_text))
        if len(report_matches) != 1:
            findings.append(
                _finding(
                    "OPSX032",
                    tasks_path,
                    repo,
                    review_line,
                    "Code Review 为 PASS 但变更头部缺少合法的 Review Report 字段。",
                    "在变更头部添加「- Review Report: <path>」指向集成级 review-report.json。",
                )
            )
        else:
            for message in _validate_review_report(
                report_matches[0].group(1), repo, "integration"
            ):
                findings.append(
                    _finding(
                        "OPSX032",
                        tasks_path,
                        repo,
                        review_line,
                        f"变更 Code Review 的 Review Report 无效：{message}",
                        "确认 review-report.json 存在且 verdict 为 PASS、P0/P1 计数为 0。",
                    )
                )
    build_ok, build_line = _execution_record(lines, "构建")
    if not build_ok:
        findings.append(
            _finding(
                "OPSX033",
                tasks_path,
                repo,
                build_line,
                "构建命令执行记录缺失或没有明确成功证据。",
                "记录「退出码 0」或 PASS；N/A 必须附非空理由。",
            )
        )
    test_ok, test_line = _execution_record(lines, "测试")
    if not test_ok:
        findings.append(
            _finding(
                "OPSX034",
                tasks_path,
                repo,
                test_line,
                "测试命令执行记录缺失或没有明确成功证据。",
                "记录「退出码 0」或 PASS；N/A 必须附非空理由。",
            )
        )
    return findings


def _validate_delivery_evidence(
    repo: Path,
    change: Path,
    baseline_path: Path | None,
    delivery_commit: str | None,
    delivery_revision: str | None,
    vcs_backend: str | None = None,
) -> list[Finding]:
    """OPSX057-061: delivery 阶段的交付范围与工作区残留证据（change 2038）。

    证据链：基线文件（`--workspace-residue-baseline`，与 Tooling 同名同
    格式）→ VCS 一致 → 交付提交路径 ⊆ tasks.md 声明范围 → 工作区残留与
    基线一致。缺证据一律失败关闭，不静默跳过；唯一出口是 tasks.md 头部
    的「- 交付证据豁免： <原因>」显式声明。本函数只读，不写任何文件。
    """
    tasks_path = change / "tasks.md"
    if not _nonempty_file(tasks_path):
        return []  # tasks.md 缺失或为空由既有规则覆盖
    tasks, lines = _parse_tasks(tasks_path)
    header_end = tasks[0].line - 1 if tasks else len(lines)
    header_text = _metadata_text(lines[:header_end])

    strict_waivers = list(DELIVERY_EVIDENCE_WAIVER_RE.finditer(header_text))
    loose_waivers = list(LOOSE_DELIVERY_EVIDENCE_WAIVER_RE.finditer(header_text))
    if len(strict_waivers) > 1 or len(loose_waivers) > len(strict_waivers):
        return [
            _finding(
                "OPSX061",
                tasks_path,
                repo,
                1,
                "交付证据豁免声明重复或格式错位。",
                "保留一条「- 交付证据豁免: <原因>」，顶格书写且原因非空。",
            )
        ]
    if strict_waivers:
        return []  # 豁免生效；声明本身即随版本控制历史留存的可审计记录

    if baseline_path is None:
        return [
            _finding(
                "OPSX057",
                tasks_path,
                repo,
                1,
                "Delivery 阶段缺少工作区证据基线。",
                "提供 --workspace-residue-baseline 指向基线文件，"
                "或在 tasks.md 头部声明「- 交付证据豁免: <原因>」。",
            )
        ]
    try:
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        stored = workspace_residue.validate_workspace_residue_snapshot(
            baseline["workspace_residue_snapshot"]
        )
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        KeyError,
        workspace_residue.WorkspaceResidueError,
    ) as error:
        return [
            _finding(
                "OPSX058",
                baseline_path,
                repo,
                1,
                f"工作区证据基线不可用：{error}",
                "重新生成基线文件（含 workspace_residue_snapshot 对象）。",
            )
        ]
    try:
        vcs = workspace_residue.detect_vcs(repo, vcs_backend)
    except workspace_residue.WorkspaceResidueError as error:
        return [
            _finding(
                "OPSX058",
                tasks_path,
                repo,
                1,
                f"无法识别版本控制：{error}。Production 的 Delivery 门要求版本控制证据。",
                "在 Git 或 SVN 工作副本中运行（双 VCS 用 --vcs-backend 显式选择），"
                "或显式声明交付证据豁免。",
            )
        ]
    if vcs != stored["vcs"]:
        return [
            _finding(
                "OPSX058",
                tasks_path,
                repo,
                1,
                f"当前 VCS（{vcs}）与基线快照（{stored['vcs']}）不一致。",
                "用同一版本控制系统重新生成基线。",
            )
        ]
    if vcs == "git":
        if not delivery_commit or delivery_revision:
            return [
                _finding(
                    "OPSX057",
                    tasks_path,
                    repo,
                    1,
                    "Git 交付证据必须提供 --delivery-commit，且不得提供 --delivery-revision。",
                    "提供交付提交（必须为当前 HEAD）。",
                )
            ]
        try:
            paths = workspace_residue.git_commit_paths(
                repo, stored["base_ref"], delivery_commit
            )
        except workspace_residue.WorkspaceResidueError as error:
            return [
                _finding(
                    "OPSX058",
                    tasks_path,
                    repo,
                    1,
                    f"交付提交不可用：{error}",
                    "确认 --delivery-commit 为当前 HEAD 且基线 base_ref 为其祖先。",
                )
            ]
    else:
        if not delivery_revision or delivery_commit:
            return [
                _finding(
                    "OPSX057",
                    tasks_path,
                    repo,
                    1,
                    "SVN 交付证据必须提供 --delivery-revision，且不得提供 --delivery-commit。",
                    "提供交付修订号（正整数）。",
                )
            ]
        try:
            paths = workspace_residue.svn_revision_paths(repo, delivery_revision)
        except workspace_residue.WorkspaceResidueError as error:
            return [
                _finding(
                    "OPSX058",
                    tasks_path,
                    repo,
                    1,
                    f"交付修订不可用：{error}",
                    "确认 --delivery-revision 为有效的已提交修订号。",
                )
            ]

    scope_values: list[str] = []
    for task in tasks:
        block_text = "\n".join(_task_block(lines, task))
        for files_match in TASK_FILES_RE.finditer(block_text):
            scope_values.extend(BACKTICK_RE.findall(files_match.group("value")))
    if scope_values:
        outside = workspace_residue.validate_delivery_paths(paths, scope_values)
    else:
        outside = sorted(paths)  # 未声明任何范围时，一切交付路径都越界
    if outside:
        return [
            _finding(
                "OPSX059",
                tasks_path,
                repo,
                1,
                "交付提交越出 tasks.md 声明范围：" + ", ".join(outside),
                "把越界改动移出本次交付，或在相关任务的「- 文件:」中补充声明。",
            )
        ]
    residue_changes = workspace_residue.compare_workspace_residue(
        repo, stored, backend=vcs_backend
    )
    if residue_changes:
        return [
            _finding(
                "OPSX060",
                tasks_path,
                repo,
                1,
                "工作区残留与基线不一致：" + ", ".join(residue_changes),
                "提交或还原残留改动，使工作区回到基线状态。",
            )
        ]
    return []


def validate_change(
    repo: Path,
    change: Path,
    phase: str,
    archive_target: Path | None = None,
    workspace_residue_baseline: Path | None = None,
    delivery_commit: str | None = None,
    delivery_revision: str | None = None,
    profile_override: str | None = None,
    vcs_backend: str | None = None,
) -> ValidationResult:
    """Validate an OPSX change without modifying repository files.

    Args:
        repo: Repository root directory.
        change: Active change directory, absolute or relative to ``repo``.
        phase: One of ``plan``, ``delivery``, or ``archive``.
        archive_target: Intended archive destination for the archive phase.

    Returns:
        The structured validation result.

    Raises:
        InvocationError: If arguments or paths cannot be used for validation.
    """
    if phase not in PHASES:
        raise InvocationError(f"不支持的阶段：{phase}")
    if phase == "archive" and archive_target is None:
        raise InvocationError("Archive 阶段必须提供 --archive-target。")
    repo = repo.resolve()
    if not repo.is_dir():
        raise InvocationError(f"仓库目录不存在：{repo}")
    change = change.absolute() if change.is_absolute() else (repo / change).absolute()
    reparse_component = _find_reparse_path_component(repo, change)
    allowed_openspec_link = (repo / "openspec").absolute()
    if reparse_component is not None and reparse_component != allowed_openspec_link:
        raise InvocationError(
            f"Change 路径不得经过符号链接、Junction 或其他重解析点：{reparse_component}"
        )
    if not change.is_dir():
        raise InvocationError(f"Change 目录不存在：{change}")
    try:
        change.relative_to(repo)
    except ValueError as error:
        raise InvocationError("Change 目录必须位于仓库内。") from error

    findings = _validate_common(repo, change)
    if any(finding.rule_id == "OPSX004" for finding in findings):
        return ValidationResult(phase, "standard", tuple(findings))
    artifact_findings, change_type = _validate_artifacts(repo, change)
    findings.extend(artifact_findings)
    delta_findings, _ = _delta_targets(repo, change)
    findings.extend(delta_findings)
    findings.extend(_validate_plan(repo, change, change_type, profile_override))
    if phase == "delivery":
        findings.extend(_validate_delivery(repo, change, "PENDING", True, profile_override))
        findings.extend(
            _validate_delivery_evidence(
                repo,
                change,
                workspace_residue_baseline,
                delivery_commit,
                delivery_revision,
                vcs_backend,
            )
        )
    elif phase == "archive":
        findings.extend(_validate_delivery(repo, change, "PASS", False, profile_override))
        findings.extend(_validate_archive_knowledge(repo, change))
        findings.extend(_validate_project_knowledge(repo))
        assert archive_target is not None
        archive_target = (
            archive_target if archive_target.is_absolute() else repo / archive_target
        )
        expected_parent = (repo / "openspec" / "changes" / "archive").resolve()
        if archive_target.parent.resolve() != expected_parent:
            findings.append(
                _finding(
                    "OPSX041",
                    archive_target,
                    repo,
                    1,
                    "Archive 目标必须直接位于 openspec/changes/archive/。",
                    "将 --archive-target 指向 archive/ 下的直接子目录。",
                )
            )
        if archive_target.exists() or archive_target.is_symlink():
            findings.append(
                _finding(
                    "OPSX040",
                    archive_target,
                    repo,
                    1,
                    "Archive 目标目录已存在，禁止覆盖。",
                    "选择未使用的归档日期或先处理已有目录。",
                )
            )
        change_match = TICKETED_CHANGE_RE.fullmatch(change.name)
        name_match = None
        if change_match:
            name_match = re.fullmatch(
                rf"{re.escape(change_match.group('ticket'))}-"
                rf"(?P<date>\d{{4}}-\d{{2}}-\d{{2}})-"
                rf"{re.escape(change_match.group('change_name'))}",
                archive_target.name,
            )
        valid_date = False
        if name_match:
            try:
                datetime.date.fromisoformat(name_match.group("date"))
                valid_date = True
            except ValueError:
                pass
        if not valid_date:
            findings.append(
                _finding(
                    "OPSX041",
                    archive_target,
                    repo,
                    1,
                    "Archive 目录名不符合 <ticket>-YYYY-MM-DD-<change-name>。",
                    "按工单号、日期和原 Change 名称生成归档目录，例如 123-2026-07-22-add-validation。",
                )
            )
    tasks_path = change / "tasks.md"
    waves: tuple[tuple[int, ...], ...] = ()
    if tasks_path.is_file():
        waves = _stable_waves(_parse_tasks(tasks_path)[0])
    return ValidationResult(phase, change_type, tuple(findings), waves)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读校验 OPSX Change 的确定性结构。",
    )
    parser.add_argument("--repo", type=Path, required=True, help="仓库根目录")
    parser.add_argument("--change", type=Path, required=True, help="活跃 Change 目录")
    parser.add_argument("--phase", choices=PHASES, required=True, help="校验阶段")
    parser.add_argument(
        "--archive-target",
        type=Path,
        help="Archive 阶段将要创建的目标目录",
    )
    parser.add_argument(
        "--workspace-residue-baseline",
        type=Path,
        help="Delivery 阶段的工作区证据基线文件（与 Tooling 同名同格式）",
    )
    parser.add_argument(
        "--delivery-commit",
        help="Delivery 阶段的 Git 交付提交（必须为当前 HEAD）",
    )
    parser.add_argument(
        "--delivery-revision",
        help="Delivery 阶段的 SVN 交付修订号",
    )
    parser.add_argument(
        "--vcs-backend",
        choices=("git", "svn"),
        help="显式选择版本控制后端；Git 与 SVN 并存时必须指定，"
        "否则交付证据拒绝隐式 Git 优先（change 2048）",
    )
    parser.add_argument(
        "--governance-profile",
        choices=("production", "tooling"),
        help="显式指定治理 Profile（覆盖 manifest 读取）",
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def _print_result(result: ValidationResult, json_output: bool) -> None:
    if json_output:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        return
    if result.ok:
        print(f"PASS: {result.phase} ({result.change_type})")
        return
    for finding in result.findings:
        print(
            f"ERROR [{finding.rule_id}] {finding.path}:{finding.line} "
            f"{finding.message}\n    修复提示：{finding.hint}"
        )
    print(f"FAIL: {len(result.findings)} 个确定性违规")


def _configure_output_encoding() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command-line validator and return its process exit code."""
    _configure_output_encoding()
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        result = validate_change(
            args.repo,
            args.change,
            args.phase,
            args.archive_target,
            args.workspace_residue_baseline,
            args.delivery_commit,
            args.delivery_revision,
            args.governance_profile,
            args.vcs_backend,
        )
    except InvocationError as error:
        if args.json:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": {
                            "rule_id": "INVOCATION_ERROR",
                            "path": "",
                            "line": 0,
                            "message": str(error),
                            "hint": "检查 --repo、--change 和 --phase 参数。",
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except Exception as error:  # pylint: disable=broad-exception-caught
        if args.json:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": {
                            "rule_id": "VALIDATOR_ERROR",
                            "path": "",
                            "line": 0,
                            "message": str(error),
                            "hint": "报告校验器异常并附上复现命令。",
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"ERROR: 校验器异常：{error}", file=sys.stderr)
        return 2

    _print_result(result, args.json)
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
