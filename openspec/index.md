# Agentic Engineering Framework 项目知识索引

本目录是当前项目的知识入口。知识仅用于辅助理解；当前实现必须以代码、Schema、配置、测试和运行证据核实，冲突必须显式报告。

## 项目概述

Agentic Engineering Framework 以一个 Shared Core 支撑两个独立生命周期：Production 与 Tooling 共用统一的 `workflow-*` 入口与状态机，差异由治理守卫承载。Commands 是用户入口，Skills 保存执行策略，Agents 负责语义审查，确定性脚本负责安装、状态、门禁、校验和 Telemetry。

## 导航

- [长期 Specs](specs/)
- [机器可验证的 Agent 运行协议](specs/backend/engineering/tech/machine-verifiable-agent-runtime/spec.md)
- [已验证 Issues](issues/)
- [历史 Changes](changes/archive/)

## 近期变更

- [2063：系统级架构探索与关键假设验证](changes/2063-architecture-exploration/proposal.md)（系统定形与模块深化分层，按需比较候选并验证决定性假设；保留既有批准、评审及手动原型边界）

- [2062：Overlay 阶段 tag 与本地产物覆盖预检](changes/archive/2062-2026-12-27-overlay-skill-tags/proposal.md)（按 tag 筛选规范、旧清单迁移与卸载兼容；精确维护本项目 `.artifacts` 排除、限制诊断和实现前预检）

- [2060：SVN 本地验证与本地目录排除](changes/archive/2060-2026-10-31-svn-local-verification/proposal.md)（本地工作副本取证、未版本化工具目录剪枝、配置冻结及未绑定规格拒绝放行；实现和知识已同步）

- [2059：共享条目退役语义与定位链补全](changes/archive/2059-2026-10-26-knowledge-retirement-contracts/proposal.md)（§7.3 退役标记替代物理删除、`business/index.md` 职责与分节-目录映射登记；已实施、Review 通过并同步长期方案）

- [2054：变更调研结论落盘与实现参考传递](changes/2054-research-note-persistence/proposal.md)（调研落盘 `research.md`、任务级「实现参考」字段与编码入口通读接线；进行中）

- [2054：深模块、测试接点与只读架构改善](changes/archive/2054-2026-10-25-deep-module-architecture/proposal.md)（方法、设计／测试接线与存量调查入口；完整测试及安装生命周期已复验）

- [2052：以远程 main 为基线整合评测与 Runtime 修复](changes/archive/2052-2026-10-25-main-integration/proposal.md)（Native v2 与显式 Runtime、嵌套目录边界、跨平台验证及证据限制）

- [2048：简化默认执行流程，收窄 Runtime 使用范围](changes/archive/2048-2026-10-05-native-first-runtime-simplification/proposal.md) · [设计与实施阶段](changes/archive/2048-2026-10-05-native-first-runtime-simplification/design.md)（已实施并归档：默认 Native、显式 Runtime、纯 SVN 串行交付与 v2 证据链）

## 任务路由

- 系统架构探索、深模块、测试接点与只读存量架构改善：[`architecture-improvement`](specs/backend/engineering/tech/architecture-improvement.md)

- 双 Profile、Shared Core 和整体架构：[`framework-unification.md`](specs/backend/engineering/tech/framework-unification.md)
- Tooling DAG、状态与恢复：[`workflow-control`](specs/backend/framework/workflow-control/overview.md)
- Production 阶段门、Review 与 Verification：[`quality-gates`](specs/backend/framework/quality-gates/overview.md)
- 项目知识、迁移和公共知识边界：[`knowledge-management`](specs/backend/framework/knowledge-management/overview.md)；[项目知识驱动验证](specs/backend/engineering/tech/knowledge-management.md#57-项目知识驱动验证)（判据、验证地图和复跑边界）。
- 安装、Manifest 与 Registry：[`install-agentic-framework`](specs/backend/framework/install-agentic-framework/overview.md)
- 会话指标与质量收敛分析：[`session-telemetry`](specs/backend/framework/session-telemetry/overview.md)
- Run Envelope、证据链、恢复与 Trust Model：[`machine-verifiable-agent-runtime`](specs/backend/engineering/tech/machine-verifiable-agent-runtime/spec.md)

## 读取规则

- 先按任务类型定位相关条目，不默认扫描整个目录。
- 当前框架合同优先读取 `specs/backend/engineering/tech/`。
- 查询具体实现入口时读取 `specs/backend/framework/` 下的对应模块，再回到其 `source_paths` 核实。
- 历史 Change 只保存当时证据，不代表当前状态。

## 外部参考

- 知识库三篇实践文章的内容分类、操作流程、治理注意点与框架借鉴候选（归档导航已试点，严格验收未通过，其余候选未实施）：[`external-reference-knowledge-base-practices.md`](specs/backend/engineering/tech/external-reference-knowledge-base-practices.md)
- 同类框架对比、近两个月模型与平台动态、项目证据缺口及候选路线（2026-10-25 快照）：[`external-reference-agentic-landscape-2026-10.md`](specs/backend/engineering/tech/external-reference-agentic-landscape-2026-10.md)。快照中关于严格审查、并行或恢复自动启用 Runtime 的描述已不适用；当前以[执行路由](../skills/workflow-code-generation/scripts/workflow_control.py)的 `select_execution_route` 为准。
- 多 Agent 协作样例（AWS sample-codex-agent-team）协议设计逐文件解读、维度级对比与补强点候选：[`external-reference-sample-codex-agent-team.md`](specs/backend/engineering/tech/external-reference-sample-codex-agent-team.md)
- HarnessX Agent Harness Foundry 的组合模型、轨迹驱动演化、模型共演化、证据边界及适配候选：[`external-reference-harnessx.md`](specs/backend/engineering/tech/external-reference-harnessx.md)
- Alibaba skill-up 的 Skill 评测、with/without 基线、对话式演进、与 HarnessX 的分层对比及试点候选：[`external-reference-skill-up.md`](specs/backend/engineering/tech/external-reference-skill-up.md)
- Matt Pocock Skills 的工程理念、使用方式、访谈来源与框架适配候选：[`external-reference-mattpocock-skills.md`](specs/backend/engineering/tech/external-reference-mattpocock-skills.md)

- Comet 流程编排状态机（rpamis/comet）的双工作流、源码核验机制、三层扩展模型、与本框架 27 skills 的迁移对照及共存策略：[`external-reference-comet.md`](specs/backend/engineering/tech/external-reference-comet.md)
- Tencent LoopForge 的平台版与 Local 版、SOP 与角色 Skill 下发机制、与本框架的对照、接入可行性及不采用结论（2026-11-15）：[`external-reference-loopforge.md`](specs/backend/engineering/tech/external-reference-loopforge.md)
- pstack（Cursor 插件技能包）的证据优先审查、验证技能生成、委派纪律、文章说法核对，以及已吸收的 5 项与不采用项（2026-11-22）：[`external-reference-pstack.md`](specs/backend/engineering/tech/external-reference-pstack.md)

- Agent 实验评测与 Review 首例（含四个经典 Bug 的普通组、standard 与 strict 实评）：[agent-evaluation](specs/backend/engineering/tech/agent-evaluation.md)
- Review 效果评测方法：[SWR-Bench 与 SWE-PRBench](specs/backend/engineering/tech/external-reference-review-evaluation-methods.md)
- design.md 模板 A/B 评测：改动清单结构验证、G 规则采纳、H/I 反噬结论与单臂方差教训：[design-template-ab-eval](specs/backend/engineering/tech/design-template-ab-eval.md)
