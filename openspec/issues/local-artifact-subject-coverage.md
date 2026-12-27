# 本地产物目录遗漏显式排除导致 Native 主体覆盖失败

## 结论与适用边界

项目 `.gitignore` 忽略目录，不代表 Native 内容主体忽略该目录。未跟踪本地产物内含嵌套 Git 仓库时，保守枚举会返回未展开目录限制；`complete=false` 必须阻止可放行主体，不应通过过滤所有点目录或重新采集基线绕过。

本次仅把已核实且经老板授权维护的项目根 `.artifacts` 加入本项目 `verify.config.json` 的 `local_exclude_dirs`。这不是框架默认排除项，也不说明其他项目的同名目录都是本地产物。规则的唯一维护来源为[本地目录配置指南](../../skills/workflow-verification/reference/config-guide.md#本地目录排除local_exclude_dirs)。

## 现象与证据

2062 集成期间，主编排方记录原主目录 `capture_subject` 的 `complete=false`，包含 5 个 `unexpanded_directory_inputs`：

- `.artifacts/public-ab-20261213/quix/`。
- `.artifacts/v2/accept/`。
- `.artifacts/v2/check/`。
- `.artifacts/v2/eval/`。
- `.artifacts/v2/model/`。

当时 `.gitignore` 已忽略 `.artifacts`，但项目的 `local_exclude_dirs` 只有 `.learn-by-gpt` 和 `resource_downloads`；`git ls-files .artifacts` 无跟踪项。仅凭后两项不能自动判定可排除，仍须核实用途并取得维护授权。原始主目录诊断保存在 `.agentic-framework/review/2062/subject-main-diagnostic.json`；本次执行过程与最终主目录复核见 2062 Change 的 `evidence.md`。

隔离复现用 `.gitignore` 忽略的 `.artifacts/eval/` 创建真实嵌套 Git 仓库：未配置时捕获保留 `unexpanded_directory_inputs:.artifacts/eval/`，`compute_subject_id` 和 `require_same_subject` 都拒绝。原异常只显示 `subject_coverage_incomplete`，掩盖了可操作的具体路径；新增诊断只附加捕获结果的限制，不改变错误码与失败关闭。

## 错误做法及后果

- 把点前缀等同于临时目录：会隐藏 `.github` 等项目输入。
- 以 Git 忽略规则代替主体覆盖检查：会在实际 Review 前再次遭遇不完整覆盖。
- 验证失败后自动扩展排除或重采基线：会更改已冻结范围，使旧报告失效，而不是修复输入覆盖。
- 用干净 Worktree 通过检查后宣称原目录已修复：只证明隔离环境，不证明原目录问题消失。

## 修复与复跑

1. 先从 `capture_subject` 或完整异常诊断取得限制路径，检查来源、用途和有效输入，不能只检查是否未跟踪。
2. 在明确的配置维护授权内，将具体纯本地产物目录合并到既有列表；保留所有 `checks`、默认排除及基线，不删除目录。
3. 在实现与 Review 前按配置指南预检覆盖；修改策略后重新捕获主体和报告，不沿用旧指纹。
4. 用 `py -3 -m pytest scripts/test_native_subject.py -q` 复跑。本次扩展既有参数化用例，确认 `.artifacts` 内已跟踪、固定基准和显式必需输入的变化仍改变主体；未声明的 `.github` 变化仍被捕获。

隔离正反例已证明精确配置可恢复覆盖，且两个异常入口保留错误码并包含实际限制路径。主编排方在集成后回到最初报错的主目录复查：同一固定基准 `1141da1` 下，`capture_subject` 返回 `complete=true`、`limitations=[]`，原 5 项限制全部消失；原始结果位于主目录 `.agentic-framework/review/2062/subject-main-fixed.json`。最终审核主体重新捕获，不沿用配置维护前的指纹。
