#!/usr/bin/env python3
"""Unit tests for markdown_to_jira.py — full line coverage."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import markdown_to_jira as m


class TestEmpty(unittest.TestCase):

    def test_none_passes_through(self):
        self.assertIsNone(m.convert(None))

    def test_empty_string_passes_through(self):
        self.assertEqual(m.convert(""), "")


class TestHeadings(unittest.TestCase):

    def test_h1(self):
        self.assertEqual(m.convert("# Title"), "h1. Title")

    def test_h2(self):
        self.assertEqual(m.convert("## Section"), "h2. Section")

    def test_h6(self):
        self.assertEqual(m.convert("###### deep"), "h6. deep")

    def test_seven_hashes_is_not_heading(self):
        # Beyond h6, leave alone
        self.assertEqual(m.convert("####### too deep"), "####### too deep")

    def test_hash_inside_line_not_converted(self):
        self.assertEqual(m.convert("see PR #123 for details"), "see PR #123 for details")

    def test_hash_without_space_not_converted(self):
        self.assertEqual(m.convert("#tag"), "#tag")


class TestBullets(unittest.TestCase):

    def test_dash_bullet(self):
        self.assertEqual(m.convert("- item"), "* item")

    def test_plus_bullet(self):
        self.assertEqual(m.convert("+ item"), "* item")

    def test_existing_star_bullet_passes_through(self):
        # Already Jira format, no double conversion
        self.assertEqual(m.convert("* item"), "* item")

    def test_indented_bullet_preserves_indent(self):
        self.assertEqual(m.convert("    - nested"), "    * nested")

    def test_bullet_with_inline_code(self):
        self.assertEqual(m.convert("- use `foo`"), "* use {{foo}}")

    def test_bullet_with_bold(self):
        self.assertEqual(m.convert("- **bold** item"), "* *bold* item")

    def test_dash_in_middle_of_line_not_bullet(self):
        self.assertEqual(m.convert("a-b is - not bullet"), "a-b is - not bullet")


class TestNumbered(unittest.TestCase):

    def test_numbered_list(self):
        self.assertEqual(m.convert("1. first"), "# first")

    def test_numbered_two_digit(self):
        self.assertEqual(m.convert("42. answer"), "# answer")

    def test_numbered_indented(self):
        self.assertEqual(m.convert("  3. nested"), "  # nested")

    def test_numbered_with_inline(self):
        self.assertEqual(m.convert("1. see `code`"), "# see {{code}}")


class TestFencedCode(unittest.TestCase):

    def test_fenced_block_no_lang(self):
        src = "```\nhello\nworld\n```"
        self.assertEqual(m.convert(src), "{code}\nhello\nworld\n{code}")

    def test_fenced_block_with_lang(self):
        src = "```python\nx = 1\n```"
        self.assertEqual(m.convert(src), "{code:python}\nx = 1\n{code}")

    def test_fenced_preserves_content_verbatim(self):
        # Inside a fence, ## and - should NOT convert
        src = "```\n## not a heading\n- not a bullet\n```"
        expected = "{code}\n## not a heading\n- not a bullet\n{code}"
        self.assertEqual(m.convert(src), expected)

    def test_unclosed_fence_is_flushed(self):
        src = "```\nstill open"
        out = m.convert(src)
        self.assertIn("{code}", out)
        self.assertIn("still open", out)

    def test_unclosed_fence_with_lang(self):
        src = "```go\nfunc main() {}"
        out = m.convert(src)
        self.assertTrue(out.startswith("{code:go}"))
        self.assertTrue(out.endswith("{code}"))


class TestInline(unittest.TestCase):

    def test_inline_code(self):
        self.assertEqual(m.convert("use `foo` here"), "use {{foo}} here")

    def test_multiple_inline_code_segments(self):
        self.assertEqual(m.convert("`a` and `b`"), "{{a}} and {{b}}")

    def test_bold(self):
        self.assertEqual(m.convert("**important**"), "*important*")

    def test_link(self):
        self.assertEqual(
            m.convert("see [docs](https://example.com)"),
            "see [docs|https://example.com]",
        )

    def test_combined_inline(self):
        src = "**bold** with `code` and [link](http://x)"
        expected = "*bold* with {{code}} and [link|http://x]"
        self.assertEqual(m.convert(src), expected)


class TestPassthrough(unittest.TestCase):

    def test_plain_paragraph(self):
        self.assertEqual(m.convert("just a sentence"), "just a sentence")

    def test_blank_lines_preserved(self):
        self.assertEqual(m.convert("a\n\nb"), "a\n\nb")


class TestRealWorldExample(unittest.TestCase):

    def test_full_ticket_description(self):
        src = """## Context

Funnel work on PR #91032 (ADSREP-811).

## Scope

- Presentation API path only
- Per-rule design

## Definition of done

* Decision documented
* Tests added"""
        out = m.convert(src)
        self.assertIn("h2. Context", out)
        self.assertIn("h2. Scope", out)
        self.assertIn("PR #91032", out)  # not turned into a heading
        self.assertIn("* Presentation API path only", out)
        self.assertIn("* Per-rule design", out)
        # Existing star bullets stay as-is
        self.assertIn("* Decision documented", out)


class TestCli(unittest.TestCase):

    def test_cli_reads_stdin_writes_stdout(self):
        import io
        stdin = io.StringIO("## Hi")
        stdout = io.StringIO()
        m._cli(stdin, stdout)
        self.assertEqual(stdout.getvalue(), "h2. Hi")


if __name__ == "__main__":
    unittest.main()
