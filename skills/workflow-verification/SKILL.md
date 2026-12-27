---
name: workflow-verification
description: 用户明确要求 Verify 时运行机器验证；默认不启用。用户要求初始化、刷新验证配置（/verify-config）时进入配置维护模式。
---

> 输出一行：`Using workflow-verification`

# 机器验证

框架脚本使用 Python 3。Windows 将示例中的 `python3` 换成 `py -3`，项目已有的验证命令保持原样。

## 开发反馈与正式验证

- **默认不启用 Verify，保留定向检查**。按验收条件运行已有测试或命令，记录命令、退出码和关键输出。行为变更或新增验收方法按[真实入口验证](reference/behavior-proof.md)取证。失败就修复或报阻塞；无法观测的行为不宣称通过。定向结果不得生成、覆盖或冒充 Verify 报告。
- **用户明确启用 Verify** 才执行下方正式流程（见 `workflow-code-generation` 步骤 1.5）。否则不采 Verify 基线，不因缺配置或报告阻塞任务。初始化或刷新配置单独走「配置维护模式」。

**信任边界**：`command` 以 `shell=True` 执行。仅自动运行受信仓库配置；外部 PR 或不可信分支须先人工确认配置，不进入配置维护模式。

## 改动前固定基准

- Git 记录 `base_sha`，后续验证传 `--diff-base <base_sha>`，即使已提交且工作区干净也不改用当前 HEAD。SVN 读取本地工作副本，省略 `--diff-base`。两者并存必须显式传 `--vcs-backend git|svn`；均无法识别则 ERROR。
- 有 `verify.config.json` 时，改动前在主仓库根单点采集一次基线（含改动文件快照 S0）。并行 Task 只读同一基线，传主仓库绝对路径。无配置不传任何基线参数，仅跑内置检查，报告「未做项目自定义机器验证」并提示 `/verify-config`。
- Scoped Delivery 仅限 Native。保留无关预存改动前，先按 [残留快照规则](reference/spec-drift-and-scope.md#scoped-delivery-残留快照显式模式) 冻结范围。启用 Verify 时须有配置，采基线时追加 `--delivery-scope <路径>`（可重复）；未启用按 [交付指南](../workflow-code-generation/reference/delivery-guide.md#scoped-delivery显式例外) 直接调用快照 API。完整 Runtime Run 要求干净工作区。

## 正式完整 Verify

实现和测试完成后，在改动所在 worktree 运行全部适用检查，不等待 LLM Review。任务质量门、合并前与集成后最终 Review 前均须验证。以下为有配置的 Git 示例，`<skill-dir>` 为本 Skill 安装目录：

```bash
# 改动前
python3 <skill-dir>/scripts/verify.py --save-baseline .agentic-framework/verify/baseline.json
# 改动后
python3 <skill-dir>/scripts/verify.py --baseline <repo-root>/.agentic-framework/verify/baseline.json --diff-base <base_sha>
```

- **Native Delivery 与 Fast-Path 兼容别名**：不传 `--run-dir`，各工作区独立写 `.agentic-framework/verify/report.json`（`schema_version: 2`、`subject_id`）。检查前后核对同一内容主体；输入变化或覆盖不完整不能 PASS。v1 独立报告不能作为新完成证据。`check_delivery.py` 重算当前主体（Git 用 `--subject-base`，SVN 用工作副本根 revision），须与 integration Review 和 Verify 一致。不得声明 Runtime 证据。
- **完整 Runtime Run**：正式验证传 `--run-dir <run-dir>`，生成绑定 Run 的 v1 Envelope；Task 验证另传 `--task-id <id> --attempt <n>`。不得以独立报告代替 Run Artifact。`scope: run` 仅适用此路径；`strict` 本身不要求 Runtime。

### 结果与失败处理

报告引用本次 `spec_drift`（Runtime 在 `payload` 内）。Verify 只证明已运行的机器检查，不代替任务验收、Review、合并批准或 Trust Gate。

| 退出码 | 动作 |
| --- | --- |
| `0` | 正式检查通过，继续其余门禁 |
| `1` | 按失败输出修复，可先定向检查，放行前重跑完整 Verify。有限轮次仍失败则标「需人工」并附输出，不停其他并行 Task |
| `2` | 门禁自身出错，标「需人工」，排查工具、环境、配置或基线，不按业务失败处理 |

`spec_drift` 失败时，更新 `openspec/changes/` 下相关 Change、长期 Specs、Issues 或 ADR，正文引用改动代码路径；确实无需更新才传 `--spec-drift-reason "<具体原因>"` 重跑。处理漂移失败、路径忽略、来源版本或 SVN 前，读 [规格关联与交付范围](reference/spec-drift-and-scope.md)。`--ignore <glob>` 与 `ignore_paths` 只影响漂移归类，不缩减构建、测试或残留快照范围。

## 配置维护模式

仅用户要求初始化、刷新或运行 `/verify-config` 时，先读 [配置写入规则](reference/config-write-policy.md) 和 [配置维护步骤](reference/config-maintenance.md)。依据仓库证据生成或刷新，校验结构并试运行；弱化变更须先获用户确认，再写入并纳入版本控制。将 `.agentic-framework/` 加入 Git 或 SVN 忽略配置。

检查类型及 `local_exclude_dirs` 保护、基线兼容详见 [配置指南](reference/config-guide.md)。`exit_code` 对照 `expect_code`；启用 `baseline_aware` 后，`forbid_pattern` 只追新增（用 `-H` 保留路径、不带行号），`count` 同时检查变化方向与绝对阈值。

**实现期间**，冻结既有检查、`ignore_paths`、`local_exclude_dirs` 和基线。不得删测试、放宽配置或失败后重采基线。仅本次实现产生新入口时，先按配置写入规则核实受限例外：已有配置和改动前基线、独立试运行成功、唯一 `name`、非空 `_note`、显式 `baseline_aware: false`。只追加，用原基线重验。
