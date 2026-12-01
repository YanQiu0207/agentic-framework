# NOTICE

本技能及其评审员改编自 [google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model)（commit `d306fb1`，2026-11-30），原项目以 Apache License 2.0 发布，许可全文见同目录 [LICENSE](LICENSE)。原项目声明「This is not an officially supported Google product」。

Copyright 2026 Google LLC.

## 改编文件

| 本仓库文件 | 上游来源 |
| --- | --- |
| `skills/workflow-design-review/SKILL.md` | `skills/egm-review/SKILL.md`、`skills/egm-review-loop/SKILL.md`、`resources/execution_instructions.md` |
| `skills/workflow-design-review/reference/standards/zoom-out.md` | `resources/document_standards/zoom-out-standard.md` |
| `skills/workflow-design-review/reference/standards/feature-spec.md` | `resources/document_standards/feature-spec-standard.md` |
| `skills/workflow-design-review/reference/standards/implementation-readiness.md` | `resources/document_standards/implementation-readiness-standard.md` |
| `agents/design-zoom-out.md` | `agents/zoom_out.md` |
| `agents/design-inventive-catalyst.md` | `agents/inventive_catalyst.md` |
| `agents/design-comprehension.md` | `agents/comprehension.md` |
| `agents/design-critic.md` | `agents/design_critic.md` |
| `agents/design-structural.md` | `agents/structural.md` |
| `agents/design-style.md` | `agents/style.md` |
| `agents/design-implementation-readiness.md` | `agents/implementation_readiness.md` |
| `agents/design-codebase-details.md` | `agents/codebase_details.md` |

## 主要改动

- 全部译为中文，评审员名字改为 `design-*`。
- 评审员只保留文档评审（REVIEW）模式，删除上游构思（BRAINSTORM）模式。
- 编排只保留不中断的完整流程：去掉逐阶段的交互门、`egm-synthesizer` 中间层和 `egm-resolve` 自动修复；发现由主 Agent 核实、分类后交用户决定。
- 取消 `disable-model-invocation`，由 `workflow-system-design` 在高风险设计时调用。
- 范围切分改为按本框架 `design.md` 的 `### 4.4` 标题；评审标准增加「本框架映射」一节。
- `design-style` 的示例词改为中文写作中的对应例子。
- 未引入上游的 `egm-brainstorm`、`egm-draft`、`egm-lite`、`egm-bootstrap`、`egm-drift-report`，这些职责在本框架已有对应技能。
