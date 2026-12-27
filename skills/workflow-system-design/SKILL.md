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

## 系统定形

新建、整体重设计系统，或跨模块职责、状态归属、协作与部署方式存在高代价且方向不明的决定时，加载 `bp-architecture-design`，完整读取 [系统架构探索](../bp-architecture-design/reference/architecture-exploration.md)，在确定方案前完成适用的场景推导、候选比较与决定性假设验证。普通小改或方向已明时不强制候选、并行或实验。

按参考收敛推荐方案和证据，无法验证的决定性假设明确交用户取舍；未完成既有必需评审或批准时，不标记 `Approved`、不交接生产实现。模块级设计仍按底线第 10 条处理，不重复探索已确定的同一决定。

## 交付物

按 [设计模板](reference/design_template.md) 写 `design.md`，文件不存在时复制模板创建。旧 `spec.md` 只允许迁移读取。保留局部编号 4～9，可与 proposal.md 的编号重叠；跨文件引用必须带文件名，如「design.md §4.1」。

涉及外部行为时，§7 按[功能验证地图](../project-knowledge/reference/verification-map.md)把验收条件对应到真实入口、隔离前提和可观察结果，每个用例一行写在表中；design.md 只写计划，实测结果写 `evidence.md`。

## 审核视图与篇幅

目标：用户只看图和表，约 10 分钟能判断方案是否合理。增量改动的 design.md 参照 [示例](reference/design_example.md) 的篇幅（约 1～3 页）；新系统可以更长，但每节仍按下列规则写。

1. **先图后文**：跨组件交互画时序图，架构变化画架构图或改前／改后对比图，部署变化画部署图，复杂生命周期画状态机。图下只补图表达不了的内容，不按步骤复述。
2. **能用表就不用段落**：术语、用例、关键决定、对外契约、风险和验证都用模板中的表，单元格写一句话。
3. **限量**：§4.3 通常只展开 1～3 个关键用例，每个用例最多 5 条「难点 → 解法」；正文每段不超过 3 句。超出时先问是否该拆分 Change，不靠加长文档解决。
4. **不写进 design.md**：调研过程与成批的 `file:line` 证据（写 `research.md`，正文只在关键现状结论后附单个 `file:line` 或引用章节）；逐个文件、函数或插入位置；代码与伪代码（新算法除外）；完整的 Schema 或接口定义（只列与设计相关的字段）；测试命令、环境配置与实测结果。
5. **交付前自检**：删除全部引导语；逐节检查「删掉这句话，审核人会少知道什么」，答不出就删。不适用的章写 `N/A` 并说明原因。

## 底线

1. **现状有证据**：可查事实自行核实，代码结论附 `file:line`。
2. **只问关键取舍**：只有无法查明且改变方案的目标优先级、约束或偏好才问用户；其余说明假设后继续。
3. **假设单列**：需求未写的推断放 §5，注明依据与影响章节；未验证的外部依赖行为说明验证方法。推断「不支持」或「超出范围」只写入 §5，标明需求是否要求、不做的后果及与需求示例或现有测试的冲突，不在 §4 当作定论。
4. **调研落盘**：摘要经用户确认后，按问题分节追加到本 Change 的 `research.md`，保留 `file:line`，不覆盖旧章节。`design.md` 只写摘要并引用相应章节。
5. **先查同类实现**：先核实现有机制能否满足需求。§4.4 只标出必须复用或扩展的组件；偏离惯例时说明取舍，未找到同类实现时注明搜索范围。
6. **设计到组件边界**：保留模板 §4.4 的「目录与职责」「实现约束」两个小节。不要逐个列文件、私有方法、插入位置或函数调用链，也不把这些清单转移到任务文档。
7. **决定只写一次**：公共决定放 §4.2，用例特有的决定放 §4.3，其他位置引用。
8. **推荐不等于批准**：同样检查用户方案的风险。完成第 11 条适用的评审后，将方案和 §5 待决项交用户确认。实现与测试只复用已批准的范围；契约冲突或范围变化时重新确认受影响的决定。
9. **批准后定稿**：更新 §5 状态，删除「推荐」「待确认」等候选措辞，头部 `状态` 改为 `Approved`。
10. **深模块检查**：新增、拆分、合并模块，改变职责或调用方可见接口时，先读 [深模块指南](../bp-component-design/reference/deep-modules.md)，按「设计讨论的记录」写 §4.4，按「选择测试接点」写 §7。只改内部实现时，在实现约束中简述边界为何不变。
11. **高风险设计先评审**：命中 [workflow-code-review](../workflow-code-review/SKILL.md) 的 `strict` 高风险条件或用户要求设计评审时，批准前调用 [workflow-design-review](../workflow-design-review/SKILL.md)，将 `summary.md` 结论和处理建议随方案交用户。必需评审未完成时不得标为 `Approved` 或交接编码。未命中上述条件时不调用。

涉及复用取舍时，在现有方案中用实际调用场景说明共同规则及差异。检查其中一路单独变化时会影响哪些调用方，尤其核对新增开关对其他路径的副作用。

按需参考：`bp-architecture-design`（整体结构）、`bp-component-design`（组件）、`bp-distributed-systems`（网络、一致性与故障恢复）、`bp-performance-optimization`（性能）、`workflow-test-generation`（测试计划）。

## 定稿与交接

批准定稿后运行 `python3 <workflow-code-generation 目录>/scripts/lint_spec.py <design.md> --phase design-code`，检查 §4.4 目录与职责、实现约束。退出码非 0 时补齐后重跑，通过才宣布完成。

`proposal.md` 或 `design.md` 涉及前端 UI（新页面、组件、用户操作路径或 `.tsx` 产物）时，编码前先调用 `workflow-frontend-design` 生成 `ui-spec.md`，再回到本流程。按用户请求交接编码、先写测试或修订设计。
