# 系统级架构探索调研

## 1. 本框架现状

- `skills/workflow-system-design/SKILL.md:14-22`：已有需求前置、知识读取、Overlay 与真实入口验证计划。
- `skills/workflow-system-design/SKILL.md:43-50`（改动前）：已有批准、深模块检查、高风险设计评审；架构方法仅为按需参考。
- `skills/bp-architecture-design/SKILL.md:18-62`（改动前）：覆盖目标、非功能约束、数据所有权、一致性与总体检查，尚未规定系统候选和实验步骤。
- `skills/bp-component-design/reference/deep-modules.md:45-51`：已有高代价且方向不明的接口候选探索，普通小改不触发。
- `commands/prototype.md:1`：仅允许用户手动调用，不得自动接入流程。
- `skills/workflow-design-review/SKILL.md` 与 `reference/standards/feature-spec.md`：设计评审不仅检查可运行问题，还检查备选、风险和文档独立可读性；不以 interrogate 替换。
- `skills/workflow-code-generation/SKILL.md:3`：仅修改 Markdown 等非代码文件时不调用编码流程。

## 2. 外部方法取舍

- pstack `architect/SKILL.md:9-11` 同样关注类型、签名和模块边界，不是完整的系统架构方法论。
- `arena/SKILL.md:13-18,32-44`：借鉴共同约束、先定判据、选择基底、保持整体一致及合成后验证；不移植模型配置和强制人数。
- `figure-it-out/SKILL.md:19-42`：借鉴可证伪目标、风险未知项优先、假设与实际测量；不移植默认自主执行授权。
- `poteto-mode/playbooks/prototype.md:7-12`：借鉴针对决策的最小隔离实验，不自动调用本框架手动原型入口。
- Matt `codebase-design/SKILL.md`、`DEEPENING.md`、`DESIGN-IT-TWICE.md`：模块深化已有适配，继续复用；不机械删除旧测试或新建平行术语、ADR 体系。

上述外部路径相对 `.learn-by-gpt/pstack/zh-CN/skills/` 与 `.learn-by-gpt/mattpocock-skills/zh-CN/skills/engineering/`；读取的是本地资料，不代表核验了上游最新版本或实际执行效果。

### 2.1 对照原始 Skill 的补充吸收

用户确认后，对照 `.learn-by-gpt/pstack/source/pstack/skills/` 下的英文原始 Skill，补齐首轮遗漏的机制：

| pstack 原文 | 首轮状态 | 本轮落点 |
| --- | --- | --- |
| `arena/SKILL.md:16`：评分标准是挑选依据，候选只看到任务本身 | 相反：候选共享比较标准 | 探索参考 §3：标准由主会话持有，候选不拿到 |
| `arena/SKILL.md:22`：候选附理由，写明考虑并放弃的方案 | 未要求 | 探索参考 §3：候选附放弃做法及原因 |
| `arena/SKILL.md:28,32`：独立评判者逐条打分；结论不一致说明有偏差或标准有歧义 | 主会话既界定又挑选 | 探索参考 §3：子 Agent 产出候选时另派全新上下文的只读评判者；不移植跨厂商要求 |
| `arena/SKILL.md:34`：选最易扩展且不破坏不变量的基础方案，打平取边界更清晰或 API 更小者 | 无选择标准 | 探索参考 §3 |
| `architect/SKILL.md:9`：同一任务只有一种做法 | 已有唯一权威来源与调用方负担，缺此条 | 探索参考 §2 |
| `architect/SKILL.md:9`：变通反复出现时重新设计，不继续打补丁 | 仅覆盖设计阶段 | `workflow-code-generation/SKILL.md` 步骤 1 与下放执行指南 Phase 1 |

不吸收的部分：跨厂商评判与模型 slug 配置依赖宿主；`interrogate` 的「复现不了就丢弃」已按审查证据分级吸收，设计问题仍不因无法运行而丢弃；`swarm` 的缺口与重派规则属于并行执行和审查侧，不在本 Change 范围。

## 3. 方案与授权

推荐扩展现有架构方法与系统设计入口，新增一份按需参考，小改设计模板；保留 Quick、深模块、设计评审和手动原型入口。用户在本轮调研报告后要求「处理吧」，并确认 Change 编号及名称。

公共库 `E:/work/shared-knowledge-base/domains/backend-system-design/methodology.md` 为 `provisional`，只适用于中小型后端；仅参考分层推导思路，不将默认技术栈、时间盒或容量阈值推广到大型系统。

## 4. 验证边界

现有设计模板评测 `openspec/specs/backend/engineering/tech/design-template-ab-eval.md` 指出，同臂波动与规则叠加会影响结论。本次采用结构回归与单轮、同请求的独立受控讨论对照；不据此推断普遍效率或正确性提升，不将文本路由检查当成真实系统验证。
