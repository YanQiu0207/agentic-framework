---
source_ref: git:c77b7f3688aa39adb4e82f1944bebb0c9cbc3567
source_paths:
    - openspec/specs/backend/engineering/tech/framework-unification.md
    - scripts/install_agentic_framework.py
    - scripts/framework_packs.py
    - scripts/test_install_agentic_framework.py
    - scripts/test_framework_packs.py
generated_at: 2026-12-13
---

# 安装器验证地图：只读查询能力包

验证框架源码树的 `--show-packs` 查询。判据见[安装约束 §12.2](../../engineering/tech/framework-unification.md#122-安装约束)；已安装项目的清单分支见[安装器概览](overview.md#可选能力)。

## 前提与隔离

在受信框架源码根目录运行。先确认本目录及所有祖先均不存在 `.agentic-framework/manifest.json`（包括失效链接）；若存在，不能用本例判断源码树分支，不要移除清单。无需安装、联网或启动服务。

## 操作与判定

```bash
python -B scripts/install_agentic_framework.py --show-packs .
python -B scripts/install_agentic_framework.py --show-packs . --dry-run
```

1. 正例退出码为 0。解析标准输出 JSON：`source` 为 `framework-source`，`path` 解析后等于当前源码根，`enabled` 等于 [`KNOWN_PACKS`](../../../../../scripts/framework_packs.py) 排序后的完整列表。
2. 反例退出码为 1，标准输出为空，标准错误包含 `--show-packs cannot be combined with installation options`。环境错误不能代替互斥参数检查。
3. 每条命令结束后复查清单仍不存在。若要核对已有清单未被改写，运行以下隔离测试，不在真实项目试装。

```bash
python -m pytest scripts/test_install_agentic_framework.py::PackSelectionTest::test_show_packs_is_read_only_and_rejects_mutating_options scripts/test_framework_packs.py::test_only_executing_source_tree_has_implicit_capabilities -q
```

在本次交付记录中保留命令、退出码、字段核对结果、错误摘要及清单前后状态，隐去本机路径。查询没有常驻进程；测试夹具自行回收临时目录。
