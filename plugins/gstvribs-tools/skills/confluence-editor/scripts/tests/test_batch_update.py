#!/usr/bin/env python3
"""Unit tests for batch_update.py"""

import argparse
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import batch_update
import confluence


def page(page_id="1", title="Page", version=3, body="<p>old text</p>"):
    return {"id": page_id, "title": title, "version": {"number": version},
            "space": {"key": "DOCS"}, "body": {"storage": {"value": body}}}


def ns(**kw):
    base = dict(pages=None, parent_id=None, ancestor_id=None, cql=None, find=None,
                replace=None, replacements_file=None, message=None, dry_run=False,
                delay=0, limit=200, no_fix_lists=False, verbose=False)
    base.update(kw)
    return argparse.Namespace(**base)


class TestLoadPairs(unittest.TestCase):

    def test_find_replace(self):
        self.assertEqual(batch_update.load_pairs(ns(find="a", replace="b")),
                         [{"find": "a", "replace": "b"}])

    def test_empty_replace_allowed(self):
        self.assertEqual(batch_update.load_pairs(ns(find="a", replace=""))[0]["replace"], "")

    def test_replacements_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump([{"find": "a", "replace": "b"}, {"find": "c"}], f)
        try:
            pairs = batch_update.load_pairs(ns(replacements_file=f.name))
        finally:
            os.unlink(f.name)
        self.assertEqual(pairs, [{"find": "a", "replace": "b"}, {"find": "c", "replace": ""}])

    def test_replacements_file_missing_find(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump([{"replace": "b"}], f)
        try:
            with self.assertRaises(ValueError):
                batch_update.load_pairs(ns(replacements_file=f.name))
        finally:
            os.unlink(f.name)

    def test_nothing_given(self):
        with self.assertRaises(ValueError):
            batch_update.load_pairs(ns())


class TestApplyPairs(unittest.TestCase):

    def test_sequential(self):
        body, total, counts = batch_update.apply_pairs(
            "a a b", [{"find": "a", "replace": "b"}, {"find": "b", "replace": "c"}])
        self.assertEqual(body, "c c c")
        self.assertEqual(counts, [2, 3])
        self.assertEqual(total, 5)

    def test_no_match(self):
        body, total, _ = batch_update.apply_pairs("xyz", [{"find": "a", "replace": "b"}])
        self.assertEqual((body, total), ("xyz", 0))


class TestResolveTargets(unittest.TestCase):

    def test_pages_list(self):
        targets = batch_update.resolve_targets(
            ns(pages="11, https://x.atlassian.net/wiki/spaces/D/pages/22/T"), "auth")
        self.assertEqual(targets, [("11", None), ("22", None)])

    @patch("confluence.list_child_pages", return_value=[{"id": "5", "title": "Child"}])
    def test_parent(self, mock_children):
        self.assertEqual(batch_update.resolve_targets(ns(parent_id="9"), "auth"), [("5", "Child")])
        mock_children.assert_called_once_with("9", "auth")

    @patch("confluence.search_cql", return_value=([{"id": "7", "title": "Desc"}], 1))
    def test_ancestor_builds_cql(self, mock_search):
        self.assertEqual(batch_update.resolve_targets(ns(ancestor_id="9", limit=50), "auth"),
                         [("7", "Desc")])
        mock_search.assert_called_once_with("ancestor = 9 AND type = page", "auth", limit=50)

    @patch("confluence.search_cql", return_value=([], 0))
    def test_raw_cql(self, mock_search):
        batch_update.resolve_targets(ns(cql="space = DOCS"), "auth")
        self.assertEqual(mock_search.call_args[0][0], "space = DOCS")


class TestProcessPage(unittest.TestCase):

    PAIRS = [{"find": "old", "replace": "new"}]

    @patch("confluence.put_content")
    @patch("confluence.fetch_content", return_value=page())
    def test_writes_once(self, _, mock_put):
        status, title, n = batch_update.process_page("1", self.PAIRS, "auth", "msg")
        self.assertEqual((status, title, n), ("OK", "Page", 1))
        mock_put.assert_called_once()
        args, kwargs = mock_put.call_args
        self.assertEqual(args[:5], ("1", "Page", "<p>new text</p>", 3, "msg"))
        self.assertEqual(kwargs["space_key"], "DOCS")

    @patch("confluence.put_content")
    @patch("confluence.fetch_content", return_value=page(body="<p>nothing</p>"))
    def test_skip_when_no_match(self, _, mock_put):
        self.assertEqual(batch_update.process_page("1", self.PAIRS, "auth", "m")[0], "SKIP")
        mock_put.assert_not_called()

    @patch("confluence.put_content")
    @patch("confluence.fetch_content", return_value=page())
    def test_dry_run_does_not_write(self, _, mock_put):
        with patch("sys.stdout"):
            status, _, _ = batch_update.process_page("1", self.PAIRS, "auth", "m",
                                                     dry_run=True, verbose=True)
        self.assertEqual(status, "DRY")
        mock_put.assert_not_called()


class TestWithRetry(unittest.TestCase):

    @patch("batch_update.time.sleep")
    def test_retries_on_429(self, mock_sleep):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise confluence.ConfluenceError("HTTP 429", status=429)
            return "ok"

        with patch("sys.stderr"):
            self.assertEqual(batch_update.with_retry(flaky, retry_delay=1), "ok")
        self.assertEqual(len(calls), 3)
        self.assertEqual([c[0][0] for c in mock_sleep.call_args_list], [1, 2])

    def test_other_errors_raise_immediately(self):
        def boom():
            raise confluence.ConfluenceError("HTTP 403", status=403)
        with self.assertRaises(confluence.ConfluenceError):
            batch_update.with_retry(boom)

    @patch("batch_update.time.sleep")
    def test_gives_up_after_max_retries(self, _):
        def always_429():
            raise confluence.ConfluenceError("HTTP 429", status=429)
        with patch("sys.stderr"), self.assertRaises(confluence.ConfluenceError):
            batch_update.with_retry(always_429, max_retries=2)


class TestRun(unittest.TestCase):

    @patch("batch_update.process_page")
    @patch("batch_update.resolve_targets", return_value=[("1", "A"), ("2", "B"), ("3", "C")])
    def test_summary_and_error_exit(self, _, mock_process):
        mock_process.side_effect = [
            ("OK", "A", 2),
            ("SKIP", "B", 0),
            confluence.ConfluenceError("HTTP 403: nope", status=403),
        ]
        with patch("builtins.print") as mock_print, self.assertRaises(SystemExit) as ctx:
            batch_update.run(ns(pages="1,2,3", find="x", replace="y"))
        self.assertEqual(ctx.exception.code, 1)
        output = "\n".join(str(c[0][0]) for c in mock_print.call_args_list if c[0])
        self.assertIn("1 changed, 1 skipped, 1 errors", output)

    @patch("batch_update.process_page", return_value=("DRY", "A", 1))
    @patch("batch_update.resolve_targets", return_value=[("1", "A")])
    def test_dry_run_summary(self, _, __):
        with patch("builtins.print") as mock_print:
            batch_update.run(ns(pages="1", find="x", replace="y", dry_run=True))
        output = "\n".join(str(c[0][0]) for c in mock_print.call_args_list if c[0])
        self.assertIn("1 would change", output)

    def test_missing_pairs_exits(self):
        with patch("builtins.print"), self.assertRaises(SystemExit):
            batch_update.run(ns(pages="1"))


if __name__ == "__main__":
    unittest.main()
