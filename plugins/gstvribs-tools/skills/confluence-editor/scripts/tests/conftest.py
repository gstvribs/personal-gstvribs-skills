"""Shared pytest config for the confluence-editor test suite.

Points every test at a fake Confluence site with dummy credentials so no test
depends on the real environment.
"""

import pytest


@pytest.fixture(autouse=True)
def _fake_confluence_env(monkeypatch):
    monkeypatch.setenv("CONFLUENCE_BASE_URL", "https://example.atlassian.net/wiki")
    monkeypatch.setenv("CONFLUENCE_EMAIL", "me@example.com")
    monkeypatch.setenv("CONFLUENCE_API_TOKEN", "test-token")
    monkeypatch.delenv("CONFLUENCE_PAT", raising=False)
