# Agentic Engineering Framework

基于 Skill 的模块化 Agentic Engineering 框架——将工程纪律与 AI 能力系统性结合，覆盖从需求澄清到代码审查的完整研发流程，并通过反馈闭环自动沉淀团队工程经验。

> 关于 Agentic Engineering 方法论的完整推导，参见 [《从第一性原理思考 Agentic Engineering》](./agentic_engineering.md)。本框架是该文章的实践落地。

效果评估：[工作流盲测](evaluation/behavior.md) · [QuixBugs 修复实验](evaluation/quixbugs/README.md) · [SWE-bench 配对实验](evaluation/swebench/paired-2026-12-13.md) · [真实任务与七天返工](evaluation/real-task-cases/README.md)。

验证工具：[独立验收与验证地图](skills/project-knowledge/reference/verification-map.md#冻结与复核) · [历史缺陷回放](evaluation/real-task-cases/README.md#把已确认的缺陷转为回归测试) · [属性、变异与有限状态验证](evaluation/properties/README.md)。

## 快速开始

### 1. 克隆仓库

```bash
git clone https://github.com/davidYichengWei/agentic-engineering-framework.git
cd agentic-engineering-framework
```

### 2. 选择一个 Profile 安装

生产项目使用 Production Profile：

```bash
python scripts/install_agentic_framework.py E:/path/to/production-project --profile production
```

大型非生产工具使用 Tooling Profile：

```bash
python scripts/install_agentic_framework.py E:/path/to/tooling-project --profile tooling
```

Tooling 可显式增加 Pack：

```bash
python scripts/install_agentic_framework.py E:/path/to/tooling-project \
    --profile tooling \
    --with frontend \
    --with telemetry
```

| Pack | 用途 | 可用 Profile |
| --- | --- | --- |
| `frontend` | 前端设计、React 规范和浏览器验证 | 仅 Tooling |
| `project-init` | 项目初始化、项目知识库和跨项目公共知识库接线 | Production、Tooling |
| `open-code-review` | 接入外部 OCR 审查工具 | Production、Tooling |
| `telemetry` | 会话成本和收敛情况分析 | Production、Tooling |

> 两个 Profile 安装的 Skill 与 Command 集合完全相同；`--profile` 只影响运行时治理强度（Review 档位、批准门、归档证据）以及是否装入 `validate_change.py`（仅 Production）。`frontend` pack 仅 Tooling 可用。详见 [「双 Profile 路由」](#双-profile-路由)。

目标路径使用 `.` 时，表示把框架安装到当前目录；给其他项目安装时，应填写该项目的真实路径。

安装器同时写入 `.codex/` 和 `.claude/`，并在目标项目的 `.agentic-framework/manifest.json` 记录 Profile、Packs、Overlay 描述符（名称、来源、清单哈希、Skill 与链接快照）和受管核心链接。每个 Overlay 的规则与链接状态单独写入 `.agentic-framework/extensions/<name>.json`，并与描述符交叉校验。用户级 Registry 位于 `~/.agentic-framework/installations.json`，记录框架仓库安装到了哪些项目及其 Overlay 来源选择。默认禁止两个生命周期入口混装；切换时必须显式传 `--switch-profile`。

Workflow 不直接读取 Overlay 状态文件或使用目标项目 Manifest 的 `source` 执行脚本：它从当前已加载的核心 workflow `SKILL.md` 真实路径（解析链接后）向上定位受信框架根，运行 `python <framework-root>/scripts/install_agentic_framework.py --validate-extensions . --tag <当前步骤指定的 tag>`，并只消费成功返回的 JSON 规则。该只读查询先校验全部扩展的 Manifest、状态和实际客户端链接，再按 tag 筛选，并拒绝 Manifest 来源与当前安装器不一致的项目；失败时不得加载 Overlay。

安装默认采用**软连接**，不复制框架内容：Skill 目录以及 Agent、Command、脚本文件均指向当前框架仓库。更新已有源文件后，所有已安装项目立即读取新内容；新增、删除、重命名资产或调整 Profile、Pack 后，运行一次批量刷新：

```bash
python scripts/install_agentic_framework.py --refresh-all
```

`--refresh-all` 只刷新由当前框架仓库登记的目标，并用目标 Manifest 二次确认项目身份；单个失效登记不会阻止其他项目继续刷新，但命令最终返回失败并列出问题目标。

旧版复制式安装需要先对每个项目重新执行一次原安装命令。安装器会把旧 Manifest 升级为链接式 Manifest，并将项目写入用户级 Registry；此后才能使用 `--refresh-all`。

旧 v2 链接式 Manifest 仍可读取，但使用 `--refresh-all` 前必须对目标项目显式重新安装一次，以升级为 v3。

> **注意**：不要在目标项目的 `.codex/` 或 `.claude/` 受管路径中直接编辑链接内容，这会直接修改框架仓库。框架仓库被移动或删除后链接会失效，需要从新位置重新安装。Windows 创建软连接需要相应权限；建议启用「开发人员模式」，安装器不会静默回退为文件复制。

安装、卸载和 `--refresh-all` 会共同更新用户级 Registry，当前不支持并发执行这些命令；请等待一个安装器进程结束后再启动下一个。

安全卸载只删除 Manifest 中记录且仍指向预期源的受管链接，不删除框架源文件或项目自有文件：

```bash
python scripts/install_agentic_framework.py . --uninstall
```

受管链接被替换为普通文件或改指向其他位置时，重装、切换和卸载都会失败；请先人工核对并恢复预期链接，`--force` 不会绕过这项链接完整性检查。该参数只为旧版复制式安装保留。安装器始终拒绝穿过目标目录中的软连接、Junction 或其他 Reparse Point 操作。

### 3. 验证

启动与 agent 的对话，尝试一个 command：

```
/code-review
```

Agent 应该会加载 `workflow-code-review` skill 并按照定义的审查流程执行。

## 双 Profile 路由

两个 Profile 共用统一的 `workflow-*` 入口与状态机；差异由 manifest 的 `profile` 字段与治理守卫（`governance_guards.py`）承载，不再由独立入口集合表达（change 2045 退役 `opsx-*` 后统一）。

| 判断 | Production | Tooling |
| --- | --- | --- |
| 适用场景 | 进入生产环境的功能、修复和架构变更 | 大型非生产工具 |
| 入口 | `/requirements-clarification` 或 `/quick-design` | 同左 |
| Artifact | `openspec/changes/<name>/` | `openspec/changes/<name>/` |
| 执行节奏 | 同一状态机；治理守卫在转移点逐 Task 判定 | Tasks 批准后 DAG 分波自主执行 |
| Task Review | 普通 Task 单综合审核；高风险 Task 五维审核（守卫强制） | 不启动 LLM Review |
| 最终 Review | 固定五维集成审核（守卫强制 `strict`） | 全部完成后一次风险分级审核 |
| 当前实现事实源 | 代码 | 代码 |

### Production 工作流

Production 与 Tooling 共用同一入口，Production 的治理语义由 `governance_guards.py` 的转移守卫在执行期即时承载：

```text
/requirements-clarification 或 /quick-design
    → /system-design
    → /code-generation 路由（Plan 总门 + 逐任务 Review 守卫 + 批准门）
        → 实现、测试和风险分档审核
        → Delivery 门禁（交付证据 + 五维 strict 集成 Review）
        → Archive 门禁（知识影响 + Delta 同步）
```

门禁由 `scripts/validate_change.py`（Plan／Delivery／Archive 三阶段）与 `skills/workflow-code-generation/scripts/governance_guards.py`（执行期转移守卫）共同提供。Skill 从自身目录向上定位 `../../scripts/validate_change.py`；安装器只在 **Production Profile** 下把该文件以软链接单独装入目标的 `.codex/scripts/` 与 `.claude/scripts/`（单文件软链接，不复制整个 `scripts/` 目录，Tooling Profile 不装）。

本框架维护受控的 `openspec/specs/` 长期辅助知识库；**代码、Schema、配置、测试和运行证据仍是当前实现事实源**。Change Artifacts 记录本次变更契约，并在归档前同步已验证、具有长期价值的 Delta。

### Tooling 工作流

Tooling 默认走 Native Delivery；DAG、状态和恢复按任务依赖、并行写入或中断恢复需求启用，不再因中等复杂度自动建立完整 Runtime Run。

```text
/requirements-clarification 或 /quick-design
    → /system-design
    → /code-generation 路由
        ├── Native Delivery（默认）
        │   → 按需 DAG／worktree、实现、测试和任务级机器检查
        │   → 独立 v2 机器验证 → 一次风险分级 Review（strict 含独立 Judge）
        │   → Native Delivery Verdict（按后端分四种终态）
        └── 完整 Runtime Run（仅显式选择）
            → init-run、Run 级 Artifact、全局机器验证与 Review
            → Trust Gate
```

完整 Runtime Run 只经显式 `--execution-mode runtime`、项目硬性审计要求或跨宿主验证启用（change 2048）；`strict` 风险、并行 Worktree 写入和长任务恢复都留在 Native——strict 走带独立 Judge 的 Native strict Review，并行用 Worktree 隔离，恢复按 tasks／工作区／验证事实只读续行。Native Delivery 只证明独立机器验证、档位匹配的集成 Review、知识影响和工作区证据，交付门重算内容主体并核对 Review／Verify／当前三方一致；不证明 Trust Gate、Harness 能力或完整证据图。Fast-Path 在兼容期保留 lightweight 有界裁决，不是完整 Runtime 的替代品。

Tooling 不对每个 Task 启动 LLM Review，以避免重复上下文和 Token 消耗；机器验证、失败隔离和 intent 检查仍保留。

#### 版本控制与交付终态

- **纯 Git**：默认交付要求工作区干净，产出 `native-delivery-pass`；存在预存残留时用 Scoped Delivery（冻结范围 + 残留快照），产出 `git-scoped-delivery-pass`——成功只表示「本次交付范围干净，预存残留未变化」。
- **纯 SVN**：原生串行开发，不创建 Git 镜像。无提交授权时本地验证完成后产出 `svn-pending-commit`（完成报告状态，不是正式交付 PASS）；取得授权提交后按确切 revision 隔离核验（节点基准、范围、内容与属性），产出 `svn-revision-verified`。提交结果不明先核对服务器日志与实际内容，不盲目重提；提交后验证失败如实报告，不自动回滚。
- **双 VCS 并存**：Verify、路由与交付门拒绝隐式选择，需显式 `--vcs-backend git|svn`。
- **兼容与回退**：Runtime v1 Schema 与既有 Run 按原合同保留可读可校验，不迁移不改写；旧并行／恢复 CLI flags 在一个兼容版本内仍接受（只表示执行需求）；Native v2 产物（`schemas/native/`）与 Runtime v1 分目录分版本，校验器显式分派，旧校验器不误读新报告。

## 功能与设计文档

| 主题 | 当前状态 | 文档入口 |
| --- | --- | --- |
| 框架特性、开发进展与开源对比 | 当前综合说明 | [框架特性、进展与框架对比](docs/framework-features-status-and-comparison.md) |
| 双 Profile 总体设计 | 当前合同 | [单仓库双 Profile 合并方案](openspec/specs/backend/engineering/tech/framework-unification.md) |
| 机器验证 Verify | 已实现；支持 `build`、`test`、`lint`、基线对比和 spec drift | [workflow-verification](skills/workflow-verification/SKILL.md)、[配置指南](skills/workflow-verification/reference/config-guide.md) |
| 项目知识库与跨项目公共知识库 | 已实现：双 Profile 统一 `openspec/` Artifact、项目长期 Specs、Change Delta、归档门禁和公共知识晋升 | [统一方案](openspec/specs/backend/engineering/tech/knowledge-management.md)、[实施任务](openspec/changes/archive/2026-07-19-unified-knowledge-management/tasks.md) |
| 会话遥测 | `telemetry` Pack 提供成本、Review 和收敛分析 | [会话遥测](docs/tooling/11-session-telemetry.md) |
| Tooling 执行模型 | 已实现；Native-first 路由、可选 DAG／恢复、显式 Runtime 启用（change 2048）和最终 Review | [控制流概览](openspec/specs/backend/framework/workflow-control/overview.md) |
| Tooling 演进记录 | 历史设计证据，不是当前实现事实源 | [Tooling 资料索引](docs/tooling/README.md) |

其中 `docs/tooling/` 来自合并前 Tooling 框架的设计快照，部分内容保留了已经废弃的旧版 `project-knowledge` 等历史描述。判断当前行为时，以代码、Skills 和双 Profile 总体设计为准。现行 `skills/project-knowledge` 是 Production 与 Tooling 共用的项目知识路由和归档规范，与历史文档所指的旧版不是同一套机制。

### 手动运行变更校验

```bash
python <agent-config-dir>/scripts/validate_change.py --repo . --change openspec/changes/<ticket>-<change-name> --phase plan
python <agent-config-dir>/scripts/validate_change.py --repo . --change openspec/changes/<ticket>-<change-name> --phase delivery
python <agent-config-dir>/scripts/validate_change.py --repo . --change openspec/changes/<ticket>-<change-name> --phase archive --archive-target openspec/changes/archive/<ticket>-YYYY-MM-DD-<change-name>
```

`<agent-config-dir>` 例如 `~/.claude` 或 `~/.codex`。在框架源码目录内开发时，也可直接使用 `python scripts/validate_change.py ...`。

Archive 阶段的 `--archive-target` 必须填写即将移动到的实际路径，日期使用执行当天。退出码 `0` 表示通过，`1` 表示存在确定性违规，`2` 表示调用、路径或校验器内部错误。需要结构化输出时追加 `--json`。

每次变更产出结构：

```
openspec/changes/<ticket>-<change-name>/
├── proposal.md         # 为什么改、改什么
├── tasks.md            # 实现任务清单
├── design.md           # 技术设计（Standard 必选，Quick 不需要）
└── specs/
    └── [capability]/
        └── spec.md     # ADDED / MODIFIED / REMOVED
```

AI 在不同阶段扮演不同角色：需求阶段是**引导者**（通过结构化提问帮你将模糊意图显式化）、设计阶段是**协作者**（分析权衡、提出替代方案）、编码阶段是**执行者**（在明确规格下自主实现）。每个阶段产出的结构化文档自然成为下一阶段的高质量上下文，形成正向循环。

**流程的严格程度与任务的风险成正比**——不必每次都走完整流程：

- **小 bug 修复？** → 直接 `/code-generation`
- **内部工具或小型服务？** → 直接 `/quick-design`
- **线上故障？** → 直接 `/troubleshooting`
- **优化热点路径？** → 直接 `/performance-optimization`
- **审查一个 diff？** → 直接 `/code-review`

## 经验沉淀（Self-Refinement）

AI agent 没有跨会话记忆——这一轮对话中纠正过的错误，下一轮可能原样重现。Self-Refinement 机制通过将纠错经验转化为持久化的 Skills 来解决这个问题。

**两种触发方式：**

- **自动触发**：当你在协作中纠正了 AI 的错误，AI 会在完成纠正后，在回复末尾给出轻量的经验沉淀建议（不超过 3 条），经你确认后执行。
- **手动触发（`/reflect`）**：主动发起当前对话的全面回顾。AI 会识别对话中所有被纠正的错误模式，对每个错误执行完整的诊断闭环：识别错误模式 → 诊断根因 → 检索现有知识 → 生成建议 → 用户确认 → 执行更新。

**典型场景：**

| 你纠正了什么 | 沉淀到哪里 |
|------------|-----------|
| "变量命名应该用 snake_case" | `std-*` 编码规范 Skill |
| "这个模块的锁应该用 bthread mutex" | `std-*` 模块规范 Skill |
| "不要跳过 spec 直接写代码" | `workflow-code-generation` Skill |
| "错误处理要用 Status 而不是返回 -1" | `bp-coding-best-practices` Skill |

这使得团队的工程经验可以**从对话中自然生长**，而非依赖人工维护文档。每次纠正都是一次改进框架的机会。

## 如何扩展

Best Practices 和 Standards 是框架中**最需要按项目定制**的部分。框架不规定具体内容——它规定的是**知识应该以什么形式存在、在什么时机被加载、如何被演进**。

### 通过 Overlay 添加私有语言规范

不要修改框架克隆中的 Skill、workflow 或安装器来保存私有规范。请把私有 Overlay 放在独立 Git 仓库；框架仓库只跟随上游更新，Overlay 仓库独立演进。

```text
my-agentic-overlay/
├── agentic-extension.json
└── skills/
    └── std-company-rust/
        ├── SKILL.md
        └── reference/
            └── style-guide.md
```

`agentic-extension.json` 声明名称、Skill 路径、适用文件后缀和阶段 tag：

```json
{
    "schema_version": 1,
    "name": "company-standards",
    "skills": [
        {
            "name": "std-company-rust",
            "path": "skills/std-company-rust",
            "files": [".rs"],
            "tags": ["implementation", "testing", "review"]
        }
    ]
}
```

安装时可重复传入 `--extension`：

```powershell
python scripts/install_agentic_framework.py E:/path/to/project `
    --profile tooling `
    --extension E:/path/to/my-agentic-overlay
```

对已安装的项目，未传 `--extension` 的普通重装会继承 Manifest 中已登记的 Overlay；显式传入一个或多个 `--extension` 则替换该选择。

每个 Skill 的 `tags` 必须是非空、无重复的小写 kebab-case 字符串列表，例如 `requirements`、`design-review`；允许自定义 tag。Workflow 的默认选择如下：

| 步骤 | 查询 tag |
| --- | --- |
| 需求澄清 | `requirements` |
| 快速设计、系统设计 | `design` |
| 设计评审 | `design-review` |
| 代码生成 | `implementation` |
| 测试生成 | `testing` |
| 代码审核 | `review` |

只有「项目已安装的 Overlay ∩ 当前步骤 tag ∩ 目标实现文件后缀」中的 Skill 才会加载。需求澄清只想加载一个 Skill，就只给该 Skill 添加 `requirements`；不同项目的专属规则仍用各自的 `--extension` 安装选择控制，不需要项目 tag。

可以从受信框架根运行只读查询，检查某个项目在指定阶段的候选：

```powershell
python scripts/install_agentic_framework.py --validate-extensions E:/path/to/project --tag requirements
```

重复 `--tag` 按任一匹配；不传时列出全部已校验规则，仅用于诊断。成功输出保留每个 Skill 的 `name`、`files`、`tags`；无匹配返回空候选，不回退到凭描述猜阶段。`--tag` 不能用于安装、刷新、卸载或能力包查询。

旧 Overlay 必须先在源清单的每个 Skill 上补齐 `tags`，再对项目普通重装或执行下方刷新命令；仅修改源清单不会更新目标项目的规则快照。补齐前安装和加载会报迁移提示，但已有旧安装仍可安全卸载，不删除 Overlay 源。

框架与 Overlay 的已有内容都使用链接。修改 Overlay 内已有 Skill 后，目标项目会立即读取新内容；新增、删除或重命名 Skill、规则或 Overlay 后，运行：

```powershell
python scripts/install_agentic_framework.py --refresh-all
```

`--refresh-all` 使用 Registry 中登记的 Overlay 路径重新读取清单；Overlay 移动或缺失时会失败，需以新路径显式重新安装。卸载框架时会一并删除 Overlay 的受管链接和状态，但不会删除 Overlay 源仓库。

Overlay 只能声明新的 Skill 目录、文件后缀和 tag 规则，不能覆盖核心或其他 Overlay 的同名 Skill，不能安装 Agent、Command、脚本，也不能修改 `AGENTS.md` 或 workflow。清单的名称、相对路径、文件后缀、tag 和链接完整性都会校验；冲突、路径穿越、无效清单或被篡改的受管链接都会失败且不覆盖项目自有文件。

### 添加最佳实践

私有 `bp-*` Skill 也应放入上文的独立 Overlay 仓库，并在 `agentic-extension.json` 的 `skills` 中声明其路径、适用文件后缀与 tag；不要为了私有规则修改核心 workflow。

只有准备贡献给上游、对所有框架用户通用的能力，才在框架仓库创建新的 `bp-*` Skill：

```
skills/
└── bp-security/
    ├── SKILL.md
    └── reference/
        └── owasp-top-10.md
```

上游公共能力可在对应的 workflow Skill 中引用。常见的集成点：

| 集成点 | 何时添加 |
|--------|----------|
| `workflow-code-generation` → 步骤 4（加载编码规范） | 编码时需要遵循的规范 |
| `workflow-code-review` → 审查维度 | Review 时需要检查的维度 |
| `workflow-test-generation` → 测试策略 | 需要考虑的测试类别 |
| `troubleshooting` → 模块专项指南 | 特定领域的排查知识 |

### 添加排查案例

将案例文件放入 troubleshooting skill 的 reference 目录：

```
skills/
└── troubleshooting/
    └── reference/
        └── cases/
            └── <module>/
                └── <case-name>.md
```

### 编写新 Skill

使用 `/skill-authoring` 获取编写指导。核心原则：

- **只写 AI 不知道的内容** — 项目特定信息，而非通用知识
- **SKILL.md 不超过 500 行** — 详细内容放在 `reference/` 文件中
- **引用深度只有一层** — 不要出现 A→B→C 链式引用

完整的编写指南见 `skills/bp-skill-authoring/`。

## 解决什么问题

AI 编码 agent 能力很强，但缺乏纪律性。没有明确的流程约束时，它们往往会：

- 跳过需求澄清，直接写代码——在意图转化链的源头就引入损耗，越往下游代价越大
- 会话中途忘记编码规范——LLM 的工作记忆有限且易失，关键上下文随对话膨胀而被稀释
- 跨会话输出质量不一致——LLM 没有持久记忆，上一次会话中学到的教训下一次全部丢失
- 生成速度远超审查速度——生成成本骤降但验证成本未降，认知过载成为新瓶颈

本框架通过将工程最佳实践编码为 agent 可读的 Skill 文件来系统性地解决这些问题：

| 核心实践 | 解决什么 | 框架中的体现 |
|---------|---------|------------|
| **Context Engineering** | 上下文质量决定输出质量上限 | Spec-First、渐进式披露、按需加载 |
| **AI 全链条参与** | 源头损耗传播最远、修复代价最高 | 从需求澄清到代码审查的完整 Workflow |
| **小任务推进、多层次验证** | 控制 AI 概率性输出的错误累积 | 任务拆解 + 完成后统一审查 + 多维度验证 |
| **Knowledge as Code** | 团队私有知识是 AI 的知识盲区 | Best Practices / Standards 编码为 Skill |
| **Error-Driven Refinement** | LLM 无跨会话记忆，纠错经验易丢失 | Self-Refinement 自动/手动反馈闭环 |

## 适合谁使用

- **个人开发者**：使用 AI 编码 agent（Claude Code、Codex CLI、CodeBuddy、Cursor、Windsurf 等），希望获得更可靠、结构化的输出。
- **工程团队**：希望标准化 AI agent 在团队代码库中的工作方式——将资深工程师的设计原则和编码规范编码为 Skill，通过 AI 分发给每个成员，拉平团队内部的能力差异。
- **Skill 作者**：希望基于成熟的结构和最佳实践来编写自定义 agent skill。

## 框架架构

```
                                   ┌──────────────┐
                                   │   用户请求    │
                                   └──────┬───────┘
                                          │
                                          ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                         Production / Tooling Workflow Skills                          │
│                                                                                     │
│         需求澄清  ──▶  系统设计  ──▶  代码生成  ──▶  测试与验证  ──▶  Review / 归档         │
│                                                                                     │
└─────────────────────────────────────────┬───────────────────────────────────────────┘
                                          │
                                       按需调用
                                          │
                      ┌───────────────────┼───────────────────┐
                      ▼                   ▼                   ▼
            ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
            │  Best Practices  │ │    Standards     │ │      Docs        │
            │   (通用知识)      │ │  (项目私有知识)     │ │  (Docs as Code)  │
            │                  │ │                  │ │                  │
            │  架构设计         │ │   语言规范         │ │  spec.md         │
            │  编码实践         │ │   模块规范         │ │  设计文档         │
            │  性能优化         │ │   测试规范         │ │  架构决策记录      │
            │  分布式系统        │ │  ...             │ │  ...             │
            │  ...             │ │                  │ │                  │
            └──────────────────┘ └──────────────────┘ └──────────────────┘

┌──────────────────────────────────────┐  ┌──────────────────────────────────────────┐
│  Troubleshooting (独立入口)            │  │  Self-Refinement (反馈闭环)               │
│                                      │  │                                          │
│  编译错误 / 运行异常 /                  │  │  自迭代 Skill (自动触发)                   │
│  流水线报错 / 现网告警                  │  │  + 经验沉淀 Command (手动触发)              │
└──────────────────────────────────────┘  └──────────────────────────────────────────┘
```

框架分为三层文件结构，对应不同的加载时机：

```
agents/      → Subagent 定义（如代码审查中的专项 reviewer）
commands/    → 用户触发的入口（如 /code-generation、/troubleshooting）
skills/      → 详细的工作流和知识定义（按需加载，不消耗常驻上下文）
```

### Agents

Agent 是可独立执行子任务的专项角色，由 workflow skill 按需调度：

| Agent | 职责 |
|-------|------|
| `codebase-researcher` | 深度代码库探索，追踪调用链、分析模块依赖 |
| `comprehensive-reviewer` | 普通风险综合审查：正确性、需求符合度、健壮性和工程规范 |
| `performance-reviewer` | 性能专项审查：热路径、内存、锁竞争、算法复杂度 |
| `robustness-reviewer` | 健壮性专项审查：边界条件、错误处理、资源泄漏 |
| `spec-compliance-reviewer` | Spec 符合度审查：验证实现是否匹配设计 |
| `standards-reviewer` | 编码规范审查：命名、风格、宏使用、锁原语 |
| `magical-prompt-reviewer` | 契约与信任链审查：变更引入的契约破坏和信任链断裂 |
| `review-critic` | 对抗性验证：对候选 finding 寻找反证，驳回误报 |
| `design-*`（8 个） | 无上下文设计评审：由 `workflow-design-review` 在 design.md 批准前分阶段派发 |

### Commands（用户触发）

Command 是加载对应 skill 的快捷方式：

**通用入口**

| Command | 加载的 Skill |
|---------|-------------|
| `/code-review` | `workflow-code-review` |
| `/architecture-improvement` | `workflow-architecture-improvement`（只读调查存量架构，用户选择后讨论） |
| `/troubleshooting` | `troubleshooting` |
| `/performance-optimization` | `bp-performance-optimization` |
| `/reflect` | `self-refinement` |
| `/skill-authoring` | `bp-skill-authoring` |

**OpenSpec 工作流**

| Command | 加载的 Skill |
|---------|-------------|
| `/requirements-clarification` | `workflow-requirements-clarification` |
| `/system-design` | `workflow-system-design` |
| `/quick-design` | `workflow-quick-design` |
| `/code-generation` | `workflow-code-generation` |
| `/test-generation` | `workflow-test-generation` |
| 归档阶段 | `validate_change.py` archive 门 + `check_delivery.py` |

**Tooling 工作流**

| Command | 加载的 Skill |
| --- | --- |
| `/requirements-clarification` | `workflow-requirements-clarification` |
| `/system-design` | `workflow-system-design` |
| `/quick-design` | `workflow-quick-design` |
| `/code-generation` | `workflow-code-generation` |
| `/test-generation` | `workflow-test-generation` |
| `/verification` | `workflow-verification` |

### Skills

Skill 是框架的核心载体——模块化、按需加载、可组合。大量 Skills 不会拖垮上下文窗口，因为框架采用三层加载机制：

| 层级 | 内容 | 加载时机 | Token 成本 |
|------|------|---------|-----------|
| **L1: Metadata** | YAML frontmatter（name, description） | Agent 启动时 | ~100/Skill |
| **L2: Instructions** | SKILL.md 主体指令 | Skill 被触发时 | < 5k |
| **L3: Resources** | reference/（参考文档）、scripts/（脚本） | 被显式引用时 | 按需 |

Skill 分为五类：

| 前缀 | 类型 | 角色 | 示例 |
|------|------|------|------|
| `workflow-*` | 统一执行入口（Production 与 Tooling 共用） | 自主执行、验证、Review 与治理守卫 | `workflow-code-generation`、`workflow-code-review` |
| `bp-*` | 最佳实践 | 通用工程知识，由工作流按需加载 | `bp-coding-best-practices`、`bp-distributed-systems` |
| `std-*` | 编码规范 | 语言/团队特定的编码标准 | `std-cpp`、`std-go` |
| *（其他）* | 工具型 | 独立能力 | `troubleshooting`、`self-refinement` |
