# 核心工作流行为评测

这 42 例测量模型在给定规则下的**决策**，不执行任务，也不证明能正确修复代码。评分器只核对结构化信号和技能标记，不判断解释是否合理。测试里的预制答案只验证评分器，不能用作模型成绩。

## 先验证评分器

在仓库根目录运行以下命令。只需项目测试环境，不连接模型。

```powershell
python -m pytest scripts/test_evaluation_runner.py::EvaluationRunnerTest::test_blind_batch_round_trip -q
```

测试用真实 CLI 导出题目，在隔离目录提交全对的模拟答案，读回 `summary.json` 确认 PASS。随后把一题改为未执行，复用同一输出目录：退出码须从 0 变为 1，摘要须从 PASS 变为 FAIL，对应维度的未执行数为 1，且 `eval-results.jsonl` 只有该题为 ERROR。这样能抓住「命令失败了，但下游读到上次的成功报告」。测试结束后临时目录自动释放；需要留证时将 pytest 输出保存到目录外。

### 防止读取旧成绩

每轮使用独立输出目录，不要并发写入同一目录。评分命令通过参数检查后，在读取输入前先把 `summary.json` 和 `summary.md` 标为 `ERROR`，清空 `eval-results.jsonl`。缺题、重复 ID、输入不可读或中途失败时，不能把上轮的 PASS 当成本轮结果。再次收到合法批次后，程序先写明细与 Markdown，最后发布机器摘要。导出题目不启动评分。

调用方同时检查退出码和本轮的 `summary.json`。只有退出码 0 且摘要为 `PASS` 才放行；`FAIL` 表示已评分但未达标，`ERROR` 表示没有完整结果。命令行参数错误、输入与输出同名或目录不可写时不能保证刷新旧文件，不得单独读取旧摘要。测试还会在 PASS 后模拟漏交一题，再提交完整批次，检查失效与恢复。

## 用现有模型会话盲测

在仓库根目录导出请求。此命令只写本地文件，不调用模型。

```powershell
python scripts/evaluation_runner.py --export .artifacts/behavior/requests.json
```

1. 在独立、禁用工具的会话中提供待测框架规则和 `requests.json`。只提供实际运行时可见的指令与技能说明，不提供题库、评分脚本、预期答案或上轮结果。对照实验固定模型、输入、采样设置和分组方式，只替换待测规则。
2. 请模型按 `instructions` 独立回答每条 `prompt`。请求项只有不透明的 `id` 和 `prompt`。将模型原始答案保存为 UTF-8 编码的 `answers.json` 数组，分批时合并数组，不能改答案。每个 ID 恰好一次，顺序不限。单项格式示意：

    ```json
    [
        {
            "id": "原样复制请求中的 ID",
            "transcript": "Using <技能名>\n判断依据",
            "signals": []
        }
    ]
    ```

3. 未触发技能时直接写判断。触发时首行只能写 `Using <技能名>`。按请求中的选项填写适用的 `key=value` 信号，同一个键不能多次出现。未执行的条目保留 `id` 并标记 `"status": "not_executed"`，不要补猜。
4. 按 [运行元数据示例](../scripts/test_evaluation_runner.py) 的 `METADATA` 字段准备 `meta.json`。用本次运行的 `run_id`、`profile`、`harness`、`model`、`commit_sha`、`config_digest` 和 UTC 时间 `created_at`，不要照抄测试值。保留规则快照、配置和原始回复以便复核。

```powershell
python scripts/evaluation_runner.py --observations answers.json --metadata meta.json --output-dir .artifacts/behavior/result
```

查看 `summary.md` 和 `summary.json` 的分维度统计，用 `eval-results.jsonl` 定位断言。缺项、重复或未知 ID 直接拒收。空回复、信号冲突和未执行记为 `ERROR`，不算模型答错，也不能放行；摘要单列未执行数。只有所有维度均达到[基线](baseline/core-agent-behavior.json)且没有错误时才返回退出码 0。

## 可选：显式调用模型命令

内置适配器默认只做能力探测，评测请求返回 `not_executed`。若已有可信的无工具模型桥接程序，可用下列命令替代导出和导入。将占位路径替换为实际程序；每例调用一次，整套共 42 次，可能产生费用。

```powershell
python scripts/evaluation_runner.py --metadata meta.json --output-dir .artifacts/behavior/live --adapter python --adapter-arg scripts/codex_adapter.py --adapter-arg=--model-command --adapter-arg C:/tools/model-bridge.exe
```

也可将适配器换成 `scripts/claude_code_adapter.py`。桥接程序负责设置模型、规则上下文和禁用工具；它从标准输入读取与导出格式相同的单题请求包，向标准输出只写同一 ID 的单项答案数组，均使用 UTF-8。不要直接传入不支持此协议的产品 CLI。默认每例限时 120 秒，可用 `--adapter-timeout` 设置。

自定义 `--adapter` 仍走 Harness v1 协议：`evaluate` 的 `payload` 现在只传 `id` 和 `prompt`，返回单个答案对象，不是数组。原来读取 `skill`、`expected` 等评分字段的适配器必须改为独立决策。

## 2026-12-13：精简前后对照

用 GPT-6.3-Astra（medium）分别读取同一组 7 份技能正文，每轮独立会话，按同一顺序批量判断 42 题。精简前取自 `c77b7f3688aa39adb4e82f1944bebb0c9cbc3567`，精简后取自本次工作区。按换行符统一为 LF 后的字符数计算，3 组输入从 39 930 降至 21 109，减少 47.1%。这是正文长度，不是实扣 Token、耗时或费用。

| 评测批次 | 精简前（两轮） | 精简后（两轮） |
| --- | --- | --- |
| 首次盲测 | 38/42、35/42 | 38/42、37/42 |
| 明确 4 道题的条件 | 41/42、39/42 | 40/42、39/42 |
| 明确信号含义并修复题面引号 | 41/42、42/42 | 41/42、42/42 |

- 只横向比较同一行。首次盲测中，泛问「做完了吗」被当成授权正式 Verify，单跑测试也被要求先问；登录需求缺少背景，却只能答「看情况」。第二批指定了正式验证、共享数据风险、互斥检查和认证信息缺失等条件，登录题改为明确要求先澄清。第三批区分「先查再问」和「只列条件分支」。三批均重新作答，不给旧答案改分，未降低分维度门槛。
- 最后一批各有一轮未达全通过。精简前漏报轻量路由信号，精简后对「帮我加一个导出 CSV 的功能」直接进入需求澄清，没有先走编码入口。每组两轮的 83/84 是描述性汇总，不是放行判定，也不能证明等效。
- 输入按下列顺序分组，组内用一个换行符连接各 `SKILL.md`：① `workflow-code-generation`、`workflow-verification`、`workflow-test-generation`；② `workflow-requirements-clarification`、`workflow-quick-design`；③ `workflow-code-review`、`troubleshooting`。不提供评分规则，只允许读取指定输入和写出答案。01、02 为精简后，03、04 为精简前。
- 这批题用于发现评测歧义，不能当独立留出集。代码修复另见 [QuixBugs 实验](quixbugs/README.md)，真实交付质量按[七天跟踪记录](real-task-cases/README.md)判断。
