"""Validate a configuration table against the spec in references/config-table.md.

The table is the fact baseline for the whole document set, so it is checked
mechanically rather than by reading. Rule codes here match the table in the
spec, which means an error message can be traced back to one paragraph.

    python scripts/validate_config_table.py examples/config-table.md
    python scripts/validate_config_table.py examples/config-table.md --require-closed

Exit code: 0 = pass, 1 = blocking errors, 2 = warnings only with --strict.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REQUIRED_SECTIONS = {
    "baseline": "项目基线",
    "requirements": "需求条目",
    "questions": "待确认问题",
    "documents": "文档清单",
}

BASELINE_REQUIRED = ("产品名称", "预期用途", "目标市场", "法规路径")

DOC_TYPES = ("requirements", "verification", "traceability")

ID_PATTERN = re.compile(r"^[A-Z]{2,6}-\d{3}$")
QUESTION_STATUS = ("open", "closed", "waived")
PLACEHOLDERS = ("TBD", "XXX", "待填", "[e.g.", "TODO")


@dataclass(frozen=True)
class Issue:
    code: str
    level: str  # "error" | "warn"
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.code} {self.message}"


def split_sections(text: str) -> dict[str, str]:
    """Return {canonical_key: body} for the four sections the spec requires."""
    sections: dict[str, str] = {}
    current: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        if current:
            sections[current] = "\n".join(buffer)

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            title = line[3:].strip()
            current = None
            for key, keyword in REQUIRED_SECTIONS.items():
                if keyword in title:
                    current = key
                    break
            buffer = []
        else:
            buffer.append(line)
    flush()
    return sections


def parse_table(body: str) -> list[list[str]]:
    """Rows of a Markdown table, header first, separator dropped."""
    rows: list[list[str]] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append(cells)
    return rows


def _cell(row: list[str], index: int) -> str:
    return row[index].strip() if index < len(row) else ""


def _is_absolute(path: str) -> bool:
    """Catch POSIX, Windows drive and UNC forms on any host OS.

    ``Path("/tmp/x.md").is_absolute()`` is False on Windows, so the platform
    predicate alone lets an absolute POSIX path through.
    """
    if path.startswith(("/", "\\")):
        return True
    if re.match(r"^[A-Za-z]:[\\/]", path):
        return True
    return Path(path).is_absolute()


def validate(text: str, require_closed: bool = False) -> list[Issue]:
    issues: list[Issue] = []
    sections = split_sections(text)

    # C1 - the four sections must exist.
    for key, keyword in REQUIRED_SECTIONS.items():
        if key not in sections:
            issues.append(Issue("C1", "error", f"缺少章节：{keyword}"))
    if issues:
        return issues

    issues.extend(_check_baseline(parse_table(sections["baseline"])))
    issues.extend(_check_requirements(parse_table(sections["requirements"])))
    issues.extend(_check_questions(parse_table(sections["questions"]), require_closed))
    issues.extend(_check_documents(parse_table(sections["documents"])))
    issues.extend(_check_placeholders(text))
    return issues


def _check_baseline(rows: list[list[str]]) -> list[Issue]:
    issues: list[Issue] = []
    if not rows:
        return [Issue("C2", "error", "项目基线为空")]
    values: dict[str, str] = {}
    for row in rows[1:]:
        field = _cell(row, 0)
        if field:
            values[field] = _cell(row, 1)
    for field in BASELINE_REQUIRED:
        if field not in values:
            issues.append(Issue("C2", "error", f"缺少必填字段：{field}"))
        elif not values[field]:
            issues.append(Issue("C2", "error", f"必填字段为空：{field}"))
        elif "[待确认]" in values[field]:
            issues.append(Issue("C3", "error", f"必填字段仍未确认：{field}"))
    return issues


def _check_requirements(rows: list[list[str]]) -> list[Issue]:
    issues: list[Issue] = []
    if len(rows) < 2:
        return [Issue("C4", "error", "需求条目为空")]

    seen: set[str] = set()
    for number, row in enumerate(rows[1:], start=2):
        req_id = _cell(row, 0)
        if not req_id:
            issues.append(Issue("C4", "error", f"第 {number} 行需求缺少 ID"))
            continue
        if not ID_PATTERN.match(req_id):
            issues.append(Issue("C4", "error", f"ID 不符合 PREFIX-NNN：{req_id}"))
        if req_id in seen:
            issues.append(Issue("C4", "error", f"ID 重复：{req_id}"))
        seen.add(req_id)

        if not _cell(row, 2):
            issues.append(Issue("C5", "error", f"{req_id} 缺少验收准则"))
        if not _cell(row, 3):
            issues.append(Issue("C5", "error", f"{req_id} 缺少证据引用"))
    return issues


def _check_questions(rows: list[list[str]], require_closed: bool) -> list[Issue]:
    issues: list[Issue] = []
    for row in rows[1:]:
        qid = _cell(row, 0)
        if not qid:
            continue
        status = _cell(row, 3).lower()
        if status not in QUESTION_STATUS:
            issues.append(Issue("C6", "error", f"{qid} 状态非法：{status or '(空)'}"))
            continue
        if status == "closed" and "结论" not in " ".join(row[1:]):
            issues.append(Issue("C6", "error", f"{qid} 已关闭但未写结论"))
        if status == "open" and require_closed:
            issues.append(Issue("C6", "error", f"{qid} 仍未关闭，不可进入正文阶段"))
    return issues


def _check_documents(rows: list[list[str]]) -> list[Issue]:
    issues: list[Issue] = []
    if len(rows) < 2:
        return [Issue("C7", "error", "文档清单为空")]

    types = {_cell(row, 0) for row in rows[1:]}
    for doc_type in DOC_TYPES:
        if doc_type not in types:
            issues.append(Issue("C7", "error", f"缺少文档类型：{doc_type}"))

    outputs: set[str] = set()
    for row in rows[1:]:
        output = _cell(row, 2)
        doc_type = _cell(row, 0) or "(未命名类型)"
        if not output:
            issues.append(Issue("C7", "error", f"{doc_type} 缺少输出文件名"))
            continue
        if not output.endswith(".md"):
            issues.append(Issue("C7", "error", f"{doc_type} 输出必须为 .md：{output}"))
        if ".." in Path(output).parts or _is_absolute(output):
            issues.append(Issue("C7", "error", f"{doc_type} 输出路径非法：{output}"))
        if output in outputs:
            issues.append(Issue("C7", "error", f"输出文件名重复：{output}"))
        outputs.add(output)
    return issues


def _check_placeholders(text: str) -> list[Issue]:
    issues: list[Issue] = []
    upper = text.upper()
    for token in PLACEHOLDERS:
        if token.upper() in upper:
            issues.append(Issue("C8", "warn", f"存在占位残留：{token}"))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a configuration table.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--require-closed", action="store_true", help="treat open questions as blocking")
    parser.add_argument("--strict", action="store_true", help="treat warnings as blocking")
    args = parser.parse_args(argv)

    text = args.path.read_text(encoding="utf-8")
    issues = validate(text, require_closed=args.require_closed)
    errors = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warn"]

    for issue in issues:
        print(issue)
    print(f"{args.path}: {len(errors)} error, {len(warns)} warn")

    if errors:
        return 1
    if warns and args.strict:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
