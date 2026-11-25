# Batch Operations

`scripts/batch_update.py` applies the same find/replace edits to many pages and
writes each page **once**, so every page gets exactly one new version.

## Choosing pages

Pass exactly one of:

| Flag | Pages |
|---|---|
| `--pages "111,222"` | These page IDs or URLs |
| `--parent-id 123` | Direct children of page 123 |
| `--ancestor-id 123` | Every descendant of page 123 (CQL `ancestor = 123`) |
| `--cql '...'` | Whatever the CQL query returns |

`--limit` caps how many pages `--ancestor-id` and `--cql` return (default 200).

## Giving the edits

```bash
# One pair
python3 batch_update.py --parent-id 123 --find "old" --replace "new" --dry-run

# Several pairs, applied in order (later pairs see earlier results)
cat > /tmp/pairs.json <<'JSON'
[
  {"find": "Old Product", "replace": "New Product"},
  {"find": "old-product.example.com", "replace": "new-product.example.com"}
]
JSON
python3 batch_update.py --ancestor-id 123 --replacements-file /tmp/pairs.json -m "Rename product" -v
```

Pages with no matches are reported as `SKIP` and not written. Errors on one
page do not stop the run; they are listed at the end and the script exits 1.

## Options

| Flag | Effect |
|---|---|
| `--dry-run` | Report what would change; with `-v`, print a unified diff per page |
| `-m, --message` | Version message (default: "Batch update via confluence-editor skill") |
| `--delay` | Seconds between page writes (default 0.5) |
| `--no-fix-lists` | Skip the broken-`<ol>` auto-merge |
| `-v, --verbose` | Per-pair counts and list-fix notes |

HTTP 429 responses are retried up to three times with exponential backoff.

## Pattern matching pitfalls

- `--find` requires an **exact** match on the storage format, including whitespace (`\n` vs `\n\n`) and entities (`&amp;`, `&quot;`)
- Use `confluence.py search <page> "text" --raw` to see the exact bytes before writing a find string
- Anchor short strings with surrounding tags: `--find "beta"` also rewrites `beta-2`

## Moving pages

```bash
python3 confluence.py move <page_id> <new_parent_id>
```

This calls `PUT /rest/api/content/{id}` with `ancestors: [{id: newParentId}]`.
Check the result with `confluence.py get <page_id> --ancestors`.

## Useful storage-format patterns

`ac:link` with custom display text (show `/deploy` instead of the page title):

```html
<ac:link>
  <ri:page ri:content-title="Deploy Guide" />
  <ac:plain-text-link-body><![CDATA[/deploy]]></ac:plain-text-link-body>
</ac:link>
```

An info panel linking back to a parent page:

```html
<ac:structured-macro ac:name="info" ac:schema-version="1">
  <ac:rich-text-body><p>
    <ac:link><ri:page ri:content-title="Team Handbook" /></ac:link>
    →
    <ac:link><ri:page ri:content-title="Onboarding" /></ac:link>
  </p></ac:rich-text-body>
</ac:structured-macro>
```

`ri:content-title` links resolve by title, and Confluence updates them when the
target page is renamed. Plain text and CDATA mentions need manual edits.
