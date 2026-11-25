#!/usr/bin/env python3
"""Confluence page editor via the REST API.

Subcommands:
  get          - Fetch a page (markdown or storage format)
  update       - Update an existing page's content
  create       - Create a new page under a parent
  move         - Move a page under a new parent
  upload-image - Upload an image as a page attachment
  search       - Search a page body for text patterns
  children     - List child pages of a given page
  search-cql   - Search for pages by title or content using Confluence CQL

Config (environment):
  CONFLUENCE_BASE_URL     Cloud: https://your-site.atlassian.net/wiki
                          Server/Data Center: the site root
  CONFLUENCE_EMAIL +
  CONFLUENCE_API_TOKEN    Cloud basic auth
  CONFLUENCE_PAT          Server/Data Center personal access token (bearer)
"""

import argparse
import base64
import difflib
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid


class ConfluenceError(Exception):
    """A Confluence request failed. `status` holds the HTTP code when there is one."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def base_url():
    """Confluence base URL from CONFLUENCE_BASE_URL, without a trailing slash."""
    url = os.environ.get("CONFLUENCE_BASE_URL", "").strip()
    if not url:
        raise ConfluenceError(
            "Set CONFLUENCE_BASE_URL (e.g. https://your-site.atlassian.net/wiki)")
    return url.rstrip("/")


def get_auth_header():
    """Authorization header value from the environment.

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
    raise ConfluenceError(
        "Set CONFLUENCE_EMAIL + CONFLUENCE_API_TOKEN (Cloud) "
        "or CONFLUENCE_PAT (Server/Data Center)")


def _open(req, timeout=60):
    """Send a prepared request and return parsed JSON ({} for an empty body)."""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        detail = body[:500]
        try:
            detail = json.loads(body).get("message", detail)
        except (json.JSONDecodeError, AttributeError):
            pass
        raise ConfluenceError(f"HTTP {e.code}: {detail}", status=e.code)
    except urllib.error.URLError as e:
        raise ConfluenceError(f"Could not reach Confluence: {e.reason}")
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise ConfluenceError(f"Non-JSON response: {raw[:200]!r}")


def api_request(method, path, auth, data=None):
    """Make an authenticated request to the Confluence REST API."""
    req = urllib.request.Request(f"{base_url()}{path}", method=method)
    req.add_header("Authorization", auth)
    req.add_header("Accept", "application/json")
    req.add_header("Content-Type", "application/json")
    if data:
        req.data = json.dumps(data).encode("utf-8")
    return _open(req)


def page_url(page_id, doc=None):
    """Browser URL for a page, preferring the webui link from an API response."""
    web = ((doc or {}).get("_links") or {}).get("webui", "")
    if web:
        return f"{base_url()}{web}"
    return f"{base_url()}/pages/viewpage.action?pageId={page_id}"


def fetch_content(page_id, auth, ancestors=False):
    """Fetch a page with body, version and space (and ancestors if asked)."""
    expand = "body.storage,version,space" + (",ancestors" if ancestors else "")
    return api_request("GET", f"/rest/api/content/{page_id}?expand={expand}", auth)


def put_content(page_id, title, body, current_version, message, auth, space_key=None):
    """Write a page body/title in ONE call. Returns the API response."""
    payload = {
        "id": page_id,
        "type": "page",
        "title": title,
        "space": {"key": space_key},
        "body": {"storage": {"value": body, "representation": "storage"}},
        "version": {"number": current_version + 1, "message": message},
    }
    return api_request("PUT", f"/rest/api/content/{page_id}", auth, payload)


def extract_page_id(page_ref):
    """Extract page ID from a URL or raw ID string."""
    if "pageId=" in page_ref:
        return page_ref.split("pageId=")[-1].split("&")[0]
    if "/pages/" in page_ref:
        parts = page_ref.split("/pages/")
        if len(parts) > 1:
            return parts[1].split("/")[0]
    # Assume raw ID
    return page_ref.strip()


def fix_broken_lists(html):
    """Fix ordered lists broken by block elements (code macros, panels, etc.).

    Confluence strips the start= attribute on <ol> elements. When a block
    element like a code macro sits between two <ol> tags, the second list
    restarts numbering at 1. The fix is to merge them into a single <ol> by
    embedding the block element inside the preceding <li>.

    Returns (fixed_html, num_fixes).
    """
    # Pattern: closing </li></ol>, one or more block-level macros, then
    # opening <ol> of the next list. We move the macros inside the last
    # <li> and remove the </ol>...<ol> boundary.
    pattern = re.compile(
        r'</li>\s*</ol>'
        r'(\s*(?:<ac:structured-macro\b[^>]*>.*?</ac:structured-macro>\s*)+)'
        r'<ol[^>]*>',
        re.DOTALL
    )

    fixes = 0

    def _merge(m):
        nonlocal fixes
        fixes += 1
        macros = m.group(1).strip()
        return f'\n{macros}</li>'

    # Apply iteratively — fixing one break may reveal another.
    prev = None
    while prev != html:
        prev = html
        html = pattern.sub(_merge, html)

    return html, fixes


def cmd_get(args):
    """Fetch a page and print its content."""
    auth = get_auth_header()
    page_id = extract_page_id(args.page)
    data = fetch_content(page_id, auth, ancestors=args.ancestors)

    output = {
        "id": data["id"],
        "title": data["title"],
        "version": data["version"]["number"],
        "space": data["space"]["key"],
        "url": page_url(data["id"], data),
    }

    if args.ancestors:
        output["ancestors"] = [
            {"id": a["id"], "title": a["title"]}
            for a in data.get("ancestors", [])
        ]

    body_val = data["body"]["storage"]["value"]

    if args.body_only:
        # Print raw body to stdout (no JSON wrapping) for piping
        print(body_val)
        return

    if args.format == "storage":
        output["body"] = body_val
    else:
        # Return storage format with a note — markdown conversion is lossy
        output["body_storage"] = body_val
        output["note"] = "Body is in Confluence storage format (HTML + Atlassian macros)"

    print(json.dumps(output, indent=2))


def find_near_matches(needle, haystack, context=80):
    """Find the closest match location when an exact match fails.

    Uses difflib.SequenceMatcher for fuzzy matching, then falls back to
    prefix-based search. Returns a diagnostic string showing where the
    closest partial match is and what differs.
    """
    lines = []

    # Try difflib SequenceMatcher for best fuzzy match
    sm = difflib.SequenceMatcher(None, needle, haystack)
    best_match = sm.find_longest_match(0, len(needle), 0, len(haystack))

    if best_match.size >= 10:
        match_pct = (best_match.size / len(needle)) * 100
        lines.append(f"  Best fuzzy match ({match_pct:.0f}% of find string, {best_match.size} chars) at body position {best_match.b}:")
        start = max(0, best_match.b - 20)
        end = min(len(haystack), best_match.b + best_match.size + context)
        snippet = haystack[start:end]
        lines.append(f"  ...{snippet!r}...")

        # Show what differs before and after the matching region
        if best_match.a > 0:
            # Characters in needle before the match didn't match
            needle_before = needle[:best_match.a][-40:]
            body_before = haystack[max(0, best_match.b - len(needle_before)):best_match.b]
            if needle_before != body_before:
                lines.append(f"  Mismatch BEFORE matched region (needle offset {best_match.a}):")
                lines.append(f"    Expected: {needle_before!r}")
                lines.append(f"    Got:      {body_before!r}")

        needle_after_start = best_match.a + best_match.size
        body_after_start = best_match.b + best_match.size
        if needle_after_start < len(needle):
            expected = needle[needle_after_start:needle_after_start + 40]
            got = haystack[body_after_start:body_after_start + 40]
            lines.append(f"  Mismatch AFTER matched region (needle offset {needle_after_start}):")
            lines.append(f"    Expected: {expected!r}")
            lines.append(f"    Got:      {got!r}")
    else:
        # Fall back to prefix search
        best_pos = -1
        best_len = 0
        for length in range(min(len(needle), 200), 10, -5):
            prefix = needle[:length]
            pos = haystack.find(prefix)
            if pos >= 0:
                best_pos = pos
                best_len = length
                break

        if best_pos >= 0:
            match_pct = (best_len / len(needle)) * 100
            lines.append(f"  Closest partial match ({match_pct:.0f}% of find string) at position {best_pos}:")
            start = max(0, best_pos - 20)
            end = min(len(haystack), best_pos + best_len + context)
            snippet = haystack[start:end]
            lines.append(f"  ...{snippet!r}...")
            if best_len < len(needle):
                got = haystack[best_pos + best_len:best_pos + best_len + 40]
                expected = needle[best_len:best_len + 40]
                lines.append(f"  Mismatch at offset {best_len}:")
                lines.append(f"    Expected: {expected!r}")
                lines.append(f"    Got:      {got!r}")
        else:
            first_line = needle.split("\n")[0][:60]
            if first_line in haystack:
                pos = haystack.find(first_line)
                lines.append(f"  First line found at position {pos}, but full match failed.")
                lines.append(f"  Check for whitespace/entity differences in subsequent lines.")
            else:
                lines.append(f"  No partial match found. First 60 chars of find string:")
                lines.append(f"    {needle[:60]!r}")

    return "\n".join(lines)


def cmd_update(args):
    """Update an existing page's content."""
    auth = get_auth_header()
    page_id = extract_page_id(args.page)

    # Fetch current version
    current = fetch_content(page_id, auth)
    current_version = current["version"]["number"]
    current_body = current["body"]["storage"]["value"]
    title = args.title if hasattr(args, 'title') and args.title else current["title"]
    space_key = current["space"]["key"]

    # Resolve find/replace from files if specified
    find_str = args.find
    replace_str = args.replace
    find_file = getattr(args, 'find_file', None)
    replace_file = getattr(args, 'replace_file', None)
    replacements_file = getattr(args, 'replacements_file', None)
    if find_file and isinstance(find_file, str):
        with open(find_file, "r") as f:
            find_str = f.read()
    if replace_file and isinstance(replace_file, str):
        with open(replace_file, "r") as f:
            replace_str = f.read()

    if args.body_file:
        with open(args.body_file, "r") as f:
            new_body = f.read()
    elif replacements_file:
        # Apply multiple find/replace pairs from a JSON file in a single update
        with open(replacements_file, "r") as f:
            pairs = json.load(f)
        if not isinstance(pairs, list) or not pairs:
            print("Error: --replacements-file must contain a non-empty JSON array", file=sys.stderr)
            sys.exit(1)
        new_body = current_body
        total_replacements = 0
        for i, pair in enumerate(pairs):
            find_val = pair.get("find", "")
            replace_val = pair.get("replace", "")
            if not find_val:
                print(f"Error: pair {i} missing 'find' key", file=sys.stderr)
                sys.exit(1)
            if find_val not in new_body:
                print(f"Error: pair {i} --find string not found in page body", file=sys.stderr)
                print(f"  find: {find_val[:100]!r}", file=sys.stderr)
                print(find_near_matches(find_val, new_body), file=sys.stderr)
                sys.exit(1)
            count = new_body.count(find_val)
            new_body = new_body.replace(find_val, replace_val)
            total_replacements += count
            print(f"Pair {i}: replaced {count} occurrence(s)", file=sys.stderr)
        print(f"Total: {total_replacements} replacement(s) across {len(pairs)} pair(s)", file=sys.stderr)
    elif find_str and replace_str is not None:
        if find_str not in current_body:
            print(f"Error: --find string not found in page body", file=sys.stderr)
            print(f"Page: {title} (v{current_version})\n", file=sys.stderr)
            print(find_near_matches(find_str, current_body), file=sys.stderr)
            sys.exit(1)
        count = current_body.count(find_str)
        new_body = current_body.replace(find_str, replace_str)
        print(f"Replaced {count} occurrence(s)", file=sys.stderr)
    elif args.title and args.title != current["title"]:
        # Title-only rename: keep body unchanged
        new_body = current_body
    else:
        print("Error: Provide either --body-file, --replacements-file, --find/--replace, or --title", file=sys.stderr)
        sys.exit(1)

    if not args.no_fix_lists:
        new_body, list_fixes = fix_broken_lists(new_body)
        if list_fixes:
            print(f"Auto-fixed {list_fixes} broken ordered list(s) (block elements splitting <ol>)", file=sys.stderr)

    if new_body == current_body and title == current["title"]:
        print("No changes detected, skipping update.", file=sys.stderr)
        sys.exit(0)

    if getattr(args, 'dry_run', False):
        # Show unified diff of changes without actually updating
        old_lines = current_body.splitlines(keepends=True)
        new_lines = new_body.splitlines(keepends=True)
        diff = difflib.unified_diff(old_lines, new_lines,
                                    fromfile=f"{title} (v{current_version})",
                                    tofile=f"{title} (v{current_version + 1})")
        diff_text = "".join(diff)
        if title != current["title"]:
            print(f"Title change: {current['title']!r} → {title!r}", file=sys.stderr)
        if diff_text:
            print(diff_text)
        else:
            print("Body unchanged (title-only change).", file=sys.stderr)
        return

    message = args.message or "Updated via confluence-editor skill"
    result = put_content(
        page_id, title, new_body, current_version, message,
        auth, space_key=space_key,
    )
    print(json.dumps({
        "status": "success",
        "title": result["title"],
        "version": result["version"]["number"],
        "url": page_url(page_id, result),
    }, indent=2))


def upload_attachment(page_id, file_path, auth, filename=None):
    """Upload a file as a page attachment (multipart PUT).

    Returns (filename, download_url) on success.
    PUT creates the attachment or adds a new version if the filename exists.
    """
    if filename is None:
        filename = os.path.basename(file_path)
    with open(file_path, "rb") as f:
        content = f.read()
    ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        f"{base_url()}/rest/api/content/{page_id}/child/attachment",
        data=body, method="PUT",
    )
    req.add_header("Authorization", auth)
    req.add_header("Accept", "application/json")
    req.add_header("X-Atlassian-Token", "nocheck")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    data = _open(req)

    if data.get("results"):
        att = data["results"][0]
    elif "id" in data:
        att = data
    else:
        raise ConfluenceError(f"Upload failed: {json.dumps(data)[:500]}")
    dl = att.get("_links", {}).get("download", "")
    download_url = f"{base_url()}{dl}" if dl else ""
    return att["title"], download_url


def download_url_to_temp(url):
    """Download a remote image URL to a temp file.

    Returns (temp_path, filename). Caller must delete temp_path when done.
    """
    # Derive filename from URL path
    path = url.split("?")[0].split("#")[0]
    filename = os.path.basename(path) or "image.png"
    # Ensure it has an image extension
    valid_ext = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")
    if not any(filename.lower().endswith(e) for e in valid_ext):
        filename += ".png"
    suffix = os.path.splitext(filename)[1]
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, os.fdopen(fd, "wb") as out:
            shutil.copyfileobj(resp, out)
    except (urllib.error.URLError, ValueError) as e:
        os.unlink(tmp_path)
        print(f"Download failed: {e}", file=sys.stderr)
        sys.exit(1)
    if os.path.getsize(tmp_path) == 0:
        os.unlink(tmp_path)
        print(f"Downloaded file is empty (URL may be invalid)", file=sys.stderr)
        sys.exit(1)
    return tmp_path, filename


def cmd_upload_image(args):
    """Upload an image as a page attachment and print storage-format snippet."""
    auth = get_auth_header()
    page_id = extract_page_id(args.page)

    if not args.file and not args.url:
        print("Error: Provide either --file or --url", file=sys.stderr)
        sys.exit(1)

    tmp_path = None
    try:
        if args.url:
            tmp_path, default_name = download_url_to_temp(args.url)
            file_path = tmp_path
            fname = args.filename or default_name
        else:
            file_path = args.file
            fname = args.filename or os.path.basename(args.file)

        att_name, download_url = upload_attachment(page_id, file_path, auth, filename=fname)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

    # Build storage-format snippet
    attrs = ""
    if args.width:
        attrs += f' ac:width="{args.width}"'
    storage_format = f'<ac:image{attrs}><ri:attachment ri:filename="{att_name}"/></ac:image>'

    print(json.dumps({
        "status": "uploaded",
        "filename": att_name,
        "storage_format": storage_format,
        "page_url": page_url(page_id),
    }, indent=2))


def cmd_move(args):
    """Move a page under a new parent."""
    auth = get_auth_header()
    page_id = extract_page_id(args.page)
    parent_id = extract_page_id(args.parent)

    # Fetch current version
    current = api_request("GET", f"/rest/api/content/{page_id}?expand=version", auth)
    current_version = current["version"]["number"]

    payload = {
        "id": page_id,
        "type": "page",
        "title": current["title"],
        "version": {"number": current_version + 1},
        "ancestors": [{"id": parent_id}],
    }

    result = api_request("PUT", f"/rest/api/content/{page_id}", auth, payload)

    # Verify new hierarchy
    verify = api_request("GET", f"/rest/api/content/{page_id}?expand=ancestors", auth)
    ancestors = [{"id": a["id"], "title": a["title"]} for a in verify.get("ancestors", [])]

    print(json.dumps({
        "status": "moved",
        "title": result["title"],
        "version": result["version"]["number"],
        "new_parent": parent_id,
        "ancestors": ancestors,
        "url": page_url(page_id, result),
    }, indent=2))


def cmd_create(args):
    """Create a new page."""
    auth = get_auth_header()

    if args.body_file:
        with open(args.body_file, "r") as f:
            body = f.read()
    elif args.body:
        body = args.body
    else:
        body = "<p>Page created via confluence-editor skill.</p>"

    if not args.no_fix_lists:
        body, list_fixes = fix_broken_lists(body)
        if list_fixes:
            print(f"Auto-fixed {list_fixes} broken ordered list(s) (block elements splitting <ol>)", file=sys.stderr)

    payload = {
        "type": "page",
        "title": args.title,
        "space": {"key": args.space},
        "body": {
            "storage": {
                "value": body,
                "representation": "storage"
            }
        }
    }

    if args.parent_id:
        payload["ancestors"] = [{"id": extract_page_id(args.parent_id)}]

    result = api_request("POST", "/rest/api/content", auth, payload)

    print(json.dumps({
        "status": "created",
        "id": result["id"],
        "title": result["title"],
        "url": page_url(result["id"], result),
    }, indent=2))


def cmd_search(args):
    """Search a page body for a text pattern and show context."""
    auth = get_auth_header()
    page_id = extract_page_id(args.page)
    data = fetch_content(page_id, auth)
    body = data["body"]["storage"]["value"]
    title = data["title"]
    version = data["version"]["number"]

    pattern = args.pattern
    context = args.context

    if args.regex:
        try:
            matches = list(re.finditer(pattern, body))
        except re.error as e:
            print(f"Invalid regex: {e}", file=sys.stderr)
            sys.exit(1)
        positions = [(m.start(), m.end()) for m in matches]
    else:
        positions = []
        start = 0
        while True:
            pos = body.find(pattern, start)
            if pos < 0:
                break
            positions.append((pos, pos + len(pattern)))
            start = pos + 1

    print(f"Page: {title} (v{version})", file=sys.stderr)
    print(f"Body length: {len(body)} chars", file=sys.stderr)
    print(f"Matches: {len(positions)}\n", file=sys.stderr)

    for i, (start_pos, end_pos) in enumerate(positions, 1):
        ctx_start = max(0, start_pos - context)
        ctx_end = min(len(body), end_pos + context)
        snippet = body[ctx_start:ctx_end]
        print(f"--- Match {i} at pos {start_pos}-{end_pos} ---")
        if args.raw:
            print(repr(snippet))
        else:
            print(f"...{snippet}...")
        print()

    if not positions:
        print("No matches found.", file=sys.stderr)
        # Show helpful diagnostics
        if not args.regex:
            first_word = pattern.split()[0] if pattern.strip() else pattern[:20]
            if first_word in body:
                pos = body.find(first_word)
                print(f"  First word '{first_word}' found at pos {pos}. Mismatch in subsequent text.", file=sys.stderr)
                print(f"  Context: ...{body[pos:pos+200]!r}...", file=sys.stderr)


def list_child_pages(page_id, auth, limit=100):
    """Direct child pages of `page_id` as [{id, title, version, url}].

    Shared by `children` and batch_update.py. Pages through all results.
    """
    children = []
    start = 0
    while True:
        data = api_request(
            "GET",
            f"/rest/api/content/{page_id}/child/page"
            f"?limit={limit}&start={start}&expand=version",
            auth,
        )
        batch = data.get("results", [])
        for child in batch:
            children.append({
                "id": str(child["id"]),
                "title": child["title"],
                "version": (child.get("version") or {}).get("number"),
                "url": page_url(child["id"], child),
            })
        if len(batch) < limit:
            break
        start += limit
    return children


def cmd_children(args):
    """List child pages of a given page."""
    auth = get_auth_header()
    page_id = extract_page_id(args.page)
    children = list_child_pages(page_id, auth, limit=args.limit or 100)

    print(json.dumps({
        "parent_id": page_id,
        "count": len(children),
        "children": children,
    }, indent=2))


def build_cql(title=None, text=None, space=None, parent_id=None, cql=None):
    """Combine search filters into one CQL string (raw `cql` overrides the rest)."""
    if cql:
        return cql
    cql_parts = []
    if title:
        escaped = title.replace('"', '\\"')
        cql_parts.append(f'title="{escaped}"')
    if text:
        escaped = text.replace('"', '\\"')
        cql_parts.append(f'text~"{escaped}"')
    if space:
        cql_parts.append(f'space="{space}"')
    if parent_id:
        cql_parts.append(f'ancestor={extract_page_id(parent_id)}')
    return " AND ".join(cql_parts)


def search_cql(cql, auth, limit=25):
    """Run a CQL content search, following `next` links up to `limit` results.

    Returns (results, total).
    """
    path = f"/rest/api/content/search?cql={urllib.parse.quote(cql)}&limit={limit}"
    results, total = [], None
    while path and len(results) < limit:
        data = api_request("GET", path, auth)
        if total is None:
            total = data.get("totalSize")
        results.extend({
            "id": str(page["id"]),
            "title": page["title"],
            "type": page.get("type", "page"),
            "url": page_url(page["id"], page),
        } for page in data.get("results", []))
        path = (data.get("_links") or {}).get("next")
    results = results[:limit]
    return results, total if total is not None else len(results)


def cmd_search_cql(args):
    """Search for pages using Confluence CQL (Content Query Language)."""
    cql = build_cql(args.title, args.text, args.space, args.parent_id, args.cql)
    if not cql:
        print("Error: Provide --title, --text, --space, --parent-id, or --cql", file=sys.stderr)
        sys.exit(1)

    auth = get_auth_header()
    results, total = search_cql(cql, auth, limit=args.limit or 25)

    print(json.dumps({
        "cql": cql,
        "count": len(results),
        "total": total,
        "results": results,
    }, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Confluence page editor")
    sub = parser.add_subparsers(dest="command", required=True)

    # get
    p_get = sub.add_parser("get", help="Fetch a page")
    p_get.add_argument("page", help="Page ID or URL")
    p_get.add_argument("--format", choices=["storage", "info"], default="info",
                       help="Output format (default: info)")
    p_get.add_argument("--ancestors", action="store_true",
                       help="Include page ancestors (hierarchy path)")
    p_get.add_argument("--body-only", action="store_true",
                       help="Print raw body to stdout (no JSON wrapping)")

    # update
    p_update = sub.add_parser("update", help="Update an existing page")
    p_update.add_argument("page", help="Page ID or URL")
    p_update.add_argument("--body-file", help="File containing new page body (storage format HTML)")
    p_update.add_argument("--find", help="String to find in current body")
    p_update.add_argument("--replace", help="Replacement string (use with --find)")
    p_update.add_argument("--find-file", help="Read --find string from file (avoids shell escaping)")
    p_update.add_argument("--replace-file", help="Read --replace string from file (avoids shell escaping)")
    p_update.add_argument("--replacements-file", help="JSON file with array of {find, replace} pairs — applies all in one update")
    p_update.add_argument("--title", help="New title for the page (rename)")
    p_update.add_argument("--message", "-m", help="Version message")
    p_update.add_argument("--dry-run", action="store_true",
                          help="Show unified diff of changes without updating")
    p_update.add_argument("--no-fix-lists", action="store_true",
                          help="Disable auto-fix for ordered lists broken by block elements")

    # move
    p_move = sub.add_parser("move", help="Move a page under a new parent")
    p_move.add_argument("page", help="Page ID or URL to move")
    p_move.add_argument("parent", help="New parent page ID or URL")

    # create
    p_create = sub.add_parser("create", help="Create a new page")
    p_create.add_argument("--title", required=True, help="Page title")
    p_create.add_argument("--space", required=True, help="Space key (e.g., DOCS)")
    p_create.add_argument("--parent-id", help="Parent page ID or URL")
    p_create.add_argument("--body-file", help="File containing page body (storage format HTML)")
    p_create.add_argument("--body", help="Inline page body (storage format HTML)")
    p_create.add_argument("--no-fix-lists", action="store_true",
                          help="Disable auto-fix for ordered lists broken by block elements")

    # search
    p_search = sub.add_parser("search", help="Search a page body for text")
    p_search.add_argument("page", help="Page ID or URL")
    p_search.add_argument("pattern", help="Text or regex pattern to search for")
    p_search.add_argument("--regex", action="store_true", help="Treat pattern as regex")
    p_search.add_argument("--context", type=int, default=80, help="Context chars around match (default: 80)")
    p_search.add_argument("--raw", action="store_true", help="Show matches as repr() for debugging entities")

    # children
    p_children = sub.add_parser("children", help="List child pages")
    p_children.add_argument("page", help="Parent page ID or URL")
    p_children.add_argument("--limit", type=int, default=100, help="Max results (default: 100)")

    # search-cql
    p_cql = sub.add_parser("search-cql", help="Search pages by title/content using CQL")
    p_cql.add_argument("--title", help="Exact title match")
    p_cql.add_argument("--text", help="Full-text search")
    p_cql.add_argument("--space", help="Restrict to space key (e.g., DOCS)")
    p_cql.add_argument("--parent-id", help="Restrict to descendants of page")
    p_cql.add_argument("--cql", help="Raw CQL query (overrides other filters)")
    p_cql.add_argument("--limit", type=int, default=25, help="Max results (default: 25)")

    # upload-image
    p_upload = sub.add_parser("upload-image", help="Upload an image to a page")
    p_upload.add_argument("page", help="Page ID or URL")
    p_upload.add_argument("--file", help="Local file path")
    p_upload.add_argument("--url", help="Remote image URL to download and attach")
    p_upload.add_argument("--filename", help="Override attachment filename")
    p_upload.add_argument("--width", type=int, help="Display width in pixels")

    args = parser.parse_args()
    try:
        {"get": cmd_get, "update": cmd_update, "move": cmd_move,
         "create": cmd_create, "upload-image": cmd_upload_image,
         "search": cmd_search, "children": cmd_children,
         "search-cql": cmd_search_cql}[args.command](args)
    except ConfluenceError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
