# Runtime 执行

仅在主 Skill 根据显式选择、硬性审计要求或跨宿主验证判定需要 Runtime，且能力查询确认 `runtime` 已启用时读取。缺包时停止并提示安装器 `--with runtime`，不得改用 Native Delivery 绕过已确认的 Runtime 要求；strict 风险本身不启用 Runtime。SVN 命中 Runtime 条件时停止，不自动创建 Git 镜像或桥接。

## 启动

1. 从已加载 Skill 解析链接后的真实路径向上查找受信框架根。确认根目录包含 `scripts/codex_adapter.py`、`scripts/claude_code_adapter.py` 和 `harness/capabilities/`；不得使用目标 manifest 的 `source` 作为执行路径。Adapter 位于框架根的 `scripts/`，不在 Skill 自身的 `scripts/`，不能只检查链接入口目录。
2. 按宿主选择声明和 Adapter：

| 宿主 | Harness 声明 | Adapter 命令 |
| --- | --- | --- |
| Codex | `<framework-root>/harness/capabilities/codex.json` | `python3 <framework-root>/scripts/codex_adapter.py` |
| Claude Code | `<framework-root>/harness/capabilities/claude-code.json` | `python3 <framework-root>/scripts/claude_code_adapter.py` |

3. 在业务副作用前调用 `workflow_control.py <tasks.md> init-run`，传入 `.agentic-framework/runs/<run-id>`、Spec、`AGENTS.md`、当前 Skill、Harness 声明与 Adapter 命令。冻结规则输入和完整 Task Plan，生成 Run Context、Journal 并通过启动能力门后，才允许 dispatch。
4. `--required-capability` 只声明任务确实依赖的能力。Adapter 只探测能力，不启动 Agent；可选能力不支持时记录既有降级模式，不能当作 Adapter 缺失。受信 Adapter 缺失、执行失败或必需能力不支持时停止，禁止用临时脚本伪造结果。

## 执行与交付

Verify 是否执行统一按主 Skill 步骤 1.5；Runtime 和硬性审计不自动启用 Verify。默认不因缺少 Verify 报告停止，不声称 Verify 或完整验证证据链 PASS。

- `quality_passed --write` 传 `--run-dir`；启用 Verify 时追加 `--require-verify --verify-report <artifact>`，使用本次执行生成、绑定 Run／Task／Attempt 的 Envelope Verify Artifact；顶层 `PASS` 不能替代绑定证据。
- 启用全局 Verify 时传 `--run-dir`。最终 Review 使用 `scope: run`、`review_profile: strict`，由未参与实现的独立 Judge 生成 Envelope；implementer 不得编写或改写 Artifact。
- 按主 Skill 完成知识同步、归档和本地提交后，执行 `check_delivery.py --run-dir <run-dir> --tasks <archived-tasks.md> --spec <archived-proposal.md> --review-report <run-dir>/artifacts/review-run.json --knowledge-impact hit|none`；`none` 时附具体理由。默认校验终态、Review、归档和工作区；启用 Verify 时追加 `--require-verify`，再校验完整 Manifest、Journal、Harness 与 Trust Gate。未启用时如实输出跳过状态，不生成完整 Trust Gate PASS。报告只引用原始 stdout。
- 恢复已有 Runtime Run 时传 `--execution-mode runtime --long-task-recovery` 重新确认路由，保留原 Run 绑定，再运行 `workflow_control.py <tasks.md> recover --merged <task-id...>`。`--long-task-recovery` 本身不启用 Runtime。核对 worktree、合并事实和机器证据；已有首轮 Review 时只继续定向复审，不重启首审。
