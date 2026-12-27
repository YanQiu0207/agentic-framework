---
name: workflow-code-generation
description: 代码修改的统一入口；新增功能、修复、优化或重构代码前调用。评估任务范围，组织实现、验证、审查和交付。仅修改 Markdown 等非代码文件时不调用。
---

> 输出一行：`Using workflow-code-generation`

# 代码生成

框架脚本使用 Python 3。Windows 将示例中的 `python3` 换成 `py -3`，项目已有的验证命令保持原样。

所有路径（含轻量任务）实现前先按 [project-knowledge](../project-knowledge/SKILL.md) §3.1～§3.2 从 `openspec/index.md` 定向读取相关模块的 `custom/` 约束和踩坑，按 §3.5 输出回执并在交付时说明采用依据。用代码核实现状；有冲突时报告双方证据，不静默改写。

## 步骤 1：评估范围与执行路径

- 缺陷根因未知先用 `troubleshooting` 定位。需求或验收标准不清时调用 `workflow-requirements-clarification`；目标明确但文件未知时先检索源码，沿调用链定位改动范围。定位后可直接沿用已有做法时按下方条件分流。只有仍需权衡实现方案且符合快速设计条件时，才调用 `workflow-quick-design`。
- 涉及安全、权限、数据迁移、并发、分布式、性能关键路径、公共 API 或大范围重构时，直接走完整需求与系统设计，无需先做快速设计。
- 已有规格和任务或完成 Quick Design 时走标准流程。否则仅满足全部轻量条件时走轻量任务，其余走标准流程。前端先用 `workflow-frontend-design` 确定 `ui-spec.md`，据此实现。

先按完整调用链确定合理改法，再按实际影响分流。不得为满足轻量条件绕开必要的签名调整、复制流程或添加特判。

**轻量条件须全部满足**：请求已确定改法，能列出全部文件，无待定设计；局部修改，不改函数签名、模块边界或公开接口，不涉及数据、权限、并发、安全或性能关键路径。通常不超过 3 个文件；更多文件仅限同一种机械变换，且不改接口、契约、控制流或模块交互。

| 规则 | 强制手段 |
| --- | --- |
| 局部优化的修改范围 | 人工判断。评估方案时和实现中发现需要扩大范围时，执行以下检查。 |

优先复用已有数据和机制。若局部优化需要新增持久化状态、调整序列化或恢复逻辑、修改公共接口或跨模块生命周期，先比较维持现状、局部改法与扩大改动的收益、兼容成本和回归范围。结合单次成本、频率和活跃规模说明影响，区分实测与估算。收益有限或缺乏证据时，优先建议保留现状，并向用户说明遗留影响。涉及正确性或安全的问题单独评估，不因性能收益小而略过。

超出已授权范围的改动先报告问题、影响和取舍，由用户决定是否纳入。继续完成范围内不受影响的工作，不重复询问已获授权的事项。

实现中同一类变通（为绕开现有结构而加的特判、适配、重复转换或补丁）出现第二次时，停止叠加，回到该处结构找根因。授权范围内的等价调整直接改并复验；需要改变设计或扩大范围时，有 `design.md` 先重新确认受影响决定，否则按本步骤重新分流。

两次修复接连卡在同一检查（测试、质量门或审查意见）上时，先写下两次修复共同依赖的前提，找一项在前提不成立时结果会不同的观察并实际执行，做完前不提交下一次修复。前提被推翻时用 `troubleshooting` 重新定位；改法因此超出授权范围时按本步骤重新分流。

### 选择执行模式

默认 Native Delivery 不初始化 Run，不因风险自动建 Run。风险不明用 `standard`；`strict` 加强 Review。并行 Worktree 和长任务恢复按需隔离、规划恢复，不自动升级；文件数和模型版本不决定执行模式。

只有显式 `--execution-mode runtime`、项目硬性审计（`--audit-required`，编排方说明来源）或跨宿主验证（`--cross-host-capability-verification`）才走标准流程的完整 Runtime Run。审计要求模糊先问所需证据。硬性要求与显式 native 冲突或 VCS 不支持时，路由报错并停止。普通 SVN Native Delivery 不额外要求高级初始化能力包；SVN 命中 Runtime 升级需求时停止，不降级。

仅在需要 Runtime 时，解析已加载 Skill 的目录和文件链接，从真实路径定位受信框架根。运行 `python3 <trusted-framework-root>/scripts/install_agentic_framework.py --show-packs <project>`，只读 JSON 的 `enabled` 数组，不得执行目标 manifest 的 `source`。根不明、查询失败或缺包时停止并提示 `--with runtime`；通过后读 [Runtime 指南](reference/runtime-guide.md)。

## 实现后自审（轻量与标准流程）

功能跑通后、交付审核前，有 `design.md` 时先对照实际差异核对组件职责、依赖方向、对外契约和授权范围。偏离时修正实现；确需改变设计时先重新确认。再检查新增分支和抽象。追问分支对应哪条业务差异、同一决策是否散落多处、调用方能否少知道一个内部步骤。发现更简单的等价实现，在授权范围内调整并复验原有行为和新增场景。若影响扩大，按步骤 1 重新分流。

## 步骤 1.5：按用户要求启用 Verify

所有路径在实现中、修复后和交付前运行已有相关测试，记录命令、退出码和必要输出。改变外部行为时，先按[真实入口验证](../workflow-verification/reference/behavior-proof.md)确定判据，交付前核对实际结果。定向测试不能替代 Verify。

用户要求独立验收，或 `strict` 任务改变外部行为时，编排方按[独立验收](../workflow-verification/reference/behavior-proof.md#独立验收)另派 `independent-acceptor`，先冻结判据，步骤 6 对最终版本复跑。缺少独立环境或证据时不得宣称独立验收通过。

- 默认不启用 Verify，Runtime 与硬性审计也不例外。不要求或初始化配置、不采 Verify 基线、不询问跳过、不因缺报告阻塞；交付注明「未运行 Verify」，不得声称 Verify PASS。
- 用户明确要求时加载 `workflow-verification`。有配置则改动前采基线，冻结既有检查、`ignore_paths` 和基线，新增检查仅按受限追加规则处理，执行完整验证；无配置仅做内置检查，用户要求初始化时才运行 `/verify-config`。任务质量门与交付门追加 `--require-verify`，传入对应路径的真实报告，失败不得跳过。

改动前检查工作区。Git 记录基准提交 `base_sha`，Native 审查和交付门沿用该值。标准 Native 有无关改动时可选 [Scoped Delivery](reference/delivery-guide.md#scoped-delivery显式例外)，须先读该节，再冻结范围并采残留快照；Runtime 必须使用干净工作区。SVN 先读 [SVN 原生交付](reference/delivery-guide.md#svn-原生交付串行工作流)，无授权不提交。

确定固定基准后、进入实现路径前，按[本地目录配置指南](../workflow-verification/reference/config-guide.md#本地目录排除local_exclude_dirs)完成内容覆盖预检。

## 轻量任务执行

当前宿主直接执行 Native Delivery，免 spec 与 tasks，Fast-Path 仅作兼容别名。先读 [轻量交付](reference/delivery-guide.md#轻量交付fast-path-兼容)，执行步骤 4 后实现，超出范围立即转标准流程。再按步骤 6 验证并走兼容交付门，只接受 `review_profile: lightweight`、`scope: integration`。

## 标准流程

### 步骤 2：通读并校验 Change

通读 `openspec/changes/<ticket>-<change-name>/` 的 `proposal.md`、`tasks.md`（缺失按步骤 3 创建后通读）及已有的 `design.md`、`specs/` 下全部 Delta、`research.md`。调研只辅助理解，实现前按 Task 的 `实现参考` 核对并复用已有代码。

- Standard 必须有 Proposal 和 Design。缺 Proposal 回 `workflow-requirements-clarification`，缺设计回 `workflow-system-design`。旧 `spec.md` 和 `docs/design-docs/` 仅供迁移，禁止写入旧 Artifact。
- Quick 允许省略 Design 和 Delta。用户要求跳过 spec 且符合 Quick 条件时，仍须用 `workflow-quick-design` 生成或补齐标有 `**状态**: Quick Draft` 的 `proposal.md`；禁止无 Proposal 修改中等及以上代码。
- 涉及 `.tsx` 或 UI 页面时，通读同目录 `ui-spec.md` 并遵守视觉与布局契约；缺失立即停止，提示先运行 `/frontend-design`。

编码前运行 `python3 <本 Skill 目录>/scripts/lint_spec.py <proposal.md> --phase code`（Quick Draft 自动检查四节）；有 `design.md` 时再运行 `python3 <本 Skill 目录>/scripts/lint_spec.py <design.md> --phase design-code`。正式设计必须为 `Approved`。仅检查草稿或归档设计的完整性时用 `--phase design-check`，其结果不能作为编码许可。校验失败先按原因补齐内容或取得批准，禁止自行改状态放行。

### 步骤 3：确认任务和批准

缺 `tasks.md` 时先按 [任务拆解指南](reference/task_planning_guide.md) 创建，填全必填字段，包括用于分波的 `depends_on` 和决定审查档位的 `review_profile`。

- 涉及不可逆或高影响架构决策、放弃方案或新增红线时，预留「intent 沉淀」任务。
- UI、样式、`.tsx` 或用户操作路径须包含三类任务：按 `ui-spec.md` 实现；用 `workflow-test-generation` 补关键交互与状态测试；用 `bp-frontend-taste` 和 `frontend-playwright-verification` 最终验证，失败返回实现任务。

设计和任务均获批才执行。展示未获批的任务和依赖，等待用户确认；Quick Design 已批准方案及任务概要且范围未变时不重复审批。获批后不逐任务等待。

### 步骤 4：实现者加载规范

编码前读取适用的 `AGENTS.md`／`CLAUDE.md` 和 `bp-coding-best-practices`。编码或测试前按 [Overlay 规范发现](reference/execution-setup.md#overlay-规范发现)，使用 `--tag implementation` 从受信框架根查询扩展，只加载匹配且通过的规范。

| 场景 | 加载 |
| --- | --- |
| `.cc/.cpp/.h`、`.go`、`.py` | 分别用 `std-cpp`、`std-go`、`std-python` |
| `.java` | 按 Overlay 规范发现加载项目 Java 规范；`std-company-java` 和 `std-company-java-supplement` 均在当前 tag 候选中且后缀匹配时两者一并加载，不绕过筛选补读 |
| 热路径、性能指标或目标 | `bp-performance-optimization` |
| CLI、部署／运维脚本、自动化命令 | `bp-cli-tool-design` |
| 前端 `.tsx`／`.ts` | `std-react`，基础组件默认用 shadcn/ui |
| 新页面、重排、导航、响应式骨架 | `bp-frontend-layout` |
| 可见 UI 完成后 | `bp-frontend-taste` |
| 网络通信、多节点协调、一致性、故障恢复 | `bp-distributed-systems` |

缺陷修复或明确要求 TDD 时，改实现前先按 `workflow-test-generation` 的红绿循环取证。

### 步骤 5：委派执行

在 Codex 中，调研、任务审核和集成审核按 [Codex 只读派发](../workflow-code-review/reference/codex-readonly.md) 执行。实现和运行验收仍按下方流程执行。

Production 按 [追加字段](reference/task_planning_guide.md#production-追加字段) 过计划门。每次合并前由编排方按任务档位发起独立 `scope: task` 审核，记录 PASS 和报告路径才可执行 `merge_success`。不得用最终集成审核代替。

Tooling 派发前读 [下放执行指南](reference/delegated-execution-guide.md)。主会话只编排、串行集成，提供指令和规范的绝对路径，不代读编码规范。Runtime 在派发前完成 `init-run` 和能力检查；Native 启用 Verify 时使用带内容主体的独立 v2 验证报告。

- 每 Task 新 Agent，单任务和串行链也不例外。只执行指定 Task，不重启流程、不改其他任务状态，完成即返回。Git 每 Task 独立分支和 Worktree；能力不足按指南停止。SVN 串行写入。
- 上游合并后才派下游；依赖缺失先核对补齐，不并行。仅并行、非线性依赖或恢复时按需用 `waves`／`dispatchable`。
- 每 Task 内嵌 `workflow-test-generation`，实现与测试同批交付，覆盖接口与核心关键路径。测试和机器检查通过才合并；owner / implementer 禁止在 task 内启动 LLM Review。
- 失败或冲突标 `需人工`，下游标 `阻塞`。Git 独立任务继续；SVN 停止后续写入，先处理现场。进度按事实报告：读取核对为「已查看」，派发或改码为「进行中」，落地、合并并核对才算「已完成」。

中断后核实已合并任务 ID，按下放执行指南运行 `python3 <本 Skill 目录>/scripts/workflow_control.py <tasks.md 路径> recover --merged <任务 ID...>`，按恢复计划核对 Worktree 和质量门，仍须执行步骤 6。

## 步骤 6：验证与交付

轻量实现后按轻量指南执行；标准任务均为 `完成`／`需人工`／`阻塞` 后，按 [标准交付](reference/delivery-guide.md#标准交付) 汇总实现、测试、合并与失败情况。

1. 最终验证前按 [统一交付证据格式](reference/delivery-guide.md#统一交付证据格式) 写交付说明，列提交文件、QA 测试点、审核顺序和对应改动。按步骤 1.5 验证；UI 加视觉和浏览器验证。
2. 调用 `workflow-code-review` 做一次最终审核。Native 用 v2 集成 Review：轻量按兼容档；标准流程中 Production 或任一任务声明 `strict` 时用 `strict`，否则用 `standard`。Runtime 用 `strict`、`scope: run`。所有 `strict` 均须独立 Judge 与三项独立性声明。修复后重验并定向复审，最多十轮，禁止启动第二次全量首审。
3. 执行 [交付前沉淀检查](reference/delivery-guide.md#交付前沉淀检查)，逐项记录架构决策、放弃方案、新增约束及沉淀位置，完成知识同步。有 Change 时核对任务状态再归档。
4. 按后端规则提交本次改动与归档产物，运行对应交付门，失败回到相应步骤。固定格式报告保留遥测字段，链接交付说明，列提交、测试、Review、Verify、知识影响、未验证项及待用户处理的 `需人工`／`阻塞` 项。交付门逐字引用 `check_delivery.py` 原始输出，失败或未运行时如实说明。
