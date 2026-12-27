# Design: Overlay Skill 阶段 tag 筛选

**作者**：Codex
**日期**：2026-12-27
**状态**：Approved

## 4. 设计方案

### 4.1 方案概览

扩展既有 Skill 条目的 `tags`，复用 Manifest／状态快照。只读查询完成全部信任校验后按 tag 返回候选；7 个 Workflow 声明阶段选择，再匹配实现文件后缀。范围与验收见 `proposal.md` §3，现状见 `research.md` §1。

### 4.2 关键决定

- 保留项目安装范围、阶段 tag、文件后缀三层交集；项目身份仍由既有 Overlay 安装选择决定，不新增项目 tag。
- tag 使用非空、唯一的小写 kebab-case 字符串列表；允许自定义语义，6 个约定 tag 对应 7 个现有入口。拒绝以固定枚举绑定所有潜在工作流。
- 查询参数 `--tag` 可重复，任一匹配；未传时可列出全部规则用于诊断。所有扩展先校验，再过滤，避免不匹配项绕过链接检查。
- 新源清单必须提供 tag；旧持久化状态允许结构性读取以便卸载和迁移，但查询拒绝缺失 tag，并给出补齐及刷新提示。放弃默认全阶段加载，代价是旧 Overlay 需要一次显式迁移。
- 沿用现有清单和状态版本，新增字段随原快照传递，不另建路由文件或扩展执行器；新查询结果附带 `tags`。不改变权限、自动执行或核心规则优先级。

### 4.3 对外行为

安装缺少或非法 `tags` 的源清单失败且不改写目标。查询无匹配返回成功的空候选，不回退；未知但语法合法的 tag 也属于无匹配。仅匹配阶段的候选可以读取 Skill 内容，文件后缀仍须匹配。未安装 Overlay 返回空列表。

`--tag` 离开只读扩展查询一律报错。旧状态无 tag 时查询失败；源清单补齐后重装／刷新得到新快照；不补齐仍可卸载受管链接。设计评审第 2 阶段仍隔离额外上下文；Java 双规范要求不得越过 tag 筛选加载非候选。

### 4.4 实现要点

| 文件 | 符号 | 改动 | 落点 | 参照实现 |
| --- | --- | --- | --- | --- |
| `scripts/install_agentic_framework.py` | `parse_args` | 新增可重复 `--tag` | `--validate-extensions` 相邻位置 | `:295` `--extension` 的追加参数模式 |
| `scripts/install_agentic_framework.py` | tag 校验 | 复用或新增最小校验函数 | `_load_extension` 前的扩展校验分组 | `:394` 名称正则与 `:471` 后缀列表校验 |
| `scripts/install_agentic_framework.py` | `_load_extension` | 校验并保留 `tags` | 技能字段读取和规范化列表 | `:435` 现有源清单校验 |
| `scripts/install_agentic_framework.py` | `_validate_extension_state` | 校验存在的 tag，容许旧状态字段缺失 | 技能结构校验 | `:734` 旧状态校验，保留路径安全检查 |
| `scripts/install_agentic_framework.py` | `validate_extensions` | 完整校验后按可选 tag 集合筛选并输出 tag | 链接检查之后 | `:864` 只读校验与 JSON 构建 |
| `scripts/install_agentic_framework.py` | `main` | 参数互斥及传递筛选条件 | 查询路由及非查询前置检查 | `:1495` 现有互斥检查 |
| `scripts/test_install_agentic_framework.py` | Overlay 夹具及用例 | 补齐 tag 和迁移、只读、过滤回归 | 现有 Overlay 用例旁 | `_create_extension`、只读 CLI 及链接篡改用例 |
| `scripts/test_profile_contracts.py` | Overlay 入口合同测试 | 覆盖 7 个入口及无绕过加载规则 | 现有 Workflow 合同测试旁 | `test_unified_skill_carries_change_artifact_contract` |
| `skills/workflow-code-generation/reference/execution-setup.md` | Overlay 规范发现 | 唯一维护筛选、空匹配和迁移规则 | 既有章节 | 现有受信框架根与失败关闭规则 |
| `skills/workflow-requirements-clarification/SKILL.md` | Overlay 入口 | 指定 `requirements` | 既有引用处 | 统一规范发现 |
| `skills/workflow-quick-design/SKILL.md` | Overlay 入口 | 指定 `design` | 既有引用处 | 统一规范发现 |
| `skills/workflow-system-design/SKILL.md` | Overlay 入口 | 指定 `design` | 既有引用处 | 统一规范发现 |
| `skills/workflow-design-review/SKILL.md` | Overlay 入口 | 指定 `design-review` | 派发前引用处 | 保留第 2 阶段隔离要求 |
| `skills/workflow-code-generation/SKILL.md` | Overlay 入口及 Java 场景、实现前覆盖预检 | 指定 `implementation`，禁止 Java 非候选绕过；固定基准后引用唯一预检规则 | 步骤 4、实现分流前 | 统一规范发现；配置指南的本地目录预检 |
| `skills/workflow-test-generation/SKILL.md` | Overlay 入口 | 指定 `testing` | §4.1 | 统一规范发现 |
| `skills/workflow-code-review/SKILL.md` | Overlay 入口 | 指定 `review`，保留审核依据约束 | 准备共同依据 | 统一规范发现 |
| `skills/workflow-code-generation/reference/delegated-execution-guide.md` | 实现者规范读取 | 指向相同实现 tag | Phase 1 第 1 条 | 主 Skill 步骤 4 |
| `README.md` | Overlay 示例及用法 | tag 声明、查询和迁移 | 如何扩展 | 现有 `--extension` 示例 |
| `openspec/specs/backend/framework/install-agentic-framework/overview.md` | Overlay 概览 | 同步清单和查询能力 | 外部规范章节 | 既有源码定位规则 |
| `openspec/specs/backend/framework/install-agentic-framework/interfaces.md` | CLI 输入 | 补充 `--tag` | CLI 列表 | 既有只读查询 |
| `openspec/specs/backend/framework/install-agentic-framework/verification.md` | Overlay tag 验证地图 | 隔离 CLI 正反例 | 既有地图追加章节 | 只读查询与状态前后比较 |
| `verify.config.json` | `local_exclude_dirs` | 仅追加本项目 `.artifacts` | 现有本地目录列表 | `scripts/native_subject.py:105` 现有目录剪枝，保留 checks |
| `scripts/native_subject.py` | `SubjectError`、`compute_subject_id`、`require_same_subject` | 在保持错误码与失败关闭的前提下附带具体 limitations | 现有异常和不完整覆盖分支 | `capture_subject` 已返回 limitations，不新增排除算法 |
| `scripts/test_native_subject.py` | 内容覆盖与本地目录用例 | 复现嵌套 Git 产物阻塞、精确排除恢复及隐藏输入保护 | 现有本地目录测试旁 | `test_local_directories_pruned_but_other_dot_inputs_survive` 与 tracked / explicit 输入测试 |
| `skills/workflow-verification/reference/config-guide.md` | 本地目录排除 | 增补唯一预检及配置维护规则 | 现有 `local_exclude_dirs` 章节 | 沿用冻结基线和受控维护机制 |
| `skills/workflow-code-generation/reference/delivery-guide.md` | 正式验证前收口 | 接线内容覆盖预检，不把换 Worktree 当配置修复 | 既有收口步骤 | 引用配置指南，不复制规则 |
| `skills/workflow-code-review/reference/reviewer-prompts.md` | 派发前固定主体 | 接线完整性与限制诊断要求 | 既有 compute_subject_id 说明 | 引用配置指南，不降低审查要求 |
| `openspec/issues/local-artifact-subject-coverage.md`、`openspec/issues/index.md` | 已验证故障 | 记录原因、修复和点目录边界 | 验证通过后新增并接索引 | 当前项目 Issue 约定，不写公共库 |

**接口与数据结构**：Skill 条目新增 `tags: list[str]`。查询接受可选 tag 集合；不传与传空选择应保持明确一致，无可变默认值。输出仍为 `schema_version` 和 `extensions`，技能条目含 `name`、`files`、`tags`；显式筛选时不返回无匹配技能的扩展容器。现有快照、哈希和受管链接交叉校验不变。

**关键流程**：`main` → 参数组合校验 → `validate_extensions` → Manifest 来源核对 → `_load_extension_states` → 全部客户端链接验证 → 全部技能 tag 校验 → 任一 tag 匹配 → JSON。安装沿用 `_load_extensions` → `_load_extension` → 原事务；卸载通过旧状态兼容读取，仍验证受管路径。

**深模块检查**：校验与 tag 选择集中在已有查询接口，调用者只需当前 tag 与目标文件后缀，不再读非候选描述猜阶段。代价是一个 CLI 选择参数与显式旧清单迁移；不新增包装层或依赖。

**用户追加的配置维护决定**：当前项目 `.artifacts` 中 5 个未展开的嵌套仓库目录造成指纹不完整，见 `evidence.md`「审核主体隔离」。老板明确要求修改技能和代码消除该问题。仅使用现有配置把已核实的本地目录剪枝；不新增默认点目录排除、不删除目录、不修改任何 checks／基线，不把未知点目录视为临时产物。异常诊断沿用 `SubjectError.code`，只在已有不完整覆盖异常中附带实际 limitations；没有完整覆盖仍失败。配置维护结束后对新策略重取 Review 主体，不沿用旧指纹或报告。

## 5. 假设与未决事项

| 编号 | 假设或问题 | 依据 | 影响章节 | 状态 |
| --- | --- | --- | --- | --- |
| D1 | 使用 6 个阶段 tag，快速设计和系统设计共享 `design` | 老板已确认上一轮方案 | §4.2、§4.4 | 已批准 |
| D2 | 旧 Overlay 必须补齐 tag，不默认全阶段加载；保留卸载 | 老板已确认迁移取舍 | §4.3 | 已批准 |
| D3 | 不增加项目 tag、继承及复杂表达式 | 老板已确认范围，安装选择已解决项目隔离 | §4.2 | 已批准 |
| D4 | 精确修正本项目 `.artifacts` 排除，并补技能预检、异常诊断及回归；禁止泛化为排除所有点目录 | 老板追加「修改下相关技能和代码，消除这个问题」；现有配置维护机制 | §4.4、§7 | 已批准 |

## 6. 风险

旧安装可能在源补齐前查询失败；报错必须说明源清单和刷新动作。过滤顺序错误可能掩盖非候选的坏链接；必须有专门反例。Java 既有硬编码加载可能绕过 tag；同时修改共用规则和实现入口并测合同。不得弱化路径或状态一致性检查。

## 7. 验证方式

已有接口是测试接点：用临时 Overlay 和目标项目，通过真实 CLI 安装、查询、迁移和卸载；替换 Registry 路径避免用户级写入。低层单元测试验证非法列表，CLI 用例验证参数互斥、任一匹配、空匹配与只读性。信任反例篡改非匹配 Skill 链接应报错。Windows 子进程使用 UTF-8 捕获，另以 CP936 宿主执行中文路径正反例。

执行 `py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py -q`、`py -3 scripts/lint_skill_graph.py`、Change 文档与任务检查；由编排方对最终集成复跑。全部为计划，真实结果写 `evidence.md`；未启用正式 Verify，不将定向测试报告为 Verify PASS。

追加任务执行 `py -3 -m pytest scripts/test_native_subject.py -q`，用隔离嵌套 Git 仓库复现未声明产物目录的失败，再验证精确配置后恢复；同时证明未声明 `.github` 输入变化、被排除目录内 tracked／固定基准／required 输入变化仍改变主体，异常保留错误码并显示限制路径。Profile 合同另检查主入口的覆盖预检引用在实现分流前，而非仅在收尾指南中出现。配置 diff 只能新增 `.artifacts`，不得删除或改写原 checks。主编排方在真实主目录复跑 `capture_subject`，确认原 5 项限制消失；无关文档不纳入提交。

## 8. 发布与运维

不操作项目之外的 Overlay。用户先给源清单每项添加 `tags`，再对目标项目重装或执行既有刷新命令；多项目刷新保留既有逐项目失败报告。源清单更新前旧安装可卸载。代码按本地 Git 交付，不推送。

## 9. 参考资料（design）

- `research.md` §1、§2。
- `skills/bp-component-design/reference/deep-modules.md`：集中行为与高层测试接点。
- `skills/workflow-code-generation/reference/execution-setup.md`：受信发现及不自动执行边界。
