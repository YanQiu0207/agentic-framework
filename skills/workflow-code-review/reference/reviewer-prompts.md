# 审查派发与中间报告

## 评审依据

正式代码评审的各角色共用以下六行，放在输入最前面，每个字段占一行，顺序不限，支持中英文冒号。六行之后必须附上具体评审任务，不能只填占位符。每行写出适用条款及来源绝对路径，用户要求注明来自本次请求。确无适用规则时说明原因。必需来源未读、校验失败或优先级冲突未解时先补齐，不填“不适用”代替。复审时核对变化。

```text
本次要求：{本次明确的范围和约束}
全局规则：{适用条款与来源}
项目规则：{适用条款与来源}
子目录规则：{按改动路径核对的局部约束与来源}
Overlay：{校验通过的适用条款与来源}
范围与优先级：{各规则覆盖的文件和冲突处理依据}
```

## Reviewer 提示模板

派发前按[本地目录配置指南](../../workflow-verification/reference/config-guide.md#本地目录排除local_exclude_dirs)完成内容覆盖预检，再固定范围与内容主体。Native 用受信框架 `scripts/native_subject.py` 的 `compute_subject_id`，基准与交付门一致（Git 固定提交，SVN 工作副本根 revision）；启用 Verify 时须与本次报告一致。Runtime 传真实 Run Context。

```text
在指定维度内审查变更。其他维度的线索只写一行 handoff note。

[Review Scope]
- 比较基点与 diff：{固定基点和差异命令，或指定文件范围}
- 审查文件：{files_under_review}
- 上下文文件：{context_files 或 None}
- Spec：{spec_path 或 N/A}
- Tasks：{tasks_path 或 N/A}
- 当前 Task：{task_id 或 N/A}
- 交付路径与档位：{Native Delivery 或 Runtime Run} / {review_profile}
- 内容主体：{Native 的 subject_id 或 Runtime 的 Run Context}
- 适用 Skill：{skill_list}
- 变更摘要：{scope_summary}

[Severity]
- P0：功能或数据错误、崩溃、严重并发错误或关键规格偏离，阻塞合入。
- P1：特定条件触发、影响可控但风险明确，裁决保留则阻塞合入。
- P2：不影响正确性、稳定性或性能基线的建议。

[Evidence]
每条 finding 标注实际达到的最高证据等级：
- 推理：只有逻辑推演。
- 代码：给出 file:line 与触发路径。
- 复现：给出实际执行的命令和关键输出，未运行不算。

正确性、健壮性与性能维的 P0/P1 能低成本触发就先复现，做不到则说明原因。优先用现有测试，临时脚本放在临时目录，不改被审文件。

[工程规范：代码组织]
综合审查和 standards-reviewer 对本次新增或修改的方法，按以下问题做语义审查：主流程能否直接读出业务阶段？细节是否按完整业务职责封装？提取方法后是否减少调用方理解成本，而非只搬动代码或增加跳转？不按固定行数拆方法，不因编译、IDEA 检查或测试通过省略此项。涉及组件边界时复用 bp-component-design 的深模块判断，不另建审核流程。
例如，onBattleEnd 可保留校验、结果判定、结算状态保存的主线，将首通与最佳成绩、通关联动、提交后清理按职责组织；不能只把整段代码移入 doBattleEnd，也不能为每次赋值增加包装方法。重组须核对调用顺序、事务与同步／异步边界，不能借整理代码改变行为。该示例用于解释判断方法，不要求其他业务照搬方法名或分段。
此项依赖人工判断，问题须引用具体代码和增加的理解成本，沿用现有严重度；单纯风格建议不升级为阻塞问题。

lightweight / standard 由 comprehensive-reviewer 按 report-format.md 输出完整 Markdown 和可原样保存的 JSON；strict 由独立 Judge 裁决并生成报告，Reviewer 不代写。
Native Delivery（含 Fast-Path）必须提供 `schema_version: 2`、`subject_id`、`verdict`、`p0_count`、`p1_count`、`scope`、`review_profile`、`round`，集成交付用 `scope: integration`。缺少与被审内容绑定的标识时报告缺失，不得猜测或退回旧六字段报告。
```

## Reviewer 意见汇总

去重后立即向用户展示。仅列实际调用的 Reviewer，每人一节；无发现写「无发现」，无 handoff note 则省略该行。

```markdown
## 📋 Reviewer 意见汇总

### 综合审查（comprehensive-reviewer）

- **F-1** [P1 · 需求符合度]
    - **位置**：`file:line`
    - **问题**：[一句话摘要]
    - **证据**：[推理／代码／复现] [依据、触发路径或命令与输出]
- **Handoff notes**：[跨维度线索或升档建议]
```

## Critic 提示与结果

```text
[Issue 列表]
逐条列出 F-{seq}、claim、evidence、evidence_level、location、severity、assumptions。

[Review 上下文]
- 相关文件：{files}
- Spec：{spec_path 或 N/A}
- Tasks：{tasks_path 或 N/A}
- 当前 Task：{task_id 或 N/A}
```

收到结果后立即逐条展示：

```markdown
## 🔍 Critic 对抗性验证

- **F-1** ✅ 成立／❌ 驳回／⚠️ 降级
    - **问题**：[Reviewer 问题摘要]
    - **理由**：[补充证据、反证或降低严重度的依据]
```
