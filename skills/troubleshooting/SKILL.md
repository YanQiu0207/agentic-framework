---
name: troubleshooting
description: 定位编译、运行、测试、流水线或现网故障。根因未知时先排查，再决定如何修复。
---

> 输出一行：`Using troubleshooting`

# 故障排查

在 Codex 中，调用 `codebase-researcher` 时按 [Codex 只读派发](../workflow-code-review/reference/codex-readonly.md) 执行。

## 取证

1. 加载 [project-knowledge](../project-knowledge/SKILL.md)，按 §3.1～§3.2 查项目 Issues、相关 `custom/pitfalls.md`，按 §3.5 输出读取回执。项目未命中且属于语言、框架、工具、网络或系统问题时再查公共 Issues。历史记录只提供线索，冲突时列双方证据。
2. 确认版本、最近变更、触发步骤、预期与实际结果、错误码或堆栈。调用 `codebase-researcher` 追踪报错路径、上下游和状态流转。复杂故障补查时间线、间歇性、环境差异和拓扑。
3. 流水线或现网问题按 [排查记录模板](reference/troubleshooting-log-template.md) 创建 `troubleshooting-<问题简述>-YYYYMMDD.md`。每次有进展就更新证据、已排除解释、待确认点和下一步。按错误码、异常或模块匹配 `reference/cases/` 的 `symptoms.keywords`，复核案例步骤。开发调试只在对话中记录；类型不清才问。

## 验证假设

- **固定复现信号**：从出错入口找最小测试、命令或重放步骤，明确什么结果算失败。间歇问题记录重复次数和命中次数，不能用一次通过排除。
- **区分解释**：提出可证伪的假设，先说哪项观察能区分它们，再执行检查。沿异常状态回溯首次偏离预期的位置：合法输入查处理逻辑，非法内部状态查产生方。连续 3 轮假设被否定，停止原方向，扩大取证范围。
- **缺日志时**：从代码找能区分分支的日志点。在可访问且获授权的环境自行取证，记录命令和关键输出；无法访问时给用户可复制的命令，说明结果能确认或排除什么。展示和落盘前脱敏。

## 结论与交接

区分事实、触发点与根因。时间先后或单一相关性不足以定因；用复现、对照或复验排除竞争解释。证据不足时只报已知事实、缺口与下一项检查，不提修复建议。

确认后给出根因、证据链和最小修复建议，说明采用了哪些知识。需要改代码时转 `workflow-code-generation`，交接原复现入口和判定信号供修后复验，不在排查中顺手改代码。

项目专属且已验证的故障写入 `openspec/issues/`。复杂典型案例按 [案例模板](reference/cases/case_template.md) 整理到 `reference/cases/<module>/` 时不复制项目私有信息。跨项目候选仅列入交付报告，未经用户确认、泛化和脱敏不得写入公共库。
