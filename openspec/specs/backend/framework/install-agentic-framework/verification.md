---
source_ref: git:c77b7f3688aa39adb4e82f1944bebb0c9cbc3567
source_paths:
    - openspec/specs/backend/engineering/tech/framework-unification.md
    - scripts/install_agentic_framework.py
    - scripts/framework_packs.py
    - scripts/test_install_agentic_framework.py
    - scripts/test_framework_packs.py
    - scripts/test_profile_contracts.py
generated_at: 2026-12-27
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

## Overlay tag 查询、迁移与卸载

判据来自[安装器概览](overview.md)的 Overlay 合同，用户用法见 [README](../../../../../README.md#通过-overlay-添加私有语言规范)。只有项目已安装、阶段 tag 命中且目标实现后缀匹配的 Skill 才可加载。

### 隔离前提

使用 `scripts/test_install_agentic_framework.py` 的临时 Overlay、临时目标和显式临时 Registry。安装与卸载需要符号链接权限；用例因缺少权限而跳过时，不能记为生命周期验证通过。不对真实项目、用户级 Registry 或外部 Overlay 试装，不删除真实安装。

Windows 启动 Python 前设置 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`；测试对子进程显式使用 `encoding="utf-8"` 捕获输出。CP936 宿主用例关闭宿主 UTF-8 模式，以编码规范名确认 GBK／CP936，再给被调 Python 显式启用 UTF-8。

### 入口与判定

先复跑全部安装与 Profile 合同用例，再按需定位单项：

```powershell
py -3 -m pytest scripts/test_install_agentic_framework.py scripts/test_profile_contracts.py -q
py -3 -m pytest scripts/test_install_agentic_framework.py -q -k "tag"
py -3 -m pytest scripts/test_profile_contracts.py -q -k "overlay"
```

| 测试接点 | 操作 | 通过条件 |
| --- | --- | --- |
| `test_extension_tag_cli_selects_any_and_is_read_only` | 从真实 CLI 安装多个 Overlay；分别不传 tag、单 tag、重复 tag、多个 tag 和无匹配 tag 查询 | JSON 只含命中技能，保留 `files` 与 `tags`；同一 Overlay 内非候选也被排除；目标全树及 Registry 的内容、链接和路径集合保持不变 |
| `test_extension_rejects_invalid_tags_without_target_changes` | 从 CLI 安装空、重复、非字符串或非法格式的 tag | 退出码 1，标准错误含 tag 原因；目标及 Registry 不变化 |
| `test_tag_option_rejects_non_query_modes_before_writes` | 在安装、卸载、刷新或能力查询中传入 `--tag` | 退出码 1，提示仅限 `--validate-extensions`，无写入 |
| `test_legacy_tags_require_migration_but_allow_uninstall` | 构造 Manifest 和状态同向缺少 tag 的旧安装，查询后卸载 | 查询失败并提示补齐源清单及刷新；未迁移刷新失败且保持原状态；旧卸载成功，仅移除受管安装，保留源清单 |
| `test_legacy_tags_migrate_by_refresh_or_reinstall` | 源清单已补 tag，旧快照分别通过刷新与普通重装迁移 | 两条路径均可重新查询，结果含补齐的 tag |
| `test_tag_snapshot_tampering_is_not_legacy` | 仅一侧删除 tag，或写入非法 tag | 查询失败，不把损坏状态当作旧安装兼容 |
| `test_tag_filter_does_not_hide_broken_unmatched_links` | 替换不匹配 tag 的 Skill 链接后查询 | 即使无候选也因链接被替换而失败；目标及 Registry 不变化 |
| `test_tag_cli_under_cp936_host_uses_utf8_children` | CP936 宿主调用 UTF-8 子进程，查询中文项目路径；再移除一条临时受管链接作为反例 | 正例输出可解析 JSON；反例返回含中文路径的缺失链接错误，退出码与内容均可正确捕获 |
| `test_overlay_workflows_declare_stage_tags`、`test_overlay_stage_rules_preserve_loading_boundaries` | 检查 7 个入口与共用规则 | tag 映射、文件后缀交集、Java 不绕过筛选、第 2 阶段设计评审隔离和按阶段缓存均保留 |

测试结果与红绿对照保留在对应 Change 的 `evidence.md`。以上测试证明确定性筛选和流程声明，不声称模型实际执行的每一次技能加载均已被强制拦截。
