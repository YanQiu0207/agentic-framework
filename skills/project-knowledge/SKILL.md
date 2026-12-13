---
name: project-knowledge
description: 项目知识读取、更新和归档规范。处理 Change、长期知识、已验证故障或知识影响检查时使用。
---

> 输出一行：`Using project-knowledge`

# 项目知识管理规范

Production 与 Tooling 的 Shared Core 合同：按 §3 读取，冲突查 §4，写入查 §5～§7，高级操作先过 §8，交付必做 §9。

## 1. 不可违反的边界

- 活跃 Change 是实现和验收契约。长期 Specs、Issues、Archive 和公共知识仅作线索；当前事实以代码、Schema、配置、测试和运行证据核实。冲突时同时展示双方证据和不确定性，不静默选边或覆盖。
- 只查当前项目和已接线的公共库，不查兄弟项目。此约定不提供权限隔离。
- 自动任务不得覆盖 `custom/`。跨项目候选留在项目或交付报告，用户明确确认后才能按 §8 晋升。

## 2. 统一目录

统一从 `<project>/openspec/` 访问，即使正文链接到外部私有目录。根索引为 `index.md`，长期知识和故障分别从 `specs/index.md`、`issues/index.md` 进入；§5 的分类目录按需创建。

当前契约位于 `changes/<ticket>-<change-name>/`：`proposal.md`、`specs/` 下的 Delta，以及适用的 `design.md`、`tasks.md`、`research.md`。历史归档在 `changes/archive/`。

## 3. 什么时候读取

### 3.1 固定入口与渐进加载

先读 `openspec/index.md`，按任务查分类索引或活跃 Change，只加载相关条目。索引未命中才在相关子目录定向检索，不默认扫描整个项目知识或公共库。

### 3.2 任务读取路由

| 任务类型 | 优先读取 |
| --- | --- |
| 需求澄清 | `openspec/index.md`、相关 `specs/business/`、相似历史 Change、相关 Issues |
| 系统设计 | 当前 Change、相关业务域、`specs/common/`、相关模块或服务的 `custom/`、相关 Issues |
| 编码实现 | 当前 Change、相关模块或服务的 `custom/constraints.md` 与 `custom/pitfalls.md`，然后读取代码 |
| 测试生成与行为验证 | 当前 Change 的验收条件、业务规则、共享契约、相关 Issues 和受影响功能的[验证地图](reference/verification-map.md) |
| Code Review | 当前 Change、相关业务规则、共享契约、模块约束、代码 Diff |
| 故障排查 | 项目 Issues、相关 `custom/pitfalls.md`、代码、日志和配置；必要时再查公共 Issues |
| 交付归档 | 当前 Change、实际 Diff、测试与运行证据、知识影响清单 |

### 3.3 什么时候查询公共知识

仅在用户要求、设计需通用方法或工具经验、项目未命中、问题涉及语言／框架／工具／网络／系统，或需选跨项目方案时查询。不得仅凭公共知识判断本项目的业务、接口、决策、部署或数据规则。

### 3.4 跨 Change 共享领域模型

解释需求、工程访谈或设计决策前，先读项目共享模型，再叠加本次 Change 已批准的差异。实现、测试与 Review 涉及领域语义时同样执行。

- 从 `openspec/specs/business/index.md` 定位术语、概念职责与关系、规则与不变量、跨模块流程（§5）。不能只看术语表或当前 Change。
- 新增、改名或退役业务域时，同轮更新 `business/index.md`：每个域一行名称、范围、`overview.md` 链接，并登记 `glossary.md` 分节到目录的映射。小项目可直接在 `specs/index.md` 登记并链接，不建空层级。
- 同名概念按上下文区分。按 §3.1 仍无定义或无法判断上下文才询问。业务定义不证明实现已满足。

### 3.5 知识读取回执

在设计、编码、测试生成或审查判断前，用现有进度消息简报：

- 已读：实际文件路径及相关约束，不只列目录。
- 未命中：查过的索引、范围与关键词。区分入口缺失、不可读、未检索和检索无结果。公共库未查说明不适用或未接线，不为回执扫库。
- 冲突：按 §4 报告，未核实注明待核实。

新会话重新读取；同会话同范围且内容未变可复用回执，变化时补读并更新。委派时传路径和约束，执行者实际读取或复用自己已加载且未变的内容并返回回执，主 Agent 汇总；派发不算已读。

交付报告注明采用依据及设计、代码、测试或审查位置，未采用说明原因。不另建文件或门禁；回执不能代替工具记录与语义核对。

## 4. 知识与代码冲突

发现冲突后停止静默归并，输出以下证据：

```markdown
## 知识与代码冲突

- 知识文件：`<path>`
- 知识结论：<原结论摘要>
- 知识版本：`source_ref: <value>`；缺失时写「未记录」
- 当前证据：`<code/schema/config/test/log path:line>`
- 当前现状：<证据所显示的行为>
- 冲突类型：自动知识可能过期 / 人工知识与实现不一致 / Change 与实现不一致 / 公共建议不适用
- 不确定性：<为什么暂时不能判断谁需要修改>
- 下一步：更新知识 / 修正代码 / 更新 Change / 继续调查，请用户确认
```

处理规则：

- 自动生成知识与代码冲突：先比较 `source_ref`、`source_paths` 和相关 Diff；可以判断「可能过期」，不能仅因仓库 HEAD 不同就断定失效。
- `custom/`、业务规则或共享契约与代码冲突：不得自动判断谁错，也不得自动修改任意一方。
- 活跃 Change 与实现冲突：实现阶段按任务继续推进；验证或交付阶段未满足契约时不得宣布完成。
- 公共知识与项目实现冲突：公共知识只作参考，不得据此擅自重构项目。

## 5. 唯一建议写入位置

以下路径相对 `openspec/`。一条知识只写一处，其余引用。归属不明留在当前 Change 或交付报告并标明待确认，不猜路径。

| 内容 | 位置 |
| --- | --- |
| 项目概述与路由 | `index.md` |
| 术语 | `specs/business/glossary.md` |
| 概念职责、关系与边界；规则与不变量；跨模块流程 | `specs/business/<domain>/` 下依次为 `overview.md`、`rules.md`、`flows.md` |
| 代码派生事实与来源 | `specs/frontend/<domain>/<module>/` 或 `specs/backend/<domain>/<service>/` 下的生成文件与 `meta.yaml` |
| 业务域、模块或服务的人工背景和约束 | 相应目录的 `custom/`（§6.2） |
| 共享协议、数据模型、错误码 | `specs/common/` 下依次为 `protocols/`、`data-models/`、`error-codes/` |
| 端内工程规范 | `specs/frontend/engineering/` 或 `specs/backend/engineering/` |
| 本次需求、设计、任务和 Delta | §2 当前契约目录；完成后归入 `changes/archive/<ticket>-YYYY-MM-DD-<change>/` |
| 已验证项目故障 | `issues/<issue>.md` |
| 跨项目方法或故障候选 | 当前 Change 的知识候选清单或轻量 Native Delivery 交付报告 |

## 6. 自动生成与人工知识

### 6.1 代码派生内容

按需生成 `overview.md`、`interfaces.md`、`architecture.md`、`dependencies.md`、`storage.md`、`config.md`。先读旧文件，按来源路径的实际变化复核，只更新相关内容。在 `meta.yaml` 或独立文档的 YAML 头部完整记录 `source_ref`、`source_paths`、`generated_at`。不得覆盖、重写、移动或删除任何 `custom/` 文件。

按 §5 的前端模块或后端服务目录按需维护 `verification.md`。设计验证路径、复跑或更新时读[功能验证地图](reference/verification-map.md)；无图先查仓库，真实执行后才沉淀。

复核来源时，可在项目根目录运行 `python <workflow-verification-dir>/scripts/verify.py --knowledge-only`，按[来源检查规则](../workflow-verification/reference/spec-drift-and-scope.md)核对告警。该命令不启动正式验证，也不改写知识。

### 6.2 人工知识

`custom/` 保存背景、约束、决策理由、例外和踩坑。修改前必须读取原文；与代码冲突时先按第 4 节报告，经确认后才能更新内容、适用范围或状态。

`custom/` 的权威文件清单如下；同类知识不得另起近义文件名：

```text
custom/
├── constraints.md    # 长期约束、红线和适用边界
├── decisions.md      # 长期有效的决策及理由
└── pitfalls.md       # 已验证的踩坑与规避方式
```

不属于以上三类的人工知识先留在当前 Change，确认形成新的长期知识类型后，必须先更新本节合同再新增文件名。

## 7. Change Delta 与 Archive

### 7.1 Change 期间

当前 Change 的 `specs/` 按长期 `openspec/specs/` 的相对路径写 Delta，用 `ADDED`、`MODIFIED`、`REMOVED`、`RENAMED` 标记。临时实现、一次性迁移和猜测不进长期 Specs。

每次写共享模型前，比较同一概念的最新条目和相关活跃 Delta，冲突按 §4 报告，不能让旧 Delta 覆盖新澄清。确认含义不等于授权写入。

- **既有含义澄清**：用户明确确认含义并授权目标条目，事实核实、无未决冲突且不改变行为时，可不建功能 Change。最小更新 §5 主位置，记录确认来源、日期、适用范围并维护根索引到条目的路径。纯业务定义注明用户确认，不冒称代码已验证。
- **未来业务变化**：新增或改变概念、规则、关系或行为，先写镜像 Delta，按 §7.2 验证后同步。没有已确认 Change 时先确认编号与范围，授权前只讨论。
- **分类不明、冲突未决或未授权**：只在当前 Change 或对话保留候选。

不擅自迁移历史条目，不豁免人工内容保护、公共库批准或交付检查。上述比较不提供文件锁或事务隔离。

### 7.2 归档前知识同步

1. 对照实际 Diff、测试和运行证据核对 Change 与长期知识。未解决冲突不得作为定论合并。
2. 只合并已验证且长期有效的 Delta 到 `openspec/specs/`，不纳入草案或中间状态。更新索引和版本元数据，已验证故障写入 `openspec/issues/`，跨项目候选只留在项目或交付报告。
3. 确认知识同步任务完成后才能将 Change 移入 `changes/archive/`。

### 7.3 共享条目的退役与删除

两条路径都需用户确认并授权目标条目。尚未生效的方案放弃走 Delta `REMOVED`，按 §7.2 合并。既有事实失效时保留正文，按下表标记：

| 位置 | 作废写法 | 索引义务 |
| --- | --- | --- |
| `specs/business/glossary.md` 条目 | 行尾追加 `_已废弃（YYYY-MM-DD，原因或替代条目）_`，不删行 | 同轮更新 `business/index.md`（或小项目的 `specs/index.md`）与引用方 |
| `rules.md` / `flows.md` / `overview.md` 条目 | 条目前加状态行：`**状态**：已废弃（YYYY-MM-DD，原因；替代：<路径或「无」>）` | 同上 |
| `issues/<issue>.md` | 头部状态行标注已失效或已被修复版本取代，正文不动 | 同步 `issues/index.md` |
| `custom/` | 仍走 §6.2 人工确认门，确认后加状态标注；`decisions.md` 条目沿用 `bp-domain-modeling/reference/adr-format.md` 的 Status 枚举（`deprecated` / `superseded by <编号>`） | 同上 |

- 自动流程（代码派生、生成类任务）禁止物理删除任何知识文件；物理删除仅限用户对具体文件的明确授权，授权不外推到同类文件。
- 第 4 节冲突报告的「下一步：更新知识」包含「标记废弃」这一处置；§6.2 所述「更新内容、适用范围或状态」的「状态」即本表操作。

## 8. 高级知识操作（按需）

仅在用户要求 SVN 初始化、外置知识、公共库接线或晋升时，检查 `knowledge-advanced` 能力包，再读取 [reference/knowledge-advanced.md](reference/knowledge-advanced.md)。项目内知识、冲突报告、已接线公共知识查询和正常归档不依赖该包。

从已加载 Skill 的真实路径（解析链接后）向上定位同时包含 `scripts/install_agentic_framework.py` 和 `skills/workflow-code-generation/SKILL.md` 的受信根，运行 `python <trusted-framework-root>/scripts/install_agentic_framework.py --show-packs <project>`，只读取 JSON 的 `enabled` 数组。不得执行目标 manifest 的 `source`。找不到受信根、查询失败或缺包时停止高级操作，提示安装器 `--with knowledge-advanced`；不得自行推断旧安装或源码根的能力。

## 9. 交付前 intent 沉淀检查（强制）

每次向用户宣布「完成」或「交付」前，无论是否创建 Change，都必须先扫描本次会话、Diff、测试和运行证据，在内部逐项检查下表；输出只保留命中项，不要求逐行展示未命中项。

| 信号 | 命中后的唯一建议动作 |
| --- | --- |
| 做出不可逆或高影响架构决策 | 在当前 Change 的 `design.md` 记录完整决策；长期有效时同步到相关业务域、模块或服务的 `custom/decisions.md`，跨端工程决策写入对应 `engineering/tech/` |
| 放弃重要方案且理由值得保留 | 先写当前 Change 的备选方案与权衡；长期约束按上一行位置同步 |
| 引入性能、兼容或安全红线 | 写当前 Change；长期有效时同步到相关 `custom/constraints.md` 或端内 `engineering/` |
| 新增或改变值得长期复用的验证路径 | 按 §6.1 核对地图、测试和索引，只同步已验证的差异 |
| 查证故障根因并完成验证 | 写入 `openspec/issues/<issue>.md`；未验证猜测只留当前 Change |
| 产生可跨项目复用的结论 | 只列入当前 Change 或交付报告；用户确认后再按第 8 节晋升 |
| 普通功能、配置或 Bug 修复，且没有长期知识影响 | 不新增知识文件，简述无长期影响的具体理由 |

输出规则：

- 无命中：只输出一句「无长期知识影响：<具体理由>」。内部检查不得省略；机器参数仍为 `--knowledge-impact none --knowledge-impact-reason "<具体理由>"`。
- 有命中：只列命中信号、目标路径与同步状态。跨项目候选保留在当前 Change 或交付报告，标记待用户确认，不自动晋升。
- 已满足 §7.1 前置条件的既有领域知识澄清：可直接更新获授权的共享条目和索引，报告目标与确认来源，不强制另建功能 Change；不得用此分支晋升未来变化或未验证事实。
- 其他有长期影响但没有 Change 的任务：先创建 Change 并完成同步，再交付；不得用 `none` 绕过。

若命中但当前无法完成沉淀，在当前 `tasks.md` 新建「知识同步」任务并保持未完成；不得归档或宣布全部完成。

## 10. 与工作流的关系

统一的 `workflow-*` 与排障、归档流程按 §3 定向读取。轻量 Native Delivery 可免 Change，不免 §9；Archive 必须完成 §7 同步。Profile 各自的审批、Review、DAG、Worktree 和恢复规则不变。
