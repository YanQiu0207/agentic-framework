# 2062 Overlay tag 实现证据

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

知识已同步至安装模块现有概览、接口及验证地图。独立只读调研核对了调用链与旧状态兼容；它不是最终代码审核。最终审核原始回答及机器报告保存在 `.agentic-framework/review/2062/`，由只读审查进程生成，主编排方仅原样保存。未运行 Verify，不声明 Runtime、Trust Gate 或对模型加载的宿主级硬隔离；未修改用户项目或外部 Overlay。

## 审核主体隔离

主目录内容指纹校验返回 `subject_coverage_incomplete`。实际 `capture_subject` 的限制为 `.artifacts/public-ab-20261213/quix/` 和 `.artifacts/v2/{accept,check,eval,model}/` 的 `unexpanded_directory_inputs`；诊断原文保存在主目录 `.agentic-framework/review/2062/subject-main-diagnostic.json`。本任务不修改这些既有目录，不放宽输入覆盖或排除配置。

最终审核和交付门改在同一 Git 仓库的干净集成 Worktree 执行，绑定相同固定基线 `1141da1` 与最终提交内容。主目录中新出现的无关未跟踪文件 `docs/pstack自学指南.md` 不纳入本任务提交，亦不删除或改写。不把隔离 Worktree 的交付检查表述为主目录指纹校验通过。
