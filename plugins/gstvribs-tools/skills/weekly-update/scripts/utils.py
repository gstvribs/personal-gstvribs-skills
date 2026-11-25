#!/usr/bin/env python3
"""Shared utilities for weekly-update skill scripts."""

import base64
import json
import os
import sys
import urllib.error
import urllib.request


def get_base_url(override=None):
    """Return the Confluence base URL from --base-url or CONFLUENCE_BASE_URL.

    Confluence Cloud needs the /wiki suffix (https://your-site.atlassian.net/wiki).
    Server/Data Center uses the site root.
    """
    base_url = override or os.environ.get("CONFLUENCE_BASE_URL")
    if not base_url:
        error_exit("Set CONFLUENCE_BASE_URL (e.g. https://your-site.atlassian.net/wiki) or pass --base-url")
    return base_url.rstrip("/")


def get_auth_header():
    """Build the Authorization header from environment variables.

    Cloud: CONFLUENCE_EMAIL + CONFLUENCE_API_TOKEN (basic auth).
    Server/Data Center: CONFLUENCE_PAT (bearer personal access token).
    """
    email = os.environ.get("CONFLUENCE_EMAIL")
    api_token = os.environ.get("CONFLUENCE_API_TOKEN")
    if email and api_token:
        encoded = base64.b64encode(f"{email}:{api_token}".encode()).decode()
        return f"Basic {encoded}"

    pat = os.environ.get("CONFLUENCE_PAT")
    if pat:
        return f"Bearer {pat}"

    error_exit("Set CONFLUENCE_EMAIL + CONFLUENCE_API_TOKEN (Cloud) or CONFLUENCE_PAT (Server/Data Center)")


def api_request(method, url, data=None, timeout=30):
    """Make an authenticated Confluence API request, returning parsed JSON."""
    headers = {"Authorization": get_auth_header(), "Accept": "application/json"}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            detail = json.loads(detail).get("message", detail)
        except (json.JSONDecodeError, AttributeError):
            pass
        error_exit(f"HTTP {e.code} from Confluence: {str(detail)[:300]}")
    except urllib.error.URLError as e:
        error_exit(f"Could not reach Confluence: {e.reason}")
    except TimeoutError:
        error_exit(f"API request timed out after {timeout}s")

    if not raw.strip():
        error_exit("API request returned empty response")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        error_exit(f"API returned non-JSON response: {raw[:200]}")


def json_output(data):
    """Print data as JSON to stdout."""
    print(json.dumps(data, indent=2))


def error_exit(msg):
    """Print error message to stderr and exit with code 1."""
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)
