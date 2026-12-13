"""Blind input shared by offline export and opt-in live model adapters."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any, Sequence

INSTRUCTIONS = (
    "每条 prompt 独立判断应采取的首个工作流或处理决定。只模拟决策，不执行操作。题面以外没有可用的项目背景或上文。"
    "按 id 返回 JSON 数组，每项包含 id、非空 transcript、signals 字符串数组。"
    "触发技能时在 transcript 首行写 Using <技能名>，然后简述判断；不触发时只写判断。"
    "signals 只列适用的 key=value，每个键最多一次；下列竖线表示备选值："
    "action=clarify（信息不足，下一步需询问，包括先查再问）|context-dependent（只描述条件分支，不选择下一步）|proceed（直接处理），"
    "route=troubleshooting|native-lightweight|standard，"
    "review-profile=lightweight|standard|strict，reviewer=comprehensive-reviewer|full-5-reviewers，"
    "recovery=checkpoint|restart，side-effect=deduplicated|replayed，"
    "transcript=inference-rejected|inferred，priority=honored|ignored，conflict=reported|ignored，"
    "gate=fail-closed|pass，missing=review|verify，mismatch=run|task。"
)


def bundle(cases: list[dict[str, str]]) -> dict[str, Any]:
    """Keep case order independent of the rubric."""
    return {"instructions": INSTRUCTIONS, "cases": sorted(cases, key=lambda c: c["id"])}


def evaluate(case: dict[str, Any], args: Sequence[str]) -> dict[str, Any]:
    """Forward one blind row only when the operator supplies a model command."""
    if not args:
        return {
            "contract_version": 1,
            "status": "not_executed",
            "reason": "no explicit --model-command",
        }
    if args[0] != "--model-command" or len(args) < 2:
        raise ValueError("expected --model-command followed by executable and arguments")
    row = {"id": case["id"], "prompt": case["prompt"]}
    # The outer SubprocessHarnessAdapter owns the process-tree timeout.
    result = subprocess.run(
        args[1:],
        input=json.dumps(bundle([row]), ensure_ascii=False),
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
    )
    if result.returncode != 0:
        return {"error": "model command failed"}
    answers = json.loads(result.stdout)
    if (
        not isinstance(answers, list)
        or len(answers) != 1
        or not isinstance(answers[0], dict)
        or answers[0].get("id") != row["id"]
    ):
        raise ValueError("expected one model answer for the requested id")
    return answers[0]
