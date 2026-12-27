# 执行准备

委派任务前读取「任务执行」。

## Overlay 规范发现

从当前已加载的核心 workflow `SKILL.md` 真实路径（必须解析目录链接和文件链接）向上定位框架根，在项目根目录运行以下命令（Windows 用 `py -3` 替换 `python3`）。

`python3 <framework-root>/scripts/install_agentic_framework.py --validate-extensions .`

框架根以同时存在 `scripts/install_agentic_framework.py` 和 `skills/workflow-code-generation/SKILL.md` 为准；不得把链接入口（如 `~/.codex/skills/workflow-code-generation`）的父目录直接当作框架根。

无法确定该受信框架根时不得加载 Overlay，并报告失败。

只消费校验返回的 JSON，按目标文件后缀匹配 `skills[].files`，读取当前客户端对应 Skill 的名称和描述，按阶段选用。校验失败时报告原因，不从未验证的路径补读。

需求、快速设计、系统设计和设计评审按拟修改的实现文件匹配，不按文档后缀匹配。文件未定时从目标模块的同类实现确认语言，仍不明确则推迟到落点确定时补查。只提取约束当前方案的条款，如事务边界、热更新和数据生命周期。Java 项目同时核对已提供的 `std-company-java` 和 `std-company-java-supplement`。纯操作或仅限代码审核的技能留到对应阶段。同一项目、客户端和扩展配置未变时可复用已校验结果，范围变化时重新匹配。

不得直接读取 `.agentic-framework/extensions/*.json`，也不得从目标项目 Manifest 的 `source` 获得可执行路径。

Overlay 只补充规范，不自动执行、不覆盖核心 Skill，也不修改 workflow。

## 任务执行

派发、路由、DAG、失败隔离、合并与恢复统一按 [下放执行指南](delegated-execution-guide.md) 执行；完整 Runtime Run 的启动、Adapter 定位与 `init-run` 按 [Runtime 指南](runtime-guide.md) 执行；Review 档位定义见 [任务拆解指南原则 8](task_planning_guide.md#原则-8为每个任务标注-review-档位)。SVN 工作副本串行写入，不创建 Git 镜像或桥接。
