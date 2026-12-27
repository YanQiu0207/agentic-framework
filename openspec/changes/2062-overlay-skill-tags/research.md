# Overlay tag 调研

## 1. 已核实的调用链

以本次改动前提交 `1141da1` 为基线。先前会话已向老板说明注册、受管链接和按阶段加载机制；本轮已确认 tag 方案。

- `scripts/install_agentic_framework.py:435` `_load_extension` 读取源清单，当前只保留 `name`、`path`、`files`，是新增 tag 输入校验的位置。
- `scripts/install_agentic_framework.py:710` `_extension_state` 与 `:722` `_extension_descriptor` 直接保存规范化后的技能条目，可复用现有快照与交叉校验，不另建 tag 状态文件。
- `scripts/install_agentic_framework.py:734` `_validate_extension_state` 被安装、刷新、卸载和只读查询共用。不能在这里无条件拒绝缺少 tag 的旧状态，否则会破坏已确认的卸载兼容性。
- `scripts/install_agentic_framework.py:864` `validate_extensions` 先核对框架来源及扩展状态，再核对客户端链接，输出只包含 `name`、`files`。tag 过滤必须放在信任检查之后。
- `scripts/install_agentic_framework.py:1495` `main` 路由只读查询与安装操作。新增参数必须在非查询路径拒绝，避免静默忽略。
- `skills/workflow-code-generation/reference/execution-setup.md:15` 当前要求按后缀读取描述后按阶段选用；改为 tag 查询在前，再判断匹配规范是否适用于目标文件。
- 7 个入口：`workflow-requirements-clarification`、`workflow-quick-design`、`workflow-system-design`、`workflow-design-review`、`workflow-code-generation`、`workflow-test-generation`、`workflow-code-review`。实现子 Agent 的规范读取由 `reference/delegated-execution-guide.md:81` 衔接。

## 2. 知识采用与边界

已读项目知识入口、安装模块 `overview.md`、`interfaces.md`、`verification.md` 和 `custom/constraints.md`；采用不覆盖项目文件、安全校验受管链接、安装测试与 Profile 合同测试同时执行的约束。业务模型入口不存在；这里的 tag 是工具配置，不引入业务域。

公共库已定向读 `index.md`、`domains/index.md` 和 `domains/agentic-engineering/index.md`；本次未采用公共条目。项目 Issues 索引未命中 tag 专项；不删除未跟踪产物。当前知识与实现的 tag 能力无冲突。
