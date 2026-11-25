#!/usr/bin/env python3
"""Batch find/replace across many Confluence pages — one version bump per page.

Pick the target pages with any one of:
  --pages        Comma-separated page IDs or URLs
  --parent-id    Direct children of a page
  --ancestor-id  Every descendant of a page (CQL `ancestor =`)
  --cql          Any CQL query

Give the edits with --find/--replace, or --replacements-file for several pairs.
All pairs for a page are applied in memory, then the page is written once.

Examples:
  # Preview a rename across every page under a parent
  python3 batch_update.py --ancestor-id 123456 --find "Old Name" --replace "New Name" --dry-run

  # Apply several pairs to specific pages
  python3 batch_update.py --pages "111,222,333" --replacements-file /tmp/pairs.json -m "Rename"

  # Pages found by CQL
  python3 batch_update.py --cql 'space = DOCS AND title ~ "Runbook"' --find "v1" --replace "v2"
"""

import argparse
import difflib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import confluence  # noqa: E402

MAX_RETRIES = 3
RETRY_DELAY = 2


def with_retry(fn, *args, max_retries=MAX_RETRIES, retry_delay=RETRY_DELAY, **kwargs):
    """Call fn, retrying with exponential backoff on HTTP 429."""
    for attempt in range(max_retries):
        try:
            return fn(*args, **kwargs)
        except confluence.ConfluenceError as e:
            if e.status != 429 or attempt == max_retries - 1:
                raise
            delay = retry_delay * (2 ** attempt)
            print(f"  Rate limited, retrying in {delay}s "
                  f"(attempt {attempt + 1}/{max_retries})...", file=sys.stderr)
            time.sleep(delay)


def load_pairs(args):
    """Return the list of {find, replace} pairs from the CLI args."""
    if args.replacements_file:
        with open(args.replacements_file) as f:
            pairs = json.load(f)
        if not isinstance(pairs, list) or not pairs:
            raise ValueError("--replacements-file must contain a non-empty JSON array")
        for i, pair in enumerate(pairs):
            if not pair.get("find"):
                raise ValueError(f"pair {i} missing 'find' key")
        return [{"find": p["find"], "replace": p.get("replace", "")} for p in pairs]
    if args.find and args.replace is not None:
        return [{"find": args.find, "replace": args.replace}]
    raise ValueError("Provide --find/--replace or --replacements-file")


def resolve_targets(args, auth):
    """Return [(page_id, title)] for the selected pages."""
    if args.pages:
        ids = [confluence.extract_page_id(p) for p in args.pages.split(",") if p.strip()]
        return [(pid, None) for pid in ids]
    if args.parent_id:
        parent = confluence.extract_page_id(args.parent_id)
        return [(c["id"], c["title"]) for c in confluence.list_child_pages(parent, auth)]
    cql = args.cql or f"ancestor = {confluence.extract_page_id(args.ancestor_id)} AND type = page"
    results, _ = confluence.search_cql(cql, auth, limit=args.limit)
    return [(r["id"], r["title"]) for r in results]


def apply_pairs(body, pairs):
    """Apply pairs sequentially. Returns (new_body, total_count, per_pair_counts)."""
    counts = []
    for pair in pairs:
        n = body.count(pair["find"])
        counts.append(n)
        if n:
            body = body.replace(pair["find"], pair["replace"])
    return body, sum(counts), counts


def process_page(page_id, pairs, auth, message, dry_run=False, fix_lists=True, verbose=False):
    """Edit one page. Returns ("OK" | "SKIP" | "DRY", title, replacement_count)."""
    current = with_retry(confluence.fetch_content, page_id, auth)
    title = current["title"]
    version = current["version"]["number"]
    old_body = current["body"]["storage"]["value"]

    new_body, total, counts = apply_pairs(old_body, pairs)
    if not total:
        return "SKIP", title, 0
    if verbose:
        for i, n in enumerate(counts):
            print(f"    pair {i}: {n} occurrence(s)")
    if fix_lists:
        new_body, fixes = confluence.fix_broken_lists(new_body)
        if fixes and verbose:
            print(f"    auto-fixed {fixes} broken ordered list(s)")

    if dry_run:
        if verbose:
            diff = difflib.unified_diff(
                old_body.splitlines(keepends=True), new_body.splitlines(keepends=True),
                fromfile=f"{title} (v{version})", tofile=f"{title} (v{version + 1})")
            sys.stdout.writelines(diff)
        return "DRY", title, total

    with_retry(confluence.put_content, page_id, title, new_body, version, message,
               auth, space_key=current["space"]["key"])
    return "OK", title, total


def run(args):
    try:
        pairs = load_pairs(args)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    auth = confluence.get_auth_header()
    targets = resolve_targets(args, auth)
    if not targets:
        print("No pages matched.", file=sys.stderr)
        return

    message = args.message or "Batch update via confluence-editor skill"
    changed = skipped = 0
    errors = []
    for i, (page_id, title) in enumerate(targets):
        label = title or page_id
        try:
            status, title, n = process_page(
                page_id, pairs, auth, message,
                dry_run=args.dry_run, fix_lists=not args.no_fix_lists, verbose=args.verbose)
        except confluence.ConfluenceError as e:
            print(f"  ERROR {label}: {e}")
            errors.append(f"{label}: {e}")
            continue
        if status == "SKIP":
            print(f"  SKIP  {title} (no matches)")
            skipped += 1
        else:
            print(f"  {'WOULD' if status == 'DRY' else 'OK   '} {title} ({n} replacement(s))")
            changed += 1
        if args.delay and not args.dry_run and i < len(targets) - 1:
            time.sleep(args.delay)

    verb = "would change" if args.dry_run else "changed"
    print(f"\n{changed} {verb}, {skipped} skipped, {len(errors)} errors")
    if errors:
        for err in errors:
            print(f"  {err}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Batch find/replace across Confluence pages (one version per page).")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--pages", help="Comma-separated page IDs or URLs")
    target.add_argument("--parent-id", help="Direct children of this page")
    target.add_argument("--ancestor-id", help="All descendants of this page")
    target.add_argument("--cql", help="CQL query selecting the pages")
    parser.add_argument("--find", help="Text to find (storage format)")
    parser.add_argument("--replace", help="Replacement text")
    parser.add_argument("--replacements-file",
                        help="JSON array of {find, replace} pairs, applied in order")
    parser.add_argument("--message", "-m", help="Version message")
    parser.add_argument("--dry-run", action="store_true", help="Report what would change without writing")
    parser.add_argument("--delay", type=float, default=0.5,
                        help="Seconds between page updates (default: 0.5)")
    parser.add_argument("--limit", type=int, default=200,
                        help="Max pages from --ancestor-id/--cql (default: 200)")
    parser.add_argument("--no-fix-lists", action="store_true",
                        help="Disable auto-fix for ordered lists broken by block elements")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show per-pair counts and diffs")
    args = parser.parse_args()

    try:
        run(args)
    except confluence.ConfluenceError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
