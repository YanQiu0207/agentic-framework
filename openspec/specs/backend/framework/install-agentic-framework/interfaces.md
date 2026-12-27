# 框架安装器接口

主要 CLI 输入：

- `target_dir`：目标项目目录。
- `--profile production|tooling`：选择唯一生命周期。
- `--with <pack>`：追加可选 Pack。
- `--switch-profile`、`--refresh-all`、`--uninstall`：切换、刷新和卸载受管资产。
- `--extension <path>`：选择项目安装的 Overlay；重复传入可选择多个。
- `--validate-extensions <target>`：只读校验全部 Overlay，返回 `schema_version` 和 `extensions`；Skill 条目包含 `name`、`files`、`tags`。
- `--tag <tag>`：仅配合扩展只读查询使用，可重复，按任一匹配筛选 Skill；无匹配返回空候选，不传列出全部已校验规则。

Overlay 源清单的 `skills[].tags` 必须是非空、唯一的小写 kebab-case 字符串列表。旧状态缺少 tag 时查询失败并提示迁移；源清单补齐后重装／刷新，旧安装仍支持安全卸载。

详细参数、退出行为和安全检查必须回到 `scripts/install_agentic_framework.py:parse_args()` 核实。
