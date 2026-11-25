---
name: weekly-update
description: Generate and publish a weekly work-activity update to the user's Confluence page. Use when the user says "update my weekly updates", "weekly update", "what did I do this week", "generate weekly summary", or "update my progress page". Gathers GitHub PRs, Slack messages, Google docs/slides, and calendar events, deduplicates against existing entries, and publishes to a Confluence page. Also use proactively at the end of the week or when the user mentions wanting to share what they shipped.
allowed-tools: Bash(python3:*) Bash(gh:*) Read Write Edit AskUserQuestion Agent Skill
user-invocable: true
argument-hint: "[--dry-run]"
---

# Weekly Update Generator

Gathers work activity from multiple sources, drafts a weekly update, and publishes it to a Confluence weekly updates page.

## Configuration

Read these from the environment. If any required value is missing, ask the user for it before starting, and suggest they export it in their shell profile.

| Variable | Required | Purpose |
|----------|----------|---------|
| `CONFLUENCE_BASE_URL` | yes | Cloud: `https://your-site.atlassian.net/wiki`. Server/Data Center: the site root |
| `CONFLUENCE_EMAIL` + `CONFLUENCE_API_TOKEN` | Cloud | Atlassian account email and an API token from https://id.atlassian.com/manage-profile/security/api-tokens |
| `CONFLUENCE_PAT` | Server/DC | Personal access token, used instead of email + API token |
| `WEEKLY_UPDATE_PAGE_ID` | yes | ID of the weekly updates page (the number in the page URL) |
| `WEEKLY_UPDATE_PROJECT` | no | Default project name for items without a bracket prefix. Ask the user if unset |

Scripts live in this skill's directory:
```
SCRIPTS="${SKILL_BASE_DIR}/scripts"
```

## Arguments

- `--dry-run`: Build the HTML update but do not publish to Confluence. Print the payload metadata instead.

## Workflow

### Step 1: Determine Date Range

Fetch the current Confluence page to find the most recent entry:

```bash
python3 ${SCRIPTS}/confluence_fetch.py --page-id $WEEKLY_UPDATE_PAGE_ID
```

The script outputs JSON with `page_id`, `title`, `version`, `body_html`, and `week_starts`. Each entry uses a single `<time>` tag with the Monday date. Use the most recent date to determine the last documented week. Calculate the current week's Monday date. If an entry already exists for the current week (check for placeholder text like "to fill in"), replace its `<ul>` content rather than creating a new `<h3>` block.

### Step 2: Gather Data from All Sources (in parallel)

Launch data gathering from all sources simultaneously. Skip any source whose tools are not available in this session and say which ones were skipped in the draft.

#### 2a. Pull Requests

Use the GitHub CLI for PRs the user opened or merged during the week:

```bash
gh search prs --author=@me --created=">=<YYYY-MM-DD>" --limit 100 \
    --json number,title,url,repository,state,createdAt,closedAt
gh search prs --author=@me --merged-at=">=<YYYY-MM-DD>" --limit 100 \
    --json number,title,url,repository,state,createdAt,closedAt
```

Merge the two lists by URL. Add `--owner <org>` if the user only wants PRs from certain orgs.

#### 2b. Presentations and Documents

If a Google Workspace MCP server is connected (tools for Gmail, Drive, and Docs), use it to find recent slides and docs:

1. **Presentations created/shared**: Gmail search `from:me (slides.google.com OR docs.google.com) after:<YYYY/MM/DD> before:<YYYY/MM/DD>`
2. **Docs with comments**: Gmail search `from:comments-noreply@docs.google.com after:<YYYY/MM/DD> before:<YYYY/MM/DD>`
3. **Recent presentations**: Drive query `modifiedTime > '<YYYY-MM-DD>' and mimeType = 'application/vnd.google-apps.presentation'`

For each discovered Google Doc/Slides URL, extract the document ID. Read the doc to get its title if it is not in the Gmail snippet.

#### 2c. Slack Messages

Use an `Agent` subagent to search Slack for work-related messages the user wrote during the week. The agent should invoke the `use-slack-api` skill to search Slack with these queries:

1. **Data & dashboards**: `from:me dashboard OR "data analysis" OR metrics OR experiment after:<YYYY-MM-DD>`
2. **Launches & announcements**: `from:me launched OR shipped OR deployed OR "go live" OR created after:<YYYY-MM-DD>`
3. **General work shares**: `from:me has:link after:<YYYY-MM-DD>` — to catch shared links to tools, docs, or artifacts

For each relevant message, extract:
- The channel name and message text
- Any links to dashboards, documents, or tools shared
- Brief summary of what was shared or announced

Only include substantive work items (e.g., "created this dashboard", "launched this feature", "shared analysis results"). Skip casual conversation, reactions, and thread replies that are just follow-ups.

#### 2d. Calendar Events

If a calendar tool is connected (Google Calendar MCP or similar), list events for the week:
- `time_min`: start of week (RFC3339)
- `time_max`: end of week (RFC3339)
- `max_results`: 50

Filter the results to include only relevant events:
- **Include**: Presentations given, team meetings, 1:1s with stakeholders, design reviews, readouts, planning sessions
- **Exclude**: Daily standups (unless the user presented), focus time blocks, lunch, personal events

Present the filtered calendar events as context for what the user worked on, not as line items in the update.

### Step 3: Cross-Reference and Deduplicate

Compare gathered data against the existing Confluence page content to avoid duplicating items already documented.

1. **Extract IDs from existing entries**: Parse `body_html` for PR links (`repo/pull/123`) and document titles from both:
   - The current week entry (if one exists)
   - The previous week entry

2. **Filter each gathered item by ID match**:
   - For PRs: if the PR URL or `repo/pull/123` appears in either entry, skip it
   - For docs: if a doc with the same title appears, skip it

3. **Present an "Excluded items" summary** showing what was filtered and why, so the user can re-include if needed.

### Step 4: Categorize by Project Name

Group work items by **project name**. Use `WEEKLY_UPDATE_PROJECT` as the **default project name** for all items unless a different project is clearly indicated by a bracket prefix in the PR title (e.g., `[Search]` → "Search"). If a PR title has no bracket prefix, assign it to the default project. Items with an explicit bracket prefix that differs from the default get their own top-level `<li>`.

Examples, with `WEEKLY_UPDATE_PROJECT=Checkout Revamp`:
- `[Checkout] Add saved card selector` → Project: **Checkout Revamp** (matches the default)
- `feat: update payment config` → Project: **Checkout Revamp** (no prefix, uses the default)
- `[Search] Fix result ranking` → Project: **Search** (different project)

Group PRs and docs under their project name. If multiple projects exist, each gets its own top-level `<li>`. Items that don't map to a clear project go under the default project.

### Step 5: Draft Update and Interactive Review

#### 5a. Present the full draft

Present the draft in markdown format showing:
- The week date range
- Each project with its items
- Links to PRs and documents

#### 5b. Per-item interactive review

Use `AskUserQuestion` to iterate through items. Batch related items (e.g., multiple PRs under the same project) into a single multi-select question.

For each item/group, offer:
- **Include** — Keep as-is
- **Exclude** — Remove from update
- **Edit** — User provides modified wording

#### 5c. Catch missed items

Ask one final question:
> "Are there any updates that were missed?"

Options:
- **No, looks complete** — Proceed with reviewed items
- **Yes, I have additions** — User describes missing items

#### 5d. Present final draft

Show the final draft with all decisions applied. Confirm before publishing.

### Step 6: Publish to Confluence

#### Build the HTML block

Use Confluence storage format. Each weekly entry uses an `<h3>` with a `<time>` tag for the week start date, followed by a `<ul>` with project items:

```html
<h3><span style="color:var(--ds-text,#333333);">Week of </span><span style="color:var(--ds-text,#333333);"> <time datetime="YYYY-MM-DD" /></span></h3>
<ul>
  <li>Project Name
    <ul>
      <li><a href="URL">repo/pull/123</a> - Description of the change</li>
    </ul>
  </li>
</ul>
```

Important formatting rules:
- Use `<h3>` for the week header, NOT `<p>` or `<em>`
- The `<time>` tag uses the Monday date of the week
- **Top-level `<li>` items are always the project name** (e.g., "Checkout Revamp", "Search", "Dashboards"), NOT generic categories like "Code Changes"
- Sub-items are nested `<ul>/<li>` with links and descriptions
- PR links use format: `<a href="URL">repo/pull/123</a> - Description`
- Document/dashboard links use: `<a href="URL">title</a> - Description`

#### Next-week placeholder

After building the HTML for the current week, also build a placeholder block for the **next week**. Calculate the next Monday date and create:

```html
<h3><span style="color:var(--ds-text,#333333);">Week of </span><span style="color:var(--ds-text,#333333);"> <time datetime="NEXT-MONDAY-DATE" /></span></h3>
<ul><li><em><span style="color:var(--ds-text,#333333);">(to fill in NEXT-FRIDAY-MONTH DAY)</span></em></li></ul>
```

This placeholder goes **above** the current week's entry so the page always has a next-week slot ready. Only add this placeholder if one does not already exist for the next week (check existing `<time>` tags).

#### Publish

1. Re-fetch the page to get the latest version:
   ```bash
   python3 ${SCRIPTS}/confluence_fetch.py --page-id $WEEKLY_UPDATE_PAGE_ID
   ```

2. Write current body and new HTML to temp files, then publish:
   ```bash
   python3 ${SCRIPTS}/confluence_publish.py \
       --page-id $WEEKLY_UPDATE_PAGE_ID \
       --current-version <version> \
       --current-body-file /tmp/confluence_current_body.html \
       --new-html-file /tmp/confluence_new_html.html \
       --title "<page title from fetch>" \
       --dry-run
   ```

3. If `--dry-run` was NOT passed, remove the `--dry-run` flag and publish for real.

4. Report the result with the `page_url` returned by the script.

#### Verify

Confirm the update succeeded by checking the response for the new version number.

## Important Notes

- Always present the draft for user review before publishing. Data sources can produce false positives.
- The user may have work items not captured by any automated source — always ask if anything is missing.
- Keep the writing style concise: bullet points with links, not verbose paragraphs.
- Calendar events serve as context for what the user worked on, not as direct line items.
- Never print or echo `CONFLUENCE_API_TOKEN` or `CONFLUENCE_PAT`.

## Error Recovery

| Issue | Fix |
|-------|-----|
| `confluence_fetch.py` returns HTTP 401/403 | Check `CONFLUENCE_EMAIL` / `CONFLUENCE_API_TOKEN` (or `CONFLUENCE_PAT`); API tokens expire, so create a new one if needed |
| HTTP 404 on fetch | Check `WEEKLY_UPDATE_PAGE_ID`, and that `CONFLUENCE_BASE_URL` ends in `/wiki` on Cloud |
| `confluence_publish.py` returns HTTP 409 (version conflict) | Re-fetch the page to get the latest version, then retry publish |
| `gh search prs` fails with auth error | Ask the user to run `! gh auth login` |
| No PRs returned | Confirm the date is `YYYY-MM-DD` and covers the right week; PRs in orgs the token cannot see are not returned |
| Slack search returns nothing | Verify `use-slack-api` auth is fresh; check the date range covers a workday |
| Google Workspace or calendar tools unavailable | Skip those sources and note it in the draft |
| Confluence HTML renders incorrectly | Inspect the published page; rebuild the `<h3>/<ul>` block manually and re-publish with `--dry-run` first |
| Placeholder for next week already exists | Skip adding a new placeholder; only the current week's `<ul>` is replaced |
