#!/usr/bin/env python3
"""Unit tests for jira.py"""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jira


# --- Fixtures ---

def make_issue(key="CODE-1234", summary="Test issue", status="Open",
               issue_type="Task", assignee=None, points=None, description=None,
               parent=None, sprint=None):
    fields = {
        "summary": summary,
        "status": {"name": status},
        "issuetype": {"name": issue_type},
        "assignee": {"name": assignee} if assignee else None,
        "priority": {"name": "Medium"},
        "customfield_10016": points,
        "description": description,
        "labels": [],
        "components": [],
        "created": "2026-01-01T00:00:00.000+0000",
        "updated": "2026-01-02T00:00:00.000+0000",
        "reporter": {"name": "reporter@example.com"},
        "parent": {"key": parent} if parent else None,
        "customfield_10020": sprint,
    }
    return {"key": key, "fields": fields}


def mock_urlopen_response(data):
    resp = MagicMock()
    resp.read.return_value = json.dumps(data).encode() if data else b""
    resp.__enter__ = lambda s: s
    resp.__exit__ = MagicMock(return_value=False)
    return resp


# --- Tests ---

class TestGetAuthHeader(unittest.TestCase):

    def test_cloud_basic_auth(self):
        with patch.dict(os.environ, {"JIRA_EMAIL": "a@example.com", "JIRA_API_TOKEN": "tok"}):
            self.assertEqual(jira.get_auth_header(), "Basic YUBleGFtcGxlLmNvbTp0b2s=")
            self.assertTrue(jira.is_cloud())

    def test_server_pat(self):
        self.assertEqual(jira.get_auth_header(), "Bearer test-pat")
        self.assertFalse(jira.is_cloud())

    def test_atlassian_host_is_cloud(self):
        with patch.dict(os.environ, {"JIRA_BASE_URL": "https://acme.atlassian.net"}):
            self.assertTrue(jira.is_cloud())

    def test_deployment_override(self):
        env = {"JIRA_EMAIL": "a@example.com", "JIRA_API_TOKEN": "tok", "JIRA_DEPLOYMENT": "server"}
        with patch.dict(os.environ, env):
            self.assertFalse(jira.is_cloud())

    def test_exits_without_credentials(self):
        with patch.dict(os.environ, {"JIRA_PAT": ""}):
            with self.assertRaises(SystemExit):
                jira.get_auth_header()

    def test_base_url_required(self):
        with patch.dict(os.environ, {"JIRA_BASE_URL": ""}):
            with self.assertRaises(SystemExit):
                jira.base_url()

    def test_base_url_strips_slash(self):
        with patch.dict(os.environ, {"JIRA_BASE_URL": "https://acme.atlassian.net/"}):
            self.assertEqual(jira.base_url(), "https://acme.atlassian.net")


class TestExtractIssueKey(unittest.TestCase):

    cases = [
        ("raw key", "CODE-1234", "CODE-1234"),
        ("browse url", "https://acme.atlassian.net/browse/CODE-5678", "CODE-5678"),
        ("whitespace", "  CODE-99  ", "CODE-99"),
    ]

    def test_all_cases(self):
        for name, input_val, expected in self.cases:
            with self.subTest(name=name):
                self.assertEqual(jira.extract_issue_key(input_val), expected)


class TestFormatIssue(unittest.TestCase):

    def test_basic_format(self):
        issue = make_issue()
        out = jira.format_issue(issue)
        self.assertEqual(out["key"], "CODE-1234")
        self.assertEqual(out["summary"], "Test issue")
        self.assertEqual(out["status"], "Open")
        self.assertIsNone(out["assignee"])
        self.assertNotIn("description", out)

    def test_verbose_includes_extra_fields(self):
        issue = make_issue(assignee="alice@example.com", description="Details")
        out = jira.format_issue(issue, verbose=True)
        self.assertEqual(out["assignee"], "alice@example.com")
        self.assertEqual(out["description"], "Details")
        self.assertIn("labels", out)
        self.assertIn("created", out)

    def test_verbose_includes_parent(self):
        issue = make_issue(parent="CODE-50")
        out = jira.format_issue(issue, verbose=True)
        self.assertEqual(out["parent"], "CODE-50")

    def test_verbose_includes_sprint(self):
        issue = make_issue(sprint="Sprint 42")
        out = jira.format_issue(issue, verbose=True)
        self.assertEqual(out["sprint"], "Sprint 42")

    def test_verbose_no_parent_key(self):
        issue = make_issue()
        out = jira.format_issue(issue, verbose=True)
        self.assertNotIn("parent", out)


class TestApiRequest(unittest.TestCase):

    @patch("jira.urllib.request.urlopen")
    def test_get_sets_auth_header(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({"key": "X-1"})
        result = jira.api_request("GET", "/rest/api/2/issue/X-1", "Bearer tok")
        self.assertEqual(result["key"], "X-1")
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.get_header("Authorization"), "Bearer tok")
        self.assertEqual(req.full_url, "https://jira.example.com/rest/api/2/issue/X-1")

    @patch("jira.urllib.request.urlopen")
    def test_post_sends_json(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({"key": "X-2"})
        data = {"fields": {"summary": "s"}}
        jira.api_request("POST", "/rest/api/2/issue", "tok", data)
        req = mock_urlopen.call_args[0][0]
        self.assertEqual(req.method, "POST")
        self.assertEqual(json.loads(req.data), data)

    @patch("jira.urllib.request.urlopen")
    def test_get_with_params(self, mock_urlopen):
        mock_urlopen.return_value = mock_urlopen_response({"total": 0, "issues": []})
        jira.api_request("GET", "/rest/api/2/search", "tok", params={"jql": "x", "maxResults": 5})
        req = mock_urlopen.call_args[0][0]
        self.assertIn("jql=x", req.full_url)
        self.assertIn("maxResults=5", req.full_url)

    @patch("jira.urllib.request.urlopen")
    def test_http_error_exits(self, mock_urlopen):
        mock_urlopen.side_effect = HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b"{}"))
        with self.assertRaises(SystemExit):
            jira.api_request("GET", "/p", "t")

    @patch("jira.urllib.request.urlopen")
    def test_http_error_with_non_json_body(self, mock_urlopen):
        mock_urlopen.side_effect = HTTPError("u", 500, "Server Error", {}, io.BytesIO(b"plain text fail"))
        with self.assertRaises(SystemExit):
            jira.api_request("GET", "/p", "t")

    @patch("jira.urllib.request.urlopen")
    def test_empty_body_returns_ok(self, mock_urlopen):
        resp = MagicMock()
        resp.read.return_value = b""
        resp.__enter__ = lambda s: s
        resp.__exit__ = MagicMock(return_value=False)
        mock_urlopen.return_value = resp
        result = jira.api_request("PUT", "/p", "t", {"x": 1})
        self.assertEqual(result["status"], "ok")


class TestCmdGet(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_get_issue(self, _, mock_api):
        mock_api.return_value = make_issue(description="desc")
        args = MagicMock(issue="CODE-1234")
        with patch("builtins.print") as mock_print:
            jira.cmd_get(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["key"], "CODE-1234")
        self.assertEqual(out["description"], "desc")


class TestCmdCreate(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_minimal(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-100"}
        args = MagicMock(
            project="CODE", summary="New task", description=None,
            type="Task", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name=None, raw=False
        )
        with patch("builtins.print") as mock_print:
            jira.cmd_create(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "created")
        self.assertEqual(out["key"], "CODE-100")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["fields"]["project"]["key"], "CODE")
        self.assertEqual(payload["fields"]["summary"], "New task")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_with_all_fields(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-101"}
        args = MagicMock(
            project="CODE", summary="Full", description="desc",
            type="Story", points=3.0, assignee="alice@example.com",
            labels=["bug"], priority="High", components=["backend"],
            epic=None, epic_name=None, raw=False
        )
        # 'parent' is a reserved MagicMock attr; set it separately
        args.parent = "CODE-50"
        with patch("builtins.print"):
            jira.cmd_create(args)
        payload = mock_api.call_args[0][3]
        f = payload["fields"]
        self.assertEqual(f["description"], "desc")
        self.assertEqual(f["issuetype"]["name"], "Story")
        self.assertEqual(f["customfield_10016"], 3.0)
        self.assertEqual(f["assignee"]["name"], "alice@example.com")
        self.assertEqual(f["labels"], ["bug"])
        self.assertEqual(f["parent"]["key"], "CODE-50")
        self.assertEqual(f["priority"]["name"], "High")
        self.assertEqual(f["components"], [{"name": "backend"}])

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_epic(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-200"}
        args = MagicMock(
            project="CODE", summary="Q1 Goals", description=None,
            type="Epic", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name="Q1 Epic Name", raw=False
        )
        with patch("builtins.print") as mock_print:
            jira.cmd_create(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["key"], "CODE-200")
        payload = mock_api.call_args[0][3]
        f = payload["fields"]
        self.assertEqual(f["issuetype"]["name"], "Epic")
        self.assertEqual(f["customfield_10011"], "Q1 Epic Name")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_epic_defaults_name_to_summary(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-201"}
        args = MagicMock(
            project="CODE", summary="My Epic", description=None,
            type="Epic", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name=None, raw=False
        )
        with patch("builtins.print"):
            jira.cmd_create(args)
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["fields"]["customfield_10011"], "My Epic")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_with_epic_link(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-300"}
        args = MagicMock(
            project="CODE", summary="Sub task", description=None,
            type="Task", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None,
            epic="CODE-200", epic_name=None, raw=False
        )
        with patch("builtins.print"):
            jira.cmd_create(args)
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["fields"]["customfield_10014"], "CODE-200")


class TestCmdUpdate(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_update_summary(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(
            issue="CODE-1", summary="New title", description=None,
            points=None, assignee=None, labels=None, priority=None, components=None,
            raw=False
        )
        with patch("builtins.print") as mock_print:
            jira.cmd_update(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "updated")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["fields"]["summary"], "New title")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_update_no_fields_exits(self, _, mock_api):
        args = MagicMock(
            issue="CODE-1", summary=None, description=None,
            points=None, assignee=None, labels=None, priority=None, components=None,
            raw=False
        )
        with self.assertRaises(SystemExit):
            jira.cmd_update(args)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_update_all_optional_fields(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(
            issue="CODE-1", summary=None, description=None,
            points=5.0, assignee="alice@example.com", labels=["x"],
            priority="High", components=["api"], raw=False
        )
        with patch("builtins.print"):
            jira.cmd_update(args)
        f = mock_api.call_args[0][3]["fields"]
        self.assertEqual(f["customfield_10016"], 5.0)
        self.assertEqual(f["assignee"]["name"], "alice@example.com")
        self.assertEqual(f["labels"], ["x"])
        self.assertEqual(f["priority"]["name"], "High")
        self.assertEqual(f["components"], [{"name": "api"}])


class TestCmdSearch(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_search_returns_issues(self, _, mock_api):
        mock_api.return_value = {
            "total": 2,
            "issues": [make_issue(key="CODE-1"), make_issue(key="CODE-2")]
        }
        args = MagicMock(jql="project = CODE", max_results=10)
        with patch("builtins.print") as mock_print:
            jira.cmd_search(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["total"], 2)
        self.assertEqual(len(out["issues"]), 2)
        self.assertEqual(out["issues"][0]["key"], "CODE-1")


class TestCmdComment(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_add_comment(self, _, mock_api):
        mock_api.return_value = {"id": "99"}
        args = MagicMock(issue="CODE-1", body="Fixed in PR #5", raw=False)
        with patch("builtins.print") as mock_print:
            jira.cmd_comment(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "commented")
        self.assertEqual(out["comment_id"], "99")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["body"], "Fixed in PR #5")


class TestFormatComment(unittest.TestCase):

    def test_format_full(self):
        c = {
            "id": "15283524",
            "author": {"name": "alice@example.com"},
            "created": "2026-01-01T00:00:00.000+0000",
            "updated": "2026-01-02T00:00:00.000+0000",
            "body": "hello",
        }
        out = jira.format_comment(c)
        self.assertEqual(out["id"], "15283524")
        self.assertEqual(out["author"], "alice@example.com")
        self.assertEqual(out["body"], "hello")

    def test_format_missing_author(self):
        out = jira.format_comment({"id": "1", "body": "x"})
        self.assertIsNone(out["author"])


class TestCmdCommentList(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_list_comments(self, _, mock_api):
        mock_api.return_value = {
            "total": 2,
            "comments": [
                {"id": "100", "author": {"name": "a@example.com"}, "body": "first"},
                {"id": "101", "author": {"name": "b@example.com"}, "body": "second"},
            ],
        }
        args = MagicMock(issue="CODE-1", max_results=50)
        with patch("builtins.print") as mock_print:
            jira.cmd_comment_list(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["total"], 2)
        self.assertEqual(out["showing"], 2)
        self.assertEqual(out["comments"][0]["id"], "100")
        # GET against the comment collection with maxResults param
        self.assertEqual(mock_api.call_args[0][0], "GET")
        self.assertEqual(mock_api.call_args[0][1], "/rest/api/2/issue/CODE-1/comment")
        self.assertEqual(mock_api.call_args[1]["params"], {"maxResults": 50})

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_list_comments_empty(self, _, mock_api):
        mock_api.return_value = {"comments": []}
        args = MagicMock(issue="CODE-1", max_results=50)
        with patch("builtins.print") as mock_print:
            jira.cmd_comment_list(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["showing"], 0)
        self.assertEqual(out["comments"], [])


class TestCmdCommentEdit(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_edit_comment(self, _, mock_api):
        mock_api.return_value = {"id": "15283524"}
        args = MagicMock(issue="PROJ-708", comment_id="15283524",
                         body="merged body", raw=True)
        with patch("builtins.print") as mock_print:
            jira.cmd_comment_edit(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "comment_edited")
        self.assertEqual(out["comment_id"], "15283524")
        self.assertEqual(mock_api.call_args[0][0], "PUT")
        self.assertEqual(mock_api.call_args[0][1],
                         "/rest/api/2/issue/PROJ-708/comment/15283524")
        self.assertEqual(mock_api.call_args[0][3], {"body": "merged body"})

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_edit_comment_converts_markdown(self, _, mock_api):
        mock_api.return_value = {"id": "1"}
        args = MagicMock(issue="CODE-1", comment_id="1", body="## H", raw=False)
        with patch("builtins.print"):
            jira.cmd_comment_edit(args)
        self.assertEqual(mock_api.call_args[0][3]["body"], "h2. H")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_edit_comment_falls_back_to_arg_id(self, _, mock_api):
        # API returns no id -> use the provided comment_id
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(issue="CODE-1", comment_id="42", body="x", raw=True)
        with patch("builtins.print") as mock_print:
            jira.cmd_comment_edit(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["comment_id"], "42")


class TestCmdCommentDelete(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_delete_comment(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(issue="PROJ-708", comment_id="15283529")
        with patch("builtins.print") as mock_print:
            jira.cmd_comment_delete(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "comment_deleted")
        self.assertEqual(out["comment_id"], "15283529")
        self.assertEqual(mock_api.call_args[0][0], "DELETE")
        self.assertEqual(mock_api.call_args[0][1],
                         "/rest/api/2/issue/PROJ-708/comment/15283529")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_delete_comment_from_url(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(issue="https://acme.atlassian.net/browse/CODE-9",
                         comment_id="7")
        with patch("builtins.print"):
            jira.cmd_comment_delete(args)
        self.assertEqual(mock_api.call_args[0][1], "/rest/api/2/issue/CODE-9/comment/7")


class TestCmdAssign(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_assign_server_uses_username(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(issue="CODE-1", user="alice")
        with patch("builtins.print") as mock_print:
            jira.cmd_assign(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["assignee"], "alice")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["fields"]["assignee"], {"name": "alice"})

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Basic t")
    def test_assign_cloud_resolves_account_id(self, _, mock_api):
        mock_api.side_effect = [[{"accountId": "abc123"}], {"status": "ok"}]
        args = MagicMock(issue="CODE-1", user="bob@example.com")
        with patch.dict(os.environ, {"JIRA_EMAIL": "me@example.com", "JIRA_API_TOKEN": "x"}):
            with patch("builtins.print"):
                jira.cmd_assign(args)
        lookup = mock_api.call_args_list[0]
        self.assertEqual(lookup[0][1], "/rest/api/2/user/search")
        self.assertEqual(lookup[1]["params"], {"query": "bob@example.com"})
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["fields"]["assignee"], {"accountId": "abc123"})

    @patch("jira.api_request", return_value=[])
    @patch("jira.get_auth_header", return_value="Basic t")
    def test_assign_cloud_unknown_user_exits(self, _, mock_api):
        args = MagicMock(issue="CODE-1", user="nobody")
        with patch.dict(os.environ, {"JIRA_EMAIL": "me@example.com", "JIRA_API_TOKEN": "x"}):
            with self.assertRaises(SystemExit):
                jira.cmd_assign(args)


class TestCmdTransition(unittest.TestCase):

    transitions_response = {
        "transitions": [
            {"id": "11", "name": "In Progress"},
            {"id": "21", "name": "Done"},
            {"id": "31", "name": "Blocked"},
        ]
    }

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_list_transitions(self, _, mock_api):
        mock_api.return_value = self.transitions_response
        args = MagicMock(issue="CODE-1", list=True, to=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_transition(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(len(out["transitions"]), 3)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_exact_match(self, _, mock_api):
        mock_api.side_effect = [self.transitions_response, {"status": "ok"}]
        args = MagicMock(issue="CODE-1", list=False, to="Done", resolution=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_transition(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["to"], "Done")
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["transition"]["id"], "21")
        # "Done" auto-sets resolution
        self.assertEqual(payload["fields"]["resolution"]["name"], "Done")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_case_insensitive(self, _, mock_api):
        mock_api.side_effect = [self.transitions_response, {"status": "ok"}]
        args = MagicMock(issue="CODE-1", list=False, to="done", resolution=None)
        with patch("builtins.print"):
            jira.cmd_transition(args)
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["transition"]["id"], "21")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_substring_match(self, _, mock_api):
        mock_api.side_effect = [self.transitions_response, {"status": "ok"}]
        args = MagicMock(issue="CODE-1", list=False, to="progress", resolution=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_transition(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["to"], "In Progress")
        # "In Progress" should NOT auto-set resolution
        payload = mock_api.call_args_list[1][0][3]
        self.assertNotIn("fields", payload)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_no_match_exits(self, _, mock_api):
        mock_api.return_value = self.transitions_response
        args = MagicMock(issue="CODE-1", list=False, to="Nonexistent", resolution=None)
        with self.assertRaises(SystemExit):
            jira.cmd_transition(args)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_no_target_exits(self, _, mock_api):
        mock_api.return_value = self.transitions_response
        args = MagicMock(issue="CODE-1", list=False, to=None, resolution=None)
        with self.assertRaises(SystemExit):
            jira.cmd_transition(args)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_close_auto_resolution(self, _, mock_api):
        close_transitions = {
            "transitions": [
                {"id": "301", "name": "Close"},
                {"id": "11", "name": "In Progress"},
            ]
        }
        mock_api.side_effect = [close_transitions, {"status": "ok"}]
        args = MagicMock(issue="CODE-1", list=False, to="Close", resolution=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_transition(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["to"], "Close")
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["fields"]["resolution"]["name"], "Done")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_transition_explicit_resolution(self, _, mock_api):
        mock_api.side_effect = [self.transitions_response, {"status": "ok"}]
        args = MagicMock(issue="CODE-1", list=False, to="In Progress", resolution="Won't Do")
        with patch("builtins.print"):
            jira.cmd_transition(args)
        payload = mock_api.call_args_list[1][0][3]
        self.assertEqual(payload["fields"]["resolution"]["name"], "Won't Do")


class TestResolveBoardId(unittest.TestCase):

    @patch("jira.api_request")
    def test_resolves_board_id(self, mock_api):
        mock_api.return_value = {"values": [{"id": 10944, "name": "PROJ Board", "type": "scrum"}]}
        result = jira.resolve_board_id("tok", "PROJ")
        self.assertEqual(result, "10944")
        mock_api.assert_called_once_with(
            "GET", "/rest/agile/1.0/board", "tok",
            params={"projectKeyOrId": "PROJ"}
        )

    @patch("jira.api_request")
    def test_exits_when_no_board_found(self, mock_api):
        mock_api.return_value = {"values": []}
        with self.assertRaises(SystemExit):
            jira.resolve_board_id("tok", "NOPE")


class TestCmdSprint(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_sprint_list_requires_board_or_project(self, _, mock_api):
        args = MagicMock(action="list", board_id=None, project=None)
        with self.assertRaises(SystemExit):
            jira.cmd_sprint(args)
        mock_api.assert_not_called()

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_sprint_list_custom_board(self, _, mock_api):
        mock_api.return_value = {"values": []}
        args = MagicMock(action="list", board_id="99", project=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_sprint(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["board_id"], "99")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_sprint_list_by_project(self, _, mock_api):
        # First call: resolve board ID, second call: list sprints
        mock_api.side_effect = [
            {"values": [{"id": 10944, "name": "PROJ Board", "type": "scrum"}]},
            {"values": [{"id": 90558, "name": "Sprint 48", "state": "active"}]},
        ]
        args = MagicMock(action="list", board_id=None, project="PROJ")
        with patch("builtins.print") as mock_print:
            jira.cmd_sprint(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["board_id"], "10944")
        self.assertEqual(out["sprints"][0]["name"], "Sprint 48")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_sprint_list_board_id_overrides_project(self, _, mock_api):
        mock_api.return_value = {"values": []}
        args = MagicMock(action="list", board_id="123", project="PROJ")
        with patch("builtins.print") as mock_print:
            jira.cmd_sprint(args)
            out = json.loads(mock_print.call_args[0][0])
        # board_id takes precedence, no resolve call
        self.assertEqual(out["board_id"], "123")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_sprint_add(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(action="add", sprint_id="555", issues=["CODE-1", "CODE-2"],
                         board_id=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_sprint(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "added_to_sprint")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["issues"], ["CODE-1", "CODE-2"])

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_sprint_add_missing_args_exits(self, _, mock_api):
        args = MagicMock(action="add", sprint_id=None, issues=None, board_id=None)
        with self.assertRaises(SystemExit):
            jira.cmd_sprint(args)


class TestCmdLink(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_link_issues(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(inward="CODE-1", outward="CODE-2", link_type="Blocks")
        with patch("builtins.print") as mock_print:
            jira.cmd_link(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "linked")
        self.assertEqual(out["type"], "Blocks")
        payload = mock_api.call_args[0][3]
        self.assertEqual(payload["inwardIssue"]["key"], "CODE-1")
        self.assertEqual(payload["outwardIssue"]["key"], "CODE-2")


class TestCmdBulkCreate(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_from_file(self, _, mock_api):
        mock_api.side_effect = [
            {"key": "CODE-10"},
            {"key": "CODE-11"},
        ]
        data = [
            {"summary": "Task A", "type": "Task", "points": 2},
            {"summary": "Task B", "description": "d"},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic=None, raw=False)
            with patch("builtins.print") as mock_print:
                jira.cmd_bulk_create(args)
                out = json.loads(mock_print.call_args[0][0])
            self.assertEqual(out["count"], 2)
            self.assertEqual(out["issues"][0]["key"], "CODE-10")
            self.assertEqual(out["issues"][1]["key"], "CODE-11")
        finally:
            os.unlink(tmp)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_invalid_json_exits(self, _, mock_api):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"not": "a list"}, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic=None, raw=False)
            with self.assertRaises(SystemExit):
                jira.cmd_bulk_create(args)
        finally:
            os.unlink(tmp)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_with_global_epic(self, _, mock_api):
        mock_api.side_effect = [{"key": "CODE-20"}, {"key": "CODE-21"}]
        data = [
            {"summary": "Task X"},
            {"summary": "Task Y"},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic="CODE-100", raw=False)
            with patch("builtins.print"):
                jira.cmd_bulk_create(args)
            # Both calls should include the epic link field
            for call in mock_api.call_args_list:
                payload = call[0][3]
                self.assertEqual(payload["fields"]["customfield_10014"], "CODE-100")
        finally:
            os.unlink(tmp)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_per_item_epic(self, _, mock_api):
        mock_api.side_effect = [{"key": "CODE-30"}]
        data = [
            {"summary": "Task Z", "epic": "CODE-55"},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic=None, raw=False)
            with patch("builtins.print"):
                jira.cmd_bulk_create(args)
            payload = mock_api.call_args[0][3]
            self.assertEqual(payload["fields"]["customfield_10014"], "CODE-55")
        finally:
            os.unlink(tmp)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_per_item_assignee_labels_priority_points(self, _, mock_api):
        mock_api.side_effect = [{"key": "CODE-800"}]
        data = [{
            "summary": "Full",
            "points": 3,
            "assignee": "alice@example.com",
            "labels": ["a"],
            "priority": "High",
        }]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic=None, raw=False)
            with patch("builtins.print"):
                jira.cmd_bulk_create(args)
            f_ = mock_api.call_args[0][3]["fields"]
            self.assertEqual(f_["customfield_10016"], 3)
            self.assertEqual(f_["assignee"]["name"], "alice@example.com")
            self.assertEqual(f_["labels"], ["a"])
            self.assertEqual(f_["priority"]["name"], "High")
        finally:
            os.unlink(tmp)
        mock_api.side_effect = [{"key": "CODE-40"}]
        data = [
            {"summary": "My Epic", "type": "Epic", "epic_name": "Custom Epic Name"},
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic=None, raw=False)
            with patch("builtins.print"):
                jira.cmd_bulk_create(args)
            payload = mock_api.call_args[0][3]
            self.assertEqual(payload["fields"]["customfield_10011"], "Custom Epic Name")
        finally:
            os.unlink(tmp)


class TestRenderBody(unittest.TestCase):

    def test_converts_markdown_by_default(self):
        self.assertEqual(jira.render_body("## Hi", raw=False), "h2. Hi")

    def test_raw_skips_conversion(self):
        self.assertEqual(jira.render_body("## Hi", raw=True), "## Hi")

    def test_empty_passes_through(self):
        self.assertEqual(jira.render_body("", raw=False), "")
        self.assertIsNone(jira.render_body(None, raw=False))


class TestConversionWired(unittest.TestCase):
    """Ensure render_body is actually called by create/update/comment/bulk."""

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_converts_description(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-500"}
        args = MagicMock(
            project="CODE", summary="s", description="## Heading\n- bullet",
            type="Task", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name=None, raw=False
        )
        with patch("builtins.print"):
            jira.cmd_create(args)
        sent = mock_api.call_args[0][3]["fields"]["description"]
        self.assertIn("h2. Heading", sent)
        self.assertIn("* bullet", sent)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_create_raw_preserves_markdown(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-501"}
        args = MagicMock(
            project="CODE", summary="s", description="## Heading",
            type="Task", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name=None, raw=True
        )
        with patch("builtins.print"):
            jira.cmd_create(args)
        sent = mock_api.call_args[0][3]["fields"]["description"]
        self.assertEqual(sent, "## Heading")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_update_converts_description(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(
            issue="CODE-1", summary=None, description="## H",
            points=None, assignee=None, labels=None, priority=None, components=None,
            raw=False
        )
        with patch("builtins.print"):
            jira.cmd_update(args)
        sent = mock_api.call_args[0][3]["fields"]["description"]
        self.assertEqual(sent, "h2. H")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_comment_converts_body(self, _, mock_api):
        mock_api.return_value = {"id": "1"}
        args = MagicMock(issue="CODE-1", body="use `foo`", raw=False)
        with patch("builtins.print"):
            jira.cmd_comment(args)
        sent = mock_api.call_args[0][3]["body"]
        self.assertEqual(sent, "use {{foo}}")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_comment_edit_converts_body(self, _, mock_api):
        mock_api.return_value = {"id": "1"}
        args = MagicMock(issue="CODE-1", comment_id="1", body="use `foo`", raw=False)
        with patch("builtins.print"):
            jira.cmd_comment_edit(args)
        sent = mock_api.call_args[0][3]["body"]
        self.assertEqual(sent, "use {{foo}}")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_converts_per_item_description(self, _, mock_api):
        mock_api.side_effect = [{"key": "CODE-700"}]
        data = [{"summary": "T", "description": "## hdr"}]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(data, f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project="CODE", epic=None, raw=False)
            with patch("builtins.print"):
                jira.cmd_bulk_create(args)
            sent = mock_api.call_args[0][3]["fields"]["description"]
            self.assertEqual(sent, "h2. hdr")
        finally:
            os.unlink(tmp)


class TestParseCustomFields(unittest.TestCase):

    def test_plain_string(self):
        result = jira.parse_custom_fields(["customfield_123=hello"])
        self.assertEqual(result, {"customfield_123": "hello"})

    def test_select(self):
        result = jira.parse_custom_fields(["customfield_20000:select=2026 - H2"])
        self.assertEqual(result, {"customfield_20000": {"value": "2026 - H2"}})

    def test_select_id(self):
        result = jira.parse_custom_fields(["customfield_16000:select-id=15101"])
        self.assertEqual(result, {"customfield_16000": {"id": "15101"}})

    def test_json(self):
        result = jira.parse_custom_fields(['customfield_99:json=[{"key":"ASSET-1730"}]'])
        self.assertEqual(result, {"customfield_99": [{"key": "ASSET-1730"}]})

    def test_multiple_fields(self):
        result = jira.parse_custom_fields([
            "customfield_20000:select=2026 - H2",
            'customfield_26404:json=[{"key":"ASSET-1730"}]',
        ])
        self.assertEqual(len(result), 2)
        self.assertEqual(result["customfield_20000"], {"value": "2026 - H2"})
        self.assertEqual(result["customfield_26404"], [{"key": "ASSET-1730"}])

    def test_empty_list(self):
        self.assertEqual(jira.parse_custom_fields([]), {})

    def test_none(self):
        self.assertEqual(jira.parse_custom_fields(None), {})

    def test_missing_equals_exits(self):
        with self.assertRaises(SystemExit):
            jira.parse_custom_fields(["no_equals_sign"])

    def test_unknown_type_hint_exits(self):
        with self.assertRaises(SystemExit):
            jira.parse_custom_fields(["customfield_1:bogus=val"])

    def test_value_with_equals_sign(self):
        result = jira.parse_custom_fields(["customfield_1=a=b=c"])
        self.assertEqual(result, {"customfield_1": "a=b=c"})


class TestCmdCreateWithCustomFields(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_custom_fields_merged(self, _, mock_api):
        mock_api.return_value = {"key": "PROJ-100"}
        args = MagicMock(
            project="PROJ", summary="Test custom fields", description=None,
            type="Task", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name=None, raw=False,
            custom_field=[
                "customfield_20000:select=2026 - H2",
                'customfield_26404:json=[{"key":"ASSET-1730"}]',
                'customfield_26405:json=[{"key":"ASSET-9508"}]',
                "customfield_16000:select=P1",
            ]
        )
        with patch("builtins.print"):
            jira.cmd_create(args)
        f = mock_api.call_args[0][3]["fields"]
        self.assertEqual(f["customfield_20000"], {"value": "2026 - H2"})
        self.assertEqual(f["customfield_26404"], [{"key": "ASSET-1730"}])
        self.assertEqual(f["customfield_26405"], [{"key": "ASSET-9508"}])
        self.assertEqual(f["customfield_16000"], {"value": "P1"})

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_no_custom_fields(self, _, mock_api):
        mock_api.return_value = {"key": "CODE-100"}
        args = MagicMock(
            project="CODE", summary="s", description=None,
            type="Task", points=None, assignee=None, labels=None,
            parent=None, priority=None, components=None, epic=None,
            epic_name=None, raw=False, custom_field=None
        )
        with patch("builtins.print"):
            jira.cmd_create(args)
        f = mock_api.call_args[0][3]["fields"]
        self.assertNotIn("customfield_20000", f)


class TestCmdUpdateWithCustomFields(unittest.TestCase):

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_custom_fields_only(self, _, mock_api):
        mock_api.return_value = {"status": "ok"}
        args = MagicMock(
            issue="CODE-1", summary=None, description=None,
            points=None, assignee=None, labels=None, priority=None,
            components=None, raw=False,
            custom_field=["customfield_20000:select=2026 - H1"]
        )
        with patch("builtins.print") as mock_print:
            jira.cmd_update(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["status"], "updated")
        f = mock_api.call_args[0][3]["fields"]
        self.assertEqual(f["customfield_20000"], {"value": "2026 - H1"})


class TestCmdFieldMeta(unittest.TestCase):

    editmeta_response = {
        "fields": {
            "customfield_20000": {
                "name": "Release Train",
                "required": True,
                "schema": {"type": "option", "custom": "select"},
                "operations": ["set"],
                "allowedValues": [
                    {"id": "36102", "value": "2026 - H1", "disabled": False},
                    {"id": "36103", "value": "2026 - H2", "disabled": False},
                    {"id": "20400", "value": "2023 - H1", "disabled": True},
                ],
            },
            "summary": {
                "name": "Summary",
                "required": True,
                "schema": {"type": "string"},
                "operations": ["set"],
            },
        }
    }

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_all_required_fields(self, _, mock_api):
        mock_api.return_value = self.editmeta_response
        args = MagicMock(issue="PROJ-49850", field=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_field_meta(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["issue"], "PROJ-49850")
        self.assertEqual(len(out["required_fields"]), 2)
        cf = next(f for f in out["required_fields"] if f["field_id"] == "customfield_20000")
        self.assertEqual(cf["name"], "Release Train")
        self.assertEqual(len(cf["sample_values"]), 2)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_specific_field(self, _, mock_api):
        mock_api.return_value = self.editmeta_response
        args = MagicMock(issue="PROJ-49850", field="customfield_20000")
        with patch("builtins.print") as mock_print:
            jira.cmd_field_meta(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["field_id"], "customfield_20000")
        self.assertEqual(out["name"], "Release Train")
        self.assertTrue(out["required"])
        self.assertEqual(len(out["allowed_values"]), 3)

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_unknown_field_exits(self, _, mock_api):
        mock_api.return_value = self.editmeta_response
        args = MagicMock(issue="PROJ-49850", field="customfield_99999")
        with self.assertRaises(SystemExit):
            jira.cmd_field_meta(args)


class TestInstanceConfig(unittest.TestCase):
    """Behavior that depends on Cloud vs Server/DC and custom field env vars."""

    def create_args(self, **overrides):
        base = dict(project="CODE", summary="s", description=None, type="Task",
                    points=None, assignee=None, labels=None, parent=None,
                    priority=None, components=None, epic=None, epic_name=None,
                    raw=False, custom_field=None)
        base.update(overrides)
        return MagicMock(**base)

    @patch("jira.api_request", return_value={"issues": [], "isLast": True})
    @patch("jira.get_auth_header", return_value="Basic t")
    def test_cloud_search_uses_search_jql(self, _, mock_api):
        with patch.dict(os.environ, {"JIRA_EMAIL": "me@example.com", "JIRA_API_TOKEN": "x"}):
            with patch("builtins.print") as mock_print:
                jira.cmd_search(MagicMock(jql="project = CODE", max_results=5))
                out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(mock_api.call_args[0][1], "/rest/api/2/search/jql")
        self.assertEqual(out["total"], 0)

    @patch("jira.api_request", return_value={"total": 0, "issues": []})
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_server_search_uses_search(self, _, mock_api):
        with patch("builtins.print"):
            jira.cmd_search(MagicMock(jql="project = CODE", max_results=5))
        self.assertEqual(mock_api.call_args[0][1], "/rest/api/2/search")
        self.assertIn("customfield_10016", mock_api.call_args[1]["params"]["fields"])

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_points_without_field_exits(self, _, mock_api):
        with patch.dict(os.environ, {"JIRA_STORY_POINTS_FIELD": ""}):
            with self.assertRaises(SystemExit):
                jira.cmd_create(self.create_args(points=3))
        mock_api.assert_not_called()

    @patch("jira.api_request", return_value={"key": "CODE-2"})
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_epic_uses_parent_without_link_field(self, _, mock_api):
        with patch.dict(os.environ, {"JIRA_EPIC_LINK_FIELD": ""}):
            with patch("builtins.print"):
                jira.cmd_create(self.create_args(epic="CODE-1"))
        fields = mock_api.call_args[0][3]["fields"]
        self.assertEqual(fields["parent"], {"key": "CODE-1"})
        self.assertNotIn("customfield_10014", fields)

    @patch("jira.api_request", return_value={"key": "CODE-3"})
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_epic_name_skipped_without_field(self, _, mock_api):
        with patch.dict(os.environ, {"JIRA_EPIC_NAME_FIELD": ""}):
            with patch("builtins.print"):
                jira.cmd_create(self.create_args(type="Epic", summary="Q1"))
        fields = mock_api.call_args[0][3]["fields"]
        self.assertNotIn("customfield_10011", fields)

    def test_story_points_omitted_without_field(self):
        with patch.dict(os.environ, {"JIRA_STORY_POINTS_FIELD": ""}):
            out = jira.format_issue(make_issue(points=5))
        self.assertIsNone(out["story_points"])

    @patch("jira.api_request", return_value={"status": "ok"})
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_update_url_uses_base_url(self, _, mock_api):
        args = MagicMock(issue="CODE-1", summary="s", description=None, points=None,
                         assignee=None, labels=None, priority=None, components=None,
                         raw=False, custom_field=None)
        with patch("builtins.print") as mock_print:
            jira.cmd_update(args)
            out = json.loads(mock_print.call_args[0][0])
        self.assertEqual(out["url"], "https://jira.example.com/browse/CODE-1")

    @patch("jira.api_request")
    @patch("jira.get_auth_header", return_value="Bearer t")
    def test_bulk_create_without_project_exits(self, _, mock_api):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([{"summary": "No project"}], f)
            tmp = f.name
        try:
            args = MagicMock(file=tmp, project=None, epic=None, raw=False)
            with self.assertRaises(SystemExit):
                jira.cmd_bulk_create(args)
            mock_api.assert_not_called()
        finally:
            os.unlink(tmp)


class TestMain(unittest.TestCase):
    """Cover the argparse main() dispatcher for every subcommand."""

    SUBCOMMAND_ARGS = [
        ["get", "CODE-1"],
        ["create", "--project", "CODE", "--summary", "s"],
        ["update", "CODE-1", "--summary", "s"],
        ["search", "project = CODE"],
        ["comment", "CODE-1", "hi"],
        ["comment-list", "CODE-1"],
        ["comment-edit", "CODE-1", "100", "new body"],
        ["comment-delete", "CODE-1", "100"],
        ["assign", "CODE-1", "alice"],
        ["transition", "CODE-1", "--list"],
        ["sprint", "list", "--board-id", "1"],
        ["link", "CODE-1", "CODE-2"],
        ["bulk-create", "/tmp/x.json"],
        ["field-meta", "CODE-1"],
    ]

    def test_dispatches_each_subcommand(self):
        for argv in self.SUBCOMMAND_ARGS:
            with self.subTest(cmd=argv[0]):
                cmd_name = argv[0].replace("-", "_")
                func = f"jira.cmd_{cmd_name}"
                with patch("sys.argv", ["jira.py"] + argv), patch(func) as mock_cmd:
                    jira.main()
                    mock_cmd.assert_called_once()


if __name__ == "__main__":
    unittest.main()
