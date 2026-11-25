#!/usr/bin/env python3
"""Parse and validate JIRA issue identifiers.

Accepts various formats: JIRA-123, ENG-456, full URL
(https://your-site.atlassian.net/browse/PROJ-123, or any URL on the host in
JIRA_BASE_URL). Extracts project key and issue number. Returns structured JSON.

Usage:
    python3 parse_jira_id.py --id JIRA-123
    python3 parse_jira_id.py --id https://your-site.atlassian.net/browse/CODE-456
    python3 parse_jira_id.py --id ENG-789 --validate
"""

import argparse
import json
import os
import re
import sys
import urllib.parse


# Matches standard JIRA issue keys: 1+ uppercase letters, dash, 1+ digits
JIRA_KEY_PATTERN = re.compile(r"^([A-Z][A-Z0-9]+)-(\d+)$")

# Matches browse URLs: https://<host>/browse/PROJ-123
BROWSE_URL_PATTERN = re.compile(
    r"(https?://([^/\s]+))/browse/([A-Z][A-Z0-9]+-\d+)"
)


def configured_base_url():
    """JIRA_BASE_URL without a trailing slash, or None."""
    url = os.environ.get("JIRA_BASE_URL")
    return url.rstrip("/") if url else None


def is_jira_host(host):
    """Accept Atlassian Cloud sites and the host configured in JIRA_BASE_URL."""
    host = host.lower()
    if host.endswith(".atlassian.net"):
        return True
    base = configured_base_url()
    return bool(base) and urllib.parse.urlparse(base).netloc.lower() == host


def parse_jira_id(identifier):
    """Parse a JIRA issue identifier from various formats.

    Accepts:
      - Raw key: CODE-1234, ENG-456
      - Full URL: https://your-site.atlassian.net/browse/CODE-1234
      - URL with query params: .../browse/CODE-1234?param=value

    Args:
        identifier: String containing a JIRA issue reference.

    Returns:
        Dict with keys: project, number, full_id, url, input_format.
        `url` uses JIRA_BASE_URL when set, else the URL's own site; it is
        None for a raw key when JIRA_BASE_URL is unset.

    Raises:
        ValueError: If the identifier cannot be parsed as a valid JIRA key.
    """
    identifier = identifier.strip()
    if not identifier:
        raise ValueError("Empty identifier")

    base = configured_base_url()

    # Try URL format first
    url_match = BROWSE_URL_PATTERN.search(identifier)
    if url_match and is_jira_host(url_match.group(2)):
        full_id = url_match.group(3)
        key_match = JIRA_KEY_PATTERN.match(full_id)
        if key_match:
            return {
                "project": key_match.group(1),
                "number": int(key_match.group(2)),
                "full_id": full_id,
                "url": f"{base or url_match.group(1)}/browse/{full_id}",
                "input_format": "url",
            }

    # Try raw key format (strip whitespace)
    raw = identifier.strip()
    key_match = JIRA_KEY_PATTERN.match(raw)
    if key_match:
        full_id = raw
        return {
            "project": key_match.group(1),
            "number": int(key_match.group(2)),
            "full_id": full_id,
            "url": f"{base}/browse/{full_id}" if base else None,
            "input_format": "key",
        }

    raise ValueError(
        f"Cannot parse JIRA identifier: '{identifier}'. "
        f"Expected formats: PROJ-123, https://your-site.atlassian.net/browse/PROJ-123"
    )


def validate_jira_key(project, number):
    """Validate that project key and number are reasonable.

    Args:
        project: Project key string (e.g., "CODE").
        number: Issue number integer.

    Returns:
        List of warning strings (empty if valid).
    """
    warnings = []

    if len(project) < 2:
        warnings.append(f"Project key '{project}' is unusually short (< 2 chars)")

    if len(project) > 10:
        warnings.append(f"Project key '{project}' is unusually long (> 10 chars)")

    if number <= 0:
        warnings.append(f"Issue number {number} must be positive")

    if number > 999999:
        warnings.append(f"Issue number {number} is unusually large (> 999999)")

    return warnings


def main():
    parser = argparse.ArgumentParser(
        description="Parse and validate JIRA issue identifiers.",
    )
    parser.add_argument(
        "--id", required=True, dest="jira_id",
        help="JIRA issue identifier (key like CODE-123 or browse URL)",
    )
    parser.add_argument(
        "--validate", action="store_true",
        help="Include validation warnings in output",
    )

    args = parser.parse_args()

    try:
        result = parse_jira_id(args.jira_id)
    except ValueError as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)

    if args.validate:
        warnings = validate_jira_key(result["project"], result["number"])
        result["warnings"] = warnings

    print(json.dumps(result, indent=2))


if __name__ == "__main__":  # pragma: no cover
    main()
