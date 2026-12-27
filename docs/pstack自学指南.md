# pstack 自学指南：入口、剧本、技能与工程原理

## 0. 本文怎么学

**核心是 pstack 本身，不是「39 项技巧」的再整理。**本文先讲怎么使用、为什么这样工作，再逐项列出本地版本的全部 22 个剧本、58 个技能（其中含 24 个原则技能），最后给出练习路线。每个条目都有原文入口，可以逐项慢慢读，不必一次记住。

来源是本地保存的 pstack 译文，固定提交为 `792440e8a560a4a3f63748cdee70491ecd412982`，版本依据见[技能导航](../.learn-by-gpt/pstack/skills-index.md)。这是一份教学导读，不是逐字翻译，也不声称覆盖未来版本。下面的原理归纳、练习与中文剧本释义属于教学整理，实际执行细节以链接的原文为准。

建议顺序：先读第 1～3 章，再从第 4 章挑真实任务的剧本；第 5 章是完整技能目录，按需阅读；最后学习委派和自动化。安装不是学习原理的前提。

## 1. pstack 是怎样组织工作的

### 1.1 四个组成部分

| 组成 | 职责 | 不要混淆 |
| --- | --- | --- |
| `poteto-mode` | 接收目标，匹配剧本，主导规划、委派、验证和报告 | 不是让用户手工安排全部技能 |
| Playbooks（剧本） | 为修 Bug、开发功能、性能优化等任务规定执行路径 | 剧本不是独立的斜杠技能 |
| Skills（技能） | 提供架构、调查、验证、写作等专项方法 | 不要求每个任务全部使用 |
| Principles（原则） | 在特定决策情境下指导取舍 | 原则技能已计入 58 个技能，不是额外的 24 个 |

```text
目标、完成检查、真实约束
            ↓
      poteto-mode 选剧本
            ↓
   主会话规划与判断，按需委派
            ↓
   调用专项技能，应用相关原则
            ↓
      实际验证、取证、报告
```

原文：[poteto-mode](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/SKILL.md)、[官方译文导览](../.learn-by-gpt/pstack/zh-CN/docs/guide/README.md)。

### 1.2 它并不是「没有规则」

`poteto-mode` 有不可协商项、技能触发条件、模型配置和委派规则，并要求匹配剧本后把步骤写入待办清单。学习重点不是「规则越少越好」，而是看它怎样划分入口、按情境读细则，并用工具取得证据。

它也不是把所有技术决定交给用户：可逆选择倾向于自行推进；不可逆操作有停止条件。实际使用时，宿主的安全规则、你的授权和项目约束仍优先，不能把 pstack 的自主性描述当成无限权限。

## 2. 第一次怎样使用

### 2.1 先确认宿主与安装条件

本地[安装指南](../.learn-by-gpt/pstack/zh-CN/docs/guide/01-setup.md)介绍了 Cursor 和 Claude Code 的安装方式与模型设置；命令前缀随宿主不同。这里只学习保存版本，不把旧安装命令当作当前有效承诺。正式安装前应核对宿主版本、插件来源、外部依赖、模型可用性、权限和费用。

本文中的 `/poteto-mode` 等表示 pstack 原生入口，不表示当前 Codex 已安装并能直接调用。不要照抄原文里的模型标识到不同宿主。

### 2.2 不知道入口时先问 poteto-help

`poteto-help` 用于选择技能、剧本和提示词，它本身不开始执行实际任务。先学会问路，再决定是否启动消耗 Token 的执行。

原文：[poteto-help](../.learn-by-gpt/pstack/zh-CN/skills/poteto-help/SKILL.md)。

### 2.3 给目标，不必编排整个流程

一个任务说明可以有五项，每项一句：目标、完成检查、证据、已知信息、真实约束。不必每次都写满。

```text
/poteto-mode
CSV 导出漏掉最后一行。夹具有 100 条已知记录。
先复现，再修复。导出内容应逐条一致，不改公开接口。
给我同一检查在修复前后失败、通过的输出。
```

方案已确定时可以指定；方案只是猜测时，要标明可质疑。关于原因的直觉应与已观察到的事实分开，避免过早缩窄调查方向。

原文：[路由与提示词指南](../.learn-by-gpt/pstack/zh-CN/docs/guide/02-poteto-mode.md)。

## 3. 先学会的六个基本动作

### 3.1 对齐理解

先区分目标、约束、方案与假设。可以调用 `in-your-own-words`，也可以直接要求复述。示例：「目标是减少浪费，动态分配只是候选方案，先不要改代码。」

### 3.2 读懂现状与原因

`how` 研究当前机制与归属，`why` 调查设计理由和历史，`recall` 恢复近期工作上下文，`teach` 帮你理解。不要把现有实现直接当作正确需求，也不要为历史选择编造理由。

### 3.3 设计实验，而不是只讲合理故事

在 Bug fix 中先复现，列出有依据的候选原因，再用能区分它们的运行时检查排除。一次没出现不证明偶发问题消失；多个原因可能同时存在。

### 3.4 固定契约，再选择实现

跨函数边界的变更在本版本中触发 `architect`。它关注类型、签名和模块形状，不等于每次必须生成长设计文档。原型用于验证不确定性，`arena` 用于比较多个候选，`swarm` 用于划分并发工作。

### 3.5 证明结果，也证明检查有用

旧代码应因目标问题失败，修复后用相同检查通过；环境故障不能冒充复现。测试应抓住行为错误，同时允许不改变契约的内部重构。真实流程的问题，要回到相应入口验证。

### 3.6 从重复错误改造环境

`correct` 倾向先用结构消除错误，再用类型、lint 和行为测试阻止复发，最后才写需要判断的文档规则。新增检查必须能抓住真实历史错误；这不是要求为每次失误大规模重构。

以上六点的原文入口均在第 5 章。它们是学习顺序，不是新增的强制工作流。

## 4. 全部 22 个作业剧本

剧本由 `poteto-mode` 按任务选择。下面中文名称与学习问题是导读，不代表单独存在同名命令。先读适用剧本，不必按表依次执行。

| 剧本 | 学什么、什么时候读 | 原文 |
| --- | --- | --- |
| `investigation` | 只读调查：先理解现状并取证，区分调查与改代码。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/investigation.md) |
| `bug-fix` | 修复缺陷：复现、排除假设、修根因、在相同入口复验。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/bug-fix.md) |
| `perf-issue` | 性能问题：学习先测量瓶颈，再评估修复收益。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/perf-issue.md) |
| `hillclimb` | 指标爬坡：围绕明确目标迭代实验，记录结果与停止条件。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/hillclimb.md) |
| `runtime-forensics` | 运行时取证：学习如何从实际运行状态缩小问题范围。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/runtime-forensics.md) |
| `trace-forensics` | 追踪取证：围绕已捕获的 trace 分析证据。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/trace-forensics.md) |
| `feature` | 新增功能：设计形状、委派实现、验证用户可观察行为。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/feature.md) |
| `refactoring` | 重构：先固定行为，再逐步调整结构，验证等价性。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/refactoring.md) |
| `prototype` | 原型：用有限成本实验裁决技术不确定性。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/prototype.md) |
| `visual-parity` | 视觉一致：按目标界面对照实现，而非只凭描述判断。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/visual-parity.md) |
| `authoring-a-skill` | 编写技能：把可重复的方法整理成可执行的能力。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/authoring-a-skill.md) |
| `eval` | 评测：学习怎样用可核对的任务与结果评价候选。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/eval.md) |
| `babysit` | 看护 PR：处理检查与反馈，推进到可交付状态。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/babysit.md) |
| `shipping` | 交付：学习满足条件后的 PR 栈落地路径与风险边界。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/shipping.md) |
| `autonomous-run` | 自主运行：明确目标、权限、证据与交接约定。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/autonomous-run.md) |
| `autopilot-full` | 完整自动驾驶：学习较大范围 PR 队列自动推进的约束。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/autopilot-full.md) |
| `autopilot-stack` | 栈自动驾驶：学习围绕 PR 栈组织推进与检查。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/autopilot-stack.md) |
| `session-pickup` | 会话接手：从实际状态恢复工作，不盲信旧摘要。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/session-pickup.md) |
| `pause-safely` | 安全暂停：保留可恢复状态、证据与下一步。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/pause-safely.md) |
| `multi-phase-plan` | 多阶段计划：组织依赖、阶段边界与可验证的推进。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/multi-phase-plan.md) |
| `worktree-cleanup` | 工作树清理：识别保留内容与风险，不能把未跟踪当垃圾。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/worktree-cleanup.md) |
| `opening-a-pr` | 创建 PR：组织聚焦的改动说明、范围与验证证据。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/playbooks/opening-a-pr.md) |

### 4.1 推荐先完整走读的三个剧本

- **Bug fix：**观察同一个问题如何经历复现、候选假设、修复和复验。关键不在提交多少代码，而在证据是否支持根因。
- **Feature：**观察主会话怎样掌握设计、规划和验证，怎样把实现委派出去，而不是一派了之。
- **Refactoring：**观察它怎样先固定行为、分小步改结构，并把新功能或新 Bug 拆出去，避免混淆目标。

这三个剧本的流程不能互换：修复是纠正行为，功能开发是增加行为，重构是保持行为。

## 5. 全部 58 个技能逐项学习

下面按本地技能导航的分组列全，每行是一个学习点，并提供完整技能文件。说明取自本地导航；它有的写用途、有的只写触发条件，所以深入学习应打开原文，检查输入、步骤、证据与停止条件。不要只从名字猜能力。

对于每一项，给自己回答四问：它解决什么问题？何时值得用？要提供什么输入？什么证据算完成？


### 5.1 总入口

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `poteto-mode` | poteto 的 Agent 风格：简洁而详尽的回复、审慎使用子 Agent、去除 slop（AI 劣质产出）痕迹的文字、简单的代码，以及经过验证的工作。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/SKILL.md) |

### 5.2 原则

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `principle-attack-the-premise` | 当两个或更多共享同一前提的修复在同一道门禁上失败时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-attack-the-premise/SKILL.md) |
| `principle-boundary-discipline` | 在接入校验、错误处理或框架适配器时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-boundary-discipline/SKILL.md) |
| `principle-build-the-lever` | 适用于任何非平凡的工作，不只是批量工作：编辑、迁移、分析、检查。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-build-the-lever/SKILL.md) |
| `principle-encode-lessons-in-structure` | 当你发现自己第二次写下同一条指令，或注意到反复出现的纠正时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-encode-lessons-in-structure/SKILL.md) |
| `principle-exhaust-the-design-space` | 面对代码库中没有先例的全新 UI 交互或架构决策时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-exhaust-the-design-space/SKILL.md) |
| `principle-experience-first` | 在出现产品、UX 或功能范围的取舍时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-experience-first/SKILL.md) |
| `principle-explain-the-number` | 在你测量之前，以及在你信任、报告或依据一个测得的数字行动之前使用：加速比、回退、吞吐量、延迟或评测结果。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-explain-the-number/SKILL.md) |
| `principle-fix-root-causes` | 调试时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-fix-root-causes/SKILL.md) |
| `principle-foundational-thinking` | 在写逻辑之前使用：选择核心类型和数据结构、安排脚手架与功能工作的先后、思考并发的参与者共享什么。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-foundational-thinking/SKILL.md) |
| `principle-guard-the-context-window` | 在上下文逐渐被填满时使用：大段输出、长文件、重复读取、扇出规划。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-guard-the-context-window/SKILL.md) |
| `principle-laziness-protocol` | 在重构、评估 diff 大小，或想要添加抽象、分层或信号传递时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-laziness-protocol/SKILL.md) |
| `principle-make-operations-idempotent` | 在设计会在崩溃、重启和重试中运行的命令、生命周期步骤或处理循环时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-make-operations-idempotent/SKILL.md) |
| `principle-migrate-callers-then-delete-legacy-apis` | 在引入新的内部 API 而旧调用方仍然存在时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-migrate-callers-then-delete-legacy-apis/SKILL.md) |
| `principle-minimize-reader-load` | 在评审或调整难以追踪的代码时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-minimize-reader-load/SKILL.md) |
| `principle-model-the-domain` | 在编写有状态的逻辑，或代码分支很多、或在多个文件里重复同一种形状假设时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-model-the-domain/SKILL.md) |
| `principle-never-block-on-the-human` | 在可逆的工作上，想问「我该做 X 吗？」时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-never-block-on-the-human/SKILL.md) |
| `principle-outcome-oriented-execution` | 在有明确阶段边界的计划性重写和迁移中使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-outcome-oriented-execution/SKILL.md) |
| `principle-prove-it-works` | 在完成任务之后、宣布完成之前使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-prove-it-works/SKILL.md) |
| `principle-redesign-from-first-principles` | 在把新需求整合进现有设计时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-redesign-from-first-principles/SKILL.md) |
| `principle-separate-before-serializing-shared-state` | 当并发的参与者可能写入同一个文件、分支、键或状态对象时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-separate-before-serializing-shared-state/SKILL.md) |
| `principle-sequence-verifiable-units` | 适用于多步骤工作（批量扫荡、迁移、一连串相似的编辑），以及你如何堆叠提交和 PR。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-sequence-verifiable-units/SKILL.md) |
| `principle-subtract-before-you-add` | 在安排新增、重构或重写的先后顺序时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-subtract-before-you-add/SKILL.md) |
| `principle-test-behavior-not-implementation` | 在编写、修改或保留测试时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-test-behavior-not-implementation/SKILL.md) |
| `principle-type-system-discipline` | 在设计类型、评审函数签名，或用任何静态类型语言写代码时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/principle-type-system-discipline/SKILL.md) |

### 5.3 验证

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `benchmark-checklist` | 在汇报或依据某个性能测量结果行动之前，先审查它（限制因素、调优、极限、错误、可重复性、相关性，以及工作是否真的发生了）。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/benchmark-checklist/SKILL.md) |
| `blast-radius` | 在改动交付之前，找出它可能在别处弄坏什么，范围超出 diff 本身，并且通过运行真实代码而不是写文字说明，来证明它之所以安全的那个关键事实。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/blast-radius/SKILL.md) |
| `create-formal-verification-skill` | 生成一个项目本地技能，对 bug 代价最高而测试最难覆盖的代码做形式化验证，适用于任何语言，使用合适的验证工具。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/create-formal-verification-skill/SKILL.md) |
| `create-verification-skill` | 生成一个项目本地的验证技能，像用户一样驱动你的应用，适用于任何语言、框架或平台。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/create-verification-skill/SKILL.md) |
| `maintain-formal-verification-skill` | 在代码变化之后，让项目的形式化验证重新与代码对齐：找出触及被验证代码的提交，更新模型、工具或性质以描述代码现在的样子，重新运行，并说明每个失败是验证的漂移还是代码中的 bug。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/maintain-formal-verification-skill/SKILL.md) |
| `maintain-verification-skill` | 定期运行的一轮维护，让项目的验证技能和功能地图保持准确：每个功能一个并行的源码阅读者，一个实时会话驱动所有功能，最多一个包含已证明修正的 PR。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/maintain-verification-skill/SKILL.md) |
| `statechart` | 检查在状态之间迁移的系统（如产品流程、协议或服务）的 TLA+ 模型，并把它画成 Mermaid 状态图。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/statechart/SKILL.md) |
| `tdd` | 仅在用户明确要求 TDD、失败测试或回归测试时使用，或当该 bug 有明显且低成本的本地测试目标时使用。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/tdd/SKILL.md) |

### 5.4 编排与审查

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `architect` | 在写代码之前先勾勒类型、签名和模块结构，并在实现填充的过程中持续参与。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/architect/SKILL.md) |
| `arena` | 对同一任务并行派出 N 个候选，选定一个作为基底，再把落选候选中最强的部分嫁接进去。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/arena/SKILL.md) |
| `figure-it-out` | 在没有更窄的剧本适用时，设计一份可审计的剧本：大型迁移、雄心勃勃的多部分改动，或者人离开之后再来评审的工作。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/figure-it-out/SKILL.md) |
| `interrogate` | 用于「interrogate」「adversarial review」「multi-model review」「challenge this」「stress test this code」「find blind spots」或「tear this apart」。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/interrogate/SKILL.md) |
| `no-comments` | 派生 Comment Sicko，修复被接受的发现，并为声称的约束提供编码化方案。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/no-comments/SKILL.md) |
| `show-me-your-work` | 为长时间运行或无人值守的工作保留一份可评审的决策记录：一个 TSV 日志，每个决策一行（做了什么、为什么、证据、结果）。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/show-me-your-work/SKILL.md) |
| `swarm` | 扇出 N 个并行 worker，收齐它们，并返回一份报告。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/swarm/SKILL.md) |

### 5.5 理解与沟通

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `bro` | 用通俗的人话重述你上一条消息，不带行话。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/bro/SKILL.md) |
| `how` | 用于「how does X work」、改动前的代码走读，以及放置／归属／分层问题（「where should this live」「which package owns this」「is this the right layer」）。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/how/SKILL.md) |
| `in-your-own-words` | 用你自己的话重述你认为用户的目标是什么、他们想解决什么问题。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/in-your-own-words/SKILL.md) |
| `ketchup` | 用平实的话和小图，让用户了解自他上一条消息以来这次对话里发生了什么变化。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/ketchup/SKILL.md) |
| `ketchup-video` | 像 /ketchup 一样让用户了解最新情况，但用一段带字幕的短视频（幻灯片）讲述发生了什么，等待处理的决定以文字形式放在视频下方。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/ketchup-video/SKILL.md) |
| `recall` | 根据你自己的聊天历史、实时状态和共享记录（用户报告、此前的修复、事故）重建你近期的工作上下文，然后交回一份精炼的当前状态简报。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/recall/SKILL.md) |
| `sharpen` | 让任务更深入，而不是更大，然后重写提示词。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/sharpen/SKILL.md) |
| `teach` | 用平实的话讲清一整块工作，让人真正理解。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/teach/SKILL.md) |
| `why` | 用于「why does X work this way」「why we picked Y」、设计理由、回退、复盘，或有数据支撑的阈值。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/why/SKILL.md) |

### 5.6 写作

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `technical-writing` | 分层的技术写作标准：Diátaxis 结构、Google developer style 句子、STE 指令规则、Global English 句法。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/technical-writing/SKILL.md) |
| `typescript-best-practices` | TypeScript 最佳实践。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/typescript-best-practices/SKILL.md) |
| `unslop` | 去除任何文字中的 AI 痕迹。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/unslop/SKILL.md) |

### 5.7 配置与自我改进

| 技能 | 用途或触发点 | 原文 |
| --- | --- | --- |
| `automate-me` | 用于 「automate me」、「create/update/refresh my -mode skill」、「turn/capture my preferences or working style into a skill」，或希望 Agent 遵循用户的工作方式。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/automate-me/SKILL.md) |
| `correct` | 找出 Agent 在这个仓库里反复犯的错误，并让每一个都不可能再犯。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/correct/SKILL.md) |
| `make-bot-ui` | 构建通过 webhook 唤醒 Grok Bot 的自定义 UI；学习前后端密钥边界与事件输入校验。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/make-bot-ui/SKILL.md) |
| `poteto-help` | 引导用户完成 pstack 的设置和 /poteto-mode，并为任务挑选合适的技能、剧本或原则。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/poteto-help/SKILL.md) |
| `reflect` | 从当前对话记录中挖掘可沉淀的经验，并把每一条落到对某个现有技能的具体编辑上。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/reflect/SKILL.md) |
| `setup-pstack` | 配置 pstack 为每个角色使用哪些模型，以及使用什么推理预算。 | [阅读](../.learn-by-gpt/pstack/zh-CN/skills/setup-pstack/SKILL.md) |

### 5.8 原则要读到什么程度

原则不是口号。例如读 `principle-explain-the-number` 时，应能检查测量是否真的执行目标工作；读 `principle-make-operations-idempotent` 时，应能说明重试后为何不会重复产生副作用；读 `principle-guard-the-context-window` 时，应能区分必须保留的证据与可以摘要的信息。

不要只背名字。一个原则只有影响了具体选择，才值得在当前任务里引用。`poteto-mode` 本身要求先完整阅读本次适用原则的技能文件。

## 6. 验证体系：不是再写一份报告

### 6.1 运行时验证技能

`create-verification-skill` 建立项目专用的启动、就绪检查、驱动、观测、清理路径。应先查仓库已有工具，而不是发明新框架。生成技能后，要按自己的说明真实跑通，清理后仍保留证据。

### 6.2 功能地图

功能地图把「用户功能」连接到入口、前置条件、操作方法和可观察终态。它是复跑导航，不是通过证明。只验证方便的 CLI 入口，不自动证明 UI 入口正确。`maintain-verification-skill` 用来随实现更新维护这些路径。

### 6.3 形式化验证

`create-formal-verification-skill` 与维护技能处理模型、性质和实现的对应关系。它不是给所有项目默认加一套证明流程；读时重点追问模型覆盖什么、假设是什么、反例如何回到真实代码。`statechart` 在该版本针对 TLA+ 模型生成状态图，不能简单理解为任意代码自动生成正确状态机。

### 6.4 数字与影响范围

`benchmark-checklist` 审查数字能否信任；`blast-radius` 检查改动在 diff 之外的影响。前者不只问「快了多少」，后者不只问「改的文件测试过了吗」。

原文入口见第 5 章「验证」组。

## 7. 主会话、子 Agent 与自动化

### 7.1 主会话不只是派发器

本版本的 `poteto-mode` 要求主会话掌握剧本、待办、派发与结果，对子 Agent 的工作负责，审查实际 diff 并自行总结。`worker.md` 传递操作者规则和任务标准，不能假设子 Agent 自动知道主会话的一切。

- [worker.md](../.learn-by-gpt/pstack/zh-CN/skills/poteto-mode/worker.md)：学习规则怎样跨委派传递，以及不能自行加码的边界。
- [poteto-agent](../.learn-by-gpt/pstack/zh-CN/agents/poteto-agent.md)：负责委派的编码与辅助任务，不是运行主入口的替代品。
- [comment-sicko](../.learn-by-gpt/pstack/zh-CN/agents/comment-sicko.md)：针对指定范围审视注释与变通代码的专用角色，不是删除所有注释的授权。

### 7.2 三个容易混淆的技能

| 技能 | 主要区别 |
| --- | --- |
| `swarm` | 把工作拆开并发组织，核心是边界和协调 |
| `arena` | 让多个候选解决同一任务，核心是比较与选择 |
| `interrogate` | 质疑设计、检查前提与取舍，核心是审问方案 |

并发数量不是目标。共享文件、分支、设备或数据库会造成干扰；学习本地委派规则之后，还要核对实际宿主支持什么。

### 7.3 无人值守不是无限授权

先读 [Overnight 指南](../.learn-by-gpt/pstack/zh-CN/docs/guide/07-overnight.md)与 `show-me-your-work`。理解目标、预算、停止条件、决策日志和交接，再考虑 autonomous-run 或 autopilot 剧本。原文有外部动作与权限假设，不能原样覆盖你的批准策略。

本地还保存了 [benny 自动化](../.learn-by-gpt/pstack/zh-CN/automations/benny/README.md)，用于 Slack 问题报告的分诊、复现与候选修复。它是独立的安装与自动化源文件，不是普通斜杠技能，也没有因为文档存在就自动启用。

## 8. 用真实任务练习，而不是一次学完

| 练习 | 建议学习点 | 完成标准 |
| --- | --- | --- |
| 读懂一个已有模块，不改代码 | investigation、how、why、teach | 能沿真实代码解释入口、数据流和关键决策；未知项明确标出 |
| 修复一个可本地复现的小 Bug | bug-fix、tdd、prove-it-works | 旧代码因目标问题失败，修复后相同检查通过 |
| 增加一个小功能 | feature、architect、验证技能 | 真实入口可操作，新行为符合验收，无越权改动 |
| 做一次聚焦重构 | refactoring、测试行为原则 | 固定契约前后不变，且能指出结构负担降低在哪里 |
| 分析一次性能问题 | perf-issue、benchmark-checklist | 数据可复跑、口径一致，能解释收益和未解决瓶颈 |
| 处理一次重复错误 | correct、reflect | 预防机制能抓住真实旧错误，而不只多一条提醒 |

不必为练习启动多个 Agent，也不必先建一套验证平台。先选低风险、可隔离、结果可观测的任务。

## 9. 官方译文的十章阅读路线

1. [安装与模型设置](../.learn-by-gpt/pstack/zh-CN/docs/guide/01-setup.md)。
2. [入口与任务路由](../.learn-by-gpt/pstack/zh-CN/docs/guide/02-poteto-mode.md)。
3. [理解代码与历史](../.learn-by-gpt/pstack/zh-CN/docs/guide/03-understand.md)。
4. [设计与候选比较](../.learn-by-gpt/pstack/zh-CN/docs/guide/04-design.md)。
5. [构建与清理](../.learn-by-gpt/pstack/zh-CN/docs/guide/05-build-and-clean.md)。
6. [验证与交付](../.learn-by-gpt/pstack/zh-CN/docs/guide/06-verify-and-ship.md)。
7. [长时间自主运行](../.learn-by-gpt/pstack/zh-CN/docs/guide/07-overnight.md)。
8. [原则如何影响决策](../.learn-by-gpt/pstack/zh-CN/docs/guide/08-principles.md)。
9. [适配自己的工作方式](../.learn-by-gpt/pstack/zh-CN/docs/guide/09-make-it-yours.md)。
10. [配方与常见陷阱](../.learn-by-gpt/pstack/zh-CN/docs/guide/10-recipes-and-pitfalls.md)。

## 10. 与「39 项技巧」的关系及学习边界

[39 项技巧文章](土豆姐_Lauren_Tan_AI编程39项技巧与工程实践.md)用于补充理解作者的工程观点，不再充当 pstack 学习目录。文章主题、技能目录和剧本不是一一对应关系。例如本地版本没有独立的 `reframe` 技能，不能把文章中出现的名称自动当成可用命令。

本文没有比较本框架与 pstack 谁更强，也不主张为了追齐目录继续增加功能。学习以后先用真实任务评价是否有帮助，再决定采用什么。

**验证边界：**本文基于本地文本与目录核对，不是运行认证；没有在当前 Codex 环境安装并实测上述入口，没有核对线上最新版本。正式使用前应按目标宿主重新确认安装、权限、模型和工具依赖。本文部分链接指向本机研究目录，向其他人分享时需一并提供对应材料。
