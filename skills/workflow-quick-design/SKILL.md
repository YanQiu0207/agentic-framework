---
name: workflow-quick-design
description: 快速设计。需求较清楚、风险低的内部工具或小型服务需要方案时使用。提出设计与任务概要，合并确认后生成 Quick Draft 和 tasks.md。
---

> 输出一行：`Using workflow-quick-design`

# 快速设计

框架脚本使用 Python 3。Windows 将示例中的 `python3` 换成 `py -3`，项目已有的验证命令保持原样。

核心业务新功能、多团队接口、架构变更、需正式签核或命中 `workflow-code-generation` 步骤 1 的 Quick 升级条件时，停止快速路径。标准版需求不完整先转 `workflow-requirements-clarification`，完整后转 `workflow-system-design`。

所有路径先加载 [project-knowledge](../project-knowledge/SKILL.md)，按 §3.1～§3.2 从 `openspec/index.md` 定向读取知识，按 §3.5 输出回执并在设计中说明采用依据。新系统也要检查入口，缺失时如实报告。

提出方案前按 [Overlay 规范发现](../workflow-code-generation/reference/execution-setup.md#overlay-规范发现)，使用 `--tag design` 查询并核对目标模块的适用约束。

## 工作流程

### Step 1：补齐影响方案的信息

从请求、上游产物与对话提取问题、主要用户、关键约束和新建或扩展范围。信息足够时不提问；一次问清影响方案且相互独立的缺项，答案明确后再处理依赖项。其余写明假设后继续。

涉及项目术语时先按 `project-knowledge` §3.4 读共享模型。遇到新增定义、歧义或模型变化，加载 `bp-domain-modeling`，按「讨论中的沉淀检查」核对定义与记录状态，遵守建模和写入授权规则。

### Step 2：调研已有系统

新系统跳过代码调研。扩展已有系统时，查相关长期 Specs、历史 Change 和 Issues；仅在接线且需要通用方法时查公共库 `domains/`。自行用代码、Schema、配置、测试或运行证据核实模块、接口、依赖和技术约束；有冲突列出双方证据与不确定性。向用户简报调研结论。

扩展现有流程时，若直接改法会重复业务判断，比较先整理现有结构再实现的方案。说明哪部分必须一起变化、哪部分应独立保留。

### Step 3：同时提出方案与任务概要

直接推荐一个具体方案：整体思路、组件职责、适用的接口与数据流、关键选择及放弃备选的理由、风险、部署与监控、验收标准。

涉及模块职责、接口变更或重构时，加载 `bp-component-design` 和它的 `reference/deep-modules.md`，在方案中写明行为归属、验证接口、替换依赖和测试保护，不单独审批测试接点。

按可独立演示或验证的最小行为拆分任务概要，优先让一条路径从入口跑到结果，而非逐层铺开。列出任务、真正阻塞它的依赖、主要产物与验证方式；遵守 Step 7 指南的拆分约束。涉及前端时一并列出实现、测试和最终浏览器验证任务。

### Step 4：合并确认

请用户同时确认方案和任务范围。方向变化回到 Step 3；细节调整同步更新两者。明确批准后才进入 Step 5，不再单独审批 `tasks.md`。后续调研或 UI 设计实质改变范围时回到本步重新确认，不沿用旧批准。

### Step 5：写入 Quick Draft

复用已确认的快速设计 Change。新建时按批准目标生成唯一的小写 kebab-case 名称，含义不清先确认。运行 `python3 <agent-config-dir>/scripts/suggest_ticket_number.py openspec/changes/archive`，展示推荐值并等待用户确认纯数字工单号。

按 [Quick Draft 模板](reference/quick-proposal-template.md) 将已确认内容写入 `openspec/changes/<ticket>-<change-name>/proposal.md`，告知路径。旧 `docs/design-docs/` 仅迁移时读取。保留 `Quick Draft` 状态，写明「问题」「目标」「整体方案」「验收标准」及知识影响，省略空的可选章节。按 [审核视图与篇幅](../workflow-system-design/SKILL.md#审核视图与篇幅) 写，全文目标约 1 页：先图后表；成批的调研证据不写进 Draft，关键现状结论可附单个 `file:line`。

涉及重要取舍时，写入前加载 `bp-domain-modeling`，按「讨论中的沉淀检查」把决定、理由、备选和后果写入「关键权衡」，不另建 `design.md`。长期知识按 `project-knowledge` 授权与晋升。

### Step 6：检查前端分支

涉及前端 UI（新页面、组件、用户操作路径或 `.tsx` 产物）时，先调用 `workflow-frontend-design` 定方向，再用 `bp-frontend-layout` 搭骨架，完成 `ui-spec.md` 后才拆任务。否则直接进入 Step 7。

### Step 7：生成任务

按 [任务规划指南](../workflow-code-generation/reference/task_planning_guide.md) 在同目录生成 `tasks.md`。新项目跳过指南的代码调研，已有系统复用 Step 2 结果。核对任务与获批概要一致，生成了 `ui-spec.md` 就必须包含实现、测试和最终浏览器验证任务。范围未变直接进入 Step 8。

### Step 8：交接编码

立即加载 `workflow-code-generation`，从步骤 1 路由，按步骤 1.5 仅在用户明确要求时启用 Verify，再核对已有 `proposal.md` 和 `tasks.md` 并进入步骤 4。范围未变不重复审批，不得跳过前置检查直接编码。
