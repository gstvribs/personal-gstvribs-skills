#!/usr/bin/env python3
"""Coverage-fill tests for confluence.py CLI commands and main dispatch."""

import argparse
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confluence


def _ns(**kw):
    return argparse.Namespace(**kw)


PAGE_DATA = {
    "id": "123",
    "title": "Test",
    "version": {"number": 4},
    "body": {"storage": {"value": "<p>hello world hello again</p>"}},
}


class TestCmdMove(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_move_pipeline(self, _tok, mock_api):
        mock_api.side_effect = [
            {"title": "T", "version": {"number": 3}},  # current
            {"title": "T", "version": {"number": 4}},  # PUT result
            {"ancestors": [{"id": "999", "title": "P"}]},  # verify
        ]
        args = _ns(page="123", parent="999")
        buf = io.StringIO()
        with redirect_stdout(buf):
            confluence.cmd_move(args)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["status"], "moved")
        self.assertEqual(out["new_parent"], "999")
        self.assertEqual(len(out["ancestors"]), 1)


class TestCmdCreate(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_create_with_inline_body(self, _tok, mock_api):
        mock_api.return_value = {"id": "555", "title": "X"}
        args = _ns(title="X", space="DEV", parent_id=None,
                   body_file=None, body="<p>hi</p>", no_fix_lists=True)
        buf = io.StringIO()
        with redirect_stdout(buf):
            confluence.cmd_create(args)
        self.assertIn("created", buf.getvalue())

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_create_with_body_file(self, _tok, mock_api):
        mock_api.return_value = {"id": "1", "title": "T"}
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
            f.write("<p>from file</p>")
            path = f.name
        try:
            args = _ns(title="T", space="DEV", parent_id=None,
                       body_file=path, body=None, no_fix_lists=True)
            with redirect_stdout(io.StringIO()):
                confluence.cmd_create(args)
            payload = mock_api.call_args[0][3]
            self.assertIn("from file", payload["body"]["storage"]["value"])
        finally:
            os.unlink(path)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_create_with_default_body(self, _tok, mock_api):
        mock_api.return_value = {"id": "1", "title": "T"}
        args = _ns(title="T", space="DEV", parent_id=None,
                   body_file=None, body=None, no_fix_lists=True)
        with redirect_stdout(io.StringIO()):
            confluence.cmd_create(args)
        payload = mock_api.call_args[0][3]
        self.assertIn("created via confluence-editor", payload["body"]["storage"]["value"])

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_create_with_parent_and_fix_lists(self, _tok, mock_api):
        mock_api.return_value = {"id": "1", "title": "T"}
        args = _ns(title="T", space="DEV", parent_id="999",
                   body_file=None, body="<ol><li>a</li></ol>", no_fix_lists=False)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            confluence.cmd_create(args)
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["ancestors"], [{"id": "999"}])


class TestCmdSearch(unittest.TestCase):

    @patch("confluence.api_request", return_value=PAGE_DATA)
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_text_finds_matches(self, _tok, _api):
        args = _ns(page="123", pattern="hello", regex=False, context=10, raw=False)
        buf, err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf), redirect_stderr(err):
            confluence.cmd_search(args)
        self.assertIn("Match 1", buf.getvalue())
        self.assertIn("Match 2", buf.getvalue())
        self.assertIn("Matches: 2", err.getvalue())

    @patch("confluence.api_request", return_value=PAGE_DATA)
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_regex_valid(self, _tok, _api):
        args = _ns(page="123", pattern="hel+o", regex=True, context=5, raw=False)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            confluence.cmd_search(args)

    @patch("confluence.api_request", return_value=PAGE_DATA)
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_invalid_regex_exits(self, _tok, _api):
        args = _ns(page="123", pattern="(", regex=True, context=5, raw=False)
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                confluence.cmd_search(args)

    @patch("confluence.api_request", return_value=PAGE_DATA)
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_raw_output(self, _tok, _api):
        args = _ns(page="123", pattern="hello", regex=False, context=5, raw=True)
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            confluence.cmd_search(args)
        # raw uses repr() => quoted strings
        self.assertIn("'", buf.getvalue())

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_no_matches_diagnostics(self, _tok, mock_api):
        mock_api.return_value = {
            **PAGE_DATA,
            "body": {"storage": {"value": "alpha beta gamma"}},
        }
        args = _ns(page="123", pattern="alpha mismatch tail", regex=False, context=20, raw=False)
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            confluence.cmd_search(args)
        self.assertIn("No matches found", err.getvalue())


class TestCmdChildren(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_children_returns_list(self, _tok, mock_api):
        mock_api.return_value = {"results": [
            {"id": "1", "title": "A", "version": {"number": 2}},
            {"id": "2", "title": "B", "version": {"number": 1}},
        ]}
        args = _ns(page="123", limit=50)
        buf = io.StringIO()
        with redirect_stdout(buf):
            confluence.cmd_children(args)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["children"][0]["title"], "A")

    @patch("confluence.api_request", return_value={"results": []})
    @patch("confluence.get_auth_header", return_value="tok")
    def test_children_default_limit(self, _tok, mock_api):
        args = _ns(page="123", limit=None)
        with redirect_stdout(io.StringIO()):
            confluence.cmd_children(args)
        # limit=100 in the URL
        self.assertIn("limit=100", mock_api.call_args[0][1])


class TestCmdSearchCQL(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_cql_title(self, _tok, mock_api):
        mock_api.return_value = {"results": [
            {"id": "1", "title": "A", "type": "page"},
        ], "totalSize": 1}
        args = _ns(title="My Page", text=None, space=None,
                   parent_id=None, cql=None, limit=10)
        buf = io.StringIO()
        with redirect_stdout(buf):
            confluence.cmd_search_cql(args)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["count"], 1)
        self.assertIn('title="My Page"', out["cql"])

    @patch("confluence.api_request", return_value={"results": []})
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_cql_combined_filters(self, _tok, mock_api):
        args = _ns(title='He said "hi"', text='quote"d',
                   space="DEV", parent_id="999", cql=None, limit=5)
        with redirect_stdout(io.StringIO()):
            confluence.cmd_search_cql(args)
        path = mock_api.call_args[0][1]
        self.assertIn("limit=5", path)

    @patch("confluence.api_request", return_value={"results": []})
    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_cql_raw_overrides(self, _tok, mock_api):
        args = _ns(title="x", text=None, space=None,
                   parent_id=None, cql="type=page AND label=foo", limit=10)
        buf = io.StringIO()
        with redirect_stdout(buf):
            confluence.cmd_search_cql(args)
        out = json.loads(buf.getvalue())
        # Raw CQL replaces all other parts
        self.assertEqual(out["cql"], "type=page AND label=foo")

    @patch("confluence.get_auth_header", return_value="tok")
    def test_search_cql_no_filters_exits(self, _tok):
        args = _ns(title=None, text=None, space=None,
                   parent_id=None, cql=None, limit=10)
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                confluence.cmd_search_cql(args)


class TestCmdUploadImage(unittest.TestCase):

    @patch("confluence.upload_attachment", return_value=("img.png", "https://x/img.png"))
    @patch("confluence.get_auth_header", return_value="tok")
    def test_upload_local_file(self, _tok, mock_up):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG")
            path = f.name
        try:
            args = _ns(page="123", file=path, url=None, filename=None, width=200)
            buf = io.StringIO()
            with redirect_stdout(buf):
                confluence.cmd_upload_image(args)
            out = json.loads(buf.getvalue())
            self.assertEqual(out["status"], "uploaded")
            self.assertIn("ac:width=\"200\"", out["storage_format"])
        finally:
            os.unlink(path)

    @patch("confluence.upload_attachment", return_value=("dl.png", "u"))
    @patch("confluence.download_url_to_temp")
    @patch("confluence.get_auth_header", return_value="tok")
    def test_upload_via_url(self, _tok, mock_dl, _up):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            path = f.name
        mock_dl.return_value = (path, "dl.png")
        try:
            args = _ns(page="123", file=None, url="http://x/y.png",
                       filename=None, width=None)
            with redirect_stdout(io.StringIO()):
                confluence.cmd_upload_image(args)
        finally:
            if os.path.exists(path):
                os.unlink(path)

    @patch("confluence.get_auth_header", return_value="tok")
    def test_upload_no_source_exits(self, _tok):
        args = _ns(page="123", file=None, url=None, filename=None, width=None)
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                confluence.cmd_upload_image(args)


class TestMain(unittest.TestCase):

    @patch("confluence.cmd_get")
    def test_main_dispatch_get(self, mock_cmd):
        with patch("sys.argv", ["confluence", "get", "12345"]):
            confluence.main()
        mock_cmd.assert_called_once()

    @patch("confluence.cmd_search_cql")
    def test_main_dispatch_search_cql(self, mock_cmd):
        with patch("sys.argv", ["confluence", "search-cql", "--title", "X"]):
            confluence.main()
        mock_cmd.assert_called_once()

    def test_main_no_command_errors(self):
        with patch("sys.argv", ["confluence"]):
            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    confluence.main()


if __name__ == "__main__":
    unittest.main()
