#!/usr/bin/env python3
"""Unit tests for confluence.py"""

import base64
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import confluence


# --- Fixtures ---

def make_page(page_id="123", title="Test Page", version=5, space="DEV", body="<p>Hello</p>"):
    return {
        "id": page_id,
        "title": title,
        "version": {"number": version},
        "space": {"key": space},
        "body": {"storage": {"value": body}},
    }


def mock_urlopen_response(data):
    resp = MagicMock()
    resp.read.return_value = json.dumps(data).encode()
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


def mock_stream_response(payload):
    """A urlopen() context manager whose body is read in chunks (for copyfileobj)."""
    stream = io.BytesIO(payload)
    resp = MagicMock()
    resp.read.side_effect = stream.read
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


# --- Tests ---

class TestAuth(unittest.TestCase):

    def test_cloud_basic_auth(self):
        expected = "Basic " + base64.b64encode(b"me@example.com:test-token").decode()
        self.assertEqual(confluence.get_auth_header(), expected)

    def test_pat_bearer_when_no_email_token(self):
        env = {"CONFLUENCE_PAT": "pat123"}
        with patch.dict(os.environ, env):
            os.environ.pop("CONFLUENCE_EMAIL")
            self.assertEqual(confluence.get_auth_header(), "Bearer pat123")

    def test_basic_auth_wins_over_pat(self):
        with patch.dict(os.environ, {"CONFLUENCE_PAT": "pat123"}):
            self.assertTrue(confluence.get_auth_header().startswith("Basic "))

    def test_missing_credentials_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(confluence.ConfluenceError):
                confluence.get_auth_header()


class TestBaseUrl(unittest.TestCase):

    def test_strips_trailing_slash(self):
        with patch.dict(os.environ, {"CONFLUENCE_BASE_URL": "https://x.atlassian.net/wiki/"}):
            self.assertEqual(confluence.base_url(), "https://x.atlassian.net/wiki")

    def test_missing_raises(self):
        with patch.dict(os.environ, {"CONFLUENCE_BASE_URL": ""}):
            with self.assertRaises(confluence.ConfluenceError):
                confluence.base_url()


class TestPageUrl(unittest.TestCase):

    def test_prefers_webui_link(self):
        doc = {"_links": {"webui": "/spaces/DOCS/pages/1/T"}}
        self.assertEqual(confluence.page_url("1", doc),
                         "https://example.atlassian.net/wiki/spaces/DOCS/pages/1/T")

    def test_falls_back_to_viewpage(self):
        self.assertEqual(confluence.page_url("7"),
                         "https://example.atlassian.net/wiki/pages/viewpage.action?pageId=7")


class TestExtractPageId(unittest.TestCase):

    cases = [
        ("raw id", "123456789", "123456789"),
        ("view url", "https://example.atlassian.net/wiki/pages/viewpage.action?pageId=999", "999"),
        ("edit url", "https://example.atlassian.net/wiki/pages/editpage.action?pageId=42", "42"),
        ("path url", "https://example.atlassian.net/wiki/spaces/X/pages/555/Title", "555"),
        ("url with params", "https://x.com/pages/viewpage.action?pageId=1&foo=bar", "1"),
        ("whitespace", "  123  ", "123"),
    ]

    def test_all_cases(self):
        for name, input_val, expected in self.cases:
            with self.subTest(name=name):
                self.assertEqual(confluence.extract_page_id(input_val), expected)


class TestApiRequest(unittest.TestCase):

    @patch("confluence.urllib.request.urlopen")
    def test_get_request_sets_headers(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({"id": "1"})
        result = confluence.api_request("GET", "/rest/api/content/1", "Basic abc")
        self.assertEqual(result["id"], "1")
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.get_header("Authorization"), "Basic abc")
        self.assertEqual(req.full_url, "https://example.atlassian.net/wiki/rest/api/content/1")

    @patch("confluence.urllib.request.urlopen")
    def test_put_sends_json_body(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({"ok": True})
        data = {"title": "T"}
        confluence.api_request("PUT", "/path", "tok", data)
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.method, "PUT")
        self.assertEqual(json.loads(req.data), data)

    @patch("confluence.urllib.request.urlopen")
    def test_http_error_raises_with_status(self, mock_urlopen):
        mock_urlopen.side_effect = HTTPError(
            "u", 403, "Forbidden", {}, io.BytesIO(b'{"message": "Not permitted"}'))
        with self.assertRaises(confluence.ConfluenceError) as ctx:
            confluence.api_request("GET", "/p", "t")
        self.assertEqual(ctx.exception.status, 403)
        self.assertIn("Not permitted", str(ctx.exception))

    @patch("confluence.urllib.request.urlopen")
    def test_empty_response_returns_empty_dict(self, mock_urlopen):
        resp = mock_urlopen_response({})
        resp.read.return_value = b""
        mock_urlopen.return_value = resp
        self.assertEqual(confluence.api_request("DELETE", "/p", "t"), {})


class TestMainErrorHandling(unittest.TestCase):

    @patch("confluence.api_request", side_effect=confluence.ConfluenceError("HTTP 404: gone", status=404))
    def test_confluence_error_exits_1(self, _):
        with patch("sys.argv", ["confluence", "get", "1"]), patch("builtins.print"):
            with self.assertRaises(SystemExit) as ctx:
                confluence.main()
        self.assertEqual(ctx.exception.code, 1)



class TestCmdGet(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_info_format_includes_metadata(self, _, mock_api):
        mock_api.return_value = make_page()
        args = MagicMock(page="123", format="info", ancestors=False, body_only=False)
        with patch("builtins.print") as mock_print:
            confluence.cmd_get(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["id"], "123")
        self.assertEqual(out["title"], "Test Page")
        self.assertEqual(out["version"], 5)
        self.assertIn("body_storage", out)
        self.assertNotIn("body", out)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_storage_format_returns_raw_body(self, _, mock_api):
        mock_api.return_value = make_page(body="<h1>Raw</h1>")
        args = MagicMock(page="123", format="storage", ancestors=False, body_only=False)
        with patch("builtins.print") as mock_print:
            confluence.cmd_get(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["body"], "<h1>Raw</h1>")


class TestCmdUpdate(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_find_replace_succeeds(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body="<p>old text</p>", version=3),
            {"title": "Test Page", "version": {"number": 4}},
        ]
        args = MagicMock(page="123", find="old text", replace="new text", body_file=None, message="m", title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
        with patch("builtins.print") as mock_print:
            confluence.cmd_update(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "success")
        self.assertEqual(out["version"], 4)
        payload = mock_api.call_args_list[1][0][3]
        self.assertIn("new text", payload["body"]["storage"]["value"])
        self.assertEqual(payload["version"]["number"], 4)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_find_not_found_exits(self, _, mock_api):
        mock_api.return_value = make_page(body="<p>content</p>")
        args = MagicMock(page="123", find="missing", replace="x", body_file=None, message=None, title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
        with self.assertRaises(SystemExit):
            confluence.cmd_update(args)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_no_changes_exits_zero(self, _, mock_api):
        mock_api.return_value = make_page(body="<p>same</p>")
        args = MagicMock(page="123", find="same", replace="same", body_file=None, message=None, title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
        with self.assertRaises(SystemExit) as ctx:
            confluence.cmd_update(args)
        self.assertEqual(ctx.exception.code, 0)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_body_file_update(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body="<p>old</p>", version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as f:
            f.write("<p>from file</p>")
            tmp = f.name
        try:
            args = MagicMock(page="123", body_file=tmp, find=None, replace=None, message=None, title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
            with patch("builtins.print"):
                confluence.cmd_update(args)
            payload = mock_api.call_args_list[1][0][3]
            self.assertEqual(payload["body"]["storage"]["value"], "<p>from file</p>")
        finally:
            os.unlink(tmp)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_no_edit_args_exits(self, _, mock_api):
        mock_api.return_value = make_page()
        args = MagicMock(page="123", body_file=None, find=None, replace=None, message=None, title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
        with self.assertRaises(SystemExit):
            confluence.cmd_update(args)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_default_version_message(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body="<p>x</p>", version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        args = MagicMock(page="123", find="x", replace="y", body_file=None, message=None, title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
        with patch("builtins.print"):
            confluence.cmd_update(args)
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["version"]["message"], "Updated via confluence-editor skill")


class TestCmdUpdateTitle(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_title_rename_with_body_change(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body="<p>old</p>", version=2, title="Old Title"),
            {"title": "New Title", "version": {"number": 3}},
        ]
        args = MagicMock(page="123", find="old", replace="new", body_file=None,
                         message="rename", title="New Title", dry_run=False, no_fix_lists=True, replacements_file=None)
        with patch("builtins.print") as mock_print:
            confluence.cmd_update(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "success")
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["title"], "New Title")
        self.assertIn("new", payload["body"]["storage"]["value"])

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_title_only_change_proceeds(self, _, mock_api):
        """Title change with same body should still update (not exit 0)."""
        mock_api.side_effect = [
            make_page(body="<p>same</p>", version=1, title="Old"),
            {"title": "New", "version": {"number": 2}},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as f:
            f.write("<p>same</p>")
            tmp = f.name
        try:
            args = MagicMock(page="123", body_file=tmp, find=None, replace=None,
                             message="rename only", title="New", dry_run=False, no_fix_lists=True, replacements_file=None)
            with patch("builtins.print") as mock_print:
                confluence.cmd_update(args)
                out = json.loads(mock_print.call_args[0][0])
            self.assertEqual(out["status"], "success")
            payload = mock_api.call_args_list[1][0][3]
            self.assertEqual(payload["title"], "New")
        finally:
            os.unlink(tmp)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_no_title_uses_current(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body="<p>old</p>", version=1, title="Keep This"),
            {"title": "Keep This", "version": {"number": 2}},
        ]
        args = MagicMock(page="123", find="old", replace="new", body_file=None,
                         message="m", title=None, dry_run=False, no_fix_lists=True, replacements_file=None)
        with patch("builtins.print"):
            confluence.cmd_update(args)
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["title"], "Keep This")


class TestCmdCreate(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_create_with_parent(self, _, mock_api):
        mock_api.return_value = {"id": "999", "title": "New"}
        args = MagicMock(title="New", space="DEV", parent_id="100", body="<p>Hi</p>", body_file=None)
        with patch("builtins.print") as mock_print:
            confluence.cmd_create(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "created")
        self.assertEqual(out["id"], "999")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["ancestors"][0]["id"], "100")
        self.assertEqual(payload["body"]["storage"]["value"], "<p>Hi</p>")

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_create_without_parent(self, _, mock_api):
        mock_api.return_value = {"id": "888", "title": "Root"}
        args = MagicMock(title="Root", space="DEV", parent_id=None, body=None, body_file=None)
        with patch("builtins.print"):
            confluence.cmd_create(args)
        payload = mock_api.call_args[0][3]
        self.assertNotIn("ancestors", payload)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_create_from_file(self, _, mock_api):
        mock_api.return_value = {"id": "777", "title": "F"}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as f:
            f.write("<h1>File</h1>")
            tmp = f.name
        try:
            args = MagicMock(title="F", space="DEV", parent_id=None, body=None, body_file=tmp)
            with patch("builtins.print"):
                confluence.cmd_create(args)
            payload = mock_api.call_args[0][3]
            self.assertEqual(payload["body"]["storage"]["value"], "<h1>File</h1>")
        finally:
            os.unlink(tmp)


class TestFixBrokenLists(unittest.TestCase):

    def test_merges_ol_split_by_code_macro(self):
        html = (
            '<ol>\n<li>Step one</li>\n<li>Step two</li>\n<li>Paste scopes:</li>\n</ol>\n'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="abc">'
            '<ac:plain-text-body><![CDATA[some code]]></ac:plain-text-body>'
            '</ac:structured-macro>\n'
            '<ol>\n<li>Click authorize</li>\n<li>Sign in</li>\n</ol>'
        )
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 1)
        # Should be a single <ol> now
        self.assertEqual(fixed.count('<ol>'), 1)
        self.assertEqual(fixed.count('</ol>'), 1)
        # Macro should be embedded before </li> of the last item before break
        self.assertIn('Paste scopes:', fixed)
        self.assertIn('</ac:structured-macro></li>', fixed)
        # All items present
        self.assertIn('Step one', fixed)
        self.assertIn('Click authorize', fixed)
        self.assertIn('Sign in', fixed)

    def test_merges_multiple_breaks(self):
        html = (
            '<ol>\n<li>A</li>\n<li>B:</li>\n</ol>\n'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="1">'
            '<ac:plain-text-body><![CDATA[code1]]></ac:plain-text-body>'
            '</ac:structured-macro>\n'
            '<ol>\n<li>C</li>\n<li>D:</li>\n</ol>\n'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="2">'
            '<ac:plain-text-body><![CDATA[code2]]></ac:plain-text-body>'
            '</ac:structured-macro>\n'
            '<ol>\n<li>E</li>\n</ol>'
        )
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 2)
        self.assertEqual(fixed.count('<ol>'), 1)
        self.assertEqual(fixed.count('</ol>'), 1)

    def test_no_change_when_no_breaks(self):
        html = '<ol>\n<li>A</li>\n<li>B</li>\n</ol>\n<p>Text</p>'
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 0)
        self.assertEqual(fixed, html)

    def test_preserves_existing_p_tags(self):
        html = (
            '<ol>\n<li><p>Already wrapped</p></li>\n</ol>\n'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="x">'
            '<ac:plain-text-body><![CDATA[code]]></ac:plain-text-body>'
            '</ac:structured-macro>\n'
            '<ol>\n<li>Next item</li>\n</ol>'
        )
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 1)
        self.assertIn('<p>Already wrapped</p>', fixed)
        self.assertEqual(fixed.count('<ol>'), 1)

    def test_handles_inline_formatting_in_li(self):
        html = (
            '<ol>\n<li>Text with <strong>bold</strong>:</li>\n</ol>\n'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="y">'
            '<ac:plain-text-body><![CDATA[code]]></ac:plain-text-body>'
            '</ac:structured-macro>\n'
            '<ol>\n<li>Next</li>\n</ol>'
        )
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 1)
        self.assertIn('Text with <strong>bold</strong>:', fixed)
        self.assertEqual(fixed.count('<ol>'), 1)

    def test_does_not_merge_separate_lists(self):
        """Two separate <ol> tags with a <p> between them should NOT merge."""
        html = '<ol>\n<li>A</li>\n</ol>\n<p>Some text</p>\n<ol>\n<li>B</li>\n</ol>'
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 0)
        self.assertEqual(fixed, html)

    def test_handles_panel_macro_between_lists(self):
        html = (
            '<ol>\n<li>Step one</li>\n</ol>\n'
            '<ac:structured-macro ac:name="note" ac:schema-version="1" ac:macro-id="n1">'
            '<ac:rich-text-body><p>A note</p></ac:rich-text-body>'
            '</ac:structured-macro>\n'
            '<ol>\n<li>Step two</li>\n</ol>'
        )
        fixed, count = confluence.fix_broken_lists(html)
        self.assertEqual(count, 1)
        self.assertEqual(fixed.count('<ol>'), 1)


class TestCmdUpdateFixLists(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_auto_fixes_broken_lists_on_update(self, _, mock_api):
        broken_body = (
            '<ol><li>A</li><li>B:</li></ol>'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="z">'
            '<ac:plain-text-body><![CDATA[x]]></ac:plain-text-body></ac:structured-macro>'
            '<ol><li>C</li></ol>'
        )
        mock_api.side_effect = [
            make_page(body="<p>old</p>", version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as f:
            f.write(broken_body)
            tmp = f.name
        try:
            args = MagicMock(page="123", body_file=tmp, find=None, replace=None,
                             message="m", no_fix_lists=False, title=None, dry_run=False, replacements_file=None)
            with patch("builtins.print"):
                confluence.cmd_update(args)
            payload = mock_api.call_args_list[1][0][3]
            submitted = payload["body"]["storage"]["value"]
            self.assertEqual(submitted.count('<ol>'), 1)
        finally:
            os.unlink(tmp)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_no_fix_lists_flag_skips_fix(self, _, mock_api):
        broken_body = (
            '<ol><li>A</li></ol>'
            '<ac:structured-macro ac:name="code" ac:schema-version="1" ac:macro-id="z">'
            '<ac:plain-text-body><![CDATA[x]]></ac:plain-text-body></ac:structured-macro>'
            '<ol><li>B</li></ol>'
        )
        mock_api.side_effect = [
            make_page(body="<p>old</p>", version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as f:
            f.write(broken_body)
            tmp = f.name
        try:
            args = MagicMock(page="123", body_file=tmp, find=None, replace=None,
                             message="m", no_fix_lists=True, title=None, dry_run=False, replacements_file=None)
            with patch("builtins.print"):
                confluence.cmd_update(args)
            payload = mock_api.call_args_list[1][0][3]
            submitted = payload["body"]["storage"]["value"]
            # Should still have two <ol> tags since fix is disabled
            self.assertEqual(submitted.count('<ol>'), 2)
        finally:
            os.unlink(tmp)


class TestUploadAttachment(unittest.TestCase):

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".png")
        with os.fdopen(fd, "wb") as f:
            f.write(b"\x89PNGdata")

    def tearDown(self):
        os.unlink(self.path)

    @patch("confluence.urllib.request.urlopen")
    def test_upload_returns_filename_and_url(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({
            "results": [{
                "title": "screenshot.png",
                "_links": {"download": "/download/attachments/123/screenshot.png"},
            }]
        })
        name, url = confluence.upload_attachment("123", self.path, "Basic abc", filename="screenshot.png")
        self.assertEqual(name, "screenshot.png")
        self.assertEqual(url, "https://example.atlassian.net/wiki/download/attachments/123/screenshot.png")
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.method, "PUT")
        self.assertTrue(req.full_url.endswith("/rest/api/content/123/child/attachment"))
        self.assertEqual(req.get_header("X-atlassian-token"), "nocheck")
        self.assertEqual(req.get_header("Authorization"), "Basic abc")
        self.assertIn(b'filename="screenshot.png"', req.data)
        self.assertIn(b"\x89PNGdata", req.data)
        self.assertIn(b"Content-Type: image/png", req.data)

    @patch("confluence.urllib.request.urlopen")
    def test_upload_defaults_to_basename(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({
            "results": [{"title": os.path.basename(self.path), "_links": {"download": "/dl"}}]
        })
        confluence.upload_attachment("123", self.path, "tok")
        req = mock_urlopen.call_args[0][0]
        self.assertIn(f'filename="{os.path.basename(self.path)}"'.encode(), req.data)

    @patch("confluence.urllib.request.urlopen")
    def test_upload_single_result_format(self, mock_urlopen):
        """Confluence sometimes returns the attachment directly instead of in results[]."""
        mock_urlopen.return_value = mock_urlopen_response({
            "id": "att456", "title": "img.jpg",
            "_links": {"download": "/dl/img.jpg"},
        })
        name, url = confluence.upload_attachment("1", self.path, "tok")
        self.assertEqual(name, "img.jpg")

    @patch("confluence.urllib.request.urlopen")
    def test_upload_http_error_raises(self, mock_urlopen):
        mock_urlopen.side_effect = HTTPError("u", 413, "Too Large", {}, io.BytesIO(b"{}"))
        with self.assertRaises(confluence.ConfluenceError):
            confluence.upload_attachment("1", self.path, "tok")

    @patch("confluence.urllib.request.urlopen")
    def test_upload_unexpected_response_raises(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({"results": []})
        with self.assertRaises(confluence.ConfluenceError):
            confluence.upload_attachment("1", self.path, "tok")


class TestDownloadUrlToTemp(unittest.TestCase):

    def _resp(self, payload=b"imagebytes"):
        return mock_stream_response(payload)

    @patch("confluence.urllib.request.urlopen")
    def test_downloads_to_temp_file(self, mock_urlopen):
        mock_urlopen.return_value = self._resp()
        tmp_path, filename = confluence.download_url_to_temp("https://example.com/diagram.png")
        try:
            self.assertEqual(filename, "diagram.png")
            self.assertTrue(tmp_path.endswith(".png"))
            with open(tmp_path, "rb") as f:
                self.assertEqual(f.read(), b"imagebytes")
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    @patch("confluence.urllib.request.urlopen")
    def test_adds_extension_when_missing(self, mock_urlopen):
        mock_urlopen.return_value = self._resp()
        tmp_path, filename = confluence.download_url_to_temp("https://example.com/noext")
        try:
            self.assertEqual(filename, "noext.png")
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    @patch("confluence.urllib.request.urlopen")
    def test_strips_query_params(self, mock_urlopen):
        mock_urlopen.return_value = self._resp()
        tmp_path, filename = confluence.download_url_to_temp("https://example.com/photo.jpg?w=800")
        try:
            self.assertEqual(filename, "photo.jpg")
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    @patch("confluence.urllib.request.urlopen", side_effect=URLError("refused"))
    def test_download_failure_exits(self, _):
        with self.assertRaises(SystemExit):
            confluence.download_url_to_temp("https://example.com/bad.png")

    @patch("confluence.urllib.request.urlopen")
    def test_empty_download_exits(self, mock_urlopen):
        mock_urlopen.return_value = self._resp(b"")
        with self.assertRaises(SystemExit):
            confluence.download_url_to_temp("https://example.com/empty.png")



class TestCmdGetAncestors(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_get_with_ancestors_includes_hierarchy(self, _, mock_api):
        page_data = make_page()
        page_data["ancestors"] = [
            {"id": "100", "title": "Parent"},
            {"id": "101", "title": "Grandparent"},
        ]
        mock_api.return_value = page_data
        args = MagicMock(page="123", format="info", ancestors=True, body_only=False)
        with patch("builtins.print") as mock_print:
            confluence.cmd_get(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertIn("ancestors", out)
        self.assertEqual(len(out["ancestors"]), 2)
        self.assertEqual(out["ancestors"][0]["id"], "100")
        self.assertEqual(out["ancestors"][0]["title"], "Parent")

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_get_without_ancestors_flag_excludes(self, _, mock_api):
        mock_api.return_value = make_page()
        args = MagicMock(page="123", format="info", ancestors=False, body_only=False)
        with patch("builtins.print") as mock_print:
            confluence.cmd_get(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertNotIn("ancestors", out)


class TestCmdMove(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_move_page_succeeds(self, _, mock_api):
        # First call: get current version
        # Second call: PUT move
        # Third call: verify with ancestors
        mock_api.side_effect = [
            make_page(version=3),
            {"title": "Test Page", "version": {"number": 4}},
            {
                "id": "123",
                "title": "Test Page",
                "ancestors": [{"id": "999", "title": "New Parent"}],
            },
        ]
        args = MagicMock()
        args.page = "123"
        args.parent = "999"
        with patch("builtins.print") as mock_print:
            confluence.cmd_move(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "moved")
        self.assertEqual(out["new_parent"], "999")
        # Verify PUT payload had ancestors
        put_call = mock_api.call_args_list[1]
        payload = put_call[0][3]
        self.assertEqual(payload["ancestors"][0]["id"], "999")
        self.assertEqual(payload["version"]["number"], 4)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_move_prints_new_ancestors(self, _, mock_api):
        mock_api.side_effect = [
            make_page(version=1),
            {"title": "Test Page", "version": {"number": 2}},
            {
                "id": "123",
                "title": "Test Page",
                "ancestors": [
                    {"id": "500", "title": "New Parent"},
                    {"id": "400", "title": "Grandparent"},
                ],
            },
        ]
        args = MagicMock()
        args.page = "123"
        args.parent = "500"
        with patch("builtins.print") as mock_print:
            confluence.cmd_move(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertIn("ancestors", out)
        self.assertEqual(len(out["ancestors"]), 2)
        self.assertEqual(out["ancestors"][0]["title"], "New Parent")
        self.assertEqual(out["ancestors"][1]["title"], "Grandparent")


class TestCmdUploadImage(unittest.TestCase):

    @patch("confluence.upload_attachment", return_value=("shot.png", "https://example.atlassian.net/wiki/dl"))
    @patch("confluence.get_auth_header", return_value="t")
    def test_upload_local_file(self, _, mock_upload):
        args = MagicMock(page="123", file="/tmp/shot.png", url=None, filename=None, width=None)
        with patch("builtins.print") as mock_print:
            confluence.cmd_upload_image(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "uploaded")
        self.assertEqual(out["filename"], "shot.png")
        self.assertIn("ri:filename", out["storage_format"])
        self.assertNotIn("ac:width", out["storage_format"])

    @patch("confluence.upload_attachment", return_value=("diagram.png", "https://example.atlassian.net/wiki/dl"))
    @patch("confluence.download_url_to_temp", return_value=("/tmp/tmpXYZ.png", "diagram.png"))
    @patch("confluence.get_auth_header", return_value="t")
    @patch("confluence.os.path.exists", return_value=True)
    @patch("confluence.os.unlink")
    def test_upload_from_url(self, mock_unlink, _, mock_token, mock_dl, mock_upload):
        args = MagicMock(page="456", file=None, url="https://example.com/diagram.png",
                         filename=None, width=None)
        with patch("builtins.print") as mock_print:
            confluence.cmd_upload_image(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "uploaded")
        self.assertEqual(out["filename"], "diagram.png")
        mock_dl.assert_called_once_with("https://example.com/diagram.png")
        mock_unlink.assert_called_once_with("/tmp/tmpXYZ.png")

    @patch("confluence.upload_attachment", return_value=("img.png", "https://example.atlassian.net/wiki/dl"))
    @patch("confluence.get_auth_header", return_value="t")
    def test_width_in_storage_format(self, _, mock_upload):
        args = MagicMock(page="123", file="/tmp/img.png", url=None, filename=None, width=600)
        with patch("builtins.print") as mock_print:
            confluence.cmd_upload_image(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertIn('ac:width="600"', out["storage_format"])

    @patch("confluence.get_auth_header", return_value="t")
    def test_no_file_or_url_exits(self, _):
        args = MagicMock(page="123", file=None, url=None, filename=None, width=None)
        with self.assertRaises(SystemExit):
            confluence.cmd_upload_image(args)

    @patch("confluence.upload_attachment", return_value=("custom.png", "https://example.atlassian.net/wiki/dl"))
    @patch("confluence.get_auth_header", return_value="t")
    def test_filename_override(self, _, mock_upload):
        args = MagicMock(page="123", file="/tmp/original.png", url=None,
                         filename="custom.png", width=None)
        with patch("builtins.print") as mock_print:
            confluence.cmd_upload_image(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["filename"], "custom.png")
        mock_upload.assert_called_once_with("123", "/tmp/original.png", "t", filename="custom.png")


class TestFindNearMatches(unittest.TestCase):

    def test_partial_prefix_match(self):
        result = confluence.find_near_matches("<li>Check ownership</li>", "<li>Check ownership FIRST</li>")
        self.assertIn("fuzzy match", result.lower())
        self.assertIn("Mismatch", result)

    def test_entity_mismatch_detected(self):
        # User passes " but body has &quot;
        result = confluence.find_near_matches(
            'shows "Pipeline got auto paused?"',
            'shows &quot;Pipeline got auto paused?&quot;'
        )
        self.assertIn("fuzzy match", result.lower())

    def test_no_match_at_all(self):
        result = confluence.find_near_matches("completely different", "<p>Hello world</p>")
        self.assertIn("No partial match", result)

    def test_first_line_found(self):
        result = confluence.find_near_matches("Hello\nworld", "<p>Hello</p><p>other</p>")
        self.assertIn("First line found", result)


class TestFindReplaceFile(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_find_file_replace_file(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body='<p>&quot;old&quot;</p>', version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as ff:
            ff.write('&quot;old&quot;')
            find_file = ff.name
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as rf:
            rf.write('&quot;new&quot;')
            replace_file = rf.name
        try:
            args = MagicMock(
                page="123", body_file=None, find=None, replace=None,
                find_file=find_file, replace_file=replace_file,
                replacements_file=None,
                message="m", title=None, no_fix_lists=True, dry_run=False,
            )
            with patch("builtins.print") as mock_print:
                confluence.cmd_update(args)
                out = json.loads(mock_print.call_args[0][0])
            self.assertEqual(out["status"], "success")
            payload = mock_api.call_args_list[1][0][3]
            self.assertIn('&quot;new&quot;', payload["body"]["storage"]["value"])
        finally:
            os.unlink(find_file)
            os.unlink(replace_file)


class TestCmdUpdateReplacementsFile(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_multiple_replacements_applied_in_one_update(self, _, mock_api):
        mock_api.side_effect = [
            make_page(body="<p>aaa bbb ccc</p>", version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        pairs = [
            {"find": "aaa", "replace": "AAA"},
            {"find": "bbb", "replace": "BBB"},
            {"find": "ccc", "replace": "CCC"},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(pairs, f)
            tmp = f.name
        try:
            args = MagicMock(
                page="123", body_file=None, find=None, replace=None,
                find_file=None, replace_file=None, replacements_file=tmp,
                message="batch", title=None, dry_run=False, no_fix_lists=True,
            )
            with patch("builtins.print") as mock_print:
                confluence.cmd_update(args)
                out = json.loads(mock_print.call_args[0][0])
            self.assertEqual(out["status"], "success")
            # Only 2 API calls: one GET, one PUT
            self.assertEqual(mock_api.call_count, 2)
            payload = mock_api.call_args_list[1][0][3]
            self.assertEqual(payload["body"]["storage"]["value"], "<p>AAA BBB CCC</p>")
        finally:
            os.unlink(tmp)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_replacements_file_pair_not_found_exits(self, _, mock_api):
        mock_api.return_value = make_page(body="<p>hello</p>")
        pairs = [{"find": "missing", "replace": "x"}]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(pairs, f)
            tmp = f.name
        try:
            args = MagicMock(
                page="123", body_file=None, find=None, replace=None,
                find_file=None, replace_file=None, replacements_file=tmp,
                message=None, title=None, dry_run=False, no_fix_lists=True,
            )
            with self.assertRaises(SystemExit):
                confluence.cmd_update(args)
        finally:
            os.unlink(tmp)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_replacements_file_sequential_application(self, _, mock_api):
        """Later pairs see the result of earlier ones."""
        mock_api.side_effect = [
            make_page(body="<p>foo</p>", version=1),
            {"title": "T", "version": {"number": 2}},
        ]
        pairs = [
            {"find": "foo", "replace": "bar"},
            {"find": "bar", "replace": "baz"},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(pairs, f)
            tmp = f.name
        try:
            args = MagicMock(
                page="123", body_file=None, find=None, replace=None,
                find_file=None, replace_file=None, replacements_file=tmp,
                message="m", title=None, dry_run=False, no_fix_lists=True,
            )
            with patch("builtins.print"):
                confluence.cmd_update(args)
            payload = mock_api.call_args_list[1][0][3]
            self.assertEqual(payload["body"]["storage"]["value"], "<p>baz</p>")
        finally:
            os.unlink(tmp)

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_replacements_file_empty_array_exits(self, _, mock_api):
        mock_api.return_value = make_page()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([], f)
            tmp = f.name
        try:
            args = MagicMock(
                page="123", body_file=None, find=None, replace=None,
                find_file=None, replace_file=None, replacements_file=tmp,
                message=None, title=None, dry_run=False, no_fix_lists=True,
            )
            with self.assertRaises(SystemExit):
                confluence.cmd_update(args)
        finally:
            os.unlink(tmp)


class TestCmdGetBodyOnly(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_body_only_prints_raw_body(self, _, mock_api):
        mock_api.return_value = make_page(body="<h1>Raw</h1>")
        args = MagicMock(page="123", format="info", ancestors=False, body_only=True)
        with patch("builtins.print") as mock_print:
            confluence.cmd_get(args)
            # Should print raw body, not JSON
            output = mock_print.call_args[0][0]
        self.assertEqual(output, "<h1>Raw</h1>")
        # Should NOT be valid JSON
        with self.assertRaises(json.JSONDecodeError):
            json.loads(output)


class TestCmdUpdateDryRun(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_dry_run_shows_diff_no_update(self, _, mock_api):
        mock_api.return_value = make_page(body="<p>old text</p>", version=3)
        args = MagicMock(
            page="123", find="old text", replace="new text",
            body_file=None, message=None, title=None,
            find_file=None, replace_file=None, replacements_file=None,
            dry_run=True, no_fix_lists=True,
        )
        with patch("builtins.print") as mock_print:
            confluence.cmd_update(args)
        # Should only be one API call (GET), no PUT
        self.assertEqual(mock_api.call_count, 1)
        # Should print diff output
        printed = mock_print.call_args[0][0]
        self.assertIn("-<p>old text</p>", printed)
        self.assertIn("+<p>new text</p>", printed)


class TestCmdChildren(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_lists_child_pages(self, _, mock_api):
        mock_api.return_value = {
            "results": [
                {"id": "10", "title": "Child A", "version": {"number": 2}},
                {"id": "20", "title": "Child B", "version": {"number": 1}},
            ]
        }
        args = MagicMock(page="100", limit=100)
        with patch("builtins.print") as mock_print:
            confluence.cmd_children(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["parent_id"], "100")
        self.assertEqual(out["count"], 2)
        self.assertEqual(out["children"][0]["id"], "10")
        self.assertEqual(out["children"][1]["title"], "Child B")

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_empty_children(self, _, mock_api):
        mock_api.return_value = {"results": []}
        args = MagicMock(page="100", limit=100)
        with patch("builtins.print") as mock_print:
            confluence.cmd_children(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["count"], 0)
        self.assertEqual(out["children"], [])


class TestCmdSearchCql(unittest.TestCase):

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_search_by_title(self, _, mock_api):
        mock_api.return_value = {
            "results": [{"id": "42", "title": "Found Page", "type": "page"}],
            "totalSize": 1,
        }
        args = MagicMock(title="Found Page", text=None, space=None,
                         parent_id=None, cql=None, limit=25)
        with patch("builtins.print") as mock_print:
            confluence.cmd_search_cql(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["results"][0]["title"], "Found Page")
        self.assertIn('title="Found Page"', out["cql"])

    @patch("confluence.api_request")
    @patch("confluence.get_auth_header", return_value="t")
    def test_search_by_text_and_space(self, _, mock_api):
        mock_api.return_value = {"results": [], "totalSize": 0}
        args = MagicMock(title=None, text="some content", space="DOCS",
                         parent_id=None, cql=None, limit=25)
        with patch("builtins.print") as mock_print:
            confluence.cmd_search_cql(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertIn("text~", out["cql"])
        self.assertIn("space=", out["cql"])

    def test_no_filters_exits(self):
        with patch("confluence.get_auth_header", return_value="t"):
            args = MagicMock(title=None, text=None, space=None,
                             parent_id=None, cql=None, limit=25)
            with self.assertRaises(SystemExit):
                confluence.cmd_search_cql(args)


if __name__ == "__main__":
    unittest.main()


class TestSearchCqlPagination(unittest.TestCase):

    @patch("confluence.api_request")
    def test_follows_next_links_up_to_limit(self, mock_api):
        mock_api.side_effect = [
            {"results": [{"id": 1, "title": "A"}, {"id": 2, "title": "B"}],
             "totalSize": 5, "_links": {"next": "/rest/api/content/search?cursor=abc"}},
            {"results": [{"id": 3, "title": "C"}, {"id": 4, "title": "D"}],
             "_links": {"next": "/rest/api/content/search?cursor=def"}},
        ]
        results, total = confluence.search_cql("space = DOCS", "auth", limit=3)
        self.assertEqual([r["id"] for r in results], ["1", "2", "3"])
        self.assertEqual(total, 5)
        self.assertEqual(mock_api.call_args_list[1][0][1], "/rest/api/content/search?cursor=abc")

    @patch("confluence.api_request", return_value={"results": [{"id": 1, "title": "A"}]})
    def test_stops_without_next(self, mock_api):
        results, total = confluence.search_cql("x", "auth", limit=25)
        self.assertEqual((len(results), total), (1, 1))
        mock_api.assert_called_once()
