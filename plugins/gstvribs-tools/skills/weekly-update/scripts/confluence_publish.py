#!/usr/bin/env python3
"""Build and publish an update to a Confluence page.

Usage (direct args mode):
    python3 confluence_publish.py --page-id 123456789 \\
        --current-version 42 --current-body-file /tmp/body.html \\
        --new-html-file /tmp/new_entry.html --title "Weekly updates"

    python3 confluence_publish.py --page-id 123456789 \\
        --current-version 42 --current-body-file /tmp/body.html \\
        --new-html-file /tmp/new_entry.html --title "Weekly updates" \\
        --insert-after '<time datetime=' --dry-run

Usage (input file mode):
    python3 confluence_publish.py --page-id 123456789 --input-file /tmp/input.json

Input file JSON format:
{
    "current_version": 42,
    "current_body": "<existing HTML>",
    "new_html": "<new entry HTML to insert>",
    "title": "Weekly updates"
}
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils import api_request, error_exit, get_base_url, json_output


def find_insertion_point(body_html, insert_after=None):
    """Find the insertion point in the page body.

    If insert_after is provided, search for that pattern and insert after it.
    Otherwise, insert after the shortlink info macro (before the first <h3>).
    If no macro found, insert at position 0.
    """
    if insert_after:
        idx = body_html.find(insert_after)
        if idx != -1:
            return idx + len(insert_after)

    # Insert after the shortlink info macro, before the first <h3>
    match = re.search(r'</ac:structured-macro>', body_html)
    if match:
        return match.end()

    # Fallback: insert before the first <h3>
    match = re.search(r'<h3>', body_html)
    if match:
        return match.start()

    return 0


def build_payload(current_version, title, current_body, new_html, insert_after=None):
    """Build the Confluence REST API update payload.

    Inserts new_html at the appropriate position in current_body.
    """
    insert_idx = find_insertion_point(current_body, insert_after)
    updated_body = current_body[:insert_idx] + new_html + current_body[insert_idx:]

    return {
        "version": {"number": current_version + 1},
        "title": title,
        "type": "page",
        "body": {
            "storage": {
                "value": updated_body,
                "representation": "storage",
            }
        },
    }


def load_input_data(args):
    """Load input data from either --input-file or direct CLI args."""
    if args.input_file:
        try:
            with open(args.input_file, "r") as f:
                input_data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            error_exit(f"Failed to read input file: {e}")

        required = ["current_version", "current_body", "new_html", "title"]
        for key in required:
            if key not in input_data:
                error_exit(f"Input file missing required key: '{key}'")
        return input_data

    if not all([args.current_version, args.title]):
        error_exit(
            "Either --input-file or (--current-version + --current-body-file "
            "+ --new-html-file + --title) are required"
        )

    input_data = {
        "current_version": args.current_version,
        "title": args.title,
    }

    if args.current_body_file:
        try:
            with open(args.current_body_file, "r") as f:
                input_data["current_body"] = f.read()
        except OSError as e:
            error_exit(f"Failed to read current body file: {e}")
    else:
        error_exit("--current-body-file is required when not using --input-file")

    if args.new_html_file:
        try:
            with open(args.new_html_file, "r") as f:
                input_data["new_html"] = f.read()
        except OSError as e:
            error_exit(f"Failed to read new HTML file: {e}")
    else:
        error_exit("--new-html-file is required when not using --input-file")

    return input_data


def publish(page_id, args, base_url, dry_run, insert_after=None):
    """Load input data, build payload, and publish to Confluence."""
    input_data = load_input_data(args)

    payload = build_payload(
        input_data["current_version"],
        input_data["title"],
        input_data["current_body"],
        input_data["new_html"],
        insert_after,
    )

    if dry_run:
        json_output({
            "success": True,
            "dry_run": True,
            "new_version": input_data["current_version"] + 1,
            "payload_size": len(json.dumps(payload)),
            "body_size": len(payload["body"]["storage"]["value"]),
        })
        return

    url = f"{base_url}/rest/api/content/{page_id}"
    resp = api_request("PUT", url, data=payload, timeout=60)

    new_version = resp.get("version", {}).get("number", input_data["current_version"] + 1)
    page_url = resp.get("_links", {}).get("base", base_url) + resp.get("_links", {}).get("webui", f"/pages/{page_id}")

    json_output({
        "success": True,
        "new_version": new_version,
        "page_url": page_url,
    })


def main():
    parser = argparse.ArgumentParser(description="Build and publish update to Confluence page.")
    parser.add_argument("--page-id", required=True, help="Confluence page ID")
    parser.add_argument("--input-file",
                        help="JSON file with current_version, current_body, new_html, title")
    parser.add_argument("--current-version", type=int,
                        help="Current page version number")
    parser.add_argument("--current-body-file",
                        help="File containing current page body HTML")
    parser.add_argument("--new-html-file",
                        help="File containing new HTML entry to insert")
    parser.add_argument("--title",
                        help="Page title")
    parser.add_argument("--insert-after",
                        help="Pattern to insert after (default: insert before first entry)")
    parser.add_argument("--base-url",
                        help="Confluence base URL (default: $CONFLUENCE_BASE_URL)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Build payload but don't publish")
    args = parser.parse_args()

    base_url = None if args.dry_run else get_base_url(args.base_url)
    publish(args.page_id, args, base_url, args.dry_run, args.insert_after)


if __name__ == "__main__":
    main()
