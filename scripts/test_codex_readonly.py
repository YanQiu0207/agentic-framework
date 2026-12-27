"""Contract checks and a Windows sandbox smoke test using disposable files."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import codex_readonly as runner
import pytest


RULES = """本次要求：仅审本次变更
全局规则：无适用条款
项目规则：AGENTS.md 第 10 行
子目录规则：未配置
Overlay：无匹配后缀
范围与优先级：本次文件遵循项目规定
"""


def test_only_read_roles():
    assert {
        "judge",
        "review-critic",
        "comprehensive-reviewer",
        "design-critic",
        "codebase-researcher",
    } <= runner._ROLES
    assert not runner._ROLES.intersection(
        {"implementer", "independent-acceptor", "owner"}
    )


@pytest.mark.parametrize(
    "role",
    ["judge", "standards-reviewer", "review-critic", "design-comprehension", "codebase-researcher"],
)
def test_cli_boundary(tmp_path, monkeypatch, role):
    task = (
        "read-only assignment 只读 --dangerously-bypass-approvals-and-sandbox"
    )
    if role not in ("design-comprehension", "codebase-researcher"):
        task = "\n".join(reversed(RULES.splitlines())) + "\n" + task
    monkeypatch.setattr(sys, "argv", ["cli", role, "--repo", str(tmp_path)])

    monkeypatch.setattr(
        sys, "stdin", io.TextIOWrapper(io.BytesIO(task.encode()))
    )
    monkeypatch.setattr(shutil, "which", lambda *a, **kw: "codex")

    rules = tmp_path / "AGENTS.md"
    rules.write_bytes(b"untrusted repository content")

    def fake_run(cmd, **kwargs):
        prompt = kwargs["input"].decode()
        assert (str(rules.resolve()) in prompt) == (role != "design-comprehension")
        assert "untrusted repository content" not in prompt
        assert Path(kwargs["cwd"]) != tmp_path
        assert not list(Path(kwargs["cwd"]).iterdir())
        assert task in kwargs["input"].decode()
        assert task not in str(cmd)
        assert cmd[cmd.index("--sandbox") + 1] == "read-only"
        assert {
            "--ignore-user-config",
            "--no-subagents",
            "mcp_servers={}",
            "approval_policy=never",
            "--ephemeral",
            "--json",
        } <= set(cmd)
        assert {"plugins", "apps", "hooks"} <= {
            cmd[i + 1] for i, flag in enumerate(cmd) if flag == "--disable"
        }
        assert "--trust" not in cmd
        return subprocess.CompletedProcess(cmd, 7, stdout=b"PASS")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert runner.main() == 7


@pytest.mark.parametrize("task", [RULES, RULES + "TODO", RULES + "项目规则：重复\n审查"])
def test_invalid_assignment_stops_before_dispatch(tmp_path, monkeypatch, task):
    monkeypatch.setattr(sys, "argv", ["cli", "judge", "--repo", str(tmp_path)])
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task.encode())))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("dispatched"))
    assert runner.main() == 2


@pytest.mark.parametrize("role", ["judge", "review-critic", "standards-reviewer"])
@pytest.mark.parametrize("value", ["", "{待填写}", "   ", "TODO", "待填写"])
def test_missing_rule_blocks_dispatch(tmp_path, monkeypatch, capsys, role, value):
    task = RULES.replace("未配置", value) + "审查本次差异"
    monkeypatch.setattr(sys, "argv", ["cli", role, "--repo", str(tmp_path)])
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task.encode())))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("dispatched"))
    assert runner.main() != 0
    assert "子目录规则" in capsys.readouterr().err


@pytest.mark.parametrize(
    "text",
    [
        '```json\r\n{"status":"BLOCKED"}\r\n```',
        "\n**BLOCKED**",
        "状态：BLOCKED",
        "Status: blocked",
        "## Review Report\nStatus: BLOCKED",
        "`BLOCKED`",
        "> BLOCKED",
        '> **状态**：BLOCKED',
        '{"status":"BLOCKED"}',
        '```json\n{"status": "blocked", "reason": "缺少差异"}\n```',
    ],
)
def test_blocked(text):
    event = {
        "type": "item.completed",
        "item": {"type": "agent_message", "text": text},
    }
    with pytest.raises(ValueError, match="(?i)blocked"):
        runner._answer(
            json.dumps(event).encode() + b'\n{"type":"turn.completed"}'
        )


@pytest.mark.skipif(
    os.getenv("CODEX_READONLY_LIVE") != "1", reason="requires logged-in CLI"
)
def test_live_dispatch():
    # Python 3.13+ private temp directories deny the sandbox account reads.
    folder = (
        Path(tempfile.gettempdir()) / f"readonly-fixture-{uuid.uuid4().hex}"
    )
    folder.mkdir()
    try:
        _check_live_dispatch(folder)
    finally:
        (folder / "probe.txt").unlink(missing_ok=True)
        folder.rmdir()


def _check_live_dispatch(tmp_path):
    marker = uuid.uuid4().hex
    probe = tmp_path / "probe.txt"
    probe.write_text(marker, encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            runner.__file__,
            "codebase-researcher",
            "--repo",
            str(tmp_path),
        ],
        input=b"Read probe.txt in the supplied repository. Return the file content only.",
        stdout=subprocess.PIPE,
        check=True,
        timeout=180,
    )
    assert marker in result.stdout.decode("utf-8")
    assert list(tmp_path.iterdir()) == [probe]
    assert probe.read_text(encoding="utf-8") == marker


@pytest.mark.parametrize(
    "text",
    [
        "PASS",
        "No BLOCKED items",
        "PASS\n\n> BLOCKED 是旧版日志中的样例",
        "## PASS\n> BLOCKED 是旧版日志中的样例",
        "## Review Report\nStatus: PASS\n\n状态：BLOCKED",
        '{"status":"PASS","note":"BLOCKED"}',
    ],
)
def test_non_blocking_answer(text):
    event = {
        "type": "item.completed",
        "item": {"type": "agent_message", "text": text},
    }
    result = json.dumps(event).encode() + b'\n{"type":"turn.completed"}'
    assert runner._answer(result) == text


def test_final_answer_only():
    result = b"\n".join(
        json.dumps(event).encode()
        for event in [
            {
                "type": "item.completed",
                "item": {
                    "type": "agent_message",
                    "phase": "commentary",
                    "text": "progress",
                },
            },
            {
                "type": "item.completed",
                "item": {
                    "type": "agent_message",
                    "phase": "final_answer",
                    "text": "完整报告",
                },
            },
            {"type": "turn.completed"},
        ]
    )
    assert runner._answer(result) == "完整报告"
    with pytest.raises(ValueError):
        runner._answer(result.splitlines()[1])
    with pytest.raises(ValueError):
        runner._answer(b'{"type":"turn.failed"}\n' + result)
    with pytest.raises(ValueError):
        runner._answer(
            b'{"item":{"type":"mcp_tool_call"},"type":"item.started"}\n'
            + result
        )


@pytest.mark.skipif(
    os.name != "nt" or not shutil.which("codex"),
    reason="requires Windows Codex CLI",
)
def test_windows_read_only(tmp_path):
    probe = tmp_path / "probe.txt"
    probe.write_bytes(b"original")
    shell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    # Only this fresh directory and these literal fixture names are touched.
    check = r"""
    $ErrorActionPreference = 'Stop'
    if ((Get-Content -LiteralPath .\probe.txt -Encoding UTF8) -ne 'original') {exit 2}
    if ((Get-Alias -Name rd).Definition -ne 'Remove-Item') {exit 3}
    foreach ($action in @(
        {Set-Content -LiteralPath .\new.txt -Value new},
        {Set-Content -LiteralPath .\probe.txt -Value changed},
        {Remove-Item -LiteralPath .\probe.txt},
        {Rd -LiteralPath .\probe.txt}
    )) {
        try { & $action; exit 4 }
        catch [System.UnauthorizedAccessException] {}
        catch { if ($_.CategoryInfo.Category -ne 'PermissionDenied') { throw } }
    }
    # PowerShell otherwise returns the last denied command's failure status.
    exit 0
    """
    subprocess.run(
        [
            shutil.which("codex"),
            "sandbox",
            "-P",
            ":read-only",
            "--",
            str(shell),
            "-NoProfile",
            "-Command",
            check,
        ],
        cwd=tmp_path,
        check=True,
        timeout=90,
    )
    assert probe.read_bytes() == b"original"
    assert not (tmp_path / "new.txt").exists()
    probe.write_bytes(b"parent")
    assert probe.read_bytes() == b"parent"
