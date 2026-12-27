# 2062 Overlay tag 交付说明

## 任务归因

- **Feature**: 2062-overlay-skill-tags
- **Task**: Task 1 / Overlay tag 查询与加载闭环
- **Review Profile**: standard
- **Review Retries**: 2
- **Verify Retries**: 0
- **Manual Intervention**: 配置维护范围由用户追加确认

## 任务归因

- **Feature**: 2062-overlay-skill-tags
- **Task**: Task 2 / 本地产物配置维护、覆盖预检与诊断
- **Review Profile**: standard
- **Review Retries**: 2
- **Verify Retries**: 0
- **Manual Intervention**: 无

## 提交文件清单

本 Change 的需求、设计、任务与 Delta 已由主编排方建立；实现提交覆盖下表中的代码、消费方、测试、知识及本说明。最终提交状态和审核结论由主编排方核对，真实执行证据见 `evidence.md`。

| 文件 | 操作 | 用途 |
| --- | --- | --- |
| 本 Change 的 `proposal.md` | 新增 | 已批准需求与验收 |
| 本 Change 的 `design.md` | 新增 | 已批准接口、兼容及实现范围 |
| 本 Change 的 `research.md` | 新增 | 改动前代码依据与知识读取 |
| 本 Change 的 `tasks.md` | 新增 | 依赖链与真实执行状态，由主编排方维护 |
| 本 Change 的 `specs/backend/framework/install-agentic-framework/overview.md` | 新增 | 镜像长期概览目标的 tag 合同 Delta |
| `scripts/install_agentic_framework.py` | 修改 | tags 输入校验、旧状态兼容及只读筛选 |
| `scripts/test_install_agentic_framework.py` | 修改 | 确定性行为与真实 CLI 回归 |
| `scripts/test_profile_contracts.py` | 修改 | 7 个阶段入口与加载边界合同 |
| `skills/workflow-requirements-clarification/SKILL.md` | 修改 | `requirements` 查询 |
| `skills/workflow-quick-design/SKILL.md` | 修改 | `design` 查询 |
| `skills/workflow-system-design/SKILL.md` | 修改 | `design` 查询 |
| `skills/workflow-design-review/SKILL.md` | 修改 | `design-review` 查询，保留独立理解测试隔离 |
| `skills/workflow-code-generation/SKILL.md` | 修改 | `implementation` 查询、Java 候选约束及实现分流前的内容覆盖预检 |
| `skills/workflow-test-generation/SKILL.md` | 修改 | `testing` 查询 |
| `skills/workflow-code-review/SKILL.md` | 修改 | `review` 查询，保留既有评审依据约束 |
| `skills/workflow-code-generation/reference/execution-setup.md` | 修改 | 统一 tag 筛选、后缀交集、失败及缓存规则 |
| `skills/workflow-code-generation/reference/delegated-execution-guide.md` | 修改 | 实现与内嵌测试按各自 tag 查询 |
| `README.md` | 修改 | 清单示例、阶段用法和旧清单迁移 |
| `openspec/specs/backend/framework/install-agentic-framework/overview.md` | 修改 | 当前安装与查询合同 |
| `openspec/specs/backend/framework/install-agentic-framework/interfaces.md` | 修改 | `tags`、`--tag` 接口 |
| `openspec/specs/backend/framework/install-agentic-framework/verification.md` | 修改 | 隔离 CLI 正反例复跑入口 |
| `verify.config.json` | 修改 | 经授权只在本项目列表追加 `.artifacts`，保留既有检查 |
| `scripts/native_subject.py` | 修改 | 不完整覆盖错误附带限制路径，保持分类码和拒绝行为 |
| `scripts/test_native_subject.py` | 修改 | 嵌套仓库正反例及点目录、tracked／base／required 输入保护 |
| `skills/workflow-verification/reference/config-guide.md` | 修改 | 唯一维护实现／Review 前预检及受控配置维护规则 |
| `skills/workflow-code-generation/reference/delivery-guide.md` | 修改 | 接线预检规则 |
| `skills/workflow-code-review/reference/reviewer-prompts.md` | 修改 | 接线审核主体覆盖预检 |
| `openspec/issues/local-artifact-subject-coverage.md` | 新增 | 已复现故障、修复边界和复跑方式 |
| `openspec/issues/index.md` | 修改 | 接入已验证故障索引 |
| 本 Change 的 `delivery.md` | 新增 | 提交清单、QA 点与审核顺序 |
| 本 Change 的 `evidence.md` | 新增 | 红绿、测试及环境证据 |

不应提交本地临时 Overlay、临时目标、Registry、Python 缓存、Worktree 和 `.agentic-framework/` 下的审核／运行记录。不修改用户级配置或真实安装，不删除未跟踪产物。

## QA 测试点

- 一个 Skill 可声明多个 tag，同一 Overlay 内不同 tag 的技能不会连带加载。
- 查询支持单 tag、多 tag 任一匹配、重复选择、无匹配和无选择诊断；输出保留 `tags` 与 `files`。
- 缺失、空、重复、非法类型、大小写或非法字符的 tag 明确失败；失败不写入目标或 Registry。
- `--tag` 用于安装、刷新、卸载或能力查询时拒绝，不静默忽略。
- 不匹配 tag 的技能存在坏链接时仍拒绝查询；Manifest 与状态只一侧丢 tag 时不能冒充旧安装。
- 旧安装缺少 tag 时查询提示迁移；源清单未补齐时刷新失败但不破坏原状态；补齐后刷新与普通重装均恢复查询；未迁移旧安装仍可卸载并保留源。
- 7 个入口明确指定阶段 tag，再匹配实现文件后缀；Java 双规范不绕过筛选；设计评审第 2 阶段仍不接收额外规则。
- CP936 宿主在关闭 UTF-8 模式时，仍可通过显式 UTF-8 子进程参数处理中文项目路径、JSON 和含中文路径的错误。
- `.gitignore` 已忽略但未显式排除的嵌套产物仓库仍造成不完整覆盖；新增诊断保留错误码并显示实际限制路径，精确声明后恢复。
- 项目配置只增加 `.artifacts`；未声明 `.github`、已跟踪、固定基准和显式必需输入仍参与主体，不修改任何检查、默认排除或基线。

## 审核顺序

1. 契约与配置：先读本 Change 的 `proposal.md`、`design.md` 和 Delta，核对 tag 选择、无匹配、旧清单迁移与卸载兼容；核对追加配置维护授权及 `verify.config.json` 只有精确目录变化。
2. 核心实现：读安装器 `_skill_tags`、`_load_extension`、`_validate_extension_state`、`validate_extensions` 和 `main`，重点检查完整校验先于过滤、互斥参数、持久化快照与只读性；再读 `SubjectError` 与两个覆盖失败分支，确认只增强诊断。
3. 调用方：读统一规范发现、7 个 Workflow 和委派指南，核对阶段选择先于 Skill 内容读取、后缀交集及已有隔离要求；预检规则只维护在配置指南，交付与审核入口只引用。
4. 测试：读安装测试新增用例与 Profile 合同，核对真实 CLI、快照对照、旧状态和 CP936 正反例；读 Native 主体测试，核对未声明嵌套仓库失败、显式配置恢复与保护输入变化；执行 `evidence.md` 中的命令。
5. 使用与知识：对照 README、安装模块概览、接口、验证地图及新增 Issue，核对用户升级步骤、可复跑路径和已验证边界。

## 知识影响与交付边界

新增契约已同步到安装模块的现有长期文档，不另建公共知识条目。只有本地确定性查询与流程声明属于本次验证范围；没有改造宿主技能执行器，也不声称所有模型调用都受到硬隔离。正式 Verify、最终 Review、归档和交付门由主编排方按实际结果处理。

主目录覆盖问题按老板后续明确授权，追加为 Task 2 的配置维护与诊断任务；不改写首次未获维护授权时的诊断历史，不删除真实产物，不重采基线。隔离验证不代替集成后原主目录的覆盖复查。
