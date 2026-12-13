# QuixBugs：单行修复对照实验

## 结果（2026-12-13）

使用 [QuixBugs 固定版本](https://github.com/jkoppel/QuixBugs/tree/4257f44b0ff1181dedaedee6a447e133219fcebf) 的全部 40 个 Python 程序。先验证未修复原版和官方参考实现，再用相同的官方测试评估作答。每个程序的默认测试全部通过才算修复。

| 条件 | 独立会话 | 每轮修复程序 | 每轮通过测试 | 每轮失败测试 |
| --- | ---: | ---: | ---: | ---: |
| 未修复原版 | — | 0/40 | 89 | 187 |
| 官方参考实现 | — | 40/40 | 276 | 0 |
| 仅题面（01、04、05） | 3 | 40/40 | 276 | 0 |
| 题面加 3 份技能（02、03、06） | 3 | 40/40 | 276 | 0 |

所有运行均按官方默认跳过 2 项慢测试。模型为 GPT-6.3-Astra，推理强度为 medium，每个会话一次提交同一批 40 题。实验组额外提供排障、编码实践和 Python 规范，未执行完整开发流程。题目公开，无法排除训练记忆。重复作答不是独立的新题，**结果持平，不证明框架提升了修复率**。

### 官方测试之外

事后核查发现，`wrap("a longword", 3)` 可以暴露官方测试未覆盖的问题。第一次换行后的剩余文本以空格开头，下一次分割位置为 0，后续迭代不再消耗输入。用 `sys.settrace` 记录行事件，超过 10 000 次即中断，避免挂死。参考实现和 6 份答案中的 5 份触发保护；仅对照组 04 返回 `["a", " lo", "ngw", "ord"]`，拼接和宽度断言通过。该输入在看过答案后选取，不计入官方成绩，也不能据此排名。

## 复跑

在仓库根目录准备独立目录和可运行 Linux 容器的 Docker。下列命令只把依赖安装到实验目录；镜像标签可能变化，本轮本地镜像 ID 为 `sha256:1c03896dbf0ef4a2b86f1462395249e810c589e25d8c0b002faabc38aa144686`。

```powershell
$d = ".artifacts/quixbugs"
git clone https://github.com/jkoppel/QuixBugs.git "$d/quix"
python -m pip install --no-compile --only-binary=:all: --target "$d/deps" pytest==8.3.4 pytest-timeout==2.3.1
docker pull python:3.11-slim
python evaluation/quixbugs/run.py "$d/quix" "$d/deps" "$d/inputs" export
```

1. 从 `inputs` 中只把 `problem.txt`、`part0.txt` 和 `part1.txt` 提供给独立会话。实验组先额外提供 `treatment.txt`。不要共享整个目录、上轮回答、题库测试或参考解。
2. 固定模型、推理强度和题目顺序。只让模型给出 JSON 对象，键为程序名，值为原始行号和完整替换行组成的数组。保留原始答案，人工检查是否含危险操作、硬编码、篡改测试或越界修改。多余工具和项目上下文应禁用。
3. 用下列命令分别运行原版、参考实现和已审核的答案。每次必须指定新的输出目录；脚本通过 Git 从固定提交取文件，不改动源仓库。

```powershell
python evaluation/quixbugs/run.py "$d/quix" "$d/deps" "$d/before" buggy
python evaluation/quixbugs/run.py "$d/quix" "$d/deps" "$d/reference" reference
python evaluation/quixbugs/run.py "$d/quix" "$d/deps" "$d/run01" "$d/answers01.json"
```

只挂载专用的依赖和候选目录。容器断网、只读、非特权，限制 CPU、内存和进程数；这不替代对代码和依赖的审核。每项测试限时 2 秒。查看 `pytest.log` 和 `score.json`，退出码 0 表示评分完成，不表示修复成功。缺题、非法替换、测试收集失败或计数不全不能形成有效成绩，应单独报告，不可手改答案后计作首次通过。
