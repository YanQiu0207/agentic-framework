#!/usr/bin/env python3
"""研发后验证门禁（框架参考实现）。

读取 verify.config.json，执行其中定义的检查，产出结构化报告。
支持改动前后的基线对比：只把「相对基线新增」的违规判为失败，
从而把「是不是这次引入的」从口头辩解变成两份报告的差集。
同时内置 spec drift 检查：改了代码但规格 / 任务 / ADR 没更新时，
必须提供「无需更新原因」。

用法：
    # 改动前：采集基线
    python verify.py --save-baseline .agentic-framework/verify/baseline.json

    # 改动后：验证并与基线对比
    python verify.py --baseline .agentic-framework/verify/baseline.json

    # 不带基线：所有检查按绝对标准判定
    python verify.py

standalone 报告为 Native v2（顶层 schema_version=2 与 subject_id）：检查前后
核对同一内容主体，检查期间输入变化或覆盖不完整时结果无效。Runtime Envelope
（--run-dir）沿用 v1 合同不变。

退出码：
    0 = 全部通过 / 采集基线成功
    1 = 存在（新增）违规或 spec drift
    2 = 配置或运行错误
"""

from __future__ import annotations

import argparse
import datetime
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

_FRAMEWORK_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(_FRAMEWORK_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_FRAMEWORK_SCRIPTS))
from native_delivery import NativeDeliveryError
from native_delivery import validate_verify_report as validate_native_verify_report
from native_subject import SubjectError
from native_subject import capture_subject as capture_native_subject
from native_subject import compare_subjects as compare_native_subjects
from native_subject import local_directory_prefixes
from native_subject import validate_local_exclude_dirs
from validate_change import generated_knowledge_documents
from vcs import VcsError
from vcs import collect_changes
from vcs import inspect_workspace
from workspace_residue import (
    WorkspaceResidueError,
    capture_workspace_residue,
)

RUNTIME_VERIFY_DIR = Path(".agentic-framework/verify")
LEGACY_VERIFY_DIR = Path(".verify")


@dataclass
class CheckResult:
    """单个检查的结果。"""

    name: str
    type: str
    status: str  # "pass"（通过）| "fail"（违规）| "error"（命令/配置执行错误）
    detail: str = ""
    value: Any = None  # 本次测得的值：count 为数字，forbid_pattern 为命中行列表
    new_items: list[str] = field(default_factory=list)  # 相对基线的新增违规行


_DEFAULT_TIMEOUT = 120  # 秒；为约 55 秒的全量验证保留负载余量，同时防止永久阻塞
_HEARTBEAT_SECONDS = 5.0
_PROCESS_CLEANUP_TIMEOUT_SECONDS = 5.0
_OUTPUT_SUMMARY_LINES = 3
_OUTPUT_SUMMARY_CHARS = 600
# 计入 tracked-changed 的公共接口 SVN 节点 item 状态：本地版本化改动或异常节点。
# 属性改动（property_status modified/conflicted）另行计入，见
# _svn_status_changes_from_facts。
_SVN_TRACKED_ITEMS = frozenset(
    {
        "added",
        "deleted",
        "replaced",
        "modified",
        "merged",
        "conflicted",
        "missing",
        "obstructed",
        "incomplete",
    }
)
_CODE_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".go",
    ".h",
    ".hpp",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".mjs",
    ".py",
    ".rs",
    ".sh",
    ".bat",
    ".cmd",
    ".ps1",
    ".psm1",
    ".psd1",
    ".ts",
    ".tsx",
}
_CODE_FILE_NAMES = {"dockerfile", "makefile"}
# 活跃 Change 的规格类文件名（任意目录）；Delta（openspec/changes/**.md）、
# 长期知识（openspec/specs|issues）与 ADR 目录由 _is_spec_file 按路径识别。
_SPEC_FILE_NAMES = {
    "spec.md",
    "ui-spec.md",
    "tasks.md",
    "proposal.md",
    "design.md",
}
_DOC_SUFFIXES = {".md", ".mdx"}


class CommandTimeout(Exception):
    """命令执行超时。用独立异常而非复用 returncode，避免与 expect_code=1 混淆。"""

    def __init__(
        self,
        command: str,
        timeout: float,
        elapsed: float,
        stdout: str,
        stderr: str,
        cleanup_complete: bool = True,
    ) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.cleanup_complete = cleanup_complete
        detail = _output_summary(stdout, stderr)
        details = [detail] if detail else []
        if not cleanup_complete:
            details.append("进程树清理不完整")
        suffix = f"；{'；'.join(details)}" if details else ""
        super().__init__(
            f"命令超时（timeout={timeout:g}s elapsed={elapsed:.1f}s）："
            f"{command[:160]}{suffix}"
        )


def _output_tail(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " | ".join(lines[-_OUTPUT_SUMMARY_LINES:])[-_OUTPUT_SUMMARY_CHARS:]


def _output_summary(stdout: str, stderr: str) -> str:
    parts = []
    stdout_tail = _output_tail(stdout)
    stderr_tail = _output_tail(stderr)
    if stdout_tail:
        parts.append(f"stdout={stdout_tail}")
    if stderr_tail:
        parts.append(f"stderr={stderr_tail}")
    return "；".join(parts)


def _diagnostic(message: str) -> None:
    print(f"[verify] {message}", file=sys.stderr, flush=True)


def _kill_process_tree(
    proc: subprocess.Popen, timeout: float = _PROCESS_CLEANUP_TIMEOUT_SECONDS
) -> bool:
    """有界终止进程树；返回是否确认完成了树级终止。"""
    try:
        if sys.platform == "win32":
            completed = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=max(0.001, timeout),
                check=False,
            )
            if completed.returncode == 0:
                return True
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                return True
            except ProcessLookupError:
                if proc.poll() is not None:
                    return True
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except (OSError, ProcessLookupError):
        return proc.poll() is not None
    return False


def _timeout_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _close_process_pipes(proc: subprocess.Popen) -> None:
    for pipe in (proc.stdout, proc.stderr):
        try:
            if pipe is not None:
                pipe.close()
        except (AttributeError, OSError):
            pass


def _cleanup_timed_out_process(
    proc: subprocess.Popen,
) -> tuple[str, str, bool]:
    """在固定期限内终止进程树并收集输出。"""
    deadline = time.monotonic() + _PROCESS_CLEANUP_TIMEOUT_SECONDS
    tree_terminated = _kill_process_tree(
        proc, max(0.001, deadline - time.monotonic())
    )
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        _close_process_pipes(proc)
        return "", "", False
    try:
        stdout, stderr = proc.communicate(timeout=remaining)
        return stdout or "", stderr or "", tree_terminated
    except subprocess.TimeoutExpired as error:
        stdout = _timeout_output(error.output)
        stderr = _timeout_output(error.stderr)
        _close_process_pipes(proc)
        try:
            proc.kill()
        except (AttributeError, OSError, ProcessLookupError):
            pass
        remaining = deadline - time.monotonic()
        if remaining > 0:
            try:
                proc.wait(timeout=remaining)
            except (AttributeError, OSError, subprocess.TimeoutExpired):
                pass
        return stdout, stderr, False


def run_command(
    command: str,
    timeout: float = _DEFAULT_TIMEOUT,
    check_name: str = "<unnamed>",
    heartbeat_seconds: float = _HEARTBEAT_SECONDS,
) -> tuple[int, str, str]:
    """执行命令，输出有界心跳，超时时终止进程树。"""
    if timeout <= 0 or heartbeat_seconds <= 0:
        raise ValueError("timeout and heartbeat_seconds must be positive")
    child_env = os.environ.copy()
    child_env.update(
        {
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    kwargs: dict[str, Any] = {
        "shell": True,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "encoding": "utf-8",   # 固定 UTF-8，避免 Windows GBK 等本机编码导致解码崩溃
        "errors": "replace",   # 不可解码字节替换为 U+FFFD，门禁继续产出结构化报告
        "env": child_env,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True  # POSIX：新进程组，方便 killpg
    proc = subprocess.Popen(command, **kwargs)
    started = time.monotonic()
    next_heartbeat = heartbeat_seconds
    _diagnostic(f"start check={check_name!r} pid={proc.pid} command={command}")
    while True:
        elapsed = time.monotonic() - started
        remaining = timeout - elapsed
        if remaining <= 0:
            stdout, stderr, cleanup_complete = _cleanup_timed_out_process(proc)
            elapsed = time.monotonic() - started
            summary = _output_summary(stdout, stderr)
            details = []
            if summary:
                details.append(f"summary={summary}")
            if not cleanup_complete:
                details.append("cleanup=incomplete")
            detail = f" {' '.join(details)}" if details else ""
            _diagnostic(
                f"end check={check_name!r} pid={proc.pid} exit=TIMEOUT "
                f"elapsed={elapsed:.1f}s timeout={timeout:g}s{detail}"
            )
            raise CommandTimeout(
                command,
                timeout,
                elapsed,
                stdout,
                stderr,
                cleanup_complete=cleanup_complete,
            )
        wait_seconds = min(remaining, max(0.001, next_heartbeat - elapsed))
        try:
            stdout, stderr = proc.communicate(timeout=wait_seconds)
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - started
            if elapsed >= timeout:
                continue
            _diagnostic(
                f"heartbeat check={check_name!r} pid={proc.pid} "
                f"elapsed={elapsed:.1f}s timeout={timeout:g}s"
            )
            next_heartbeat += heartbeat_seconds
            continue
        elapsed = time.monotonic() - started
        summary = _output_summary(stdout, stderr) if proc.returncode != 0 else ""
        detail = f" summary={summary}" if summary else ""
        _diagnostic(
            f"end check={check_name!r} pid={proc.pid} exit={proc.returncode} "
            f"elapsed={elapsed:.1f}s timeout={timeout:g}s{detail}"
        )
        return proc.returncode, stdout, stderr


def _nonempty_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _vcs_failure_message(error: VcsError) -> str:
    """把公共 VCS 接口的分类失败翻译为面向使用方的定向提示。"""
    if error.code == "not_working_copy":
        return "当前目录不在 Git 仓库或 SVN 工作副本内，无法判定改动文件"
    if error.code == "ambiguous_backend":
        return (
            "检测到 Git 与 SVN 并存，拒绝隐式选择后端；"
            "请用 --vcs-backend git|svn 显式指定"
        )
    if error.code == "tool_missing":
        return f"版本控制工具不可用（{error.code}: {error.operation}）"
    return f"VCS 查询失败（{error.code}: {error.operation}）"


def _svn_status_changes_from_facts(
    statuses: Sequence[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """从公共接口的 SVN 节点状态取本地改动文件。

    纯 SVN 模式按规则「只 svn add、不 svn commit」，一个 Change 期间不产生提交，
    工作副本的本地改动即「本次改动」的全部，`--diff-base` 在 SVN 下不使用。

    - item 为 added/deleted/replaced/modified/merged/conflicted/missing/
      obstructed/incomplete → tracked-changed（版本化改动或异常节点）。
    - 属性列 modified/conflicted → tracked-changed：属性也是项目输入，
      Task 11 起计入，不再跳过纯属性行。
    - unversioned → untracked；ignored/external/normal/none 跳过。

    路径由公共接口的 XML 解析直接给出，天然保留空格，无需文本列宽切分。
    """
    tracked: list[str] = []
    untracked: list[str] = []
    for item in statuses:
        status = item["status"]
        if status == "unversioned":
            untracked.append(item["path"])
        elif status in _SVN_TRACKED_ITEMS or item.get("property_status") in (
            "modified",
            "conflicted",
        ):
            tracked.append(item["path"])
    return sorted(set(tracked)), sorted(set(untracked))


def _changed_files(
    diff_base: str, vcs_backend: str | None = None
) -> tuple[str | None, list[str], list[str], str | None]:
    """经公共 VCS 接口返回 (backend, tracked, untracked, error)。

    Git 用 collect_changes 对固定基准取 tracked 改动与未跟踪文件，重命名保留
    新旧两条路径；SVN 读公共接口的本地节点状态。双 VCS 未显式指定后端、工具
    缺失或查询失败都返回 error——工具错误不算无改动。
    """
    try:
        facts = inspect_workspace(Path.cwd(), vcs_backend)
    except VcsError as error:
        return None, [], [], _vcs_failure_message(error)
    _WORKSPACE_FACTS_CACHE.clear()
    _WORKSPACE_FACTS_CACHE.append(facts)
    if facts["backend"] == "svn":
        tracked, untracked = _svn_status_changes_from_facts(facts["statuses"])
        return "svn", tracked, untracked, None
    try:
        changes = collect_changes(Path.cwd(), diff_base, facts["backend"])
    except VcsError as error:
        return "git", [], [], _vcs_failure_message(error)
    tracked: list[str] = []
    untracked: list[str] = []
    for change in changes:
        if change["status"] == "?":
            untracked.append(change["path"])
        else:
            tracked.append(change["path"])
            if change["old_path"]:
                tracked.append(change["old_path"])
    return "git", sorted(set(tracked)), sorted(set(untracked)), None


def _is_code_file(path_text: str) -> bool:
    path = Path(path_text)
    suffix = path.suffix.lower()
    if suffix in _CODE_SUFFIXES:
        return True
    if path.name.lower() in _CODE_FILE_NAMES:
        return True
    return (
        "scripts" in {part.lower() for part in path.parts}
        and suffix not in _DOC_SUFFIXES
    )


def _is_spec_file(path_text: str) -> bool:
    path = Path(path_text)
    lower_parts = tuple(part.lower() for part in path.parts)
    parts = set(lower_parts)
    name = path.name.lower()
    if (
        path.suffix.lower() in _DOC_SUFFIXES
        and len(lower_parts) >= 2
        and lower_parts[0] == "openspec"
        and lower_parts[1] in {"specs", "issues"}
    ):
        return True
    if name in _SPEC_FILE_NAMES:
        return True
    # 活跃 Change 目录下的 Delta 等其余 .md 也属规格类
    if (
        path.suffix.lower() in _DOC_SUFFIXES
        and len(lower_parts) >= 3
        and lower_parts[0] == "openspec"
        and lower_parts[1] == "changes"
    ):
        return True
    if path.suffix.lower() in _DOC_SUFFIXES and parts.intersection({"adr", "adrs"}):
        return True
    return False


def _glob_match(path_text: str, patterns: Sequence[str]) -> bool:
    """Return whether a path is covered by any glob ignore pattern.

    Patterns match against the posix-relative path, case-sensitively
    (``fnmatchcase`` for consistent cross-OS behavior). ``*`` and ``**`` cross
    directory separators; ``?`` matches a single character. A pattern naming a
    directory (``dir/`` or ``dir``) also covers everything beneath it.
    """
    if not patterns:
        return False
    posix = Path(path_text).as_posix()
    for pattern in patterns:
        normalized = pattern.strip()
        if not normalized:
            continue
        if fnmatch.fnmatchcase(posix, normalized):
            return True
        directory_prefix = normalized.rstrip("/") + "/"
        if posix.startswith(directory_prefix):
            return True
    return False


def evaluate_spec_drift(
    diff_base: str,
    reason: str,
    cli_patterns: Sequence[str] = (),
    config_patterns: Sequence[str] = (),
    baseline_paths: Sequence[str] = (),
    vcs_backend: str | None = None,
    local_directories: list[str] | None = None,
) -> CheckResult:
    """Require an explicit reason when code changed but specs/tasks/ADR did not.

    Three ignore sources, tracked separately for audit:
    - ``cli_patterns`` / ``config_patterns``: glob patterns (``--ignore`` /
      ``ignore_paths``), matched case-sensitively via fnmatch.
    - ``baseline_paths``: exact file paths from the baseline changed-files
      snapshot (S0 — pre-existing local changes), matched by set membership
      (NOT glob, so file names containing ``*?[`` are handled literally).
    - ``local_directories``: local directory exclusions, untracked files only.

    ``openspec/`` spec/tasks files are never ignored — doing so would let spec
    drift be silently bypassed; they are recorded in ``refused_ignores`` and
    still classified. Each ignored file's contributing source(s) are recorded in
    ``ignore_sources``.
    """
    backend, tracked, untracked, error = _changed_files(diff_base, vcs_backend)
    if error:
        return CheckResult(
            "Z-spec-drift",
            "spec_drift",
            "error",
            f"无法读取改动文件列表：{error}",
        )

    changed = sorted(set(tracked + untracked))
    ignored_files: list[str] = []
    refused_ignores: list[str] = []
    ignore_sources: dict[str, list[str]] = {}
    baseline_set = set(baseline_paths)
    root = Path(
        _WORKSPACE_FACTS_CACHE[0].get("root", Path.cwd())
        if _WORKSPACE_FACTS_CACHE else Path.cwd()
    )
    try:
        local_prefixes = local_directory_prefixes(
            root, [] if local_directories is None else local_directories
        )
    except SubjectError:
        return CheckResult(
            "Z-spec-drift", "spec_drift", "error", "local_exclude_dirs 配置非法"
        )
    untracked_set = set(untracked) - set(tracked)
    if cli_patterns or config_patterns or baseline_set or local_prefixes:
        effective: list[str] = []
        for path in changed:
            sources: list[str] = []
            if path in baseline_set:
                sources.append("baseline")
            if _glob_match(path, cli_patterns):
                sources.append("cli")
            if _glob_match(path, config_patterns):
                sources.append("config")
            if path in untracked_set and _glob_match(path, local_prefixes):
                sources.append("local_exclude_dirs")
            if sources:
                if _is_spec_file(path):
                    # Safety rail: never ignore openspec/ spec/tasks files.
                    refused_ignores.append(path)
                    effective.append(path)
                else:
                    ignored_files.append(path)
                    ignore_sources[path] = sources
            else:
                effective.append(path)
        changed = effective
    code_files = [path for path in changed if _is_code_file(path)]
    spec_files = [
        path for path in changed if _is_spec_file(path) and path in tracked
    ]
    untracked_spec_files = [
        path for path in changed if _is_spec_file(path) and path in untracked
    ]
    related_spec_files = _related_spec_files(
        code_files, spec_files + untracked_spec_files
    )
    value = {
        # SVN 模式不使用 diff-base（读工作副本本地改动），报告置 None 避免误导
        "diff_base": None if backend == "svn" else diff_base,
        "code_files": code_files,
        "spec_files": spec_files,
        "untracked_spec_files": untracked_spec_files,
        "related_spec_files": related_spec_files,
        "reason": reason,
        "ignored_files": ignored_files,
        "refused_ignores": refused_ignores,
        "ignore_sources": ignore_sources,
        "ignore_patterns": {
            "cli": list(cli_patterns),
            "config": list(config_patterns),
            "baseline": list(baseline_paths),
            "local_exclude_dirs": list(local_prefixes),
        },
    }
    if not code_files:
        return CheckResult(
            "Z-spec-drift",
            "spec_drift",
            "pass",
            "无代码文件变更",
            value=value,
        )
    if related_spec_files:
        return CheckResult(
            "Z-spec-drift",
            "spec_drift",
            "pass",
            f"代码变更 {len(code_files)} 个，相关规格类文件已更新 {len(related_spec_files)} 个",
            value=value,
        )
    if reason.strip():
        return CheckResult(
            "Z-spec-drift",
            "spec_drift",
            "pass",
            "代码已变更但规格类文件未变更；已提供无需更新原因",
            value=value,
        )
    return CheckResult(
        "Z-spec-drift",
        "spec_drift",
        "fail",
        "改了代码，但未能证明相关 proposal.md / design.md / spec.md / ui-spec.md / "
        "tasks.md / Delta / 长期知识 / ADR 已更新；"
        "请补更新（正文需引用改动代码路径），或通过 --spec-drift-reason 写明无需更新原因",
        value=value,
    )


def _related_spec_files(code_files: list[str], spec_files: list[str]) -> list[str]:
    """Return spec files that can be mechanically tied to changed code files.

    统一判定：规格类文件正文出现任一改动代码路径（posix 或原样）即算相关。
    tasks.md / proposal.md / design.md / Delta / 长期知识 / ADR 均按此处理；
    文件名规则命中的 spec.md / ui-spec.md 若不位于 openspec/ 下（如旧目录），
    其父目录与代码路径通常无交集，同样按正文判定。
    """
    related: set[str] = set()
    for spec_file in spec_files:
        path = Path(spec_file)
        try:
            body = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for code_file in code_files:
            if code_file in body or Path(code_file).as_posix() in body:
                related.add(spec_file)
                break
    return sorted(related)


def _is_relative_to(path: Path, parent: Path) -> bool:
    """Python 3.8 compatible Path.is_relative_to."""
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _meta_source_records(path: Path) -> list[tuple[str, list[str]]]:
    """Parse the source fields needed from a generated-knowledge meta file."""
    records: list[tuple[str, list[str]]] = []
    source_ref: str | None = None
    source_paths: list[str] = []
    reading_paths = False
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if path.name == "verification.md":
        if not lines or lines[0].strip() != "---":
            return []
        lines = lines[1:]
    for line in lines:
        stripped = line.strip()
        if path.name == "verification.md" and stripped == "---":
            break
        if path.suffix == ".md" and stripped.startswith(("##", "```", "~~~")):
            break
        if stripped.startswith("source_ref:"):
            if source_ref is not None:
                records.append((source_ref, source_paths))
            source_ref = stripped.split(":", 1)[1].strip().strip("\"'")
            source_paths = []
            reading_paths = False
        elif source_ref is not None and stripped == "source_paths:":
            reading_paths = True
        elif reading_paths and stripped.startswith("- "):
            source_paths.append(stripped[2:].strip().strip("\"'"))
        elif reading_paths and stripped:
            reading_paths = False
    if source_ref is not None:
        records.append((source_ref, source_paths))
    return records


def _git_result(repo: Path, args: list[str]) -> tuple[int, str]:
    result = subprocess.run(
        ["git", "-C", str(repo), "--literal-pathspecs", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.returncode, result.stdout.strip()


def _svn_result(repo: Path, args: list[str]) -> tuple[int, str]:
    """Run svn in the working copy rooted at repo; return (returncode, stdout).

    本地查询仍带超时；失败返回 exit=1 + 空 stdout，
    由调用方报告本地修订信息无法核对，不查询远程 revision。
    """
    try:
        result = subprocess.run(
            ["svn", *args],
            cwd=str(repo),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_DEFAULT_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return 1, ""
    return result.returncode, result.stdout.strip()


def _git_source_warnings(
    relative_meta: str,
    source_ref: str,
    source_paths: list[str],
    repo: Path,
    valid_refs: dict[str, bool],
    latest_commits: dict[str, tuple[int, str]],
    ancestry: dict[tuple[str, str], bool],
    worktree: dict[str, tuple[int, str]],
) -> list[str]:
    """Validate a `git:<sha>` source_ref: commit exists and each source_path's
    last commit is an ancestor of the ref commit."""
    warnings: list[str] = []
    commit = source_ref.removeprefix("git:").strip()
    if commit not in valid_refs:
        valid_refs[commit] = bool(re.fullmatch("[0-9a-fA-F]{4,64}", commit)) and (
            _git_result(repo, ["rev-parse", "--verify", f"{commit}^{{commit}}"])[0] == 0
        )
    if not valid_refs[commit]:
        warnings.append(f"{relative_meta} 的 source_ref 不存在：{source_ref}")
        return warnings
    if not source_paths:
        warnings.append(f"{relative_meta} 的 {source_ref} 缺少 source_paths")
        return warnings
    for source_path in source_paths:
        candidate = (repo / source_path).resolve()
        if not _is_relative_to(candidate, repo) or not candidate.exists():
            warnings.append(f"{relative_meta} 的来源路径不可用：{source_path}")
            continue
        if source_path not in latest_commits:
            latest_commits[source_path] = _git_result(
                repo, ["log", "-1", "--format=%H", "--", source_path]
            )
        code, latest = latest_commits[source_path]
        if code != 0 or not latest:
            warnings.append(
                f"{relative_meta} 的来源路径没有可核对的 Git 提交：{source_path}"
            )
            continue
        ancestry_key = (latest, commit)
        if ancestry_key not in ancestry:
            code, _ = _git_result(
                repo, ["merge-base", "--is-ancestor", latest, commit]
            )
            ancestry[ancestry_key] = code == 0
        if not ancestry[ancestry_key]:
            warnings.append(
                f"{relative_meta} 来源已晚于 {source_ref}：{source_path}（最新 {latest[:12]}）"
            )
            continue
        if source_path not in worktree:
            worktree[source_path] = _git_result(
                repo, ["status", "--porcelain", "--", source_path]
            )
        code, changes = worktree[source_path]
        if code:
            warnings.append(f"{relative_meta} 无法核对工作区：{source_path}")
        elif changes:
            warnings.append(f"{relative_meta} 来源有未提交变更：{source_path}")
    return warnings


def _svn_source_warnings(
    relative_meta: str,
    source_ref: str,
    source_paths: list[str],
    repo: Path,
    valid_revs: dict[str, bool],
    latest_revs: dict[str, tuple[int, str]],
    ancestry: dict[tuple[str, str], bool],
) -> list[str]:
    """Check SVN source freshness against locally available WC revisions only.

    Uses `svn info --show-item last-changed-revision` (SVN 1.9+), consistent with
    the framework's vcs_ref convention for SVN knowledge meta files.

    `rev` 必须为正整数 revision；超过本地可见修订时告警，
    不用远程存在性查询把本地 Verify 变为联网操作。
    """
    warnings: list[str] = []
    rev = source_ref.removeprefix("svn:").strip()
    if not re.fullmatch(r"[1-9][0-9]*", rev):
        return [
            f"{relative_meta} 的 source_ref 非正整数 revision：{source_ref}"
        ]
    try:
        ref_rev_num = int(rev)
    except ValueError:
        return [f"{relative_meta} 的 source_ref 无法在本地确认：{source_ref}"]
    if rev not in valid_revs:
        code, local_rev = _svn_result(
            repo, ["info", "--show-item", "revision", "--", ".@"]
        )
        valid_revs[rev] = (
            code == 0 and local_rev.isdigit() and ref_rev_num <= int(local_rev)
        )
    if not valid_revs[rev]:
        warnings.append(
            f"{relative_meta} 的 source_ref 无法在本地确认：{source_ref}"
        )
        return warnings
    if not source_paths:
        warnings.append(f"{relative_meta} 的 {source_ref} 缺少 source_paths")
        return warnings
    for source_path in source_paths:
        candidate = (repo / source_path).resolve()
        if not _is_relative_to(candidate, repo) or not candidate.exists():
            warnings.append(f"{relative_meta} 的来源路径不可用：{source_path}")
            continue
        if source_path not in latest_revs:
            latest_revs[source_path] = _svn_result(
                repo,
                [
                    "info",
                    "--show-item",
                    "last-changed-revision",
                    "--",
                    str(candidate) + "@",
                ],
            )
        code, latest = latest_revs[source_path]
        if code != 0 or not latest:
            warnings.append(
                f"{relative_meta} 的来源路径没有可核对的 SVN 修订号：{source_path}"
            )
            continue
        ancestry_key = (latest, rev)
        if ancestry_key not in ancestry:
            try:
                ancestry[ancestry_key] = int(latest) <= ref_rev_num
            except ValueError:
                ancestry[ancestry_key] = False
        if not ancestry[ancestry_key]:
            warnings.append(
                f"{relative_meta} 来源已晚于 {source_ref}：{source_path}（最新 r{latest}）"
            )
    return warnings


def knowledge_source_warnings(repo: Path) -> list[str]:
    """Return non-blocking warnings for stale or invalid knowledge sources."""
    repo = repo.resolve()
    warnings: list[str] = []
    specs = repo / "openspec" / "specs"
    if not specs.is_dir():
        return warnings
    valid_refs: dict[str, bool] = {}
    latest_commits: dict[str, tuple[int, str]] = {}
    worktree: dict[str, tuple[int, str]] = {}
    ancestry: dict[tuple[str, str], bool] = {}
    valid_revs: dict[str, bool] = {}
    latest_revs: dict[str, tuple[int, str]] = {}
    svn_ancestry: dict[tuple[str, str], bool] = {}
    sources = list(specs.rglob("meta.yaml"))
    for root in (specs / "frontend", specs / "backend"):
        sources.extend(generated_knowledge_documents(root))
    for meta in sorted(sources):
        relative_meta = meta.relative_to(repo).as_posix()
        try:
            records = _meta_source_records(meta)
        except (OSError, UnicodeError) as error:
            warnings.append(f"{relative_meta} 无法读取：{error}")
            continue
        for source_ref, source_paths in records:
            if source_ref.startswith("git:"):
                warnings.extend(
                    _git_source_warnings(
                        relative_meta,
                        source_ref,
                        source_paths,
                        repo,
                        valid_refs,
                        latest_commits,
                        ancestry,
                        worktree,
                    )
                )
            elif source_ref.startswith("svn:"):
                warnings.extend(
                    _svn_source_warnings(
                        relative_meta,
                        source_ref,
                        source_paths,
                        repo,
                        valid_revs,
                        latest_revs,
                        svn_ancestry,
                    )
                )
            else:
                warnings.append(
                    f"{relative_meta} 的 source_ref 不可解析：{source_ref or '<empty>'}"
                )
    return warnings


_VALID_DIRECTIONS = {"not_decrease", "not_increase"}


def _check_fingerprint(check: dict) -> dict:
    """提取决定 check 行为的字段，用于检测配置在基线采集后是否被改弱/改变。"""
    ctype = check.get("type", "")
    fp: dict[str, Any] = {"type": ctype, "command": check.get("command", "")}
    if ctype == "count":
        fp["metric"] = check.get("metric", "line_count")
        fp["direction"] = check.get("direction", "not_decrease")
        fp["threshold"] = check.get("threshold")  # 阈值变更会改变判定语义，纳入指纹
    elif ctype == "exit_code":
        fp["expect_code"] = check.get("expect_code", 0)
    return fp


def _config_snapshot(config: dict) -> list[dict]:
    """所有 check 的规范化快照（按 name 排序），用于检测既有 check 被修改或删除。

    覆盖 baseline_aware=false 的 exit_code/count 等关键门槛——这些检查没有
    per-check 指纹，仅靠此快照防止 build/test 检查被静默弱化。基线之后新增
    检查必须显式为非基线模式并提供试运行记录，随后按绝对模式执行。
    """
    snap = []
    for check in config.get("checks", []):
        entry = _check_fingerprint(check)
        entry["name"] = check.get("name", "")
        entry["baseline_aware"] = bool(check.get("baseline_aware"))
        snap.append(entry)
    return sorted(snap, key=lambda x: x["name"])


def _extract_executable(command: str) -> str:
    """提取 shell 命令的第一个 token（通常为可执行文件名或路径）。解析失败时回退到按空格分割。"""
    if os.name == "nt":
        # POSIX 切词会把未加引号的 Windows 绝对路径中的反斜杠当作转义吃掉，
        # 使真实存在的工具被误判缺失；按引号感知提取首 token，保留反斜杠。
        stripped = command.lstrip()
        if stripped.startswith('"'):
            end = stripped.find('"', 1)
            return stripped[1:end] if end > 0 else stripped[1:]
        return stripped.split(None, 1)[0] if stripped else ""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.strip().split()
    return tokens[0] if tokens else ""


def _tool_reachable(token: str) -> bool:
    """判断命令 token 是否可访问：含路径分隔符用 exists，纯名称用 shutil.which。"""
    if not token:
        return True
    if os.sep in token or "/" in token:
        return os.path.exists(token)
    return shutil.which(token) is not None


def _measure_count(check: dict, stdout: str) -> int:
    """按 metric 把命令输出折算成一个整数。stdout_int 解析失败时抛 ValueError（不降级为行数）。"""
    metric = check.get("metric", "line_count")
    if metric == "stdout_int":
        stripped = stdout.strip()
        try:
            return int(stripped)
        except ValueError:
            raise ValueError(
                f"stdout_int 解析失败：输出「{stripped[:60]}」不是整数；"
                "如需行数语义请将 metric 改为 line_count"
            )
    return len(_nonempty_lines(stdout))


def evaluate_check(check: dict, baseline: dict | None) -> CheckResult:
    """执行并判定一个检查。baseline 为该检查的基线条目（{type, value}）或 None。"""
    name = check.get("name", "<unnamed>")
    ctype = check.get("type")
    command = check.get("command", "")
    if not ctype or not command:
        return CheckResult(name, ctype or "?", "error", "check 缺少 type 或 command")

    timeout = int(check.get("timeout_seconds") or _DEFAULT_TIMEOUT)
    try:
        returncode, out, err = run_command(command, timeout=timeout, check_name=name)
    except CommandTimeout as exc:
        # 超时独立报 error，不复用任何 returncode，避免与 expect_code 语义冲突
        return CheckResult(name, ctype, "error", str(exc))

    # count: 命令必须以退出码 0 成功，否则判 error——count 命令（输出整数/行数）不存在
    # 「非 0=无匹配」的语义，任何非 0 退出都意味着计数本身失败。
    if ctype == "count" and returncode != 0:
        tail = " | ".join((err or out).strip().splitlines()[-3:]) or f"exit={returncode}"
        return CheckResult(name, ctype, "error", f"命令执行失败 exit={returncode}：{tail}")

    # forbid_pattern 的合法退出码契约：
    #   exit=0 → 扫描成功（stdout 含命中或为空）
    #   exit=1 且无 stderr → grep 无匹配约定，视为「无命中」
    #   exit=1 且有 stderr → 工具报错
    #   exit>=2 → 任何情况均视为执行错误（崩溃、路径错误、工具不存在等）
    # 不能用「有无 stderr」作为唯一判据，exit>=2 无 stderr 也可能是扫描器崩溃。
    if ctype == "forbid_pattern" and returncode not in (0, 1):
        tail = " | ".join((err or out).strip().splitlines()[-3:]) or f"exit={returncode}"
        return CheckResult(name, ctype, "error", f"命令执行失败 exit={returncode}：{tail}")
    if ctype == "forbid_pattern" and returncode == 1 and err.strip():
        tail = " | ".join(err.strip().splitlines()[-3:])
        return CheckResult(name, ctype, "error", f"命令执行失败 exit={returncode}：{tail}")

    if ctype == "exit_code":
        expect = check.get("expect_code", 0)
        # 工具不存在/无执行权限属于门禁自身故障（→ error），而非代码问题（→ fail）。
        # 不先区分两者，expect_code 为某特殊值时工具缺失可能虚假 PASS。
        # POSIX shell: 126=无执行权限，127=命令未找到；Windows cmd: 9009。
        # 跨平台兜底：匹配 stderr 中常见「命令未找到」特征字符串。
        _NOT_FOUND_PHRASES = (
            "command not found",
            "not recognized as an internal or external",
            "not recognized as the name of a cmdlet",
        )
        _stderr_lc = (err or "").lower()
        _shell_not_found = returncode in (126, 127) and not sys.platform.startswith("win")
        _win_not_found = returncode == 9009
        _stderr_not_found = any(p in _stderr_lc for p in _NOT_FOUND_PHRASES)
        if _shell_not_found or _win_not_found or _stderr_not_found:
            tail = " | ".join((err or out).strip().splitlines()[-3:]) or f"exit={returncode}"
            return CheckResult(name, ctype, "error",
                               f"命令不可执行（工具缺失或无执行权限）exit={returncode}：{tail}")
        if returncode == expect:
            # 补充 shutil.which 预检：覆盖 Windows 下缺失命令返回 1（而非 9009）且
            # expect_code=1 导致虚假 PASS 的场景（stderr 被命令自身重定向时尤其危险）。
            first_token = _extract_executable(command)
            if first_token and not _tool_reachable(first_token):
                return CheckResult(
                    name, ctype, "error",
                    f"exit={returncode} 与 expect_code 相同，但 '{first_token}' 未在 PATH 中找到——"
                    "疑似工具缺失导致 exit 与 expect_code 碰巧相同；如确认为 shell 内置命令请忽略此 error",
                )
            return CheckResult(name, ctype, "pass", f"exit={returncode}")
        tail = (err or out).strip().splitlines()[-5:]
        return CheckResult(
            name, ctype, "fail",
            f"exit={returncode} 期望 {expect}；末尾输出：" + " | ".join(tail),
        )

    if ctype == "forbid_pattern":
        items = _nonempty_lines(out)
        if baseline is not None:
            # 校验 value 类型：基线损坏或格式迁移时应 fail-closed，而非被 Counter 静默接受
            # 并把当前命中"计入基线"从而放过新增违规。与 count 的 int 校验保持对称。
            if not isinstance(baseline.get("value"), list):
                return CheckResult(name, ctype, "error",
                                   f"基线 value 类型错误（期望 list，实际 {type(baseline.get('value')).__name__}），需重新运行 --save-baseline 采集基线")
            # 按出现次数比对，而非集合：grep -o 类命令对每处命中只输出相同文本，
            # 用 set 会把「新增的同名违规」误判为已在基线内而放过。
            base_counter = Counter(baseline.get("value") or [])
            new: list[str] = []
            for item, count in Counter(items).items():
                extra = count - base_counter.get(item, 0)
                if extra > 0:
                    new.extend([item] * extra)
            if new:
                return CheckResult(
                    name, ctype, "fail", f"新增 {len(new)} 处违规",
                    value=items, new_items=new,
                )
            return CheckResult(
                name, ctype, "pass", f"命中 {len(items)} 处，均在基线内", value=items,
            )
        if items:
            return CheckResult(
                name, ctype, "fail", f"命中 {len(items)} 处违规",
                value=items, new_items=items,
            )
        return CheckResult(name, ctype, "pass", "无命中", value=items)

    if ctype == "count":
        direction = check.get("direction", "not_decrease")
        if direction not in _VALID_DIRECTIONS:
            return CheckResult(name, ctype, "error",
                               f"count.direction 值「{direction}」无效，必须为 {sorted(_VALID_DIRECTIONS)}")
        try:
            current = _measure_count(check, out)
        except ValueError as exc:
            return CheckResult(name, ctype, "error", str(exc))
        if baseline is not None:
            if not isinstance(baseline.get("value"), int):
                return CheckResult(name, ctype, "error",
                                   f"基线 value 类型错误（期望 int，实际 {type(baseline.get('value')).__name__}），需重新采集基线")
            base_val = baseline["value"]
            if direction == "not_decrease" and current < base_val:
                return CheckResult(name, ctype, "fail", f"{current} < 基线 {base_val}", value=current)
            if direction == "not_increase" and current > base_val:
                return CheckResult(name, ctype, "fail", f"{current} > 基线 {base_val}", value=current)
            # 有基线时 threshold 依然作为绝对保障下/上限——否则基线本身偏低时
            # threshold 形同虚设，配置作者声明的最低门槛永远不生效。
            threshold = check.get("threshold")
            if isinstance(threshold, int):
                if direction == "not_decrease" and current < threshold:
                    return CheckResult(name, ctype, "fail",
                                       f"{current} < 绝对下限 {threshold}（基线 {base_val}）", value=current)
                if direction == "not_increase" and current > threshold:
                    return CheckResult(name, ctype, "fail",
                                       f"{current} > 绝对上限 {threshold}（基线 {base_val}）", value=current)
            return CheckResult(name, ctype, "pass", f"{current}（基线 {base_val}）", value=current)
        threshold = check.get("threshold")
        if not isinstance(threshold, int):
            # 无基线、无合法 threshold：无法做任何判断，应在 schema 校验阶段阻止；
            # 若运行时仍到此（如直接调用 evaluate_check），报 error 而不是静默 pass。
            return CheckResult(name, ctype, "error",
                               "count 检查无可用基线且无整数 threshold，无法判定；"
                               "请添加 threshold 或使用 baseline_aware + --baseline 运行")
        # not_decrease → threshold 为下限，current 不得低于它
        # not_increase → threshold 为上限，current 不得高于它
        if direction == "not_decrease" and current < threshold:
            return CheckResult(name, ctype, "fail", f"{current} < 下限阈值 {threshold}", value=current)
        if direction == "not_increase" and current > threshold:
            return CheckResult(name, ctype, "fail", f"{current} > 上限阈值 {threshold}", value=current)
        return CheckResult(name, ctype, "pass", f"{current}", value=current)

    return CheckResult(name, ctype, "error", f"未知 check 类型：{ctype}")


def _validate_config(config: dict, path: Path) -> None:
    """校验配置 schema；不合规则打印错误并 sys.exit(2)。"""
    if not isinstance(config, dict):
        print(f"[verify] 配置格式错误：顶层必须为 JSON 对象（{path}）。", file=sys.stderr)
        sys.exit(2)
    checks = config.get("checks")
    if checks is None:
        print(f"[verify] 配置缺少 checks 字段（{path}）。", file=sys.stderr)
        sys.exit(2)
    if not isinstance(checks, list):
        print(f"[verify] checks 必须是列表（{path}）。", file=sys.stderr)
        sys.exit(2)
    if len(checks) == 0:
        print(f"[verify] checks 为空列表，没有任何检查项（{path}）。", file=sys.stderr)
        sys.exit(2)
    names: list[str] = []
    for i, item in enumerate(checks):
        if not isinstance(item, dict):
            print(f"[verify] checks[{i}] 不是对象（{path}）。", file=sys.stderr)
            sys.exit(2)
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            print(f"[verify] checks[{i}].name 缺失或不是非空字符串（{path}）。", file=sys.stderr)
            sys.exit(2)
        if name in names:
            print(f"[verify] check 名称重复：「{name}」（{path}）。", file=sys.stderr)
            sys.exit(2)
        names.append(name)
        _validate_check_item(i, name, item, path)
    ignore_paths = config.get("ignore_paths", [])
    if not isinstance(ignore_paths, list) or not all(
        isinstance(pattern, str) for pattern in ignore_paths
    ):
        print(
            f"[verify] ignore_paths 必须为字符串列表（{path}）。",
            file=sys.stderr,
        )
        sys.exit(2)

    try:
        validate_local_exclude_dirs(config.get("local_exclude_dirs", []))
    except SubjectError:
        print(
            f"[verify] local_exclude_dirs 必须为项目根相对目录列表，"
            f"不能含根路径、越界路径、通配符或规格目录（{path}）。",
            file=sys.stderr,
        )
        sys.exit(2)


_ALLOWED_TYPES = {"exit_code", "forbid_pattern", "count"}
_ALLOWED_METRICS = {"line_count", "stdout_int"}


def _validate_check_item(i: int, name: str, item: dict, path: Path) -> None:
    """校验单个 check 条目的字段合法性；不合规则打印错误并 sys.exit(2)。"""

    def fail(msg: str) -> None:
        print(f"[verify] checks[{i}]（name={name!r}）{msg}（{path}）。", file=sys.stderr)
        sys.exit(2)

    ctype = item.get("type")
    if ctype not in _ALLOWED_TYPES:
        fail(f"type={ctype!r} 无效，必须为 {sorted(_ALLOWED_TYPES)}")

    command = item.get("command")
    if not isinstance(command, str) or not command.strip():
        fail("command 缺失或不是非空字符串")

    ts = item.get("timeout_seconds")
    if ts is not None and (not isinstance(ts, int) or ts <= 0):
        fail(f"timeout_seconds={ts!r} 无效，必须为正整数")

    if ctype == "exit_code":
        ec = item.get("expect_code", 0)
        if not isinstance(ec, int):
            fail(f"expect_code={ec!r} 无效，必须为整数")

    if ctype == "count":
        metric = item.get("metric", "line_count")
        if metric not in _ALLOWED_METRICS:
            fail(f"metric={metric!r} 无效，必须为 {sorted(_ALLOWED_METRICS)}")
        direction = item.get("direction", "not_decrease")
        if direction not in _VALID_DIRECTIONS:
            fail(f"direction={direction!r} 无效，必须为 {sorted(_VALID_DIRECTIONS)}")
        threshold = item.get("threshold")
        if not isinstance(threshold, int):
            fail("type=count 必须提供整数 threshold（无基线时作为绝对判定依据；有基线时作为最低保障值）")


def load_config(path: Path, require: bool = False) -> dict:
    """读配置。

    不存在时：
    - require=False（无基线模式）→ 返回空 checks，仅跑内置门禁。
    - require=True（--baseline / --save-baseline 模式）→ exit 2，已有基线的验证场景
      配置缺失属于门禁本身故障，不能视为"跳过"。
    """
    if not path.exists():
        if require:
            print(f"[verify] 配置文件不存在：{path}；"
                  "--baseline/--save-baseline 模式下配置必须存在（不能静默跳过）。", file=sys.stderr)
            sys.exit(2)
        print(f"[verify] 未找到配置 {path}，仅运行内置门禁。")
        return {"checks": []}
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[verify] 配置解析失败：{exc}", file=sys.stderr)
        sys.exit(2)
    _validate_config(config, path)
    return config


def _atomic_write_json(path: Path, data: Any) -> None:
    """原子写入 JSON：先写临时文件再 os.replace，防止中断破坏已有文件。"""
    import tempfile
    content = json.dumps(data, ensure_ascii=False, indent=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def cmd_save_baseline(
    config: dict,
    out_path: Path,
    diff_base: str = "HEAD",
    delivery_scope: Sequence[str] = (),
    vcs_backend: str | None = None,
) -> int:
    """采集基线：只记录 baseline_aware 检查的当前"值"。

    forbid_pattern 的 fail 表示「记录已存在的违规」，属正常用途，写入基线。
    count 的 fail 表示「已违反绝对 threshold」，不能写入——否则后续无改动也会 FAIL，
    导致门禁自相矛盾；与 error 同等处理，中止采集。

    同时快照当时的 changed files（S0）：verify() 后续从当前改动 S1 扣除 S0，
    让动代码前已存在的本地改动不记为本次改动（基线快照差集忽略源）。
    """
    _WORKSPACE_FACTS_CACHE.clear()
    baseline: dict[str, Any] = {
        "checks": {},
        "config_snapshot": _config_snapshot(config),
        "ignore_paths_snapshot": list(config.get("ignore_paths", [])),
        "local_exclude_dirs_snapshot": validate_local_exclude_dirs(
            config.get("local_exclude_dirs", [])
        ),
    }
    _, tracked_s0, untracked_s0, s0_error = _changed_files(diff_base, vcs_backend)
    if s0_error:
        print(f"[verify] 无法记录基线改动快照：{s0_error}", file=sys.stderr)
        baseline["changed_files_snapshot"] = []
    else:
        baseline["changed_files_snapshot"] = sorted(set(tracked_s0 + untracked_s0))
    if delivery_scope:
        try:
            baseline["workspace_residue_snapshot"] = capture_workspace_residue(
                Path.cwd(), diff_base, delivery_scope, backend=vcs_backend
            )
        except WorkspaceResidueError as error:
            print(f"[verify] Scoped Delivery 残留快照采集失败：{error}", file=sys.stderr)
            return 2
    blocked: list[CheckResult] = []
    for check in config.get("checks", []):
        if not check.get("baseline_aware"):
            continue
        res = evaluate_check(check, baseline=None)
        # count 的 fail = 当前值已低于绝对 threshold，写入此值会让后续基线对比永久失败
        if res.status == "error" or (res.status == "fail" and res.type == "count"):
            blocked.append(res)
            continue
        baseline["checks"][res.name] = {
            "type": res.type,
            "value": res.value,
            "fingerprint": _check_fingerprint(check),
        }
    if blocked:
        print("[verify] 基线采集失败：以下检查无法产出可用基线，已中止。", file=sys.stderr)
        for r in blocked:
            tag = "[ERROR]" if r.status == "error" else "[FAIL] "
            print(f"  {tag} {r.name} [{r.type}] {r.detail}", file=sys.stderr)
        return 2
    try:
        _atomic_write_json(out_path, baseline)
    except OSError as exc:
        print(f"[verify] 基线写入失败：{exc}", file=sys.stderr)
        return 2
    print(f"[verify] 基线已保存到 {out_path}（{len(baseline['checks'])} 项 baseline-aware 检查）")
    return 0


def _relative_to_or_none(path: Path, directory: Path) -> Path | None:
    try:
        return path.relative_to(directory)
    except ValueError:
        return None


def resolve_verify_write_path(path: Path, repo_root: Path) -> Path:
    """Redirect writes from the legacy verify directory to the runtime directory."""
    root = repo_root.resolve(strict=False)
    resolved = path if path.is_absolute() else root / path
    resolved = resolved.resolve(strict=False)
    legacy_dir = (root / LEGACY_VERIFY_DIR).resolve(strict=False)
    suffix = _relative_to_or_none(resolved, legacy_dir)
    if suffix is None:
        return resolved
    runtime = (root / RUNTIME_VERIFY_DIR / suffix).resolve(strict=False)
    print(
        f"[verify] 旧路径 {resolved} 仅兼容读取；新产物写入 {runtime}。",
        file=sys.stderr,
    )
    return runtime


def resolve_verify_read_path(path: Path, repo_root: Path) -> Path:
    """Read the requested path, falling back to its legacy counterpart."""
    root = repo_root.resolve(strict=False)
    resolved = path if path.is_absolute() else root / path
    resolved = resolved.resolve(strict=False)
    runtime_dir = (root / RUNTIME_VERIFY_DIR).resolve(strict=False)
    legacy_dir = (root / LEGACY_VERIFY_DIR).resolve(strict=False)
    runtime_suffix = _relative_to_or_none(resolved, runtime_dir)
    legacy_suffix = _relative_to_or_none(resolved, legacy_dir)
    fallback = legacy_dir / runtime_suffix if runtime_suffix is not None else None
    if legacy_suffix is not None:
        fallback = runtime_dir / legacy_suffix
    selected = resolved
    if not resolved.exists() and fallback is not None and fallback.exists():
        selected = fallback
    if _relative_to_or_none(selected, legacy_dir) is not None:
        print(
            f"[verify] 检测到旧 Verification 产物 {selected}；"
            "仅兼容读取，请迁移到 .agentic-framework/verify/。",
            file=sys.stderr,
        )
    return selected


_WORKSPACE_FACTS_CACHE: list[dict[str, Any]] = []


def _capture_verify_subject(
    base: str, config_path: Path | None, vcs_backend: str | None = None
) -> dict[str, Any]:
    """Capture the Native subject bound to a standalone v2 report.

    Git 用 CLI 提供的固定基准；纯 SVN 的基准取工作副本根的 WC revision
    （公共接口 facts["base"]，规范形式 svn:r<N>）。双 VCS 未显式选择后端时
    由公共接口抛 ambiguous_backend，不再隐式 Git 优先。
    """
    if _WORKSPACE_FACTS_CACHE:
        facts = dict(_WORKSPACE_FACTS_CACHE[0])
    else:
        facts = inspect_workspace(Path.cwd(), vcs_backend)
    subject_base = facts["base"] if facts["backend"] == "svn" else base
    return capture_native_subject(
        Path.cwd(),
        subject_base,
        config_path=config_path,
        backend=facts["backend"],
    )


def _config_matches_subject(
    config: dict, config_path: Path | None, subject: dict[str, Any]
) -> bool:
    """Require executed configuration and captured policy to describe one file."""
    path = (
        config_path if config_path is not None else Path("verify.config.json")
    )
    try:
        try:
            content = path.read_bytes()
        except FileNotFoundError:
            content = None
        digest = (
            hashlib.sha256(content).hexdigest() if content is not None else None
        )
        loaded = (
            json.loads(content.decode("utf-8"))
            if content is not None
            else {"checks": []}
        )
        return (
            digest == subject["coverage_policy"]["config_sha256"]
            and loaded == config
        )
    except (KeyError, OSError, UnicodeError, ValueError, TypeError):
        return False


def _subject_consistency_result(
    subject: dict[str, Any],
    base: str,
    config_path: Path | None,
    vcs_backend: str | None = None,
) -> CheckResult | None:
    """Re-capture after checks; changed or incomplete inputs are invalid.

    Returns None when the subject is unchanged and completely covered —
    the only state in which the standalone run may claim PASS.
    """
    try:
        subject_after = _capture_verify_subject(base, config_path, vcs_backend)
    except (SubjectError, VcsError) as error:
        detail = (
            _vcs_failure_message(error)
            if isinstance(error, VcsError)
            else error.code
        )
        return CheckResult(
            "native-subject",
            "native-subject",
            "error",
            f"检查后内容主体无法取得（{detail}），本次结果不能作为验证证据",
        )
    comparison = compare_native_subjects(subject, subject_after)
    if not comparison["complete"]:
        detail = "内容主体覆盖不完整，不能产生完整已验证声明："
        detail += "; ".join(comparison["limitations"][:5])
        return CheckResult("native-subject", "native-subject", "error", detail)
    if not comparison["unchanged"]:
        return CheckResult(
            "native-subject",
            "native-subject",
            "error",
            "检查期间输入发生变化，本次结果无效："
            f"{subject['subject_id']} → {subject_after['subject_id']}",
        )
    return None


def cmd_verify(
    config: dict,
    baseline_path: Path | None,
    report_path: Path,
    diff_base: str,
    spec_drift_reason: str,
    runtime_context: dict[str, Any] | None = None,
    task_id: str | None = None,
    attempt: int | None = None,
    cli_ignore_patterns: Sequence[str] = (),
    config_path: Path | None = None,
    vcs_backend: str | None = None,
) -> int:
    """跑全部检查，对 baseline_aware 项做基线对比，产出报告。

    standalone（无 runtime_context）产出 Native v2 报告：检查前捕获内容
    主体，检查后核对同一输入，改动中或覆盖不完整的结果无效。Runtime
    Envelope 沿用既有 v1 分支，不为 Native 初始化 Run。
    """
    # 进程内 facts 复用只限本次运行：入口清空，避免跨调用/跨测试残留。
    _WORKSPACE_FACTS_CACHE.clear()
    # 显式传了 --baseline 但文件不存在 → fail-closed，不能静默降级为无基线模式
    if baseline_path is not None and not baseline_path.exists():
        print(f"[verify] 指定了 --baseline 但文件不存在：{baseline_path}，需先运行 --save-baseline 采集基线。", file=sys.stderr)
        return 2

    baseline_data: dict[str, Any] = {}
    baseline_snapshot: list[str] = []
    if baseline_path and baseline_path.exists():
        try:
            raw = json.loads(baseline_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            print(f"[verify] 基线解析失败：{exc}", file=sys.stderr)
            return 2
        if not isinstance(raw, dict):
            print(f"[verify] 基线格式错误：顶层必须为 JSON 对象（{baseline_path}）。", file=sys.stderr)
            return 2
        checks_raw = raw.get("checks", {})
        if not isinstance(checks_raw, dict):
            print(f"[verify] 基线格式错误：checks 必须为对象（{baseline_path}）。", file=sys.stderr)
            return 2
        for k, v in checks_raw.items():
            if not isinstance(v, dict):
                print(f"[verify] 基线格式错误：checks.{k!r} 必须为对象（{baseline_path}）。", file=sys.stderr)
                return 2
        baseline_data = checks_raw

        # 全配置快照校验：覆盖基线已有的所有 check（含 baseline_aware=false 的 build/test）。
        # 删除或修改既有 check → fail-closed，防止在同一次变更里静默弱化门禁。
        # 新增 check 必须显式为 non-baseline，并在执行前校验其试运行记录不为空。
        # 旧基线缺失 config_snapshot → 同样 fail-closed，要求重建基线——
        # 不能 fail-open，否则版本升级时旧基线对非 baseline_aware 检查完全失去保护。
        stored_snap = raw.get("config_snapshot")
        if not isinstance(stored_snap, list):
            print(
                "[verify] 基线缺少合法 config_snapshot（旧版基线或结构损坏），"
                "需重新运行 --save-baseline 重建基线。",
                file=sys.stderr,
            )
            return 2
        current_snap = _config_snapshot(config)
        # 按 check 粒度比对快照：删除或修改已有检查 → fail-closed（防门禁被弱化）；
        # 新增检查只有显式 non-baseline 且带试运行记录时才允许，以绝对模式执行。
        # 全量相等比对会把「同一 PR 合法新增 check + 跑 --baseline」阻断，
        # 迫使工程师在改后状态重采基线，新增违规可能被记入历史基线而绕过保护。
        stored_by_name = {e["name"]: e for e in stored_snap}
        current_by_name = {e["name"]: e for e in current_snap}
        for sname, stored_entry in stored_by_name.items():
            cur_entry = current_by_name.get(sname)
            if cur_entry is None:
                print(
                    f"[verify] check '{sname}' 在基线中存在但已从配置中移除，"
                    "需重新运行 --save-baseline 更新基线后再验证。",
                    file=sys.stderr,
                )
                return 2
            if cur_entry != stored_entry:
                print(
                    f"[verify] check '{sname}' 配置已变更（命令、阈值或类型与基线不一致），"
                    "需重新运行 --save-baseline 更新基线后再验证。",
                    file=sys.stderr,
                )
                return 2
        # stored_by_name 中未出现的 check → 本次新增。只允许显式 non-baseline
        # 检查，且需留下入口来源与试运行记录；不满足则在执行前失败关闭。
        for check in config.get("checks", []):
            name = check.get("name", "<unnamed>")
            if name in stored_by_name:
                continue
            if check.get("baseline_aware") is not False:
                print(
                    f"[verify] 新增 check '{name}' 必须显式设置 baseline_aware: false；"
                    "基线采集后不得追加 baseline-aware 检查。",
                    file=sys.stderr,
                )
                return 2
            note = check.get("_note")
            if not isinstance(note, str) or not note.strip():
                print(
                    f"[verify] 新增 check '{name}' 缺少非空 _note；"
                    "必须记录本次实现的新入口来源与试运行证据。",
                    file=sys.stderr,
                )
                return 2

        # ignore_paths 会影响 Spec Drift 的输入，必须与基线时完全一致。旧基线
        # 缺快照同样失败关闭，避免通过扩大或缩小忽略路径改变门禁范围。
        stored_ignore_paths = raw.get("ignore_paths_snapshot")
        if not isinstance(stored_ignore_paths, list) or not all(
            isinstance(pattern, str) for pattern in stored_ignore_paths
        ):
            print(
                "[verify] 基线缺少合法 ignore_paths_snapshot（旧版基线或结构损坏），"
                "需重新运行 --save-baseline 重建基线。",
                file=sys.stderr,
            )
            return 2
        current_ignore_paths = list(config.get("ignore_paths", []))
        if current_ignore_paths != stored_ignore_paths:
            print(
                "[verify] ignore_paths 配置已变更，需重新运行 --save-baseline 更新基线后再验证。",
                file=sys.stderr,
            )
            return 2

        # Older baselines predate configurable local exclusions and mean [].
        try:
            stored_local_dirs = validate_local_exclude_dirs(
                raw.get("local_exclude_dirs_snapshot", [])
            )
            current_local_dirs = validate_local_exclude_dirs(
                config.get("local_exclude_dirs", [])
            )
        except SubjectError:
            print(
                "[verify] local_exclude_dirs 基线或配置非法。", file=sys.stderr
            )
            return 2
        if current_local_dirs != stored_local_dirs:
            print(
                "[verify] local_exclude_dirs 配置与基线不一致，不能改变验证范围。",
                file=sys.stderr,
            )
            return 2

        # changed_files_snapshot (S0)：基线快照差集忽略源的依据。旧基线缺字段 →
        # fail-closed，要求重采基线，不静默放过。
        baseline_snapshot = raw.get("changed_files_snapshot")
        if not isinstance(baseline_snapshot, list):
            print(
                "[verify] 基线缺少 changed_files_snapshot（旧版基线或结构损坏），"
                "需重新运行 --save-baseline 重建基线。",
                file=sys.stderr,
            )
            return 2

    # v2 standalone 报告必须绑定当前内容主体；无法取得主体（非受支持
    # VCS 工作区、基准无效、双 VCS 歧义）时不产出报告，不降级为无主体 v1。
    subject: dict[str, Any] | None = None
    if runtime_context is None:
        try:
            subject = _capture_verify_subject(diff_base, config_path, vcs_backend)
        except (SubjectError, VcsError) as error:
            detail = (
                _vcs_failure_message(error)
                if isinstance(error, VcsError)
                else error.code
            )
            print(
                f"[verify] 无法取得 Native v2 内容主体（{detail}），"
                "standalone 报告拒绝无主体写出。",
                file=sys.stderr,
            )
            return 2

        if not _config_matches_subject(config, config_path, subject):
            print(
                "[verify] 配置在加载与主体捕获之间发生变化，拒绝执行检查。",
                file=sys.stderr,
            )
            return 2

    config_paths = config.get("ignore_paths", [])
    results: list[CheckResult] = [
        evaluate_spec_drift(
            diff_base,
            spec_drift_reason,
            cli_ignore_patterns,
            config_paths,
            baseline_snapshot,
            vcs_backend,
            local_directories=config.get("local_exclude_dirs", []),
        )
    ]
    drift = results[0]
    if subject is not None and isinstance(drift.value, dict):
        bound_paths = {
            entry["path"]
            for entry in subject["entries"]
            if entry["type"] in ("file", "symlink")
        }
        unbound_specs = sorted(
            set(drift.value.get("related_spec_files", [])) - bound_paths
        )
        if unbound_specs:
            drift.status = "error"
            drift.detail = "用于放行的规格未纳入内容主体：" + "、".join(unbound_specs)
            drift.value["unbound_spec_files"] = unbound_specs
    for check in config.get("checks", []):
        name = check.get("name", "<unnamed>")
        base_entry = None
        if check.get("baseline_aware"):
            if baseline_path is not None:
                # baseline 显式指定：baseline_aware 检查必须在基线中；
                # 缺失条目不降级为无基线模式（count 无基线会静默 pass，门禁形同虚设）
                if name not in baseline_data:
                    results.append(CheckResult(
                        name, check.get("type", "?"), "error",
                        "baseline_aware 检查在基线文件中无对应条目，需重新运行 --save-baseline 更新基线",
                    ))
                    continue
                base_entry = baseline_data[name]
                # 校验 check 指纹：如果 command/direction 等关键字段在采集基线后被改变，
                # 已存储的基线值不再对应当前检查的语义，继续对比会产生错误结论。
                stored_fp = base_entry.get("fingerprint")
                # fingerprint 缺失（旧基线/损坏）视为配置漂移检测不可信，fail-closed。
                # 不静默接受旧基线：accept 旧 value 但跳过指纹校验会让配置弱化后仍 PASS。
                if not isinstance(stored_fp, dict):
                    results.append(CheckResult(
                        name, check.get("type", "?"), "error",
                        "基线条目缺少合法 fingerprint（旧版或损坏基线），需重新运行 --save-baseline 重建基线",
                    ))
                    continue
                current_fp = _check_fingerprint(check)
                if current_fp != stored_fp:
                    results.append(CheckResult(
                        name, check.get("type", "?"), "error",
                        f"check 配置与采集基线时不一致，需重新运行 --save-baseline 更新基线"
                        f"（存储：{stored_fp}，当前：{current_fp}）",
                    ))
                    continue
            # baseline_path 为 None → 不带基线运行，对存量项目无侵入
        results.append(evaluate_check(check, base_entry))

    # 孤儿基线条目检查：baseline 中存在记录，但当前 config 已关闭 baseline_aware 或删除该 check。
    # 不报 error 则攻击者可把 baseline_aware 改为 false 或删 check，从而绕过基线对比。
    if baseline_path is not None:
        active_aware = {c["name"] for c in config.get("checks", []) if c.get("baseline_aware")}
        for orphan_name in baseline_data:
            if orphan_name not in active_aware:
                results.append(CheckResult(
                    orphan_name, "?", "error",
                    "基线中存在该检查的记录，但当前配置已关闭 baseline_aware 或移除该检查——"
                    "属于配置漂移，需重新运行 --save-baseline 更新基线（或恢复 baseline_aware）",
                ))

    # 检查后核对同一内容主体：不完整或变化都以独立检查项落进报告，
    # 使 verdict 变为 ERROR；不给改动中的运行留下任何 PASS 解释空间。
    if subject is not None:
        consistency = _subject_consistency_result(
            subject, diff_base, config_path, vcs_backend
        )
        if consistency is not None:
            results.append(consistency)

    errors = [r for r in results if r.status == "error"]
    violations = [r for r in results if r.status == "fail"]
    # 退出码语义：0 = 全部通过；1 = 有新增违规（可修复）；2 = 门禁本身出错（工具/配置问题）
    # 区分两种非 0 状态，避免把「门禁失效」当「有违规」送进修复循环。
    verdict = "ERROR" if errors else ("FAIL" if violations else "PASS")
    source_warnings = knowledge_source_warnings(Path.cwd())
    payload = {
        "verdict": verdict,
        "total": len(results),
        "errors": len(errors),
        "violations": len(violations),
        "spec_drift": asdict(results[0]) if results else None,
        "warnings": source_warnings,
        "results": [asdict(r) for r in results],
    }
    report: dict[str, Any] = payload
    if runtime_context is not None:
        if (task_id is None) != (attempt is None) or (
            attempt is not None and attempt < 1
        ):
            print(
                "[verify] Runtime Task 报告必须同时提供合法 task_id 和 attempt。",
                file=sys.stderr,
            )
            return 2
        artifact_id = "verify-run" if task_id is None else f"verify-{task_id}-{attempt}"
        report = {
            "schema_version": 1,
            "artifact_type": "verify-report",
            "artifact_id": artifact_id,
            "run_id": runtime_context["run_id"],
            "task_id": task_id,
            "attempt": attempt,
            "profile": runtime_context["profile"],
            "harness": runtime_context["harness"],
            "producer": "workflow-verification",
            "commit_sha": runtime_context["commit_sha"],
            "config_digest": runtime_context["config_digest"],
            "created_at": datetime.datetime.now(datetime.timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "payload": payload,
        }
    else:
        # v2 standalone：主体绑定检查前的内容；写前先过 Native 合同自校验。
        report = {
            "schema_version": 2,
            "subject_id": subject["subject_id"],
            **payload,
        }
        try:
            validate_native_verify_report(report)
        except NativeDeliveryError as error:
            print(
                f"[verify] standalone v2 报告未通过 Native 合同校验，拒绝写出：{error}",
                file=sys.stderr,
            )
            return 2
    try:
        _atomic_write_json(report_path, report)
    except OSError as exc:
        print(f"[verify] 报告写入失败：{exc}", file=sys.stderr)
        return 2

    _print_summary(results, source_warnings, verdict, report_path)
    if errors:
        return 2
    return 1 if violations else 0


def _print_summary(
    results: list[CheckResult],
    warnings: list[str],
    verdict: str,
    report_path: Path,
) -> None:
    print("\n==== verify 门禁结果 ====")
    for r in results:
        mark = {"pass": "[PASS]", "fail": "[FAIL]", "error": "[ERR ]"}.get(r.status, "[????]")
        print(f"{mark} {r.name} [{r.type}] {r.detail}")
        for item in r.new_items[:10]:
            print(f"        新增违规：{item}")
    for warning in warnings:
        print(f"[WARN] Z-knowledge-source [source_freshness] {warning}")
    print(f"\n总判定：{verdict}（报告：{report_path}）")


def main(argv: list[str] | None = None) -> int:
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")  # 避免 Windows 控制台中文乱码
    parser = argparse.ArgumentParser(description="研发后验证门禁（配置驱动 + 基线对比）")
    parser.add_argument("--config", default="verify.config.json", help="配置文件路径")
    parser.add_argument("--save-baseline", metavar="PATH", help="采集基线并写入该路径")
    parser.add_argument("--baseline", metavar="PATH", help="对比用的基线路径")
    parser.add_argument(
        "--report",
        default=".agentic-framework/verify/report.json",
        help="结构化报告输出路径",
    )
    parser.add_argument("--run-dir", type=Path, help="已初始化的 Runtime Run 目录")
    parser.add_argument("--task-id", help="Runtime Task 标识")
    parser.add_argument("--attempt", type=int, help="Runtime 执行序号")
    parser.add_argument(
        "--diff-base",
        default="HEAD",
        help="spec drift 检查的改动基准（Git 模式：commit SHA，默认 HEAD；"
        "SVN 模式不使用，直接读 svn status 本地改动）",
    )
    parser.add_argument(
        "--spec-drift-reason",
        default="",
        help="代码变更但无需更新 spec / ui-spec / tasks / ADR 时的原因",
    )
    parser.add_argument(
        "--ignore",
        metavar="GLOB",
        action="append",
        default=[],
        help="忽略指定路径（glob，支持 * ? **；可重复）；被忽略文件不进入 spec drift 归类，"
        "openspec/ 下 spec/tasks 不可忽略",
    )
    parser.add_argument(
        "--delivery-scope",
        metavar="PATH",
        action="append",
        default=[],
        help="Scoped Delivery 冻结的可写路径或生成目录；仅可与 --save-baseline 一起使用，可重复",
    )
    parser.add_argument(
        "--vcs-backend",
        choices=["git", "svn"],
        default=None,
        help="显式选择版本控制后端；Git 与 SVN 并存时必须指定，"
        "否则拒绝隐式 Git 优先（change 2048）",
    )
    parser.add_argument(
        "--knowledge-only", action="store_true",
        help="只读检查知识来源，输出告警，不运行 Verify 或写报告",
    )
    args = parser.parse_args(argv)
    if args.knowledge_only:
        if len(sys.argv[1:] if argv is None else argv) != 1:
            parser.error("--knowledge-only 必须单独使用")
        print(json.dumps(knowledge_source_warnings(Path.cwd()), ensure_ascii=False))
        return 0

    require_config = bool(args.save_baseline or args.baseline)
    config = load_config(Path(args.config), require=require_config)

    if args.delivery_scope and not args.save_baseline:
        parser.error("--delivery-scope 仅可与 --save-baseline 一起使用")
    if args.save_baseline:
        save_path = resolve_verify_write_path(Path(args.save_baseline), Path.cwd())
        return cmd_save_baseline(
            config,
            save_path,
            args.diff_base,
            args.delivery_scope,
            vcs_backend=args.vcs_backend,
        )

    baseline_path = (
        resolve_verify_read_path(Path(args.baseline), Path.cwd())
        if args.baseline
        else None
    )
    if args.run_dir is None and (args.task_id is not None or args.attempt is not None):
        parser.error("--task-id 与 --attempt 必须配合 --run-dir 使用")
    if (args.task_id is None) != (args.attempt is None):
        parser.error("--task-id 与 --attempt 必须同时提供或同时省略")
    runtime_context = None
    if args.run_dir is not None:
        try:
            runtime_context = json.loads(
                (args.run_dir / "run-context.json").read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            parser.error(f"Runtime context 无效：{error}")
        default_report = Path(".agentic-framework/verify/report.json")
        requested = Path(args.report)
        if requested == default_report:
            artifact_id = (
                "verify-run"
                if args.task_id is None
                else f"verify-{args.task_id}-{args.attempt}"
            )
            requested = args.run_dir / "artifacts" / f"{artifact_id}.json"
        report_path = requested.resolve(strict=False)
        try:
            report_path.relative_to((args.run_dir / "artifacts").resolve(strict=False))
        except ValueError:
            parser.error("Runtime Verify 报告必须写入 Run artifacts 目录")
    else:
        report_path = resolve_verify_write_path(Path(args.report), Path.cwd())
    return cmd_verify(
        config,
        baseline_path,
        report_path,
        args.diff_base,
        args.spec_drift_reason,
        runtime_context,
        args.task_id,
        args.attempt,
        args.ignore,
        config_path=Path(args.config),
        vcs_backend=args.vcs_backend,
    )


if __name__ == "__main__":
    sys.exit(main())
