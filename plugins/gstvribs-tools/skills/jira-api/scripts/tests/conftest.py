"""Shared pytest config for the jira-api test suite.

Pins a Server/Data Center style environment (PAT auth, fixed base URL, and
custom field IDs) so tests don't depend on the caller's shell. Cloud-specific
tests opt in by setting JIRA_EMAIL + JIRA_API_TOKEN via patch.dict.
"""

import pytest

ENV = {
    "JIRA_BASE_URL": "https://jira.example.com",
    "JIRA_PAT": "test-pat",
    "JIRA_STORY_POINTS_FIELD": "customfield_10016",
    "JIRA_EPIC_LINK_FIELD": "customfield_10014",
    "JIRA_EPIC_NAME_FIELD": "customfield_10011",
    "JIRA_SPRINT_FIELD": "customfield_10020",
}


@pytest.fixture(autouse=True)
def _jira_env(monkeypatch):
    for var in ("JIRA_EMAIL", "JIRA_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    for var, value in ENV.items():
        monkeypatch.setenv(var, value)
