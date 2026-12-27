---
name: workflow-code-review
description: 代码审查。用户要求审查变更或开发流程进入 Review 时调用；按风险选择综合审查或五维审查，完成定向复审并输出报告。
---

> 输出一行：`Using workflow-code-review`

# 代码审查

## 审核 Scope

先固定审查对象和比较基点，再派发同一份 diff。按指定文件、规格、Task 或提交确定范围；未指定时检查暂存区或工作区（`git diff --cached` 或 `git diff HEAD`），另核对未跟踪文件。范围不清先澄清；基点无效或请求的 diff 为空时说明原因，不作通过结论。

- `scope: task`：Production 单个 Task，按任务声明使用 `standard` 或 `strict`。
- `scope: integration`：无 Run 的完整交付 diff。Tooling Native Delivery 默认 `standard`，任务声明 `strict` 时用 `strict`；Fast-Path 兼容别名用 `lightweight`。Production 仍按其生命周期选择 `strict`。
- `scope: run`：显式启用的完整 Runtime Run，审查全部变更，固定 `strict`，绑定真实 Run Context。

每个 Scope 只首审一次。不同 Task 和最终集成分别审查；同一范围修复走下方「复审模式」。上游改变范围时保留原报告，为新主体（新 `subject_id`）另审。

各档审核均检查本次新增的分支和抽象。沿调用链核实同一决策是否被重复实现、独立规则是否被开关强行捆绑。仅在能指出具体受影响路径、维护或行为后果和可行改法时报告。

## Review 档位

在上述约束内按 `review_profile: lightweight|standard|strict` 派发。未指定时按风险选档，不确定用 `standard`。发现高风险线索先核实，命中即升 `strict` 重审，不以低档放行。

| 档位 | 范围 | 审查、裁决与报告 |
| --- | --- | --- |
| `lightweight` | 低风险局部改动或不改变接口、契约、控制流、模块交互的跨文件机械改动；不碰数据、权限、并发、安全或性能关键路径 | `comprehensive-reviewer` 一次综合审查并出报告 |
| `standard` | 普通功能、Bug 修复或风险可控的跨模块行为、契约、交互变化 | 同上，覆盖跨模块路径 |
| `strict` | 生产关键路径、安全、权限、数据迁移、并发、分布式、性能敏感、公共 API 或大范围重构 | 五维 Reviewer 提问题，未参与实现的独立 Judge 裁决并出报告 |

严格档五维：性能 `performance-reviewer`、健壮性 `robustness-reviewer`、工程规范 `standards-reviewer`、契约与信任链 `magical-prompt-reviewer`、需求与设计 `spec-compliance-reviewer`。涉及提示词、外部工具或权限边界时不可漏审契约与信任链。

## 复审模式（re-review）

传入 `mode: re-review`（兼容 `rereview: true`）、上一轮报告（裁决明细与正式问题）和修复 diff。首审第 0 轮，复审逐轮加 1。

- 只派原问题所属维度的 Reviewer，每维一人。逐条给出「已修复、未修复或部分修复」及依据；新问题仅限修复 diff。机器或前端验证引起的修复若无保留问题，按当前档位仅审修复 diff；无上轮报告时从第 1 轮起。
- 沿用下方流程，知识与 Overlay 仅覆盖原问题及修复 diff。正式问题只列未解决项与新增项；新问题续编 `F-{seq}`，如 `#### P1-2（新增）: ...`。

## 工作流

### 准备共同依据

- 加载 [project-knowledge](../project-knowledge/SKILL.md)，按 §3.1～§3.2 从 `openspec/index.md` 定向查长期业务规则、共享契约、模块约束与 Issues。编排方与 Reviewer 均按 §3.5 返回知识读取与采用回执。
- 从 `openspec/changes/` 取相关 proposal、design、Delta、tasks，提炼规格与验收项。附调用方、被调方与接口定义。规范与需求分开核对：分别引用成文规则和原始要求，区分遗漏、实现偏差与未要求的行为。
- 编排方按文件范围核对全局、项目和子目录的适用规则，结合用户本次要求与已校验的 Overlay，向 Reviewer、Critic 和 Judge 传同一份 [评审依据](reference/reviewer-prompts.md#评审依据)，省略凭据和无关偏好。必需依据缺失或冲突未解时报告阻塞，不凭通用偏好裁决。
- 按文件和目录选 `{skill_list}`；架构边界或模块划分加入 `bp-architecture-design`，组件接口或数据模型加入 `bp-component-design`。
- 按 [Overlay 规范发现](../workflow-code-generation/reference/execution-setup.md#overlay-规范发现) 从当前 Skill 真实路径定位受信根，使用 `--tag review` 查询。失败则报告，不加载、不声称完成补充审查。成功后，对当前客户端 `skills[].files` 匹配后缀的候选先读 `name`、`description`；仅加载适用的审核依据（规范、最佳实践或领域约束），跳过纯操作技能。描述不明则记原因并继续核心审核。
- 将适用 Overlay 加入 `{skill_list}`，把来源、条目及文件范围传给对应 Reviewer、Critic 和裁决方。引用时同时给出条目与代码证据。不得自动执行命令或覆盖流程、档位、严重度、独立性及通过门槛。

### 派发与汇总

在 Codex 中，首审和复审的 Reviewer、Critic、Judge 一律按 [Codex 只读派发](reference/codex-readonly.md) 各自运行独立进程，主会话保存报告。

按 [Reviewer 提示模板](reference/reviewer-prompts.md#reviewer-提示模板) 并行派发。调用方可用 `skip_reviewers: [name]`、`extra_reviewers: [name]` 调整，但不得跳过必需角色。编排方不得自行提出问题；收齐全部结果后才汇总。

只合并同一根因的重复问题，保留最高严重度与各维度证据，统一编号 `F-{seq}`。有候选问题立即展示 [Reviewer 意见汇总](reference/reviewer-prompts.md#reviewer-意见汇总)；无问题且无待核实升档线索，直接由本档裁决方出具报告。

### 验证与裁决

`strict` 首审有候选问题或复审新增 P0/P1 时，按 [Critic 提示与结果](reference/reviewer-prompts.md#critic-提示与结果) 调用 `review-critic`，收到结果立即展示再裁决。其余情况不调用。

严格档 Judge 逐条查调用链、数据流、规格意图、注释与版本历史，交叉核对 Reviewer 证据和 Critic 反证。裁决引用代码位置、规格条目或上下文事实：成立则 keep 并定级，反证成立或证据不足则 drop，值得提醒的非正式意见记为不分级的 follow-up note。

保留任一 P0/P1 即 `NEEDS_CHANGES`，由实现者修复后复审；第 10 轮复审仍未通过，标「需人工」并终止。否则 `PASS`；P2 和 follow-up note 记入报告，交用户决定，不触发循环。

### 生成报告

按 [审查报告格式](reference/report-format.md) 从同一裁决同时生成 Markdown 和 JSON，保留标题、轮次、「（新增）」标记与机器字段，核对结论、P0/P1 数量和轮次一致。编排方与实现者只能原样保存完整 JSON，不得手写、补写或改写。

集成交付无 Run 的 strict 写成 `scope: integration` 的 v2 报告（独立 Judge 与三项独立性声明，不因此要求 Run），不构成降级；Runtime 用绑定 Run Context 的 Envelope。
