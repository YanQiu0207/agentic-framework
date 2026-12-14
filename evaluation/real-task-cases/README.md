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

## 把已确认的缺陷转为回归测试

普通复现文档仍供人工使用。需要自动复跑时，在已确认的 `regressions` 中登记独立的 `replay_file`（如 `missing.json`），同目录下的文件只写脱敏的 JSON 输入和期望输出：

```json
{"schema_version": 1, "stdin": [], "expected": "ERROR"}
```

生成器先校验任务和登记记录，再将数据快照写入新测试，不覆盖已有文件，不执行记录中的命令。运行时由操作者通过 `AEF_REPLAY_ENTRY` 指定可信 Python 适配器的绝对路径。适配器从标准输入读取一个 JSON 值，成功时以 0 退出，标准输出只写一个 JSON 值。测试在临时目录启动适配器，默认超时 15 秒（生成时可用 `--timeout-seconds` 指定 1～300 秒）。这不是权限或网络沙箱；请在隔离环境运行，适配器自行管理子进程。

以下 PowerShell 示例使用模拟登记记录和真实评分器，检查缺题拒收后旧报告失效。模拟提交号不用于历史归因。实际使用时换成已核实的任务目录、登记文件名和适配器；对故障版与修复版运行同一份测试，分别核实失败原因和通过结果。

```powershell
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$d = ".artifacts/replay-example"
python -c "import sys;sys.path.insert(0,'scripts');from test_regression_replay import write_fixture, SCORER_ENTRY;from pathlib import Path;d=Path('$d');d.mkdir(parents=True);write_fixture(d);(d/'adapter.py').write_text(SCORER_ENTRY,encoding='utf-8')"
$env:SCORER_ROOT = (Resolve-Path .).Path
$env:AEF_REPLAY_ENTRY = (Resolve-Path "$d/adapter.py").Path
python scripts/regression_replay.py --case-dir "$d/case-1" --replay-file missing.json --output-dir "$d/tests"
python -m unittest discover -s "$d/tests" -p "test_replay_*.py"
```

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

## 同一任务的成对比较

用 `paired` 对比原生宿主和框架。为两组准备独立根目录，分别保存同一份 `<task-id>/case.json` 和各自的 `outcome.json`。任务开始前锁定同一基准代码、输入、模型、预算、验收步骤和判据；每次重复用新的配对 ID，避免把模型波动当成收益。组别由根目录决定，不根据 `route` 推断。原生组的 `route` 可沿用同一任务的计划路由，不表示运行过该流程。

```powershell
python scripts/benchmark_runner.py paired --baseline-root <原生组目录> --framework-root <框架组目录> --history <合并的会话账本.jsonl> --output <新报告.json>
```

- 每组内 `task_id` 唯一，跨组仅配对同 ID、同标题、同风险和同验收标准的完成记录。缺 `outcome.json` 视为尚未完成。单侧完成的 ID 列在 `unmatched`，不参与计算。没有配对、同 ID 条件不一致或会话重复使用会拒绝生成报告。按退出码判断是否生成成功，不能沿用上轮文件。
- `pairs` 保留两组的会话引用、路由、验收状态与单次测量。每项 `metrics` 单独取两侧都有观测的任务，报告样本数 `n`、两组均值和差值 `delta = framework - baseline`。比率以 0～1 表示，差值乘 100 为百分点。验收率越高越好，成本、耗时、返工和漏审越低越好。没有可比样本时均值和差值为 `null`。
- `first_acceptance_rate` 取首次验收记录；`acceptance_rate` 排除 `manual`；`rework_rate` 排除 `pending`。
- `review_rounds` 统计审查轮次，包括零轮；`review_p0` 和 `review_p1` 只比较两侧都做过审查的任务。每任务登记的 `review_misses` 还要求已观察并明确提供 `regressions`。核对过没有登记事件可填空数组；缺字段不等于零。结果不能证明发现了所有缺陷。
- `active_seconds` 为全部关联会话的活跃秒数之和（各自的总时长减空闲时长），不是并行任务的自然历时。按 `model_tokens` 分别汇总四类 Token，全部齐备才算 `tokens_total`。实付成本取会话级 `cost_usd`；现有采集器不写实付金额，若有账单，在账本副本中按会话补入美元金额，不能用估算价格代填。缺失会话或任一有关分量时，只将对应指标置为 `null`，保留其他可用指标。只有验收结果时可以传空账本。

### 最小复跑（模拟数据）

在仓库根目录用 PowerShell 运行。使用新目录，不覆盖上一次的实验。示例只演示数据合同，不代表真实收益。

```powershell
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
@'
import json
from pathlib import Path

root = Path(".artifacts/paired-demo")
root.mkdir(parents=True, exist_ok=False)
case = {"schema_version": 1, "task_id": "demo-1", "title": "模拟导出",
        "route": "standard", "risk_level": "low", "acceptance_criteria": ["文件可读"]}
with (root / "history.jsonl").open("x", encoding="utf-8") as log:
    for arm, seconds in [("baseline", 60), ("framework", 45)]:
        task = root / arm / case["task_id"]
        task.mkdir(parents=True)
        ref = {"source": "demo", "session": arm}
        outcome = {
            "schema_version": 1, "task_id": case["task_id"],
            "first_acceptance": True, "final_verdict": "accepted",
            "review": {"rounds": 1, "p0_count": 0, "p1_count": 0},
            "follow_up": {"window_days": 7, "status": "pending"}, "session_refs": [ref],
        }
        for key, item in [("case", case), ("outcome", outcome)]:
            (task / f"{key}.json").write_text(json.dumps(item), encoding="utf-8")
        print(json.dumps({**ref, "wall_seconds": seconds, "idle_seconds": 0}), file=log)
'@ | python -
$d = ".artifacts/paired-demo"
python scripts/benchmark_runner.py paired --baseline-root "$d/baseline" --framework-root "$d/framework" --history "$d/history.jsonl" --output "$d/result.json"
```

预期 `metrics.active_seconds` 的 `n` 为 1、差值为 −15 秒；两组验收率相同，未观察的费用、Token 和返工率差值均为 `null`。
