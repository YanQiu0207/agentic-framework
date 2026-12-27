"""Lint proposal.md / design.md / Quick Draft 的章节完整性（确定性门禁）。

按文件的 `状态` 与 `--phase` 校验章节完整性，替代「AI 自述已写好」：

- **状态字段**：必须从模板占位中选定单一合法值
  （Draft / In Review / Approved / Archived / Quick Draft）。
- **proposal.md（标准）**：`--phase design` 要求 1~3 章、`--phase code`
  要求 1~3 章存在且有实质内容；不适用的章节必须显式标 `N/A`。
  （第 4 章起是知识影响与参考资料，不在此校验范围。）
- **design.md**：用 `--phase design-check` 检查完整性，编码前用 `--phase design-code` 另查 Approved。两者均要求 4~9 章存在且有实质内容
  （design 沿用旧 spec 全局章节号 4~9）；§4.4 检查目录与职责、实现约束，旧版仍检查改动清单。
- **Quick Draft**：要求 问题 / 目标 / 整体方案 / 验收标准 四节有实质内容。

「实质内容」判定：对照生成用模板（默认随框架仓库定位，可用 `--template` 覆盖），
与模板逐行相同的内容视为占位——连「复制模板未填写」也会被拦下；
找不到模板时退化为启发式（存在非 TODO 的正文行）并给 WARN。

只判「章节存在 + 非占位」，不判内容质量——那是 review 的职责。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# 本脚本位于 <skills>/workflow-code-generation/scripts/，模板按兄弟 skill 定位；
# 框架仓库与安装后的 .claude/.codex skills 目录布局一致，两处均可解析。
SKILLS_ROOT = Path(__file__).resolve().parents[2]
STANDARD_TEMPLATE = (
    SKILLS_ROOT / "workflow-requirements-clarification" / "reference" / "proposal_template.md"
)
DESIGN_TEMPLATE = (
    SKILLS_ROOT / "workflow-system-design" / "reference" / "design_template.md"
)
QUICK_TEMPLATE = (
    SKILLS_ROOT / "workflow-quick-design" / "reference" / "quick-proposal-template.md"
)

STATUSES = {"Draft", "In Review", "Approved", "Archived", "Quick Draft"}
STATUS_RE = re.compile(r"\*\*状态\*\*[ \t]*[:：][ \t]*(.*)")
CHAPTER_RE = re.compile(r"^##\s*(\d+)(?:[.、]|\s)\s*(.*)$")
SUBSECTION_RE = re.compile(r"^###\s+(.+?)\s*$")
HEADING_RE = re.compile(r"^#{1,6}\s")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
# 单独成行的占位词不算实质内容
PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd|xxx|待补充|待填写|待定)$", re.IGNORECASE)
# §4.4 改动清单：表格单元格分隔符（跳过转义竖线）与空值写法
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
BLANK_CELLS = {"", "-", "—", "n/a", "na", "暂无"}

DESIGN_PHASES = ("design-check", "design-code")
PHASE_CHAPTERS = {
    "design": (1, 2, 3),
    "code": (1, 2, 3),
    # design.md 沿用旧 spec 全局章节号（4~9），与 proposal 的 1~5 不重叠
    **dict.fromkeys(DESIGN_PHASES, (4, 5, 6, 7, 8, 9)),
}
QUICK_SECTIONS = ("问题", "目标", "整体方案", "验收标准")


def read(path: Path) -> str:
    """Read a file as UTF-8, tolerating stray bytes."""
    return path.read_text(encoding="utf-8", errors="replace")


def parse_status(text: str) -> str | None:
    """只认文档开头标题和元数据中的唯一状态行。"""
    status = None
    for line in COMMENT_RE.sub("\n", text.lstrip("\ufeff")).splitlines():
        if not line.strip() or line.startswith("# "):
            continue
        if not line.startswith("**"):
            break
        match = STATUS_RE.fullmatch(line)
        if match:
            if status is not None:
                return None
            status = match.group(1).strip()
    return status or None


def chapter_bodies(text: str) -> dict[int, str]:
    """按 `## N.` 切分正文，返回 {章节号: 正文（不含本章标题行）}。"""
    chapters: dict[int, str] = {}
    current: int | None = None
    lines: list[str] = []
    for line in text.splitlines():
        match = CHAPTER_RE.match(line)
        if match:
            if current is not None:
                chapters[current] = "\n".join(lines)
            current = int(match.group(1))
            lines = []
        elif line.startswith("## "):  # 无编号的 ## 标题结束上一章
            if current is not None:
                chapters[current] = "\n".join(lines)
            current = None
            lines = []
        elif current is not None:
            lines.append(line)
    if current is not None:
        chapters[current] = "\n".join(lines)
    return chapters


def normalize_heading(title: str) -> str:
    """去掉编号与括注，如 `2.1 整体方案` → `整体方案`、`数据模型（如适用）` → `数据模型`。"""
    title = re.sub(r"^[\d.、\s]+", "", title)
    title = re.sub(r"[（(].*?[)）]\s*$", "", title)
    return title.strip()


def quick_section_bodies(text: str) -> dict[str, str]:
    """按 `###` 切分，返回 {规范化标题: 正文}。同名小节以首个为准。"""
    sections: dict[str, str] = {}
    current: str | None = None
    lines: list[str] = []
    for line in text.splitlines():
        match = SUBSECTION_RE.match(line)
        if match:
            if current is not None and current not in sections:
                sections[current] = "\n".join(lines)
            current = normalize_heading(match.group(1))
            lines = []
        elif line.startswith("## "):
            if current is not None and current not in sections:
                sections[current] = "\n".join(lines)
            current = None
            lines = []
        elif current is not None:
            lines.append(line)
    if current is not None and current not in sections:
        sections[current] = "\n".join(lines)
    return sections


def template_lines(template_text: str) -> set[str]:
    """模板全部非空行（strip 后），用于占位对照。"""
    return {
        line.strip()
        for line in COMMENT_RE.sub("", template_text).splitlines()
        if line.strip()
    }


def has_substance(body: str, template: set[str] | None) -> bool:
    """正文是否含实质内容：跳过标题 / 空行 / 空 bullet / 模板占位 / TODO 类占位词。"""
    for line in COMMENT_RE.sub("", body).splitlines():
        stripped = line.strip()
        if not stripped or HEADING_RE.match(line) or stripped in {"-", "*"}:
            continue
        if template is not None and stripped in template:
            continue
        if PLACEHOLDER_RE.match(stripped.strip("-* ").strip()):
            continue
        return True
    return False


def split_cells(row: str) -> list[str]:
    """表格行切成单元格；转义竖线 `\\|` 不算分隔符。"""
    return [c.strip() for c in CELL_SPLIT_RE.split(row.strip().strip("|"))]


def is_blank_cell(cell: str) -> bool:
    """单元格为空或只有占位（`-`、`N/A`、TODO 等）。"""
    value = cell.strip("` ").strip()
    return value.lower() in BLANK_CELLS or bool(PLACEHOLDER_RE.match(value))


def component_design_errors(chapter4: str, template: set[str] | None) -> list[str]:
    """检查组件边界；旧版「实现要点」沿用表格校验。"""
    if chapter4.strip().startswith("N/A"):
        return []
    sections = quick_section_bodies(COMMENT_RE.sub("", chapter4))
    if "模块与组件设计" in sections:
        body = sections["模块与组件设计"]
        parts = quick_section_bodies(re.sub(r"^#### ", "### ", body, flags=re.MULTILINE))
        return [
            f"§4.4 缺少「{name}」或内容为空"
            for name in ("目录与职责", "实现约束")
            if not has_substance(parts.get(name, ""), template)
        ]
    body = sections.get("实现要点")
    if body is None:
        return ["缺少「### 4.4 模块与组件设计」小节"]
    # 跳过模板引导语和「深模块检查」行后，首行写 N/A 视为整节不适用
    first = next(
        (
            line.strip()
            for line in body.splitlines()
            if line.strip()
            and not HEADING_RE.match(line)
            and not (template is not None and line.strip() in template)
            and not line.strip().startswith("深模块检查")
        ),
        "",
    )
    if first.startswith("N/A"):
        return []
    lines = [line.strip() for line in body.splitlines()]
    header_at = next(
        (
            i
            for i, line in enumerate(lines)
            if line.startswith("|") and "参照实现" in line
        ),
        None,
    )
    columns = [] if header_at is None else split_cells(lines[header_at])
    if "文件" not in columns or "参照实现" not in columns:
        return [
            "§4.4 缺少改动清单表格（列：文件 / 符号 / 改动 / 落点 / 参照实现）；"
            "整节不适用时在 §4.4 首行写 N/A"
        ]
    file_at, ref_at = columns.index("文件"), columns.index("参照实现")

    rows: list[str] = []
    for line in lines[header_at + 1:]:
        if not line.startswith("|"):  # 表格到此结束
            break
        # 旧版模板不再随框架分发，仍排除其示例路径。
        is_example = line.startswith("| `path/to/file`") or (template is not None and line in template)
        if set(line) <= set("|-: ") or is_example:
            continue  # 分隔行、模板示例行
        rows.append(line)
    if not rows:
        return ["§4.4 改动清单没有填写改动行（模板示例行不算）"]

    errors: list[str] = []
    for row in rows:
        cells = split_cells(row)
        path = cells[file_at] if file_at < len(cells) else ""
        ref = cells[ref_at] if ref_at < len(cells) else ""
        if is_blank_cell(path):
            errors.append(f"§4.4 改动清单有行缺少文件：{row}")
            path = ""
        no_ref = is_blank_cell(ref) or ref.strip("` ").startswith(("无", "暂无"))
        if no_ref and "已查" not in ref:
            errors.append(
                f"§4.4 改动清单「{path or row}」缺少参照实现；"
                "确无同类实现时写「无，已查 <搜索范围>」"
            )
    return errors


def lint(text: str, phase: str, template_text: str | None) -> list[str]:
    """返回 ERROR 列表。状态非法 / 章节缺失 / 章节仅有占位均报错。"""
    errors: list[str] = []
    template = template_lines(template_text) if template_text is not None else None

    status = parse_status(text)
    if status is None:
        errors.append("文档头部的 `**状态**:` 字段缺失、为空或重复")
    elif status not in STATUSES:
        hint = "（未从模板占位中选定单一状态）" if "/" in status else ""
        errors.append(f"状态 `{status}` 不合法{hint}，合法值：{' / '.join(sorted(STATUSES))}")
    elif phase == "design-code" and status != "Approved":
        errors.append(f"正式设计进入编码前必须为 Approved，当前为 {status}")
    elif phase == "design-check" and status == "Quick Draft":
        errors.append("Quick Draft 仅适用于 proposal.md")

    if status == "Quick Draft" and phase not in DESIGN_PHASES:
        sections = quick_section_bodies(text)
        for name in QUICK_SECTIONS:
            if name not in sections:
                errors.append(f"缺少「{name}」小节（### {name}）")
            elif not has_substance(sections[name], template):
                errors.append(f"「{name}」小节仅有模板占位，未填写实质内容")
        return errors

    chapters = chapter_bodies(text)
    for number in PHASE_CHAPTERS[phase]:
        if number not in chapters:
            errors.append(f"缺少第 {number} 章（`## {number}.`）")
        elif not has_substance(chapters[number], template):
            errors.append(
                f"第 {number} 章仅有模板占位，未填写实质内容（不适用请显式标 N/A）"
            )
    if (
        phase in DESIGN_PHASES
        and 4 in chapters
        and has_substance(chapters[4], template)
    ):
        errors.extend(component_design_errors(chapters[4], template))
    return errors


def main(argv: list[str]) -> int:
    """Run the linter and report errors / warnings."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows 控制台默认非 UTF-8，避免中文乱码

    parser = argparse.ArgumentParser(description="校验 proposal.md / design.md 章节完整性")
    parser.add_argument("spec_md", type=Path, help="proposal.md / design.md 路径")
    parser.add_argument(
        "--phase",
        choices=tuple(PHASE_CHAPTERS),
        default="code",
        help="design / code：proposal.md 查 1~3 章；design-check：设计完整性；design-code：设计完整性和 Approved 状态。",
    )
    parser.add_argument(
        "--template",
        type=Path,
        help="占位对照模板路径；默认按状态取框架内置模板",
    )
    args = parser.parse_args(argv)
    if not args.spec_md.is_file():
        print(f"error: 找不到 {args.spec_md}", file=sys.stderr)
        return 2

    text = read(args.spec_md)
    status = parse_status(text)

    warnings: list[str] = []
    template_path = args.template
    if template_path is None:
        if args.phase in DESIGN_PHASES:
            template_path = DESIGN_TEMPLATE
        elif status == "Quick Draft":
            template_path = QUICK_TEMPLATE
        else:
            template_path = STANDARD_TEMPLATE
    template_text: str | None = None
    if template_path.is_file():
        template_text = read(template_path)
    else:
        warnings.append(f"模板 {template_path} 未找到，占位判定退化为启发式")

    errors = lint(text, args.phase, template_text)

    for message in errors:
        print(f"ERROR  {message}")
    for message in warnings:
        print(f"WARN   {message}")
    print(
        f"\nspec={args.spec_md} phase={args.phase} status={status or '缺失'} "
        f"| errors={len(errors)} warnings={len(warnings)}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
