# 功能验证地图

地图是复跑入口，不是需求、授权或通过证明。只处理本次受影响的功能。

## 先找判据，再找入口

1. 从当前验收条件、已确认的业务不变量和共享契约确定应有结果及禁止的副作用。按[知识合同](../SKILL.md) §3.4 叠加已批准的差异；遇到冲突按 §4 报告。不能用当前实现或旧测试替用户决定业务含义。关键判据仍不明时，询问影响取舍的问题，其他检查继续。
2. 从 `openspec/index.md` 按索引查 `specs/frontend/<domain>/<module>/verification.md` 或 `specs/backend/<domain>/<service>/verification.md`。没有地图或记录过期时，从 README、CI、构建脚本找运行方式，从公开接口、UI、CLI 和已有测试找操作与观测点，从测试夹具找隔离条件。能查证的先查，不因缺图阻塞。
3. 设计阶段只列计划。执行前核对实际代码、环境与授权，不照抄未经审查的命令；按[真实入口验证](../../workflow-verification/reference/behavior-proof.md)操作并取证。无法安全隔离时停止相应操作，记录未覆盖项。

## 只维护值得复用的路径

已有测试或使用文档能说明复跑方法时直接引用，不为每个功能建文件。需要跨次复用且现有说明不足时，每个功能用一小节记录：

- **依据**：链接 `specs/business/<domain>/rules.md`、共享契约或获批验收条件，不另存一份不变量；归档时将指向活跃 Change 的链接改为长期条目或实际归档路径。
- **前提与操作**：目标版本、隔离数据、启动和就绪条件、实际入口及输入、清理边界。已有脚本只写调用方式。
- **观测与反例**：从哪里读回结果、怎样区分正常结果和目标错误、证据位置。引用已验证的测试或 Issue；不写凭据、用户数据或本机临时路径。

共用来源时整组复用最近的 `meta.yaml` 中对应模块或服务的记录。来源不同则用以下格式从文件首行完整声明，替换示意值，列出实际入口、判据和测试的项目相对路径，不拼接两处字段。

```yaml
---
source_ref: git:<来源提交>
source_paths:
    - <入口路径>
    - <判据路径>
    - <测试路径>
generated_at: YYYY-MM-DD
---
```

Git 记录真实来源提交，SVN 使用 `svn:<修订号>`。来源未定、路径跑不通或新方法缺有效对照时，保留为本次计划或交付证据，不发布为已验证地图。入口、参数、判据或观测点变化时先停用受影响的旧步骤；复跑通过后只更新相关条目。若地图共用一组来源，未复核的条目不能一起刷新版本。

按知识合同 §7、§9 同步 Delta、来源与索引。轻量任务仅复用地图不算知识变更；确有长期影响且没有 Change 时先转入 Change 流程。地图不启用正式 Verify，也不改写其配置。

## 冻结与复核

按[独立验收](../../workflow-verification/reference/behavior-proof.md#独立验收)分开实现与验收会话。工具只读项目、核对记录、生成新文件，不从输入执行命令。标识和结论是声明；编排方仍要核对隔离事实、原始输出和业务判据。

从已加载技能的真实路径定位可信框架根；在目标 Git 或 SVN 工作副本根运行。使用 UTF-8，在项目外或 `.agentic-framework/verify/` 下准备独立新目录，所有记录写在同一目录。不要直接写在项目根：即使 Git 忽略，运行产物也可能改变 Native 主体。以下示例用本框架源码树演示。

### 1. 先定判据

验收方只根据获批依据返回 `plan.json`。字段为单行文字，`basis` 指向项目中可读的约定，可附章节锚点。两个会话标识用真实值替换。

```json
{
    "feature": "能力包只读查询",
    "basis": "openspec/specs/backend/engineering/tech/framework-unification.md#122-安装约束",
    "setup": "受信源码根和祖先没有安装清单；操作后复查仍无清单，无常驻服务。",
    "actor": "acceptor-01",
    "implementer": "owner-01",
    "cases": [
        {"id": "query", "kind": "positive", "action": "python -B scripts/install_agentic_framework.py --show-packs .", "expect": "退出 0，JSON 来源为 framework-source，path 对应源码根，enabled 是约定的完整排序列表"},
        {"id": "invalid", "kind": "negative", "action": "python -B scripts/install_agentic_framework.py --show-packs . --dry-run", "expect": "退出 1，标准错误含 --show-packs cannot be combined with installation options，标准输出为空"}
    ]
}
```

```powershell
$tool = "scripts/verification_map.py"  # 业务仓库改用可信框架根下的绝对路径
$d = ".agentic-framework/verify/accept-01"  # 已预建，本轮专用
python $tool freeze "$d/plan.json" "$d/lock.json"
```

### 2. 绑定版本并操作

编排方保管锁定文件与 `plan_id`。交付版本就绪后，用项目相对路径逐项传实际入口、依赖或测试文件；依据文件自动加入。每次复跑重新 `start`。

```powershell
python $tool start "$d/lock.json" "$d/run.json" --source scripts/install_agentic_framework.py --source scripts/framework_packs.py
```

验收方核对摘要后实跑。将运行单的三个标识原样填入 `obs.json`，每个用例恰好一条。逐项写实际观察值，不复制期望。每个用例使用同目录下单独的非空普通文件保存脱敏证据，不复用文件路径；`BLOCKED` 可省略文件但必须说明原因。

```json
{
    "plan_id": "来自运行单",
    "subject_id": "来自运行单",
    "run_id": "来自运行单",
    "actor": "acceptor-01",
    "results": [
        {"id": "query", "verdict": "PASS", "actual": "实际读回的字段与状态", "evidence": "query.txt"},
        {"id": "invalid", "verdict": "PASS", "actual": "实际拒绝原因与状态", "evidence": "invalid.txt"}
    ]
}
```

### 3. 核对并按需生成地图

```powershell
python $tool judge "$d/lock.json" "$d/run.json" "$d/obs.json" "$d/report.json" --map "$d/verification.md"
```

仅验收时省略 `--map`。退出 0 表示当前步骤成功，1 表示验收发现反例，2 表示输入、环境或证据受阻。失败时不使用旧报告。主体、依据或标识改变，以及用例缺项、重复均不能通过。运行单摘要用于核对一致性，不是签名。

只有全部通过且来源有可追溯版本时才生成候选地图，不覆盖旧文件。将候选与实际证据逐项比对，按 §7、§9 走知识同步；依据链接按最终模块目录生成。不要直接把报告、原始证据或未审查的命令写入知识库。
