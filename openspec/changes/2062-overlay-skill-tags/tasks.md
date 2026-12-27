# 实施任务清单

> 由 proposal.md / design.md / Delta 生成
> 任务总数：1
> 核心原则：一条端到端契约链，同批修改校验、加载调用方、测试与用法，不交付不接线的中间能力。

## 依赖关系总览

Task 1：Overlay tag 查询与 Workflow 加载闭环 → 主编排方集成验证和最终 Review。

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
- 文档映射：proposal.md §1～§4；design.md §4～§9；specs/backend/framework/install-agentic-framework/overlay-tags.md 全文。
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

## 文档覆盖映射

| 文档章节 | 任务 | 说明 |
| --- | --- | --- |
| proposal.md §1～§4 | Task 1 | 背景、需求、验收与知识同步 |
| proposal.md §5、research.md | Task 1 | 实现定位与来源，不新增功能 |
| design.md §4～§9 | Task 1 | 接口、兼容、风险、验证与发布 |
| Delta 全文 | Task 1 | 同步长期模块文档 |
