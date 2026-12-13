# 真实任务基准

本目录记录用于比较 `fast-path`、`standard` 与 `strict` 路径的真实开发任务。它不替代测试、Verify 或 Code Review；其作用是把交付结果、返工和 Telemetry 成本放到同一份可比较数据中。

> change 2048 补充（2026-10-05）：`2048-native-first-results.md` 记录五类真实任务（小修复/普通/strict/并行 Git/SVN 串行）与显式 Runtime 对照的完整实测（命令、产物、评审子代理 token、返工与门拒收事实）；其表格式记录与下方 case.json/outcome.json 流程并存，后续任务可按需选用。

## 记录流程

1. 开始实现前，创建 `evaluation/real-task-cases/<task-id>/case.json`，固定任务标题、风险级别、路由和验收标准。
2. 完成交付后，在同目录写入 `outcome.json`，填写验收结果、Review 的 P0/P1 与轮次，并关联本次 Codex 或 Claude 会话。
3. 七天后更新 `follow_up.status`：`no-rework` 表示未返工，`reworked` 表示已确认返工；尚未到观察期使用 `pending`。
4. 每次更新 Telemetry 后生成汇总报告，再按路由比较结果。

## `case.json`

```json
{
    "schema_version": 1,
    "task_id": "2027-example",
    "title": "示例：修复 JSON 输出目录创建",
    "route": "fast-path",
    "risk_level": "low",
    "acceptance_criteria": [
        "首次运行无需预建目录",
        "相关 Python 测试通过"
    ]
}
```

`route` 只允许 `fast-path`、`standard` 或 `strict`；`risk_level` 只允许 `low`、`medium` 或 `high`。验收标准必须在开始时固定，禁止在得知结果后修改。

## `outcome.json`

```json
{
    "schema_version": 1,
    "task_id": "2027-example",
    "final_verdict": "accepted",
    "first_acceptance": true,
    "review": {
        "p0_count": 0,
        "p1_count": 0,
        "rounds": 1
    },
    "follow_up": {
        "window_days": 7,
        "status": "pending"
    },
    "session_refs": [
        {
            "source": "codex",
            "session": "<session-id>"
        }
    ]
}
```

`final_verdict` 只允许 `accepted`、`rejected` 或 `manual`。一个会话只能关联一个任务，避免重复累计 Token 和耗时。

### 确认返工后登记回归用例

仅在七天内已确认返工且有证据时，给 `outcome.json` 补充实际审查档位和回归记录。以下是替换 `review` 与 `follow_up` 的示例片段，提交和工单号均为占位值：

```json
{
    "review": {
        "profile": "lightweight",
        "p0_count": 0,
        "p1_count": 0,
        "rounds": 1
    },
    "follow_up": {
        "window_days": 7,
        "status": "reworked",
        "regressions": [
            {
                "kind": "review-miss",
                "introduced_by": "0123456789abcdef0123456789abcdef01234567",
                "evidence": "issue-123",
                "replay_file": "missing-output-dir.md"
            }
        ]
    }
}
```

1. `review.profile` 从原审查报告读取：`lightweight`、`standard` 或 `strict`，不根据路由推断。
2. 每个缺陷只登记一次。已确认漏审用 `review-miss`，其余按回滚或后续修复分别用 `revert`、`fix-forward`。不要把返工自动归为漏审。`introduced_by` 指引入问题的完整小写 Git SHA 或 `svn:<正整数>`；`evidence` 填可核对的工单、回滚或修复提交。
3. 在 `<task-id>/` 中保存脱敏的复现条件、操作、预期结果和验收测试。每条记录引用一个独立的非空普通文件，文件名只用字母、数字、下划线、连字符和点，不以点结尾。校验只检查引用及文件状态，不验证归因或执行文件。旧记录无须补填，尚未确认归因的返工也可仅标记 `reworked`。

## 命令

先持续采集会话指标：

```bash
python scripts/analyze_session_metrics.py \
    --codex-dir "$HOME/.codex/sessions" \
    --cwd "$PWD" \
    --profile tooling \
    --history .agentic-framework/metrics/session-history.jsonl \
    --json .agentic-framework/metrics/latest-report.json
```

验证一个完成记录：

```bash
python scripts/benchmark_runner.py validate \
    --case-dir evaluation/real-task-cases/2027-example
```

生成路由对比报告：

```bash
python scripts/benchmark_runner.py report \
    --cases-root evaluation/real-task-cases \
    --history .agentic-framework/metrics/session-history.jsonl \
    --output .agentic-framework/metrics/real-task-benchmark.json
```

报告会按路由统计首次验收率、最终验收率、Review P0/P1、Review 轮次、七天返工率、活跃耗时和四类 Token。`pending` 不计入返工率分母；没有已观察任务时 `rework_rate` 为 `null`，已观察但无返工时为 `0`。

`total.regression_counts` 和各路由的 `regression_counts` 按类型统计已登记的缺陷数，不是返工任务数。顶层 `regressions` 保留任务、路由、实际审查档位和回归记录。按 `<task-id>/<replay_file>` 取出用例，在隔离环境对照引入提交与修复版本复验；未登记缺陷不代表没有缺陷。
