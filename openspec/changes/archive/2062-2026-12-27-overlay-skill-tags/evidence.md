# 2062 Overlay tag 实现证据

## 交付知识元数据补齐

首次交付门的 9 项检查中，知识检查报 2 个元数据错误：Delta 未登记同步记录、缺少知识冲突结论；Review、内容主体、任务终态和干净工作区检查均已通过。没有更改门禁代码或将知识影响改成 `none`。

现将原 Delta 文件从自定义 `overlay-tags.md` 更名为与既有长期目标镜像的 `overview.md`，更新引用，并在 `tasks.md` 补齐实际长期同步表、无冲突结论和真实 Diff 核对记录。长期概览、接口、地图和 Issue 在此之前已完成更新；本次只补正确的交付记录，不新增重复长期文件。随后针对这些文档差异发第 2 轮定向复审并重算内容主体，保留前两轮原始报告。

## 独立审核与归档复核

独立只读 `comprehensive-reviewer` 首审返回 `PASS`，P0／P1 均为 0，保留 2 项非阻塞 P2：Python 查询接口传入裸字符串会按字符匹配（当前 CLI 与 7 个 Workflow 传列表，不受影响）；6 处新增 Python 行超过 80 字符。本次不扩展修复，交用户决定。首审原文及 JSON 原样保存在集成 Worktree 的 `.agentic-framework/review/2062/initial-response.txt`、`review-initial.json`。

归档仅改变 Change 路径、Proposal 终态、知识索引和本段证据／轮次元数据，不修改实现、配置或测试行为。归档后另发 `mode: re-review` 第 1 轮，只复核这些收口差异并重新出具绑定新内容的报告；不复用归档前主体，不启动第二次全量首审。最终原始报告与交付门输出保留在同一审核产物目录。

## 最终集成回归

干净集成 Worktree 的最终回归实际执行：

```powershell
py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py scripts/test_framework_packs.py scripts/test_native_subject.py scripts/test_native_delivery.py scripts/test_check_delivery.py -q
```

退出码 0，`304 passed in 362.98s`，无跳过。随后补齐实现前预检入口的 2 个文件后，主编排方复跑 `py -3 -m pytest scripts/test_profile_contracts.py -q`，退出码 0，`22 passed in 0.10s`；其余代码未变化，不把两个重叠批次相加为一次测试计数。

Skill 图 `errors=0 warnings=0`，任务 `state_consistency_errors=0`，`git diff --check` 返回 0。以 JSON 结构逐字段比较 `1141da1:verify.config.json` 与当前配置，确认仅在原 `local_exclude_dirs` 末尾追加 `.artifacts`，其他字段及全部 checks 完全相同。正式 Verify 未启用；上述为相关回归，不是全仓测试或 Verify PASS。

## 追加维护的早期入口接线

集成抽查补齐了实现前预检的读取时机：`workflow-code-generation` 固定基准后、轻量／标准实现分流前引用配置指南的唯一规则，不仅在收尾的交付指南中引用。新 Profile 时序用例先因入口链接缺失失败，补齐后 `22 passed in 0.13s`；Skill 图和差异检查均返回 0。没有修改既有审批或默认 Verify 行为。

## 追加维护的主目录复查

Task 2 集成后，主编排方在最初报错的真实主目录、沿用固定基准 `1141da1` 执行 `capture_subject`，实际返回 `complete=true`、`limitations=[]`；原 5 个 `.artifacts` 未展开目录限制全部消失。原始结果保存在主目录 `.agentic-framework/review/2062/subject-main-fixed.json`，不以隔离夹具代替此项证据。

主目录无关未跟踪文档保持不动；最终交付审核仍在干净集成 Worktree 上绑定本任务提交内容，避免把无关文档纳入交付主体。这与主目录覆盖问题已修复是两个独立结论。

## 范围与环境

- 实现位于独立分支 `feat/2062-overlay-tags`，代码基线为 `1141da1`，已批准 Change 由 `b794ff2` 引入。
- Windows、Python 3.11；执行命令前设置 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`。新增 CLI 用例通过真实 Python 子进程执行安装器，并以 `encoding="utf-8"` 捕获文本。
- 测试仅操作 `TemporaryDirectory` 中的 Overlay、项目和显式 Registry，未对真实项目或用户级 Registry 执行安装、迁移、刷新或卸载。

## 改动前基线

主编排方报告并持有原始执行记录：安装器与能力包回归 `75 passed in 76.04s`，Profile 合同 `19 passed`，Skill 图 `errors=0 warnings=0`。这些是主目录代码基线的结果，不冒充本 Worktree 的执行记录。

## 最小红绿对照

```powershell
py -3 -m pytest scripts/test_install_agentic_framework.py -q -k "requires_tags_before_installing or filters_tags_and_preserves_rules"
```

1. 新增用例后、实现前：退出码 1，`2 failed, 54 deselected in 1.36s`。缺少 tag 的安装未抛出 `ValueError`；查询结果未保留 `tags`。两项均由本次目标能力缺失触发，不是环境失败。
2. 实现后同入口：退出码 0，`2 passed, 54 deselected in 0.97s`。

## 聚焦回归与 CP936 校准

```powershell
py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py -q -k "tag or overlay"
```

聚焦回归退出码 0，`12 passed, 73 deselected in 16.02s`。后续同一 Overlay 多技能筛选、旧清单未补齐刷新失败和双向快照损坏对照继续纳入最终定向回归，不使用该中间结果代替最终测试。

CP936 首次用例错误地比较 `sys.stdout.encoding == "cp936"`，实测 Python 返回规范名 `gbk`，环境变量仍为 `cp936` 且 `sys.flags.utf8_mode == 0`。改为通过标准库 `codecs.lookup` 比较编码规范名，保留关闭宿主 UTF-8 模式的断言，并明确验证 UTF-8 子进程的中文路径正反例，不把别名差异误报为产品缺陷。

## 使用流程证据所在

真实 CLI 正反例保留在现有安装测试中，完整复跑入口和每项通过条件见 `openspec/specs/backend/framework/install-agentic-framework/verification.md` 的 Overlay tag 章节。单 tag、任一匹配、无匹配及非法输入的查询，均比较目标全树的路径、文件内容、链接目标和 Registry 字节快照；错误路径不以没有异常代替只读性证据。

本实现没有增加依赖、项目 tag、表达式或外部执行能力；未运行正式 Verify，最终集成验证、独立 Review 和交付门不由实现者自证。

## 实现任务最终定向检查

| 命令 | 退出码 | 实际结果 |
| --- | --- | --- |
| `py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py -q` | 0 | `85 passed in 46.18s`，包括新增 CLI 正反例与 CP936 宿主用例，无跳过 |
| `py -3 scripts/lint_skill_graph.py` | 0 | `skills=33 commands=19 agents=17`，`errors=0 warnings=0` |
| `git diff --check` | 0 | 无差异空白错误 |

新增的 10 个安装器用例覆盖源清单、只读查询、CLI 参数、旧状态迁移／卸载、信任反例和 CP936；新增 2 个 Profile 用例覆盖 7 个入口及加载边界。测试过程中存在已安装 `pytest-asyncio` 的默认 fixture loop scope 弃用警告，不影响上述退出码，未为本任务修改全局或项目测试配置。

## 主编排方最终集成复核

实现提交已纳入主目录，主编排方抽查了筛选顺序、旧状态兼容、真实 CLI 快照及 7 个入口合同后复跑：

| 命令 | 退出码 | 实际结果 |
| --- | --- | --- |
| `py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py scripts/test_framework_packs.py -q` | 0 | `106 passed in 46.57s`，无跳过；包括 CLI 查询、迁移、旧卸载、信任反例及 CP936 宿主 |
| `py -3 scripts/lint_skill_graph.py` | 0 | `skills=33 commands=19 agents=17`，`errors=0 warnings=0` |
| `git diff --check` | 0 | 无差异空白错误 |

知识已同步至安装模块现有概览、接口及验证地图。独立只读调研核对了调用链与旧状态兼容；它不是最终代码审核。最终审核尚未启动，后续由只读审查进程生成原始回答及机器报告，主编排方仅原样保存到 `.agentic-framework/review/2062/`。未运行 Verify，不声明 Runtime、Trust Gate 或对模型加载的宿主级硬隔离；未修改用户项目或外部 Overlay。

## 审核主体隔离

主目录内容指纹校验返回 `subject_coverage_incomplete`。实际 `capture_subject` 的限制为 `.artifacts/public-ab-20261213/quix/` 和 `.artifacts/v2/{accept,check,eval,model}/` 的 `unexpanded_directory_inputs`；诊断原文保存在主目录 `.agentic-framework/review/2062/subject-main-diagnostic.json`。首次诊断时尚未取得配置维护授权，因此保留既有目录和排除配置；这不是问题已经修复的结论。

当时先在同一 Git 仓库的干净集成 Worktree 复核，绑定相同固定基线 `1141da1`，定向回归 `106 passed in 59.12s`；尚未获得最终首审报告。主目录中新出现的无关未跟踪文件 `docs/pstack自学指南.md` 不纳入本任务提交，亦不删除或改写。不把隔离 Worktree 的检查表述为主目录指纹校验通过。

## 用户追加的 Task 2：精确配置维护与诊断

老板后续明确要求「修改下相关技能和代码，消除这个问题，不要重复犯错」。按已更新并批准的任务范围，在独立分支 `fix/2062-local-input-preflight`、基线 `935f372` 中实施：

- 本项目 `verify.config.json` 仅把 `.artifacts` 追加到已有 `local_exclude_dirs`。未改任何 `checks`、默认目录、指纹算法、基线或真实 `.artifacts` 内容；没有排除所有点目录。
- `SubjectError` 增加可选诊断文本；`compute_subject_id` 使用本次捕获的限制，`require_same_subject` 使用现有比较结果的限制。两条路径保留 `code == "subject_coverage_incomplete"` 与失败关闭，不重新捕获或另算主体。
- 配置指南集中维护实现／Review 前预检、未知目录核实和受控维护要求，交付及评审入口只引用；故障沉淀到项目 Issue，不写公共知识库。

### 同入口红绿

```powershell
py -3 -m pytest scripts/test_native_subject.py -q -k "artifact_coverage_requires_explicit_policy"
```

1. 新用例加入后、诊断增强前：退出码 1，`2 failed, 70 deselected in 6.13s`。真实隔离嵌套 Git 仓库已复现覆盖失败，但 compute／compare 两条异常均只显示泛化码，缺少已捕获的 `unexpanded_directory_inputs:.artifacts/eval/`。
2. 增强诊断后同入口：退出码 0，`2 passed, 70 deselected in 13.94s`。用例同时确认显式配置前失败、配置后覆盖完整，本地产物变化不影响主体，未声明 `.github` 变化仍改变主体。

### 保护边界与主目录复核责任

扩展已有 Git／SVN 参数化测试，验证 `.artifacts` 剪枝不隐藏 tracked 或 required 输入；新增固定 Git 基准路径退出索引后仍纳入主体的用例。所有测试均在隔离临时仓库运行，不在真实主目录创建、删除或改写产物。

最终原主目录 `capture_subject` 及原 5 项限制消失的证据，由主编排方集成本提交后复核。此处不把独立 Worktree 或临时夹具结果冒充该项结果；配置策略改变后须重新绑定最终 Review 主体，旧指纹和报告不能沿用。未运行 Verify，未创建或重采基线。

### Task 2 最终定向检查

| 命令／检查 | 退出码 | 实际结果 |
| --- | --- | --- |
| `py -3 -m pytest scripts/test_native_subject.py -q` | 0 | `72 passed in 154.04s`，含真实 Git／SVN 保护用例，无跳过 |
| `py -3 scripts/lint_skill_graph.py` | 0 | `skills=33 commands=19 agents=17`，`errors=0 warnings=0` |
| `git diff --check` | 0 | 无差异空白错误 |
| 对比 `git show 935f372:verify.config.json` 与当前配置 JSON | 0 | `local_exclude_dirs` 恰为原列表追加 `.artifacts`；其余全部字段及 `checks` 相等 |

新增／扩展测试复用了原有 `repository`、`local_workspace` 和 Git／SVN 命令夹具，不新增指纹或枚举实现。最终主目录复验和统一首审仍由主编排方处理；以上不是正式 Verify、最终 Review 或交付门结论。
