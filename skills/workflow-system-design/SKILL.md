---
name: workflow-system-design
description: 系统设计。proposal.md 需求完整、需要建立或完善 design.md 时使用。调研代码并推荐方案，用户确认后才标记批准。
---

> 输出一行：`Using workflow-system-design`

# 系统设计

框架脚本使用 Python 3。Windows 将示例中的 `python3` 换成 `py -3`，项目已有的验证命令保持原样。

## 前置条件

- 检查标准版 `proposal.md` 的背景、目标、需求和验收标准，运行 `python3 <workflow-code-generation 目录>/scripts/lint_spec.py <proposal.md> --phase design`。文件缺失、内容不完整或退出码非 0 时停止，转 `workflow-requirements-clarification`。
- 设计前加载 [project-knowledge](../project-knowledge/SKILL.md)，按 §3.1～§3.2 定向读取知识，按 §3.5 输出回执并在设计中说明采用依据。涉及领域语义时按 §3.4 读共享模型；需要改变模型时加载 `bp-domain-modeling`，按知识合同记录。
- 确定方案前按 [Overlay 规范发现](../workflow-code-generation/reference/execution-setup.md#overlay-规范发现)，使用 `--tag design` 查询并核对目标模块的适用约束。

## 交付物

按 [设计模板](reference/design_template.md) 写 `design.md`，文件不存在时复制模板创建。旧 `spec.md` 只允许迁移读取。保留局部编号 4～9，可与 proposal.md 的编号重叠；跨文件引用必须带文件名，如「design.md §4.1」。

让用户约 10 分钟内读完 §4.1～§4.3 和 §5 并判断方案。概览、关键决定与对外行为三节合计不长于 `proposal.md`；§4.4 面向实现者，按模板写全，不限篇幅。§6～§9 分别写风险、验证、发布运维和设计来源。不适用的节写 `N/A - 本需求不适用` 并说明原因。

涉及外部行为时，§7 按[功能验证地图](../project-knowledge/reference/verification-map.md)把验收条件对应到真实入口、隔离前提和可观察结果，写清从哪个入口执行什么操作、看到什么结果就算通过，区分计划与实测。

## 底线

1. **现状有证据**：可查事实自行核实，代码结论附 `file:line`。
2. **只问关键取舍**：只有无法查明且改变方案的目标优先级、约束或偏好才问用户；其余说明假设后继续。
3. **假设单列**：需求未写的推断放 §5，注明依据与影响章节；未验证的外部依赖行为说明验证方法。推断「不支持」或「超出范围」只写入 §5，标明需求是否要求、不做的后果及与需求示例或现有测试的冲突，不在 §4 当作定论。
4. **调研落盘**：摘要经用户确认后，按问题分节追加到本 Change 的 `research.md`，保留 `file:line`，不覆盖旧章节。`design.md` 只写摘要并引用相应章节。
5. **先查同类实现**：新增机制前先看现有行为能否满足需求。确需新增时，默认沿用项目做法，在 §4.4「参照实现」列写明依据；偏离时在 §4.2 解释原因，没找到时注明搜索范围。
6. **实现要点写到落点**：§4.4 改动清单逐个列出新增或修改的符号、文件与插入位置，按模板说明接口、数据和关键流程。
7. **决定只写一次**：在 §4.2 写全选择、理由、放弃的方案和代价，其他位置引用。
8. **推荐不等于批准**：同样检查用户方案的风险。完成第 11 条适用的评审后，将方案和 §5 待决项交用户确认。实现与测试只复用已批准的范围；契约冲突或范围变化时重新确认受影响的决定。
9. **批准后定稿**：更新 §5 状态，删除「推荐」「待确认」等候选措辞，头部 `状态` 改为 `Approved`。
10. **深模块检查**：新增、拆分、合并模块，改变职责或调用方可见接口时，先读 [深模块指南](../bp-component-design/reference/deep-modules.md)，按「设计讨论的记录」写 §4.4，按「选择测试接点」写 §7。只改内部实现时，§4.4 仍须写「深模块检查：不适用，<理由>」。
11. **高风险设计先评审**：命中 [workflow-code-review](../workflow-code-review/SKILL.md) 的 `strict` 高风险条件或用户要求设计评审时，批准前调用 [workflow-design-review](../workflow-design-review/SKILL.md)，将 `summary.md` 结论和处理建议随方案交用户。必需评审未完成时不得标为 `Approved` 或交接编码。未命中上述条件时不调用。

涉及复用取舍时，在现有方案中用实际调用场景说明共同规则及差异。检查其中一路单独变化时会影响哪些调用方，尤其核对新增开关对其他路径的副作用。

按需参考：`bp-architecture-design`（整体结构）、`bp-component-design`（组件）、`bp-distributed-systems`（网络、一致性与故障恢复）、`bp-performance-optimization`（性能）、`workflow-test-generation`（测试计划）。

## 定稿与交接

批准定稿后运行 `python3 <workflow-code-generation 目录>/scripts/lint_spec.py <design.md> --phase design-code`，包括 §4.4 文件与参照实现列。退出码非 0 时补齐后重跑，通过才宣布完成。

`proposal.md` 或 `design.md` 涉及前端 UI（新页面、组件、用户操作路径或 `.tsx` 产物）时，编码前先调用 `workflow-frontend-design` 生成 `ui-spec.md`，再回到本流程。按用户请求交接编码、先写测试或修订设计。
