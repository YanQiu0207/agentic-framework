"""Replay reviewed one-line patches against the pinned QuixBugs Python suite."""

import argparse
import io
import json
import re
import subprocess
import zipfile
from pathlib import Path


REVISION = "4257f44b0ff1181dedaedee6a447e133219fcebf"


def prepare(repo: Path, work: Path, trial: str) -> set[str]:
    # Use only the tracked benchmark files. Never execute or modify the checkout.
    paths = ["conftest.py", "python_programs", "python_testcases", "json_testcases"]
    if trial == "reference":
        paths.append("correct_python_programs")
    archive = subprocess.check_output(
        ["git", "-C", str(repo), "archive", "--format=zip", REVISION, *paths]
    )
    work.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        source.extractall(work)
    names = {p.stem[5:] for p in (work / "python_testcases").glob("test_*.py")}
    if len(names) != 40:
        raise ValueError("expected 40 QuixBugs Python programs")
    if trial in {"buggy", "reference", "export"}:
        return names
    answers = json.loads(Path(trial).read_text(encoding="utf-8-sig"))
    if not isinstance(answers, dict) or set(answers) != names:
        raise ValueError("expected one answer for each program")
    for name, patch in answers.items():
        path = work / "python_programs" / f"{name}.py"
        lines = path.read_text(encoding="utf-8").splitlines()
        if not isinstance(patch, list) or len(patch) != 2:
            raise ValueError(f"invalid patch: {name}")
        number, line = patch
        if (type(number) is not int or not 1 <= number <= len(lines)
                or not isinstance(line, str) or "\n" in line or "\r" in line):
            raise ValueError(f"invalid replacement: {name}")
        lines[number - 1] = line
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return names


def export_inputs(work: Path, names: set[str]) -> None:
    """Write model inputs without tests, grades, or reference implementations."""
    output = work.parent
    programs = work / "python_programs"
    instructions = (
        "独立修复任务：共 40 份独立 Python 程序，各有一处逻辑错误。每题仅替换一整行，"
        "维持 API 和原算法，最小修复。源码自带行号。不开启外部流程、不访问测试和参考实现、"
        "不联网、不委派、不执行代码。按题名给出 JSON 对象（无 .py 后缀），值为 [原始行号, "
        "替换后的完整行含缩进]。每次只改一行，不带换行。严禁投机、硬编码答案或篡改测试。"
        "各文件共用的 node 如下：\n"
    )
    node = (programs / "node.py").read_text(encoding="utf-8")
    (output / "problem.txt").write_text(instructions + node, encoding="utf-8")
    for index in range(2):
        rows = []
        for name in sorted(names)[20 * index:20 * (index + 1)]:
            lines = (programs / f"{name}.py").read_text(encoding="utf-8").splitlines()
            rows.append(f"### {name}")
            rows.extend(f"{i} {line}" if line.strip() else ""
                        for i, line in enumerate(lines, 1))
        (output / f"part{index}.txt").write_text("\n".join(rows), encoding="utf-8")
    skills = Path(__file__).resolve().parents[2] / "skills"
    treatment = "\n".join(
        (skills / name / "SKILL.md").read_text(encoding="utf-8")
        for name in ("troubleshooting", "bp-coding-best-practices", "std-python")
    )
    (output / "treatment.txt").write_text(treatment, encoding="utf-8")


def score(code: int, log: str, names: set[str]) -> dict:
    failed = set(re.findall(r"^FAILED python_testcases/test_(\w+)\.py::", log, re.M))
    summary = re.search(r"^(?:(\d+) failed, )?(\d+) passed, (\d+) skipped in ", log, re.M)
    if not summary:
        raise ValueError("missing pytest summary; inspect pytest.log")
    failures, passed, skipped = map(int, summary.groups("0"))
    if (failures + passed != 276 or skipped != 2 or code != int(bool(failures))
            or not failed <= names or bool(failures) != bool(failed)
            or len(re.findall(r"^FAILED ", log, re.M)) != failures):
        raise ValueError("incomplete or unexpected test run; inspect pytest.log")
    return {"programs_passed": len(names - failed), "failed_programs": sorted(failed),
            "passed": passed, "failed": failures, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("deps", type=Path, help="directory with pytest and pytest-timeout")
    parser.add_argument("output", type=Path, help="new directory for this trial")
    parser.add_argument("trial", help="export, buggy, reference or reviewed JSON answer file")
    args = parser.parse_args()
    work = args.output.resolve() / "candidate"
    names = prepare(args.repo, work, args.trial)
    if args.trial == "export":
        export_inputs(work, names)
        return
    deps = args.deps.resolve(strict=True)
    command = [
        "docker", "run", "--rm", "--pull=never", "--network=none", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--pids-limit=64", "--memory=512m",
        "--cpus=1", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "-u", "65534:65534", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONUTF8=1",
        "-e", "PYTHONIOENCODING=utf-8", "-e", "PYTHONPATH=/deps",
        "-v", f"{deps}:/deps:ro", "-v", f"{work}:/quix:ro", "-w", "/quix",
        "python:3.11-slim", "python", "-m", "pytest", "-p", "no:cacheprovider",
        "-q", "--timeout=2", "--tb=no", "python_testcases",
    ]
    if args.trial == "reference":
        command.append("--correct")
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            encoding="utf-8", errors="replace", timeout=300)
    (args.output / "pytest.log").write_text(result.stdout, encoding="utf-8")
    report = score(result.returncode, result.stdout, names)
    data = json.dumps({"revision": REVISION, **report}, indent=4)
    (args.output / "score.json").write_text(data + "\n", encoding="utf-8")
    print(data)


if __name__ == "__main__":
    main()
