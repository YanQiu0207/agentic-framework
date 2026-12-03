# 交付说明：design.md 写清代码落点，设计与编码跟随已有实现

## 背景

design.md 精简后 §4.4 只要求写「影响正确性的部分」，AI 设计时容易自创做法、不写代码落点；编码时不跟随已有代码的定义顺序和注释。参照 Spec Kit（tasks 路径取自 plan）、Superpowers writing-plans（先列文件地图，签名精确、函数体由实现者写）、BMAD（不得自创标准，偏离须写理由）调整设计模板、设计底线、编码规范和 lint 门禁。

## 提交文件清单

| 路径 | 状态 | 用途 |
| --- | --- | --- |
| `skills/workflow-system-design/reference/design_template.md` | 修改 | §4.4 拆为改动清单（文件 / 符号 / 改动 / 落点 / 参照实现）、接口与数据结构、关键流程、深模块检查 |
| `skills/workflow-system-design/SKILL.md` | 修改 | 新增底线 5「先找同类实现再设计」、6「实现要点写到落点」，原 5～9 顺延为 7～11；按读者分层并限制 §4.1～4.3 篇幅；完成段说明 lint 检查 §4.4 |
| `skills/workflow-design-review/SKILL.md` | 修改 | 同步引用的底线条号（9→11、6→8） |
| `skills/bp-coding-best-practices/SKILL.md` | 修改 | 新增「跟随局部惯例」：插入位置、注释、命名与错误处理跟随同类定义，优先于「注释写 Why」 |
| `skills/workflow-code-generation/reference/task_planning_guide.md` | 修改 | `context_files` 的直接修改文件和 `实现参考` 取自 design.md §4.4 |
| `skills/workflow-code-generation/scripts/lint_spec.py` | 修改 | `--phase design-code` 新增 §4.4 改动清单检查 |
| `scripts/test_lint_spec.py` | 修改 | 补 §4.4 改动清单的正常、占位、转义竖线、N/A 用例 |
| `docs/tooling/08-evaluation-strategy.md` | 修改 | design-code 门禁说明补 §4.4 检查 |
| `docs/delivery/design-landing-map.md` | 新增 | 本交付说明 |

不应提交：`.agentic-framework/review/` 下的 Review 报告（已被 `.gitignore` 忽略）、`.playwright-mcp/`（与本次无关的本地目录，已写入 `.git/info/exclude`）。

## QA 测试点

- 正常：§4.4 改动清单每行有文件和参照实现（或「无，已查 <范围>」）时，`lint_spec.py <design.md> --phase design-code` 通过。
- 异常：§4.4 缺失、没有改动清单表格、只有模板示例行、文件列为空或占位、参照实现为空或为 `-` / `N/A` / `TODO` / `暂无` / `无`（未写「已查」）时报 ERROR。
- 边界：§4 或 §4.4 标 N/A（含保留模板引导语、先写「深模块检查」行的情况）时豁免；单元格内转义竖线 `\|` 不打乱列位置。
- 回归：proposal.md 与 Quick Draft 的检查不变；复制模板未填写仍被拦下。

## 审核顺序

1. `lint_spec.py`：`change_table_errors`、`split_cells`、`is_blank_cell` 及 `lint()` 中的调用。检查重点：只在 design-code 阶段且第 4 章有实质内容时运行；N/A 豁免与占位判定。
2. `test_lint_spec.py`：新增用例在旧 `lint_spec.py` 上失败，新代码上通过。
3. `design_template.md`、`workflow-system-design/SKILL.md`：§4.4 结构与底线 5、6；检查条号顺延后的引用一致。
4. `bp-coding-best-practices/SKILL.md`、`task_planning_guide.md`：编码规范与任务规划如何消费 §4.4。
5. `workflow-design-review/SKILL.md`、`08-evaluation-strategy.md`：引用与说明同步。

已知影响：活跃 Change `openspec/changes/2054-research-note-persistence/design.md` 没有 §4.4 改动清单，重新进入编码前 design-code lint 会失败，需补齐设计。
