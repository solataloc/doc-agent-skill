"""Tests for the configuration-table validator.

Each test maps to one rule code in references/config-table.md, so a failing
test names the paragraph that regressed.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_config_table import parse_table, split_sections, validate  # noqa: E402

EXAMPLE = (ROOT / "examples" / "config-table.md").read_text(encoding="utf-8")


def codes(issues) -> list[str]:
    return [issue.code for issue in issues]


def levels(issues) -> list[str]:
    return [issue.level for issue in issues]


class ExampleTable(unittest.TestCase):
    def test_example_passes_clean(self):
        issues = validate(EXAMPLE, require_closed=True)
        self.assertEqual(issues, [], msg="\n".join(map(str, issues)))

    def test_example_parses_four_sections(self):
        sections = split_sections(EXAMPLE)
        self.assertEqual(set(sections), {"baseline", "requirements", "questions", "documents"})

    def test_table_parser_drops_separator_row(self):
        rows = parse_table(split_sections(EXAMPLE)["documents"])
        self.assertEqual(rows[0][0], "文档类型")
        self.assertEqual(len(rows), 4)


class RuleChecks(unittest.TestCase):
    def test_c1_missing_section(self):
        text = EXAMPLE.split("## 4. 文档清单")[0]
        self.assertIn("C1", codes(validate(text)))

    def test_c2_missing_required_field(self):
        text = EXAMPLE.replace("| 目标市场 | 示例地区（虚构） | 已确认 |\n", "")
        self.assertIn("C2", codes(validate(text)))

    def test_c3_unconfirmed_baseline(self):
        text = EXAMPLE.replace("| 预期用途 | 在受控环境中", "| 预期用途 | [待确认] 在受控环境中")
        issues = validate(text)
        self.assertIn("C3", codes(issues))

    def test_c4_duplicate_id(self):
        text = EXAMPLE.replace("| REQ-002 |", "| REQ-001 |")
        self.assertIn("C4", codes(validate(text)))

    def test_c4_bad_id_shape(self):
        text = EXAMPLE.replace("| REQ-003 |", "| REQ3 |")
        self.assertIn("C4", codes(validate(text)))

    def test_c5_missing_acceptance(self):
        text = EXAMPLE.replace(
            "| 系统应记录每次参数变更，包含时间、操作者、变更前后值 | 变更 20 次后导出日志，20 条记录齐全且字段非空 |",
            "| 系统应记录每次参数变更，包含时间、操作者、变更前后值 |  |",
        )
        self.assertIn("C5", codes(validate(text)))

    def test_c5_missing_evidence(self):
        text = EXAMPLE.replace("| 断开负载 30 次，记录停止时延，全部 ≤200 ms | 用户口述 2026-11-27 |", "| 断开负载 30 次，记录停止时延，全部 ≤200 ms |  |")
        self.assertIn("C5", codes(validate(text)))

    def test_c6_closed_without_conclusion(self):
        text = EXAMPLE.replace(
            "| Q-001 | 输出上限是否需要覆盖 X1S 型号 → 结论：两型号共用同一上限表 |",
            "| Q-001 | 输出上限是否需要覆盖 X1S 型号 |",
        )
        self.assertIn("C6", codes(validate(text)))

    def test_c6_open_question_blocks_render(self):
        text = EXAMPLE.replace("| Q-003 | 就地显示是否允许使用触摸屏（成本影响） | §2 REQ-005 | waived |",
                               "| Q-003 | 就地显示是否允许使用触摸屏（成本影响） | §2 REQ-005 | open |")
        self.assertNotIn("C6", codes(validate(text)))
        self.assertIn("C6", codes(validate(text, require_closed=True)))

    def test_c7_missing_document_type(self):
        text = EXAMPLE.replace(
            "| traceability | 追踪矩阵 · 示例控制器 X1 | out/traceability.md |\n", "")
        self.assertIn("C7", codes(validate(text)))

    def test_c7_rejects_path_traversal(self):
        text = EXAMPLE.replace("out/requirements.md", "../requirements.md")
        self.assertIn("C7", codes(validate(text)))

    def test_c7_rejects_absolute_path(self):
        text = EXAMPLE.replace("out/requirements.md", "/tmp/requirements.md")
        self.assertIn("C7", codes(validate(text)))

    def test_c8_placeholder_is_warning_only(self):
        text = EXAMPLE + "\n<!-- TBD: 补充 Q-004 -->\n"
        issues = validate(text)
        self.assertIn("C8", codes(issues))
        self.assertIn("warn", levels(issues))
        self.assertNotIn("error", levels(issues))


if __name__ == "__main__":
    unittest.main()
