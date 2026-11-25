#!/usr/bin/env python3
"""Unit tests for parse_jira_id.py"""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import parse_jira_id


# --- Tests: parse_jira_id ---

class TestParseJiraId(unittest.TestCase):

    def test_raw_key_simple(self):
        result = parse_jira_id.parse_jira_id("CODE-1234")
        self.assertEqual(result["project"], "CODE")
        self.assertEqual(result["number"], 1234)
        self.assertEqual(result["full_id"], "CODE-1234")
        self.assertEqual(result["input_format"], "key")

    def test_raw_key_short_project(self):
        result = parse_jira_id.parse_jira_id("AB-1")
        self.assertEqual(result["project"], "AB")
        self.assertEqual(result["number"], 1)

    def test_raw_key_long_project(self):
        result = parse_jira_id.parse_jira_id("ENGINEERING-99999")
        self.assertEqual(result["project"], "ENGINEERING")
        self.assertEqual(result["number"], 99999)

    def test_raw_key_with_digits_in_project(self):
        result = parse_jira_id.parse_jira_id("AB2-456")
        self.assertEqual(result["project"], "AB2")
        self.assertEqual(result["number"], 456)

    def test_raw_key_with_whitespace(self):
        result = parse_jira_id.parse_jira_id("  CODE-99  ")
        self.assertEqual(result["full_id"], "CODE-99")

    def test_url_browse_format(self):
        result = parse_jira_id.parse_jira_id(
            "https://acme.atlassian.net/browse/CODE-5678"
        )
        self.assertEqual(result["project"], "CODE")
        self.assertEqual(result["number"], 5678)
        self.assertEqual(result["full_id"], "CODE-5678")
        self.assertEqual(result["input_format"], "url")

    def test_url_with_http(self):
        result = parse_jira_id.parse_jira_id(
            "http://acme.atlassian.net/browse/ENG-123"
        )
        self.assertEqual(result["project"], "ENG")
        self.assertEqual(result["number"], 123)
        self.assertEqual(result["input_format"], "url")

    def test_url_generates_canonical_url(self):
        # JIRA_BASE_URL (set in conftest) wins over the URL's own site
        result = parse_jira_id.parse_jira_id(
            "https://acme.atlassian.net/browse/CODE-1?focusedCommentId=9"
        )
        self.assertEqual(result["url"], "https://jira.example.com/browse/CODE-1")

    def test_url_without_base_keeps_its_site(self):
        with patch.dict(os.environ, {"JIRA_BASE_URL": ""}):
            result = parse_jira_id.parse_jira_id("https://acme.atlassian.net/browse/CODE-1")
        self.assertEqual(result["url"], "https://acme.atlassian.net/browse/CODE-1")

    def test_configured_host_url(self):
        result = parse_jira_id.parse_jira_id("https://jira.example.com/browse/OPS-7")
        self.assertEqual(result["full_id"], "OPS-7")
        self.assertEqual(result["input_format"], "url")

    def test_raw_key_generates_url(self):
        result = parse_jira_id.parse_jira_id("ENG-456")
        self.assertEqual(result["url"], "https://jira.example.com/browse/ENG-456")

    def test_raw_key_without_base_has_no_url(self):
        with patch.dict(os.environ, {"JIRA_BASE_URL": ""}):
            result = parse_jira_id.parse_jira_id("ENG-456")
        self.assertIsNone(result["url"])

    def test_invalid_empty(self):
        with self.assertRaises(ValueError) as ctx:
            parse_jira_id.parse_jira_id("")
        self.assertIn("Empty", str(ctx.exception))

    def test_invalid_whitespace_only(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("   ")

    def test_invalid_no_dash(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("CODE1234")

    def test_invalid_lowercase_project(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("code-123")

    def test_invalid_no_number(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("CODE-")

    def test_invalid_number_only(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("1234")

    def test_invalid_random_url(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("https://example.com/browse/CODE-123")

    def test_invalid_single_char_project(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("A-123")

    def test_invalid_project_starts_with_digit(self):
        with self.assertRaises(ValueError):
            parse_jira_id.parse_jira_id("1CODE-123")


# --- Tests: validate_jira_key ---

class TestValidateJiraKey(unittest.TestCase):

    def test_valid_key_no_warnings(self):
        warnings = parse_jira_id.validate_jira_key("CODE", 1234)
        self.assertEqual(warnings, [])

    def test_short_project_warns(self):
        # Single char would fail parse, but validate can be called independently
        warnings = parse_jira_id.validate_jira_key("A", 1)
        self.assertTrue(any("short" in w for w in warnings))

    def test_long_project_warns(self):
        warnings = parse_jira_id.validate_jira_key("VERYLONGPROJECT", 1)
        self.assertTrue(any("long" in w for w in warnings))

    def test_zero_number_warns(self):
        warnings = parse_jira_id.validate_jira_key("CODE", 0)
        self.assertTrue(any("positive" in w for w in warnings))

    def test_negative_number_warns(self):
        warnings = parse_jira_id.validate_jira_key("CODE", -5)
        self.assertTrue(any("positive" in w for w in warnings))

    def test_very_large_number_warns(self):
        warnings = parse_jira_id.validate_jira_key("CODE", 1000000)
        self.assertTrue(any("large" in w for w in warnings))

    def test_normal_range_no_warnings(self):
        warnings = parse_jira_id.validate_jira_key("ENG", 999)
        self.assertEqual(warnings, [])


# --- Tests: CLI ---

class TestCLI(unittest.TestCase):

    def test_basic_output(self):
        with patch("sys.argv", ["parse_jira_id.py", "--id", "CODE-123"]):
            with patch("builtins.print") as mock_print:
                parse_jira_id.main()

        output = mock_print.call_args[0][0]
        parsed = json.loads(output)
        self.assertEqual(parsed["project"], "CODE")
        self.assertEqual(parsed["number"], 123)
        self.assertEqual(parsed["full_id"], "CODE-123")

    def test_validate_flag(self):
        with patch("sys.argv", ["parse_jira_id.py", "--id", "CODE-123", "--validate"]):
            with patch("builtins.print") as mock_print:
                parse_jira_id.main()

        output = mock_print.call_args[0][0]
        parsed = json.loads(output)
        self.assertIn("warnings", parsed)
        self.assertEqual(parsed["warnings"], [])

    def test_invalid_id_exits(self):
        with patch("sys.argv", ["parse_jira_id.py", "--id", "invalid"]):
            with self.assertRaises(SystemExit) as ctx:
                parse_jira_id.main()
            self.assertEqual(ctx.exception.code, 1)

    def test_url_input(self):
        url = "https://acme.atlassian.net/browse/ENG-456"
        with patch("sys.argv", ["parse_jira_id.py", "--id", url]):
            with patch("builtins.print") as mock_print:
                parse_jira_id.main()

        output = mock_print.call_args[0][0]
        parsed = json.loads(output)
        self.assertEqual(parsed["project"], "ENG")
        self.assertEqual(parsed["number"], 456)
        self.assertEqual(parsed["input_format"], "url")


if __name__ == "__main__":
    unittest.main()
