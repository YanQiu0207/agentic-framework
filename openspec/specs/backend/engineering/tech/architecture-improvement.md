# 深模块与存量架构改善

## 定位与事实来源

框架以既有设计、测试与交付流程承载架构改善，不建立平行生命周期。模块深化方法唯一来源为 `skills/bp-component-design/reference/deep-modules.md`，系统探索方法唯一来源为 `skills/bp-architecture-design/reference/architecture-exploration.md`；当前执行合同以对应 Skill、安装器和测试为准。

source_ref: change-2054, change-2063

source_paths:
- `skills/bp-architecture-design/SKILL.md`
- `skills/bp-architecture-design/reference/architecture-exploration.md`
- `skills/bp-component-design/SKILL.md`
- `skills/bp-component-design/reference/deep-modules.md`
- `skills/workflow-system-design/SKILL.md`
- `skills/workflow-quick-design/SKILL.md`
- `skills/workflow-test-generation/SKILL.md`
- `skills/workflow-architecture-improvement/SKILL.md`
- `commands/architecture-improvement.md`
- `scripts/install_agentic_framework.py`
- `scripts/test_architecture_improvement_installation.py`

## 使用方式

- 新增或重组模块：设计流程加载组件设计方法，分析调用方认知成本、局部性、删除检验与接口可验证性；不按行数或文件数量判定质量。
- 测试计划：记录负责行为的模块、验证接口和需替换的依赖；已有适用批准直接复用。范围变化与契约冲突不能被旧批准覆盖，内嵌任务向编排方报告而非等待重复审批。
- 存量体检：调用 `/architecture-improvement`。用户痛点优先，否则从版本历史识别热点；无历史且无范围时先圈定范围。报告有证据的候选，允许无候选。
- 用户选择后只讨论；明确要求实施后才交回代码生成路由，沿用原有设计、任务批准与最终 Review。

## 维护决策

- 方法归入组件设计并由设计、测试和 Review 复用，不另建架构规范 Skill。
- 调查默认不写文件或更新知识；不因扫描建议自动创建 Change、重构、提交或增加 Runtime。
- 两个 Profile 共用新入口，不新建 Pack；新增安装资产后由用户按既有机制刷新，不在开发中自动刷新真实项目。
- 首版不提供 HTML 报告或 CDN；Markdown／Mermaid 足以表达候选前后结构。
- 不复刻上游根目录术语表、ADR 目录或自动写入方式；继续使用 `project-knowledge` 的唯一位置与授权规则。

## 系统探索与模块深化

- 新建或整体重设计系统时，由 `workflow-system-design` 加载架构探索参考，先推导目标、关键场景、职责与状态；重要且方向不明的系统决定才比较候选，不要求把整个系统完整设计多遍。
- 决定性假设是在当前条件下不成立就会改变选型的假设。在授权范围内以最小隔离实验取证；失败重议受影响选择，无法实验时明确证据缺口、风险与补证方式，交用户明确取舍，不豁免必需评审。
- 系统职责与跨模块契约先定，再按实现顺序深化子系统；模块层继续复用深模块及接口候选探索，不重复组织已定决定。
- 候选比较标准由主会话持有、不交给候选；子 Agent 产出候选时另派只读评判者。基础方案按可扩展且不破坏不变量选择，同一类操作只保留一种做法。实现中同一类变通出现第二次时回到结构找根因，规则见 `workflow-code-generation` 步骤 1。
- 方法不新增 Skill、Command、状态或批准门；`/prototype` 仍仅手动调用，不自动接入架构实验。实验不直接升级生产实现，不绕过生产访问、安装或不可逆操作授权。
- 记录沿用 `research.md`、`design.md`、`evidence.md`；新建与整体替换分别说明首次部署恢复、新旧衔接及数据切换。Quick、存量只读调查和最终 Review 的原有合同不变。

## 证据边界

安装与结构测试不证明架构建议质量。存量改善案例位于 `skills/workflow-architecture-improvement/evaluation/trigger-cases.md`，系统探索案例位于 `skills/bp-architecture-design/evaluation/trigger-cases.md`；独立演练结果记录于对应 Change。受控讨论不证明真实系统正确性；没有跨模型、多次对照实验，不宣称降低缺陷率或维护成本的实证效果。
