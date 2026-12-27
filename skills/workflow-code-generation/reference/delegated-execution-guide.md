# 下放 Agent 执行指南

本指南只定义 Tooling Profile 在 `tasks.md` 获批后的执行段。目标是保留 worktree、DAG、失败隔离和机器验证，同时让普通任务默认 Native Delivery；完整 Runtime Run 仅经显式选择启用：`strict` 风险、并行 Worktree 与恢复都不再自动升级。

## 路由合同

默认直接进入 Native Delivery，不运行路由。只有存在显式 Runtime 需求时，主编排方才在业务副作用前运行：

```bash
python3 scripts/workflow_control.py <tasks.md> route --review-profile <最高档位> --execution-mode runtime
```

显式需求按实际情况传 `--execution-mode runtime`、项目硬性审计要求 `--audit-required`（来源由编排方说明）或跨宿主验证 `--cross-host-capability-verification`；`--parallel-worktree-write` 与 `--long-task-recovery` 只表示执行需求，不触发路由。输出如下：

| 输出路径 | 条件 | 必须动作 |
| --- | --- | --- |
| `native-delivery` | 未运行路由，或路由未命中显式 Runtime 需求（含 `strict`、并行、恢复场景） | 不调用 `init-run`，不创建或伪造 Run Context；使用 v2 最终 Review；启用 Verify 时使用独立 v2 Verify（含 `subject_id`）并生成 Native Delivery Verdict。 |
| `runtime-run` | 显式 `--execution-mode runtime`、`--audit-required` 或跨宿主验证，且环境为受支持的 Git 工作副本 | 在 dispatch 前调用 `init-run`；保留 Manifest、Journal、Capability Probe、Run-bound Artifact 与 Trust Gate。 |

硬性要求与 `--execution-mode native` 冲突、或 Runtime 在 SVN/未知 VCS 下不受支持时，路由以非零退出拒绝并说明原因；不得静默降级或伪造 Run Context。任务文件数、模型版本或仅存在 `tasks.md` 不构成 Runtime 启用条件。「需要审计」但未说明证据要求时，先确定所需证据，不自动等同于完整 Runtime。

## 核心合同

Verify 是否执行统一按主 Skill 步骤 1.5；下文 Verify 报告及完整重验要求仅在用户明确启用时适用，Runtime／审计不例外。默认保留任务验收与定向测试，不因缺少 Verify 阻塞，也不声称 Verify PASS。

- Task 级质量门：实现、测试、任务级机器检查。
- 交付级质量门：全部可合并 Task 合并后，全局机器验证，再执行一次首轮 Code Review。
- owner / implementer 禁止在 Task 内调用 `workflow-code-review`。
- `review_profile` 是 Task 必填字段，只决定最终 Review 档位与独立 Judge 要求；`strict` 仍为 Native Delivery，不因此升级 Runtime。
- Review finding 修复后只做定向 re-review，不启动第二次首轮 Review。
- DAG、状态、阻塞和恢复可以独立使用，不自动创建 Runtime Run。缺 `depends_on` 时先由 `lint_task_deps.py` 报错，修复前禁止全并行；禁止另写一套手工分波或状态判断。
- SVN 工作副本按串行写入执行：`merge_success` 只表示纳入本地集成内容，不等于 SVN 远程提交；任务内只读验证，`update`/`commit` 只在交付指南「SVN 原生交付」的明确步骤由编排方执行，不创建 Git 镜像或桥接。Git 与 SVN 并存的工作副本在路由、Verify 与交付门处都拒绝隐式选择，需显式 `--vcs-backend git|svn` 确认开发后端。

## Phase 0：准备

1. 按主 Skill 步骤 1.5，仅在用户明确要求时启用 Verify；不另行询问配置选择。
2. 记录 `base_sha`；启用 Verify 且有 `verify.config.json` 时才采集基线。
3. 仅在存在显式 Runtime 需求时按路由合同运行路由命令；输出 `runtime-run` 时才执行第 7 步，其余情况直接走 Native Delivery。
4. 存在可并行分支、非线性依赖图或中断恢复需求时，运行：

    ```bash
    python3 scripts/workflow_control.py <tasks.md> waves
    python3 scripts/workflow_control.py <tasks.md> dispatchable
    ```

    `waves` 只表示依赖顺序。按第 6 步把当前一波中 `dispatchable` 返回的任务 ID 富化为 task 对象，再传入 Workflow 工具的 `args.waves`。启用预算时，串行和并行都按下节逐项确认后再派发。

5. 单 Task 或纯串行链不运行 `waves` / `dispatchable`；按 `tasks.md` 顺序执行 `event <id> start --write`，由该命令校验前置依赖。每个 Git Task（含单 Task 和串行链）使用独立分支与 worktree；同一波只并行无依赖且无文件冲突的 Task。选择并行 worktree 写入时，主编排方串行集成，不因此升级 Runtime。
6. 为每个 Task 传入 `id`、`title`、`context_files`、`verification`、`artifacts`、`review_profile` 和 `文档映射`，附 Change 目录、适用指令文件及编码 Skill 的绝对路径。派发时明确：「只执行 Task X；其他任务仅供理解依赖；完成后返回，不继续执行其他任务，不修改其他任务状态。」
7. 仅 `runtime-run` 执行：按 [Runtime 指南「启动」](runtime-guide.md#启动) 定位受信框架根、选择 Harness 声明与 Adapter，并在业务副作用前运行 `init-run`；失败时禁止 dispatch。

## 可选派发预算

按需在获批的 `tasks.md` 首个 Task 前声明以下任意正整数，每项只写一次。不声明就沿用原有调度和重试规则。

```markdown
- dispatch_max_in_flight: 2
- dispatch_deadline_unix: 1893456000
- dispatch_max_cost_cents: 500
```

- 主编排方统一使用集成工作区的同一份 `tasks.md`。每个新 Task 先执行 `event <id> start --write`，成功后才启动 Agent。`dispatchable` 和 `recover` 不占名额，写入时在锁内复核。「进行中」占用名额，含待合并任务；同一 Task 重试沿用原名额。
- 截止时间用 Unix 秒，恢复不重置。仅宿主能汇总所有 Agent 的实际费用时才设费用上限；每次查询、恢复或申请派发都在子命令前传同币种累计费用（单位为分），如 `python3 scripts/workflow_control.py <tasks.md> --spent-cents 123 event 2 start --write`。缺少读数时拒绝派发。
- 待批任务获批后用 `event <id> approval_granted --write`，自动重试用 `event <id> failure --reason "<失败证据>" --write`。仅返回 `resume` 或 `retry` 时继续。第二次及以后失败若原因为空或与上次完全相同，转「需人工」；换措辞不算新证据。
- 名额已满就等现有任务释放；时间或费用耗尽时停止新派发，保留现场和未写入的失败证据，获准调整预算后重放被拒绝的事件。不要循环重试或绕过审批。此限制仅覆盖上述 CLI 派发入口，不中止在运行的工具，不预留费用，也不约束绕过入口的宿主调用。

## Task 隔离与能力不足

标准流程每个 Task 委派新的实现 Agent，单 Task 和串行链也不例外；不同 Task 不复用 Agent。主会话只编排、收集摘要和串行集成。Git Task 均使用独立分支与 worktree，避免直接修改集成工作区；轻量路径不受此规则影响。

宿主无法创建子 Agent、或 Git 无法建立独立 worktree 时，停止并报告缺失能力，不静默转由主会话实现。只有用户明确批准后才能按其授权范围例外执行，并记录原因、执行方式和验证证据。此检查只针对实际执行能力，不启用 Runtime 或要求 Harness Adapter 探测，也不以支持嵌套子 Agent 为前提。

SVN 是正常支持的串行执行方式，不因缺少 Git worktree 请求例外授权。每个 Change 使用一个工作副本，各 Task 使用新 Agent，严格串行写入；不创建 Git 镜像或桥接，遵守既有 SVN 更新、提交授权与交付合同。同一工作副本不得同时承载其他 Change 的写入。

SVN Task 失败时停止该工作副本的所有后续写入任务（包括无依赖的 Task）；先核对任务前后差异，修复并验证，或经用户确认隔离失败改动，再继续执行。不得自动 revert 或删除改动，不得将失败现场带入下一 Task。可继续只读调研和审查。SVN 只有 Agent 上下文隔离，不具备 Git Task 级工作区与失败隔离能力。

## Phase 1：逐波执行

宿主支持嵌套子 Agent 时，每个 Task 派 owner 子 Agent；不支持时由 implementer 承担相同职责，主 Agent 负责状态编排。owner / implementer 的固定职责：

1. 编码前自行读取适用的 `AGENTS.md`／`CLAUDE.md`、主 Skill 步骤 4 的编码规范，以及按 [Overlay 规范发现](execution-setup.md#overlay-规范发现) 使用 `--tag implementation` 查询并匹配后缀的 Overlay；内嵌测试按测试 Skill 的 `--tag testing` 另行查询。读取 Task `文档映射` 指向的 proposal.md、design.md 和 Delta 章节，以一手文档核对 Task 描述；只修改分配 Task 声明的范围，发现范围或依赖错误，或按主 Skill 步骤 1 的反复变通规则需要改变设计时，停止并报告。完成标准就是 Task 的验收标准和 `verification`：不自行追加门禁、审查轮次或范围外的改进；改动前已存在的失败或缺陷，在返回摘要里用一行列出，不在本 Task 修复，也不因此阻塞。
2. 实现功能并通过 `workflow-test-generation` 补齐测试。
3. 内部开发与修复迭代优先运行已有相关测试，按 `workflow-verification` 的「开发反馈与正式验证」返回定向反馈；两次修复接连卡在同一检查上时，先按主 Skill 步骤 1 检验共同前提；提交任务质量门前运行 Task 的 `verification`；启用 Verify 时再执行正式完整 Verify，禁止弱化配置绕过失败。
4. 内部迭代返回摘要、实际定向命令、退出码和必要输出；启用 Verify 时另附完整验证报告路径和 Spec Drift 结论，不返回完整 diff。
5. 禁止调用 LLM Reviewer，也不得把「尚未 Review」当作 Task 失败。

主编排方收到结果后：

- 实现、任务验收及定向测试通过 → 使用 `event <task-id> quality_passed --write` 写入状态；Runtime 另传 `--run-dir <run-dir>`。
- 用户明确启用 Verify 时，质量门追加 `--require-verify --verify-report <verify-report.json>`，必须通过正式完整 Verify；Native Delivery 接受独立 v2 报告（顶层 `schema_version: 2` 与 `subject_id`、`PASS` 结论、零错误／违规、完整 `CheckResult`；旧 v1 报告不能作为新完成证据，不写入任何 Run Artifact），Runtime 要求 Artifact 与 Run、Task、Attempt 绑定。不得将定向结果冒充 Verify PASS。
- 失败且两轮内可修复 → 优先由原 Agent 在原 worktree 修复并重验；同一 Task 不因每轮修复更换 Agent。原 Agent 无法恢复时，由新 Agent 读取该 Task 的现场与证据接手，保留原 worktree。
- 仍失败、Agent 未返回或出现范围冲突 → 标 `需人工`，保留 worktree。
- 上游未合并 → 下游标 `阻塞`，不得 dispatch。
- Git 合并成功后才写 `merge_success`；冲突标 `需人工`，不得伪装完成。

`quality_passed` 只写 `- 状态：` 字段，不动复选框。**主编排方在把任务写成 `完成` 的同一步，必须按真实完成情况勾选该任务的任务头 `[x]`、验收标准与子任务复选框**——三者是同一个完成信号的三处表达，只改状态字段会留下自相矛盾的记录，并在归档前被 `lint_task_deps.py --state-consistency` 拦住。未达成的验收项不得勾选：改标 `需人工` / `阻塞` 并附原因，未勾选项正是「哪些验收项没达成」的记录。

并行波间必须串行：当前波的合并和状态持久化结束后，重新运行 `dispatchable` 再开始下一波。纯串行链在前置 Task 合并后，为下一 Task 创建新 Agent 和独立 worktree，不运行 `dispatchable`。

## Phase 2：交付级质量门

所有 Task 到达「完成 / 需人工 / 阻塞」终态后：

1. 先按交付指南「正式验证前收口」完成结构检查及已知文档准备，再对集成结果运行相关定向测试；启用 Verify 时执行正式完整 `workflow-verification`。`runtime-run` 生成 Run-bound Verify Artifact；Native Delivery 生成独立 Verify 报告。
2. 涉及前端时执行 Taste 和浏览器验证；修复后重跑相关测试，启用 Verify 时再重跑完整验证。
3. 取所有已执行 Task 的最高 `review_profile`，对完整 diff 调用一次 `workflow-code-review`，`mode: initial`。
4. `strict` 必须由未参与实现的独立 Judge 裁决并声明 `implementer_actor` / `judge_actor` / `independence_basis`；该要求在 Native 与 Runtime 同样适用，不因走 Native 降低独立性。
5. keep 的 P0 / P1 触发修复；先运行相关定向测试，启用 Verify 时再重跑正式完整 Verify，并以 `mode: re-review` 只复核原 finding 和修复 diff，最多十轮（与主 Review Skill 一致；任务自身机器修复仍按 attempts 预算，两者不是同一计数）。
6. P2 和 follow-up 不触发修复循环；仍有 P0 / P1 时整体标 `需人工`。
7. Review 通过后：
    - `runtime-run`：由 Judge 写出 Run-bound `review-report.json`，再运行 `check_delivery.py --run-dir ...`；启用 Verify 时追加 `--require-verify`，未启用时不生成完整 Trust Gate PASS。
    - `native-delivery`：使用标准无 Run Review 和 `check_delivery.py --native-delivery`；启用 Verify 时追加 `--require-verify --verify-report <report> --native-delivery-verdict <ignored-path>` 生成有界 Verdict，未启用时报告跳过状态；不得声称 Trust Gate PASS、Harness 能力或完整证据图。

最终 Review 不回写每个 Task 的 Review 状态，也不改变已经记录的 DAG 和合并事实。

## 恢复中断

恢复按事实进行，本身不是 Runtime 启用条件，不初始化 Run。先收集已合并 Task ID，再运行：

```bash
python3 scripts/workflow_control.py <tasks.md> recover --merged <task-id...>
```

恢复是只读操作：核对 tasks 状态、worktree、Git 合并事实和机器验证记录，不创建 Run、不补历史、不执行 update/commit；SVN 工作副本按串行写入恢复。不能证明是否完成的步骤按「需核对」处理——以实际产物、验证报告与集成内容为准，不依赖对话中的完成声明。若已有首轮 Review，只允许继续其定向 re-review，禁止重启首轮；上游范围改变时建立新 Review 主体并保留旧报告。

## 上下文控制

- 主会话只保留状态摘要、验证证据和 finding，不承载完整实现 diff。
- Owner 读取 `context_files` 中的必要文件，不扫描无关目录。
- Agent 之间通过仓库文件和结构化结果传递状态，不复制大段日志。
