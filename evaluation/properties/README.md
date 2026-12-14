# 属性测试、变异测试与有限状态验证

需要检验一条业务不变量时，先从已确认的规则确定预期，再用可信 Python 适配器连接真实的纯函数或状态转移。不要从现有实现反推判据，也不要把文档中的命令当成运行授权。

## 复跑框架案例

在框架源码根目录执行。工具仅依赖 Python 标准库，每次向标准输出写一份 JSON。

```bash
python scripts/check_properties.py --trusted-model evaluation/properties/workflow.py sample --seed 0 --samples 100 --steps 20
python scripts/check_properties.py --trusted-model evaluation/properties/workflow.py explore --max-states 10000
python scripts/check_properties.py --trusted-model evaluation/properties/workflow.py mutate
```

[适配器](workflow.py) 将一个无依赖任务的[自动控制规则](../../openspec/specs/backend/framework/workflow-control/overview.md)写成独立参考状态机，每步调用真实的 [apply_event](../../skills/workflow-code-generation/scripts/workflow_control.py)，比较状态、阶段和重试次数。输入限于启动、失败、质量通过、合并成功、合并失败这 5 个事件，拒绝的事件按状态不变处理。不涉及人工恢复、并发写盘、审批、CLI 或正式 Verify。

- **属性抽样**：从初态生成 100 条各 20 步的动作序列。未发现反例返回 `SAMPLED`，不代表穷尽。失败返回首个违规前缀；保留版本、种子、动作顺序和参数即可复跑。
- **有限状态验证**：从初态广度优先遍历全部可达状态，对每个状态检查不变量。反例给出最短动作序列。示例覆盖 14 个状态和 70 条转移；改用 `--max-states 2` 得到 `UNKNOWN`。只有队列耗尽才能在声明的模型内报告 `PASS`，不能证明未建模行为或活性。
- **变异测试**：先穷尽未修改的基线，再在各自的新进程中逐个替换转移函数，不改写生产代码。提前完成由 `start → quality_passed` 识别，超额重试由 `start → failure → failure → failure` 识别。这里检验的是两项预先定义的受控故障，不是全源码自动变异覆盖率。

## 接入项目

仅向 `--trusted-model` 提供已审查的本地 Python 文件。它会执行代码，进程隔离不是沙箱。只使用无副作用的确定性模型，禁止读写真实业务数据、联网、启动其他进程或从地图加载代码。默认每个进程限时 30 秒，可用 `--timeout` 调整。

| 模型导出 | 约定 |
| --- | --- |
| `INITIAL` | 单一不可变、可哈希的初始状态。影响下一步或判据的全部信息必须包含在状态里，不能依赖外部隐藏状态。 |
| `ACTIONS` | 非空、有固定顺序的字符串列表或元组，列出完整动作集。输入组合可编码为不同动作。 |
| `step(state, action)` | 返回新状态，旧状态不可变。拒绝输入本身有业务含义时，把拒绝结果也纳入状态。 |
| `INVARIANTS` | 检查名到状态判定函数的非空字典。每项必须返回布尔值。默认检查全部；可重复指定 `--invariant 名称` 选择子集。 |
| `MUTANTS` | 仅变异模式必需。每项为故障名和替代 `step`，每次只改变一种行为，保持判据不变。 |

变异结果：`KILLED` 表示不变量捕获故障；`SURVIVED` 表示行为已改变但判据未发现，需复核判据或等价性；`INVALID` 表示无可达差异或变异执行出错；超限等未决情形为 `UNKNOWN`。异常、超时不算杀死变异。只有所有变异都被识别才判通过。

退出码：`0` 表示 `SAMPLED` 或 `PASS`；`1` 表示存在反例或存活变异；`2` 表示检查不完整、参数或模型有误。发现存活变异时即使还存在未决项也返回 `1`，须查看每项明细。不能用未完成的检查作验收依据。
