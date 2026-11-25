---
name: confluence-editor
description: Read and edit Confluence pages through the REST API - storage-format round trips, find/replace with diff previews, one version per edit, CQL search, attachments, page moves, and batch edits across many pages. Use when the user wants to "edit a confluence page", "update confluence page", "create confluence page", "read confluence page", "modify confluence page", "search confluence", "move a confluence page", "upload an image to confluence", or provides an atlassian.net/wiki URL or a Confluence page URL.
---

# Confluence Editor

Reads and writes Confluence pages through the Confluence REST API
(`/rest/api/content`). Works with Confluence Cloud and Server/Data Center.

## Configuration

Read these from the environment. If any required value is missing, ask the
user for it and suggest they export it in their shell profile.

| Variable | Required | Purpose |
|---|---|---|
| `CONFLUENCE_BASE_URL` | yes | Cloud: `https://your-site.atlassian.net/wiki`. Server/Data Center: the site root |
| `CONFLUENCE_EMAIL` + `CONFLUENCE_API_TOKEN` | Cloud | Atlassian account email and an API token from https://id.atlassian.com/manage-profile/security/api-tokens |
| `CONFLUENCE_PAT` | Server/DC | Personal access token, used instead of email + API token |

Never print or echo `CONFLUENCE_API_TOKEN` or `CONFLUENCE_PAT`.

## The script

Use the script for anything that edits. It adds storage-format handling,
find/replace, diff previews, the broken-`<ol>` auto-fix, and the
one-version-per-edit guarantee:

```bash
SCRIPTS="${SKILL_BASE_DIR}/scripts"
python3 $SCRIPTS/confluence.py <command> [options]
```

Python 3 standard library only, no installs.

## Operations

### Get a page

```bash
python3 $SCRIPTS/confluence.py get <page_id_or_url>
python3 $SCRIPTS/confluence.py get <page_id_or_url> --format storage
python3 $SCRIPTS/confluence.py get <page_id_or_url> --ancestors
python3 $SCRIPTS/confluence.py get <page_id_or_url> --body-only > /tmp/page.html
```

Accepts page IDs, `.../wiki/spaces/<KEY>/pages/<id>/...` URLs, or
`?pageId=<id>` URLs.

### Update a page

Single find/replace:

```bash
python3 $SCRIPTS/confluence.py update <page> --find "<old HTML>" --replace "<new HTML>" -m "Why"
```

Use `--find-file` / `--replace-file` when the markup contains HTML entities or
Unicode that is awkward to quote in a shell.

Preview without writing:

```bash
python3 $SCRIPTS/confluence.py update <page> --find "old" --replace "new" --dry-run
```

Rename (optionally alongside a body edit):

```bash
python3 $SCRIPTS/confluence.py update <page> --title "New Title" -m "Renamed"
```

`-m` is stored as the version comment in page history.

### One API call per page

**Never call `update` twice on the same page.** Each call bumps the version.
Batch instead — all three forms below produce exactly **one** version:

Multiple find/replace pairs:

```bash
cat > /tmp/replacements.json <<'EOF'
[
  {"find": "old 1", "replace": "new 1"},
  {"find": "old 2", "replace": "new 2"}
]
EOF
python3 $SCRIPTS/confluence.py update <page> --replacements-file /tmp/replacements.json -m "Summary"
```

Pairs apply sequentially in memory, so later pairs see earlier results.

Large rewrite — download, edit locally as much as you like, upload once:

```bash
python3 $SCRIPTS/confluence.py get <page> --body-only > /tmp/page.html
# ...edit /tmp/page.html freely (free, no API calls)...
python3 $SCRIPTS/confluence.py update <page> --body-file /tmp/page.html -m "Summary"
```

### Create a page

```bash
python3 $SCRIPTS/confluence.py create --title "My Page" --space DOCS \
  --parent-id 123456 --body "<h2>Section</h2><p>Content.</p>"
python3 $SCRIPTS/confluence.py create --title "My Page" --space DOCS --body-file /path/page.html
```

### Move a page

```bash
python3 $SCRIPTS/confluence.py move <page> <new_parent>
```

Prints the new ancestor chain so you can confirm the move.

### Search

Within one page's body:

```bash
python3 $SCRIPTS/confluence.py search <page> "text"
python3 $SCRIPTS/confluence.py search <page> "text" --raw          # show HTML entities
python3 $SCRIPTS/confluence.py search <page> "pat.*ern" --regex
```

Across pages via CQL:

```bash
python3 $SCRIPTS/confluence.py search-cql --title "Page Title"
python3 $SCRIPTS/confluence.py search-cql --text "term" --space DOCS
python3 $SCRIPTS/confluence.py search-cql --parent-id 123456
python3 $SCRIPTS/confluence.py search-cql --cql 'space = DOCS AND title ~ "Guide"'
```

### List child pages

```bash
python3 $SCRIPTS/confluence.py children <page> [--limit 50]
```

Direct children only.

### Images and attachments

```bash
python3 $SCRIPTS/confluence.py upload-image <page> --file shot.png [--width 600]
python3 $SCRIPTS/confluence.py upload-image <page> --url https://example.com/chart.png
```

Prints a `storage_format` snippet (`<ac:image>...`) to paste into the body with
`update`. Uploading a filename that already exists adds a new version of that
attachment.

## Storage format

Confluence storage format is XHTML plus Atlassian macros. The script reads and
writes it end to end, so macros, CDATA and `ac:` elements survive a full-body
round trip.

See `references/confluence-storage-format.md` for macro/table/panel patterns.

**Ordered-list pitfall:** a block element between two `<ol>` tags makes
Confluence restart numbering at 1. `update` and `create` auto-detect and merge
those lists; disable with `--no-fix-lists`.

## Mermaid diagrams

Render a diagram to PNG, upload it, then embed the snippet:

```bash
python3 $SCRIPTS/mermaid_embedder.py --input /tmp/diagram.mmd --page-id <id> --json
python3 $SCRIPTS/confluence.py upload-image <id> --file <png_path from the JSON>
```

Needs a renderer on `PATH`: `mmdr` (optionally with the `cairosvg` Python
package for sharper text) or mermaid-cli (`npm install -g @mermaid-js/mermaid-cli`).

## Batch operations

`scripts/batch_update.py` applies the same edits to many pages, one version per
page. Pick pages by ID list, parent, ancestor, or CQL:

```bash
python3 $SCRIPTS/batch_update.py --ancestor-id 123456 --find "old" --replace "new" --dry-run -v
python3 $SCRIPTS/batch_update.py --pages "111,222" --replacements-file /tmp/pairs.json -m "Summary"
python3 $SCRIPTS/batch_update.py --cql 'space = DOCS AND label = "runbook"' --find "v1" --replace "v2"
```

Always `--dry-run` first. See `references/batch-operations.md` and
`references/learnings.md`.

## Gotchas

- **HTML entities in `--find`.** Match the *storage* format (`&quot;`, `&amp;`,
  `&lt;`), not the rendered text. Use `search <page> "text" --raw` to see exact
  bytes, or `--find-file` to sidestep shell escaping.
- **Substring over-matching.** `--find "beta"` also rewrites `beta-2`.
  Include surrounding tags or delimiters to anchor it.
- **`get` cannot look up by title** — use `search-cql --title`.
- **Cloud base URL needs `/wiki`.** Without it every call returns 404.
- **`ri:content-title` auto-resolves.** After renaming a child page, Confluence
  updates link references in parents; only plain text and CDATA need manual edits.

## Error handling

| Error | Cause | Fix |
|---|---|---|
| `Set CONFLUENCE_BASE_URL` / `Set CONFLUENCE_EMAIL + ...` | Config missing | Ask the user for the values and export them |
| HTTP 401 | Bad or expired API token / PAT | Create a new token and update the env var |
| HTTP 403 | No permission on the page or space | Ask the space admin |
| HTTP 404 | Wrong page ID, no access, or Cloud base URL missing `/wiki` | Check `CONFLUENCE_BASE_URL`; resolve the page by title via `search-cql` |
| HTTP 409 | Version conflict | Re-fetch and retry |
| HTTP 400 `Error parsing xhtml` | Invalid storage markup (often an unescaped `&`) | Fix the markup; retry with `--no-fix-lists` if the list merge caused it |
| HTTP 429 | Rate limited | Wait and retry; for batches, raise `--delay` |
| `--find string not found` | Body doesn't match | `get --format storage` to see exact markup |
| `Could not render mermaid diagram` | No renderer installed | Install `mmdr` or mermaid-cli |
