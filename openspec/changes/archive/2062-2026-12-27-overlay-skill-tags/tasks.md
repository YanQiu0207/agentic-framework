# 实施任务清单

> 由 proposal.md / design.md / Delta 生成
> 任务总数：2
> 核心原则：一条端到端契约链，同批修改校验、加载调用方、测试与用法，不交付不接线的中间能力。

## 依赖关系总览

Task 1：Overlay tag 查询与 Workflow 加载闭环 → Task 2：用户追加的本地产物配置维护与预检 → 主编排方集成验证和最终 Review。

## 变更影响概览

### 文件变更清单

| 文件 | 操作 | 涉及任务 | 说明 |
| --- | --- | --- | --- |
| `scripts/install_agentic_framework.py` | 修改 | Task 1 | tags 校验、状态兼容和查询参数 |
| `scripts/test_install_agentic_framework.py` | 修改 | Task 1 | 行为、迁移、信任及 CLI 回归 |
| `scripts/test_profile_contracts.py` | 修改 | Task 1 | 7 个 Workflow 接线合同 |
| `skills/workflow-*/SKILL.md` 中 design.md §4.4 列出的 7 个入口 | 修改 | Task 1 | 明确阶段 tag |
| `skills/workflow-code-generation/reference/execution-setup.md` | 修改 | Task 1 | 单一规范发现规则 |
| `skills/workflow-code-generation/reference/delegated-execution-guide.md` | 修改 | Task 1 | 实现者接线 |
| `README.md` | 修改 | Task 1 | 示例及迁移 |
| `openspec/specs/backend/framework/install-agentic-framework/overview.md`、`interfaces.md`、`verification.md` | 修改 | Task 1 | 长期知识同步 |
| 本 Change 的 `delivery.md`、`evidence.md` | 新增 | Task 1 | 交付清单与真实测试证据 |
| `verify.config.json`、`scripts/native_subject.py`、`scripts/test_native_subject.py` | 修改 | Task 2 | 精确排除、限制诊断与回归 |
| `skills/workflow-verification/reference/config-guide.md`、`skills/workflow-code-generation/reference/delivery-guide.md`、`skills/workflow-code-review/reference/reviewer-prompts.md` | 修改 | Task 2 | 单一预检规则和入口接线 |
| `openspec/issues/local-artifact-subject-coverage.md`、`openspec/issues/index.md` | 新增／修改 | Task 2 | 经验证的项目故障记录 |

### 受影响接口

| 接口 | 变更类型 | 调用方 | 涉及任务 |
| --- | --- | --- | --- |
| `agentic-extension.json` 的 `skills` 条目 | 新增必填 tags | 安装器、私有 Overlay | Task 1 |
| `--validate-extensions` / `validate_extensions` | 新增可选 tag 筛选 | 7 个 Workflow、只读诊断 | Task 1 |

### 构建系统变更

无依赖和构建配置改动。

## 风险与假设

| # | 描述 | 影响任务 | 假设／处理 |
| --- | --- | --- | --- |
| 1 | 旧清单缺少 tag | Task 1 | 已批准要求迁移；卸载兼容保留 |
| 2 | 不匹配项存在坏链接 | Task 1 | 全量信任校验在 tag 过滤前 |
| 3 | 修改涉及工具清单契约，不改变外部服务 API 或权限边界 | Task 1 | Native standard，保留完整验证和最终综合审核 |

## 任务列表

### 任务 1：[x] Overlay tag 查询与加载闭环
- 状态：完成
- attempts：0
- control_stage：completed
- 文件：变更影响概览中列出的全部实现、测试、规范与使用文档。
- depends_on: []
- review_profile: standard
- 文档映射：proposal.md §1～§4；design.md §4～§9；specs/backend/framework/install-agentic-framework/overview.md 全文。
- 说明：只实现已批准的 tag 筛选与兼容行为；维护安装、刷新、查询及旧卸载链，不改项目外源清单，不修改其他任务或流程状态。
- context_files:
    - `scripts/install_agentic_framework.py` — 源读取、状态、查询及 main 调用链。
    - `scripts/test_install_agentic_framework.py` — 现有 Overlay 夹具与 CLI 测试。
    - `scripts/test_profile_contracts.py` — Workflow 合同。
    - `skills/workflow-code-generation/reference/execution-setup.md` — 查询消费方及信任边界。
    - `README.md` — 公开使用入口。
    - `openspec/specs/backend/framework/install-agentic-framework/custom/constraints.md` — 安装人工约束。
- 实现参考: research.md §1；design.md §4.4（复用现有清单快照、只读查询、链接检查和 Overlay 生命周期测试）。
- verification:
    - [x] `py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py -q` 返回 0。
    - [x] `py -3 scripts/lint_skill_graph.py` 返回 0。
    - [x] `git diff --check` 返回 0；既有无关差异不修改。
    - [x] 隔离 CLI 验证任一匹配、无匹配、旧状态迁移／卸载、非法组合与目标／Registry 只读性，中文路径兼容 CP936 宿主。
- artifacts:
    - `scripts/install_agentic_framework.py` 及两份测试。
    - design.md §4.4 列出的 Workflow、README 和长期知识。
    - `delivery.md`、`evidence.md`。
- 子任务：
    - [x] 1.1：基于现有夹具补测试，并记录新增目标用例的先失败结果。
    - [x] 1.2：实现 tags、查询过滤、状态兼容和全部消费方接线。
    - [x] 1.3：定向回归、CLI 正反例、交付说明与知识同步。

### 任务 2：[x] 本地产物配置维护、覆盖预检与诊断
- 状态：完成
- attempts：0
- control_stage：completed
- 文件：design.md §4.4 追加的配置、代码、测试、3 份技能参考、代码生成主入口及 Profile 时序合同、Issue，以及本 Change 的 `delivery.md`、`evidence.md`。
- depends_on: Task 1
- review_profile: standard
- 文档映射：proposal.md §3.3 第 7 项；design.md §4.4 追加决定与 §7 追加验证。
- 说明：这是用户明确授权的配置维护任务，不是为了使原验证过关临时放宽门禁。只在当前项目原有列表加入经核实的 `.artifacts`，不改默认排除、检查项、基线或输入保护；使失败诊断暴露具体路径，并在现有技能流程中前置预检。保持 tag 行为不变。
- context_files:
    - `verify.config.json` — 本地目录显式配置和原有 checks。
    - `scripts/native_subject.py` — capture、compute、比较及排除边界。
    - `scripts/vcs.py` — untracked 枚举与 nested repository 输入。
    - `scripts/test_native_subject.py` — 真实 Git／SVN 输入覆盖测试。
    - `skills/workflow-verification/reference/config-guide.md` — 现有配置维护规则与信任边界。
- 实现参考: design.md §4.4 追加清单；现有 local_directory_prefixes、capture_subject、SubjectError 和本地目录保护测试。
- verification:
    - [x] `py -3 -m pytest scripts/test_native_subject.py -q` 返回 0，无因本次修改产生的跳过或缩减。
    - [x] 配置只追加 `.artifacts`，原 checks、默认排除与基线不变；反例证明不排除所有点目录，tracked／base／显式输入仍参与。
    - [x] `py -3 scripts/lint_skill_graph.py`、`git diff --check` 返回 0；新诊断保留错误码并包含实际限制路径。
    - [x] 独立夹具先复现缺配置失败，再证明精确声明恢复；结果写入现有 evidence.md。
- artifacts:
    - 本项目排除配置、增强错误诊断与回归。
    - 3 份技能参考和项目 Issue。
    - 更新后的 `delivery.md`、`evidence.md`。
- 子任务：
    - [x] 2.1：新增复现与输入保护测试，运行先失败对照。
    - [x] 2.2：精确配置、诊断及技能规则实现。
    - [x] 2.3：定向回归及故障记录、交付说明同步。

## 文档覆盖映射

| 文档章节 | 任务 | 说明 |
| --- | --- | --- |
| proposal.md §1～§4 | Task 1 | 背景、需求、验收与知识同步 |
| proposal.md §5、research.md | Task 1 | 实现定位与来源，不新增功能 |
| design.md §4～§9 | Task 1 | 接口、兼容、风险、验证与发布 |
| Delta 全文 | Task 1 | 同步长期模块文档 |
| proposal.md §3.3 第 7 项、design.md §4.4 与 §7 追加范围 | Task 2 | 经用户授权修复本地配置和预检，而非绕过门禁 |

## 知识同步

| Delta | 长期目标 | 动作 | 状态 | 索引更新 |
| --- | --- | --- | --- | --- |
| `specs/backend/framework/install-agentic-framework/overview.md` | `openspec/specs/backend/framework/install-agentic-framework/overview.md` | MODIFIED | Completed | 保留模块入口，`openspec/index.md` 增加 2062 归档导航 |
| Task 1 查询接口 | `openspec/specs/backend/framework/install-agentic-framework/interfaces.md` | MODIFIED | Completed | 现有安装模块入口不变 |
| Task 1 验证地图 | `openspec/specs/backend/framework/install-agentic-framework/verification.md` | MODIFIED | Completed | 现有安装模块入口不变 |
| Task 2 已验证故障 | `openspec/issues/local-artifact-subject-coverage.md` | ADDED | Completed | 已更新 `openspec/issues/index.md` |

## 知识冲突

- 结论：无冲突。长期文档的原实现描述已按本次代码与回归证据更新；人工约束未修改。目录排除只在用户授权的配置维护步骤追加 `.artifacts`，不改变全部检查或输入保护，也不覆盖公共知识。

## 实际 Diff 核对

- 核对状态：PASS。已用 `git diff 1141da1 --name-status` 对照 Change、实现与长期文档；六模块 304 项回归及后续 22 项 Profile 合同分别通过。源代码、测试和配置在首审后未再变化；交付知识元数据补齐不作为新行为或新测试通过的替代证据。
