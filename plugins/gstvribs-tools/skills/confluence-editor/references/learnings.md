# Learnings

Lessons from running bulk edits against real Confluence pages.

## Macro find/replace is fragile

- Whitespace, attribute order, and entity encoding can vary in Confluence storage format HTML
- For complex macro replacement (info panels, structured macros), prefer a `--body-file` full body update over `--find/--replace`
- Always extract exact HTML from a real page via `confluence.py get PAGE --body-only` rather than handwriting HTML
- Test with `--dry-run` before batch runs
- `difflib.SequenceMatcher` in `find_near_matches()` has O(n²) complexity — it can hang on pages over ~50k chars

## Batch operations

- Run in chunks of 10-20 pages with delays between requests to avoid rate limits (HTTP 429); `batch_update.py` retries 429s with backoff, but a delay avoids most of them
- Log both successful and skipped pages — silent skips make debugging impossible
- Confluence may normalize whitespace between saves — refetch before each edit instead of reusing an old body

## Escape `&` in XHTML attributes

- Titles in `ri:content-title` and other attributes must escape `&` as `&amp;`
- Confluence returns HTTP 400 "Error parsing xhtml: Unexpected close tag" for an unescaped `&` in an XML attribute
- Use `html.escape(title, quote=True)` before inserting a title into an XHTML template

## `--no-fix-lists` workaround

- The automatic `fix_broken_lists()` merge can produce HTTP 400 on pages with complex nested macros between list items
- If a `--body-file` update fails with a parse error, retry with `--no-fix-lists`
