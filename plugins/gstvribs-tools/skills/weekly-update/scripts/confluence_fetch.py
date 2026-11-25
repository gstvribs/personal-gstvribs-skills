#!/usr/bin/env python3
"""Fetch a Confluence page's content, version, and documented weeks.

Usage:
    python3 confluence_fetch.py --page-id 123456789
    python3 confluence_fetch.py --page-id 123456789 --base-url https://your-site.atlassian.net/wiki
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils import api_request, get_base_url, json_output


def extract_week_starts(html):
    """Extract week start dates from Confluence <time> tags.

    Each weekly entry has a single <time> tag with its Monday date. Returns
    "YYYY-MM-DD" strings in page order (most recent first by convention).
    """
    return re.findall(r'<time datetime="(\d{4}-\d{2}-\d{2})"', html)


def fetch_page(page_id, base_url):
    """Fetch page content and metadata from Confluence REST API."""
    url = f"{base_url}/rest/api/content/{page_id}?expand=body.storage,version"
    resp = api_request("GET", url)

    body_html = resp.get("body", {}).get("storage", {}).get("value", "")
    version = resp.get("version", {}).get("number", 0)
    title = resp.get("title", "")

    return {
        "page_id": page_id,
        "title": title,
        "version": version,
        "body_html": body_html,
        "week_starts": extract_week_starts(body_html),
    }


def main():
    parser = argparse.ArgumentParser(description="Fetch Confluence page content and metadata.")
    parser.add_argument("--page-id", required=True, help="Confluence page ID")
    parser.add_argument("--base-url", help="Confluence base URL (default: $CONFLUENCE_BASE_URL)")
    args = parser.parse_args()

    result = fetch_page(args.page_id, get_base_url(args.base_url))
    json_output(result)


if __name__ == "__main__":
    main()
