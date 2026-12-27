# Proposal: Overlay Skill 阶段 tag 筛选

**作者**：Codex
**日期**：2026-12-27
**变更**：2062-overlay-skill-tags
**状态**：Archived

## 1. 背景

### 1.1 问题描述

Overlay 当前按文件后缀发现候选，再由 Agent 阅读名称与描述判断阶段。老板要求每个 Skill 声明 tag，每个步骤只加载匹配 tag 的技能，避免需求澄清加载实现或审核专用规范。

### 1.2 现状分析

清单加载只保留 `name`、`path`、`files`；只读查询返回 `name`、`files`。见 `research.md` §1。项目选择继续由 `--extension` 控制，不把项目身份混入阶段 tag。

### 1.3 主要使用场景

同一个 Java 项目安装多个规范 Skill，但需求澄清只选 `requirements`；A 项目安装专属 Overlay，B 项目不安装，两个项目的安装范围仍相互独立。

## 2. 目标

在受信校验之后、读取外部 Skill 内容之前，程序按 tag 筛选；Workflow 再按目标实现文件后缀选择适用规范。

### 2.1 非目标

不增加项目 tag、继承、别名、复杂表达式、自动执行、核心 Skill 覆盖或新的依赖；不修改当前项目之外的 Overlay 或安装。

## 3. 需求概览

### 3.1 功能性需求

- 每个 Overlay Skill 必须有非空 `tags` 字符串列表，允许多个 tag。
- `--validate-extensions TARGET --tag TAG` 只返回匹配技能；重复 `--tag` 按任一匹配处理，不传时返回全部已校验技能。
- 7 个 Workflow 明确传入阶段 tag：需求澄清 `requirements`，快速设计与系统设计 `design`，设计评审 `design-review`，代码生成 `implementation`，测试生成 `testing`，代码审核 `review`。
- tag 和既有 `files` 条件同时满足才加载；没有匹配项不回退到按描述猜阶段。
- 缺少 tag 的旧 Overlay 不能继续加载，须补齐源清单并刷新；旧安装仍可安全卸载。

### 3.2 非功能性需求

沿用现有安装事务、链接与路径校验。查询不得写入项目或 Registry，不因 tag 过滤跳过任何已安装扩展的信任检查。只接受安全的小写 kebab-case tag，拒绝空值、重复及非法类型。Python 3、4 空格、UTF-8；Windows 子进程显式使用 UTF-8。

### 3.3 验收标准

1. 单 tag、多 tag、无匹配及不传 tag 的查询输出符合 §3.1，输出保留技能的 `tags` 和 `files`。
2. 缺失、空列表、重复、非法类型或非法字符的 tag 在安装或查询时明确失败；失败不修改目标或 Registry。
3. 旧状态缺少 tag 时查询报迁移提示，补齐源清单后可重装／刷新；不补齐仍能安全卸载。
4. 不匹配 tag 的扩展若存在被替换链接，查询仍失败，不以空匹配绕过信任校验。
5. `--tag` 只可与 `--validate-extensions` 一起使用；7 个入口使用正确 tag，设计评审独立可读性阶段仍不传额外规则。
6. 安装、Profile 合同、Skill 引用图及新增用例通过；CLI 正反例证明筛选与只读性，中文错误输出兼容 CP936 宿主。
7. 后续用户明确要求修复主目录内容指纹问题：在独立配置维护步骤中，把已核实为未跟踪本地产物的 `.artifacts` 加入当前项目既有 `local_exclude_dirs`，保留全部检查项和基线；不得按点目录通配排除。补充技能预检及带具体限制路径的失败诊断，回归证明其他点目录、已跟踪／固定基准和显式输入不被隐藏。

## 4. 知识影响

更新 `README.md`、`openspec/specs/backend/framework/install-agentic-framework/overview.md`、`interfaces.md`、`verification.md`；Delta 位于本 Change 的 `specs/backend/framework/install-agentic-framework/overview.md`，与实际长期目标镜像对应。规范发现只补充规则，不改变已有批准、权限、审查与失败停止要求。

主目录排除修复是老板在集成验证期间明确追加的配置维护任务；同步现有配置指南和审核／交付入口，修复并验证后记录项目 Issue。不得修改全局默认排除或重采旧基线。

## 5. 参考资料

- `research.md` §1：安装、状态和只读查询调用链。
- `skills/workflow-code-generation/reference/execution-setup.md`：统一发现规则。
- 本轮用户已确认方案和工单；确认涵盖缺少 tag 明确报错及保留旧卸载能力。
