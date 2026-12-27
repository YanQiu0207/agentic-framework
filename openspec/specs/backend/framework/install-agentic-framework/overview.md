# 框架安装器概览

安装器根据 `production` 或 `tooling` Profile 选择 Shared Core 和生命周期资产，为 Codex、Claude Code 创建受管链接，并使用 Manifest 与用户级 Registry 跟踪安装关系。

当前两个 Profile 都安装 `project-init` 和 `project-knowledge`；Profile 只决定执行生命周期，不决定项目知识 Artifact 目录。

## 可选能力

新安装默认只启用 Core。`--with <pack>` 增量增加能力，普通重装继承既有选择；只有 `--without <pack>` 显式移除能力，同一包不能同时增加和移除。新 Manifest 写入 `pack_selection_version: 1`；缺少该字段的旧安装保留此前默认可用的 `runtime` 和 `knowledge-advanced`，迁移后明确关闭的能力不会被刷新重新启用。Manifest 与 Registry 同步记录最终选择。

只读查询使用 `python <trusted-framework-root>/scripts/install_agentic_framework.py --show-packs <project>`，返回 `enabled`、`source` 和 `path`。受信根来自已加载 Skill 的真实路径，不得从目标 Manifest 的 `source` 执行代码。查询先检查项目及祖先的 Manifest；非法清单失败关闭。只有当前执行模块所属的真实框架源码树在没有安装清单时可使用完整能力，普通无安装项目不能靠同名文件冒充。能力包控制入口，不提供文件系统隔离。

`runtime` 与 `knowledge-advanced` 是入口能力标记；`frontend`、`open-code-review` 和 `telemetry` 沿用既有选装。`project-init` 属于 Core，其同名 Pack 仅保留兼容选择语义。共享查询由 `scripts/framework_packs.py` 的 `enabled_packs(repo)` 与 `require_pack(repo, pack)` 提供，缺包或非法安装抛出 `FrameworkPackError`。

`project-init` 在 Git 模式下必须在项目根 `.gitignore` 中补充 `.agentic-framework/`，统一排除 `verify/`、`locks/`、`metrics/` 和 `runs/` 等本地运行产物；OpenSpec、Schema、代码、测试、`verify.config.json` 和正式文档仍由 Git 管理。

外部私有规范通过 Overlay 接入。Overlay 源根目录必须提供 `agentic-extension.json`，清单使用 `schema_version: 1`，声明唯一名称、Skill 的安全相对路径、适用文件后缀及必填 `tags`。`tags` 是非空、无重复的小写 kebab-case 字符串列表，允许自定义 tag。安装器仅接受包含 `SKILL.md` 的目录，拒绝路径穿越、重复 Skill、核心或 Overlay 同名 Skill。

安装器为每个声明的 Overlay Skill 在 `.codex/skills/` 和 `.claude/skills/` 创建受管目录链接。目标项目的核心 Manifest 使用 schema v3，记录有序 Overlay 描述符（名称、来源、清单哈希、Skill 与链接快照）；每个 Overlay 的规则和链接独立记录在 `.agentic-framework/extensions/<name>.json`，并与描述符交叉校验。Registry 保存来源路径选择，供 `--refresh-all` 重新读取 Overlay。普通重装未传 `--extension` 时继承已登记选择；显式传入一个或多个 `--extension` 时替换选择。

旧 v2 链接式 Manifest 仍可读取，但 `--refresh-all` 要求先对目标项目显式重新安装，以升级为 v3。

刷新、重装和卸载都验证 Overlay 状态中的受管链接；链接被替换、清单无效、来源移动或与项目已有内容冲突时失败，不覆盖或删除项目自有文件。卸载只移除 Overlay 受管链接和状态，不删除 Overlay 源。Overlay 不能覆盖核心 Skill，也不能安装 Agent、Command、脚本或修改 workflow。

各 workflow 在开始前从当前已加载的核心 workflow `SKILL.md` 真实路径（解析链接后）向上定位受信框架根，运行 `python <framework-root>/scripts/install_agentic_framework.py --validate-extensions . --tag <当前步骤指定的 tag>`，并只消费其成功返回的 JSON。不得从目标项目 Manifest 的 `source` 获得可执行路径。只读查询先严格核对全部扩展的 Manifest 描述符、Overlay 状态和实际客户端链接，并要求 Manifest 来源与当前安装器框架根一致；失败时 workflow 不加载 Overlay。全部校验成功后才按 tag 任一匹配，输出候选 Skill 的 `name`、`files`、`tags`；重复 `--tag` 可选择多个 tag，不传只用于诊断全部规则。成功后按 `skills[].files` 匹配目标实现文件后缀，再读取适用 Skill 内容；无匹配不加载，不按描述猜阶段。阶段映射见 [README](../../../../../README.md#通过-overlay-添加私有语言规范)。该发现规则只补充规范，不自动执行 Overlay 内容，也不覆盖核心 workflow。

旧 Overlay 源清单缺少 `tags` 时安装失败；旧安装的状态与 Manifest 同向缺失 `tags` 时仍可结构性读取，以保留安全卸载和重装／刷新迁移，但只读查询报补齐与刷新提示，不默认全阶段加载。源清单补齐后须刷新规则快照；仅单侧丢失字段或存在非法 tag 仍按无效状态拒绝，不作为旧版本兼容。`--tag` 仅可配合 `--validate-extensions` 使用。

当前实现仍以 `scripts/install_agentic_framework.py` 和安装测试为准。本文件只用于定位。

## Manifest 的消费方（change 2041）

Manifest 的 `profile` 字段现被四个门禁脚本消费：`validate_change.py`、`check_delivery.py`、`lint_task_deps.py`（`workflow_control.py` 已接线参数，门层合并后消费）。读取由共享模块 `scripts/governance_profile.py` 承载：从被校验仓库根向上查找 `.agentic-framework/manifest.json`（祖先链上的安装会被继承），缺失或 `profile` 非法一律失败关闭，不静默回退默认值；`--governance-profile production|tooling` 显式覆盖优先。读取是惰性的——只在 `review_profile` 触及 Profile 下限时发生。框架实现仓库自身（本仓库）有 `.agentic-framework/` 运行目录但无 manifest，跑门禁经显式参数取得 Profile（见 `AGENTS.md`）。

能力包读取与治理 Profile 读取相互独立：`--governance-profile` 只覆盖治理选择，不启用 `runtime` 或 `knowledge-advanced`。旧 v3 清单可在刷新时迁移能力选择；v1／v2 仍需先执行单项目升级。

## 白名单统一（change 2045）

`opsx-*` 六个 Skill 与六个 Command 已退役归档（`openspec/changes/archive/opsx-retirement-2026-07-27/`）。Production 与 Tooling 现共用统一的 `workflow-*` 入口——Profile 差异仅由 manifest 的 `profile` 字段与治理守卫（`governance_guards.py`）承载，不再由独立 Skill 集合表达。`--switch-profile` 显式切换治理 Profile；两个 Profile 共用 Skill 与 Command，Production 独有 `validate_change.py`，`frontend` Pack 仅支持 Tooling，切换时须显式移除不适用的包。归档中的 `opsx-*` 引用不改动。

change 2046（2026-08-02）让代码追平上述文本：安装器内 `PRODUCTION_SKILLS`／`TOOLING_SKILLS` 等四组逐元素相同的常量已坍缩为单一 `DELIVERY_SKILLS`／`DELIVERY_COMMANDS`／`MANAGED_SKILL_ROOTS`／`MANAGED_COMMAND_FILES`；`_forbidden_entry_paths`／`_cross_pollution_errors` 这两处交叉污染检查已删除：装前那处因两 Profile 入口集合合并而恒为空（死逻辑）；装后那处在受管链接创建后检查、退化为恒抛 `FileExistsError` 的 always-fail 隐患（change 2045 后引入，被符号链接守门的测试在无 Developer Mode 的 Windows 上 skip 掩盖）。删除同时清理死逻辑与修复该隐患；「拒绝替换未受管目标」的前置防护由 `_preflight` 独立承载，不受影响。Profile 在安装内容层面已无差异，仅由 manifest 的 `profile` 字段、运行时治理守卫，以及两处有意保留的差异（`validate_change.py` 仅 Production、`frontend` pack 仅 Tooling）承载。

## VCS 识别与原生 SVN 初始化（change 2048）

`project-init` 在询问版本管理模式前先探测现有 `.git` / `.svn`（沿目录向上，覆盖纯 Git、纯 SVN、父级 Git 包住 SVN 工作副本与两者并存）：已有纯 SVN 默认推荐原生 SVN；已有 Git 默认推荐纯 Git；双 VCS 并存时展示识别结果并要求用户显式确认开发后端，不隐式 Git 优先。「Git + SVN」仍是显式选项，服务于确实要本地 Git + 正式提交走 SVN 的用户。

- 已配置桥接或团队镜像的项目保留现状，只标注正式提交后端；不因 `.git` 存在推断桥接正确，不创建镜像/桥接，不删除任何 `.git`、`.svn` 元数据——任何移除另行授权。
- 纯 SVN 初始化沿用逐路径 `svn add`、不自动 `svn commit`：产物加入版本控制计划后保持未提交，由用户自行提交。非工作副本目录报告并停止，提示先 `svn checkout` / `svn import`，不擅自 `svnadmin create`。
- Profile 描述使用当前统一的 `workflow-*` 入口与 Production 三阶段门禁，不再引用已退役的独立 OPSX 入口提法；Profile 仍只决定执行生命周期，不改变 `openspec/` Artifact 结构。
