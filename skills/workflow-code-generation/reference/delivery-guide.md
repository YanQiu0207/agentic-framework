# 交付指南

轻量任务进入执行前读取“轻量交付”；标准任务收尾时读取“标准交付”。所有路径都读取“交付前沉淀检查”和“统一交付证据格式”。采用 Scoped Delivery 时，在采基线前读取对应章节。

本指南中的步骤 1、1.5、3、4 指主 Skill 的同名步骤；步骤 6 指本指南的标准交付。

Verify 是否执行统一按主 Skill 步骤 1.5；本指南完整 Verify、基线及报告要求仅在用户明确启用时适用，Runtime／审计不例外。默认保留定向测试，交付时注明「未运行 Verify」。

## 正式验证前收口

轻量及标准路径在最终 Review 前执行：

1. 按[本地目录配置指南](../../workflow-verification/reference/config-guide.md#本地目录排除local_exclude_dirs)完成实现与 Review 前内容覆盖预检。完成实现与定向反馈后，先运行低成本结构检查，例如 `git diff --check`；适用时检查 Skill 引用或任务状态一致性。检查失败先修复，不将静态检查冒充正式 Verify。
2. 核对修改范围，收口已知的 Change 文档、规格关联、知识影响说明及可提前完成的文档更新；按下方「使用文档与核心流程验收」完成适用检查，未达成的验收不得提前勾选。
3. 按原流程执行定向测试、前端验证、最终 Review 和后续交付步骤；仅在启用时执行正式完整 Verify。检查分类与证据边界以 `workflow-verification` 的「开发反馈与正式验证」为准。

Git 下 Native 交付门（含轻量兼容路径）追加 `--subject-base <base_sha>`，与审查和已启用的 Verify 使用同一改动前基准。修复、知识同步、任务状态更新或归档改变内容主体时，审查方须核对差异并重新出具绑定当前内容的报告；启用 Verify 时还须重跑完整验证。不得改写报告、复用失效证据或调整指纹排除规则。

## 使用文档与核心流程验收

轻量与标准交付均适用：

- 新增或改变用户可见的使用方式（命令、参数、配置、安装、升级或操作路径）时，同步已有使用文档；无适用文档时补充最小使用说明，不另建重复手册。纯内部重构且外部行为不变时，不要求新增教程。
- 按使用文档和[真实入口验证](../../workflow-verification/reference/behavior-proof.md)复跑核心流程，对照已确认需求与验收标准检查预期结果；在现有交付说明或证据报告中记录文档路径、必要前置条件、实际步骤、结果与证据。失败则修复后重验；无法执行时说明阻塞原因和补验方式，不得声称该流程已验证。
- Agent 负责可客观执行的验证并提供证据；产品是否符合真实意图、体验是否满意，由用户判断。仅在确有此类待确认项时提供可操作的验收路径，不要求所有任务新增人工批准或等待。尚未确认的结果不得标为「用户已验收」，既有批准、失败停止与交付门要求保持不变。

## 轻量交付（Fast-Path 兼容）

轻量任务由当前宿主执行，属于 Native Delivery，不创建或伪造 Run Context，也不增加完整 Runtime 的声明。**Fast-Path 只是旧调用方的兼容别名，不再按「主会话直接修改」定义另一条默认路径。**轻量交付使用 lightweight integration Review；有 Change 的标准交付见下方「标准交付」。

1. 加载编码规范（同步骤 4）。
2. 实现改动；仅在启用 Verify 且有配置时，改动前按 `workflow-verification` 采基线。发现外溢（超出步骤 1 路由判据）→ **立即退出**，转标准流程。
3. **机器验证**：先执行上方「正式验证前收口」并运行相关定向测试；启用 Verify 时加载 `workflow-verification` 完整验证，通过后继续。失败回第 2 步修复，不将失败当作跳过。
4. **前端验证**：若涉及 UI / 样式 / `.tsx` / 用户操作路径，加载 `bp-frontend-taste` 后再用 `frontend-playwright-verification` 做浏览器验证；产生代码改动时回到第 3 步重验。
5. **统一 Code Review**：实现、测试和机器验证全部完成后，加载一次 `workflow-code-review`（`review_profile: lightweight`、`scope: integration`、`mode: initial`）。

   Review Artifact 必须由审查流程生成，implementer 只能原样保存，不得依据对话手写 JSON。

   结论为 `NEEDS_CHANGES`（存在 keep 的 P0 / P1）→ 自行修复、运行相关定向测试，启用 Verify 时再重跑完整验证，再按 `mode: re-review` 定向复核，最多 10 轮；禁止启动第二次全量首审。
6. **交付前沉淀检查**：见下方[「交付前沉淀检查」](#交付前沉淀检查)（强制，Fast-Path 不豁免）。
7. **提交**：将本次改动提交本地 git（push / `svn commit` 由用户决定）；用户明确要求不提交时，在交付报告标注「未提交待用户处理」。
8. **交付门（机器判定）**：Fast-Path 兼容别名免传 spec / tasks 与 `--run-dir`，但必须传由审查流程生成的 lightweight integration Review 与长期知识影响结论：除已获授权的既有领域知识澄清按 [project-knowledge](../../project-knowledge/SKILL.md) §7.1、§9 处理外，有长期影响须转入 Change 流程；兼容参数 `--knowledge-impact hit` 不代替同步。无长期影响时运行 `python3 <本 skill 目录>/scripts/check_delivery.py --review-report <review-report.json> --knowledge-impact none --knowledge-impact-reason "<具体理由>"`。

   门禁校验 `scope: integration` 的 lightweight Review（P0／P1 = 0）、工作区干净与知识影响结论。启用 Verify 时追加 `--require-verify --verify-report <report.json>`，校验真实报告后才可输出兼容裁决 `fast-path-pass`；未启用时输出跳过状态，不伪造 Verify 或 Trust Gate PASS。

   交付报告只能逐字引用该命令的原始输出，并标为「Fast-Path 兼容裁决」；由于没有归档路径，不得把它概括为「交付门 PASS」。

   新的标准 Native Delivery 必须走下方标准流程的 `--native-delivery` 门。

   非 0 → 补齐缺失的必要证据或提交后重跑；未启用 Verify 不属于缺失项。
9. 按[「统一交付证据格式」](#统一交付证据格式)输出改动说明，**结束**。

## 标准交付

全部 wave 处理完、`tasks.md` 任务为 `完成` / `需人工` / `阻塞` 时，**禁止直接宣布交付**，先走：

1. **汇总报告**（一次性，不逐 task）：汇总每个 task 的实现、测试和机器检查结果，列出哪些 `需人工`、哪些 `阻塞`、哪些合并冲突。
2. **机器验证**：先执行上方「正式验证前收口」，对合并结果运行相关定向测试；启用 Verify 时再跑完整 `workflow-verification`。

   `runtime-run` 传 `--run-dir <run-dir>` 生成 Run 级 Verify Artifact；`native-delivery` 生成独立 Verify 报告，不创建 Run Artifact。

   有配置时传 `--baseline <repo-root>/.agentic-framework/verify/baseline.json`。无论有无配置，Git 都传 `--diff-base <base_sha>`；SVN 省略该参数。

   FAIL → 派 fix Agent 修复后重验；仍 FAIL 标 `需人工`。
3. **前端验证**：若涉及 UI / 样式 / `.tsx` / 用户操作路径，加载 `bp-frontend-taste` 后再用 `frontend-playwright-verification` 做浏览器验证。失败则修复并回到第 2 步重验。
4. **一次最终审核**：对本次全部变更调用一次 `workflow-code-review`（`mode: initial`）。

   Native 出具绑定当前内容的 v2 `scope: integration` 报告。Production 或任一任务声明 `strict` 时使用 `strict`，由独立 Judge 裁决；否则用 `standard`，由 `comprehensive-reviewer` 裁决。Runtime 固定为绑定 Run Context 的 `strict`、`scope: run` Envelope。独立 Judge 不得参与实现，须提供 `implementer_actor`、`judge_actor`、`independence_basis`。实现者不得手写或改写报告。

   存在 keep 的 P0 / P1 时派 fix agent 修复、运行相关定向测试，启用 Verify 时再重跑完整验证，再按 `mode: re-review` 只复核 finding 和修复 diff；最多 10 轮，禁止启动第二次全量首审。
5. **交付前沉淀检查**：见下方[「交付前沉淀检查」](#交付前沉淀检查)，执行统一知识影响检查，并逐条核销步骤 3 / Phase 1 预留的「intent 沉淀」任务。命中长期知识影响时记录目标 `openspec/specs/` 或 `openspec/issues/` 及同步状态；Fast-Path 未创建 Change 时必须说明无长期知识影响的理由。
6. **知识同步与归档**：加载 `project-knowledge`，对照实际 Diff 和验证证据完成 Delta、索引、Issues 与冲突检查；知识同步任务未完成时禁止归档。**归档移动前必须先跑 `python3 <本 skill 目录>/scripts/lint_task_deps.py <tasks.md 路径> --state-consistency`**：`tasks.md` 的任务头复选框、`- 状态：` 字段与验收标准／子任务复选框必须同向。

   `状态：完成` 的任务，任务头须标 `[x]` 且验收项与子任务全部勾选——复选框由执行方按**真实完成情况**勾选，不得为过门而批量勾选；未达成的验收项应改状态为 `需人工` / `阻塞` 并附原因。

   非 0 → 修正后重跑，不得带着矛盾状态归档。

   通过后把 `proposal.md` 头部 `状态` 改为 `Archived`，并将整个 Change 移到 `openspec/changes/archive/<ticket>-YYYY-MM-DD-<change-name>/`。
7. **提交归档产物**：将工作区本次残留的全部改动（fix 修复、spec / tasks / ADR / issues 等文档）提交本地 git，提交信息关联 feature，交付时工作区必须干净；push / `svn commit` 仍由用户决定。
8. **交付门（机器判定）**：`runtime-run` 对归档后的路径运行 `python3 <本 skill 目录>/scripts/check_delivery.py --run-dir <run-dir> --tasks <archived-tasks.md> --spec <archived-proposal.md> --review-report <run-dir>/artifacts/review-run.json --knowledge-impact hit|none`；`none` 时追加 `--knowledge-impact-reason "<具体理由>"`。

   门禁校验任务终态（含状态字段与复选框一致性）、Review、归档、Git 状态与知识影响结论；启用 Verify 时追加 `--require-verify`，再校验完整 Manifest、Journal、Harness 与 Trust Gate。未启用时不因缺少 Verify 停止，也不生成完整 Trust Gate PASS。

   `native-delivery` 运行 `python3 <本 skill 目录>/scripts/check_delivery.py --native-delivery --native-delivery-verdict <repo>/.agentic-framework/native-delivery/verdict.json --tasks <archived-tasks.md> --spec <archived-proposal.md> --review-report <review-report.json> --knowledge-impact hit|none`；`none` 时追加 `--knowledge-impact-reason "<具体理由>"`。

   该门校验 Native v2 集成 Review、当前主体和 strict 独立性声明。启用 Verify 时追加 `--require-verify --verify-report <verify-report.json>`，校验同一 `subject_id` 后生成有界 Verdict；未启用时不生成依赖 Verify 的 Verdict，如实报告跳过。不得声明 Trust Gate 或 Harness 能力。交付报告只能逐字引用 `check_delivery.py` 成功执行的原始 stdout，不得概括为「交付门 PASS」。缺归档路径、干净 Git 状态、有效 Review 或已启用的 Verify 产物，或命令非 0 时，只报缺失项或失败输出。

   非 0 → 回对应步骤修复后重跑。
9. 按[「统一交付证据格式」](#统一交付证据格式)交付，等用户验收 `需人工` / `阻塞` 项的处理。

## Scoped Delivery（显式例外）

默认交付门保持「工作区干净」（Git）；SVN 原生路径按下方「SVN 原生交付」处理预期本地改动。

本次任务须在动代码前冻结允许修改路径／生成目录并保存残留快照，Native Delivery 才可显式传 `check_delivery.py --scoped-delivery --workspace-residue-baseline <snapshot.json>`。启用 Verify 时沿用 `workflow-verification --save-baseline --delivery-scope <路径>`；未启用时不运行 Verify，从解析后的受信框架根 `scripts/` 导入 `workspace_residue`，按下列方式保存快照：

```python
import json
from pathlib import Path
from workspace_residue import capture_workspace_residue

snapshot = capture_workspace_residue(
    Path("<repo-root>"), "<base_sha>", ["<允许修改路径>", "<生成目录>"], backend="git"
)
out = Path("<snapshot.json>")  # 放在 .agentic-framework/verify/
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"workspace_residue_snapshot": snapshot}, ensure_ascii=False), encoding="utf-8")
```

SVN 传 `backend="svn"`，第二个参数 `diff_base` 可传空字符串。与 Verify 基线一样，仅在改动前采集一次。

- Scoped Delivery 必须与 `--native-delivery` 一起使用，并声明 `--knowledge-impact hit|none`；`none` 时必须追加 `--knowledge-impact-reason "<具体理由>"`。Git 同时传 `--delivery-commit <HEAD>`，SVN 同时传 `--delivery-revision <已提交 revision>`。
- 交付门比较 S1 与 S0，并拒绝提交 Diff 超出冻结范围的路径；`--ignore`、`ignore_paths` 和 `changed_files_snapshot` 不参与此判定。
- Scoped Delivery 不适用于完整 Runtime Run；S0 与范围重叠、内容变化、提交证据缺失或无法判定时，切换干净 worktree／工作副本。
- 启用 Verify 且证据齐备时，Git Scoped 产出 v2 `git-scoped-delivery-pass`（提交 sha、冻结范围与 S0 残留摘要入证据，不用 `git_clean` 包装脏工作区）；SVN Scoped 按「SVN 原生交付」产出 `svn-revision-verified`。未启用时仅报告范围与残留检查结果，不生成上述 Verdict。Scoped 成功报告只能逐字引用「本次交付范围干净，预存残留未变化」，不得声称「Git 工作区干净」。

## SVN 原生交付（串行工作流）

纯 SVN 工作副本的 Native Delivery 按固定串行顺序推进；`update` / `commit` 只发生在下述明确步骤，查询与门禁绝不代执行：

1. **保护预存改动**：开始前检查工作副本本地改动。干净副本可继续；有预存改动时先展示影响，需要 Scoped Delivery 的在动代码前冻结范围并采残留快照，不得自动 revert 或用更新覆盖未知状态。
2. **更新并记录基准**：完成必要更新后记录仓库身份（UUID + repository-relative URL）与节点基准。混合版本、switched、sparse、externals 等无法完整判定的状态不发完整 PASS，明确报告限制。
3. **串行开发、验证、审查**：工作副本是唯一开发内容，不创建 Git 镜像或桥接。并行只允许只读调研/审查；写入串行。
4. **提交前上游核对**：提交前查询上游（`svn status -u`）。相关上游有变化时更新、解决冲突，并按新主体重新验证／审查——一次 `svn status -u` 的结果不是「之后不会再变化」的保证；文本无冲突也不代表验证过他人改动与自己改动的组合。
5. **无授权 → 待提交**：没有提交授权时，本地完成验证与审查后运行 `check_delivery.py --native-delivery`（SVN 不适用 Git clean，本地预期改动即交付内容），产出 `svn-pending-commit`。这是完成报告状态，**不是正式交付 PASS**；交付报告逐字引用原始输出并注明待提交。
6. **有授权 → 明确提交**：展示范围与差异后执行 `svn commit`，记录实际返回 revision。超时或响应丢失导致结果不明时，先核对服务器日志与实际内容，不盲目重提、不推断成功；SVN 可能接纳他人不同文件的提交，正式声明只绑定核验过的 revision。
7. **确切版本验证**：更新到交付 revision，对当前内容重跑相关测试与 Review；启用 Verify 时再重跑完整验证（提交前的报告只保留为提交前证据），再以 `--scoped-delivery --delivery-revision <N>` 运行交付门；仅在启用 Verify 且证据齐备时产出 `svn-revision-verified`。提交后验证失败时如实报告「已提交、版本验证失败」，不自动回滚共享版本；是否修复或回退由后续明确任务决定。

## 交付前沉淀检查

Fast-Path 与标准交付都按 [project-knowledge](../../project-knowledge/SKILL.md) §9 执行此检查。复跑路径有长期变化时，核对[功能验证地图](../../project-knowledge/reference/verification-map.md)是否需要同步。

逐项核对架构决策、放弃方案、新增红线约束等信号，按 §9 报告命中项或无影响理由。命中则更新相关 `proposal.md`、`design.md` 或长期 Specs；当前无法完成时在 `tasks.md` 建「intent 沉淀」任务。

## 统一交付证据格式

### 交付说明

所有交付路径均须在最终验证与 Review 前准备交付说明，后续改动时同步更新，并纳入本次提交范围；不得绕过既有重验与复审要求。有 Change 时写入其目录的 `delivery.md`，随 Change 归档；无 Change 时写入 `docs/delivery/<change-name>.md`。项目已有交付文档约定时沿用，最终报告链接实际路径。

交付说明包含：

- **提交文件清单**：逐项列出本次应提交文件的路径、新增／修改／删除状态和用途，包含交付说明自身。另列不应提交的本地产物；不得把无关预存改动纳入本次提交，也不得据此删除文件。提交状态沿用下方报告规则，不将已提交文件标为待提交。
- **QA 测试点**：仅列「测什么、预期什么」，覆盖本次相关的正常、异常和回归场景；仅在必要时补特殊前置条件或操作说明，不展开完整测试用例。已验证结果和未验证风险放入证据报告，不混入测试点；无适用测试点时说明理由。
- **审核顺序**：按便于理解本次变更的顺序编号，每项列出改动内容及原因、涉及文件和检查重点。默认按「契约与配置 → 核心实现 → 调用方 → 测试 → 文档」组织，只保留适用项；不要用无序文件列表代替审核路径。

交付说明不替代测试、Review、Verify 或交付门证据，不新增机器门禁。

### 最终证据报告

最终报告必须包含：

```markdown
## 任务归因
- **Feature**: [feature 标识]
- **Task**: [Task ID/名称]
- **Review Profile**: lightweight / standard / strict
- **Review Retries**: [非负整数]
- **Verify Retries**: [非负整数]
- **Manual Intervention**: 无 / [介入阶段，多个位置用中文逗号分隔]
```

每个 task 输出一个完整区块；同一 task 再次交付时重新输出完整区块。字段名和标题是遥测解析接口，不得改写或省略，不得从对话推测未知值。

- **改动文件**：列出代码、规格、任务、ADR 和关键文档。
- **提交状态**：本地 commit hash（代码与归档产物），或「未提交待用户处理」及原因。
- **交付门**：完整粘贴 `check_delivery.py` 的原始 stdout，不增写 Verdict 摘要、PASS 结论或「交付门 PASS」类措辞。未运行、非 0、缺少归档路径、工作区不干净或 Artifact 无效时，只写实际状态和原始错误，不得声明交付通过。
- **测试命令**：列出实际运行命令、结果；未运行写原因。
- **review 结论**：列出 review_profile、通过 / finding / 需人工。
- **机器验证**：未启用时写「未运行 Verify」；启用时列出真实报告路径、`spec_drift` 结论和配置消费状态。工具或配置错误如实报告，不在任务内弱化配置。
- **使用流程与用户确认**：按上方「使用文档与核心流程验收」列出适用流程的实际验证结果与证据；有待用户确认的产品判断时，单独列出确认事项和验收路径，不将工程验证通过表述为用户已验收。无此类待确认项时不制造占位审批。
- **前端截图 / DOM 验证**：涉及 UI 时列截图路径、DOM / console / 交互检查；不涉及写「不涉及」。
- **未验证风险**：列出无法验证项、阻塞原因和建议补验方式。
