---
name: jira-api
description: Create, update, search, comment, transition, assign, and link Jira issues through the Jira REST API, plus sprints, comment edit/delete, field metadata, and bulk create. Works with Jira Cloud and Server/Data Center. Use when the user wants to "create jira ticket", "update jira issue", "search jira", "add comment to ticket", "edit jira comment", "delete jira comment", "list comments", "assign ticket", "move ticket to done", "bulk create jira tickets", "add issues to sprint", "link jira issues", "find jira field metadata", or provides an *.atlassian.net/browse URL.
---

# Jira Issue Manager

One script talks to the Jira REST API (v2) on Cloud or Server/Data Center. It
returns stable JSON, converts Markdown to Jira wiki markup, maps assignees to
the right identifier for the deployment, and handles the field traps below.

```bash
python3 ${SKILL_BASE_DIR}/scripts/jira.py <command> [options]
```

## Configuration

Read from the environment. If a required value is missing, ask the user for
it and suggest they export it in their shell profile. Never print or echo a
token.

| Variable | Required | Purpose |
|---|---|---|
| `JIRA_BASE_URL` | yes | Cloud: `https://your-site.atlassian.net`. Server/DC: the site root |
| `JIRA_EMAIL` + `JIRA_API_TOKEN` | Cloud | Atlassian account email and an API token from https://id.atlassian.com/manage-profile/security/api-tokens |
| `JIRA_PAT` | Server/DC | Personal access token, used instead of email + API token |
| `JIRA_STORY_POINTS_FIELD` | no | Custom field ID for story points (`--points`, `story_points` in output) |
| `JIRA_EPIC_LINK_FIELD` | no | Epic Link custom field. Unset means `--epic` sets `parent` (Cloud) |
| `JIRA_EPIC_NAME_FIELD` | no | Epic Name custom field, for older Jira that requires it on Epic create |
| `JIRA_SPRINT_FIELD` | no | Sprint custom field, shown in `get` output |
| `JIRA_DEPLOYMENT` | no | `cloud` or `server`, to override auto-detection |

Which deployment is in use: `JIRA_DEPLOYMENT=cloud|server` if set, else an
`*.atlassian.net` base URL means Cloud, else email + API token means Cloud and
`JIRA_PAT` means Server/DC. Set `JIRA_DEPLOYMENT=server` for a Server/DC site
that uses basic auth.

Custom field IDs differ per instance. Find them with `field-meta` (see below)
before setting the `*_FIELD` variables.

## Operations

### Get an issue

```bash
python3 .../jira.py get PROJ-1234
python3 .../jira.py get https://your-site.atlassian.net/browse/PROJ-1234
```

### Create an issue

```bash
python3 .../jira.py create \
  --project PROJ \
  --summary "Fix login bug" \
  --description "Users cannot log in when..." \
  --type Task \
  --assignee alice@example.com \
  --labels bug critical \
  --priority High
```

Required: `--project`, `--summary`. Default type is Task.

Epic:

```bash
python3 .../jira.py create --project PROJ --type Epic \
  --summary "Q1 Performance Goals" --epic-name "Q1 Performance"
```

`--epic-name` is only sent when `JIRA_EPIC_NAME_FIELD` is set and defaults to
the summary. Task under an epic: `--epic PROJ-1234`.

### Update an issue

```bash
python3 .../jira.py update PROJ-1234 --summary "Updated title" --priority Medium
```

### Search via JQL

```bash
python3 .../jira.py search "project = PROJ AND status = Open" --max-results 10
```

- `project = PROJ AND assignee = currentUser()`
- `project = PROJ AND sprint in openSprints()`
- `project = PROJ AND status != Done ORDER BY updated DESC`
- `project = PROJ AND labels = "tech-debt"`

### Add a comment

```bash
python3 .../jira.py comment PROJ-1234 "Fixed in PR #123"
```

Markdown is converted to Jira wiki markup before sending. `--raw` sends the
text verbatim (use it when you already wrote wiki markup).

### List, edit, delete comments

| Operation | Command |
|---|---|
| List comments | `jira.py comment-list PROJ-1234` |
| Edit a comment | `jira.py comment-edit PROJ-1234 15283524 "New text"` |
| Delete a comment | `jira.py comment-delete PROJ-1234 15283529` |

`comment-edit` accepts Markdown (auto-converted to wiki markup); `--raw` sends
verbatim. To merge two comments: edit the first with the combined body, then
delete the second.

### Assign an issue

```bash
python3 .../jira.py assign PROJ-1234 alice@example.com
```

Cloud assigns by `accountId`, so the script looks the user up by email or
display name first. Server/DC assigns by username.

### Transition (change status)

```bash
python3 .../jira.py transition PROJ-1234 --list
python3 .../jira.py transition PROJ-1234 --to "In Progress"
python3 .../jira.py transition PROJ-1234 --to Done
```

### Link issues

```bash
python3 .../jira.py link PROJ-1234 PROJ-1235 --link-type "Blocks"
```

Common types: `Blocks`, `Relates`, `Cloners`, `Duplicate`.

### Sprints

```bash
python3 .../jira.py sprint list --project PROJ
python3 .../jira.py sprint list --board-id 12345
python3 .../jira.py sprint add --sprint-id 84475 --issues PROJ-1234 PROJ-1235
```

`sprint list` needs `--board-id` or `--project` (the first board for the
project is used).

### Bulk create from JSON

```bash
python3 .../jira.py bulk-create tasks.json --project PROJ --epic PROJ-1234
```

```json
[
  {"summary": "Task 1", "description": "Details", "type": "Task"},
  {"summary": "Task 2", "type": "Story", "labels": ["feature"], "assignee": "alice@example.com"}
]
```

Each object may override `project`, `type`, `points`, `assignee`, `labels`,
`priority`, `description`, `epic`. `--project` is required unless every item
sets its own.

### Field metadata

```bash
python3 .../jira.py field-meta PROJ-1234
python3 .../jira.py field-meta PROJ-1234 --field customfield_10016
```

Reads `editmeta` off an existing issue in the target project. Without
`--field` it lists required fields with sample values; with `--field` it shows
one field's schema and allowed values. Use it to find the IDs for the
`JIRA_*_FIELD` variables.

## Custom fields

`--custom-field KEY=VALUE` on `create` / `update`, with an optional type hint:

| Type hint | Format | Produces |
|---|---|---|
| (none) | `customfield_X=text` | `"text"` |
| `:select` | `customfield_X:select=Option Name` | `{"value": "Option Name"}` |
| `:select-id` | `customfield_X:select-id=12345` | `{"id": "12345"}` |
| `:json` | `customfield_X:json=[{"key":"K"}]` | parsed raw JSON |

Confirm a field ID with `field-meta` before relying on it.

## Parse issue IDs

```bash
python3 .../scripts/parse_jira_id.py --id PROJ-1234
python3 .../scripts/parse_jira_id.py --id https://your-site.atlassian.net/browse/ENG-456
python3 .../scripts/parse_jira_id.py --id PROJ-1234 --validate
```

Returns `project`, `number`, `full_id`, `url`, `input_format`. URLs are
accepted from any `*.atlassian.net` site or the host in `JIRA_BASE_URL`.
`url` is built from `JIRA_BASE_URL` when set, else from the input URL; it is
`null` for a bare key with no `JIRA_BASE_URL`.

## Gotchas

- **Wiki markup, not Markdown.** The v2 API stores rich text as wiki markup on
  both Cloud and Server/DC, which is why the script converts Markdown first.
  Reads come back as wiki markup strings.
- **No `name` on Cloud users.** Cloud returns `displayName` / `emailAddress`
  only, and assigns by `accountId`.
- **Cloud search has no `total`.** Cloud's `/search/jql` is paginated without
  a count, so `total` falls back to the number of issues on the page. Don't
  read it as a corpus-wide count.
- **Epic Link is gone on Cloud.** Cloud links issues to epics through
  `parent`. Leave `JIRA_EPIC_LINK_FIELD` unset there; set it on Server/DC.
- **Unknown fields fail the request.** A wrong custom field ID gives HTTP 400.
  Check it with `field-meta`.

## Error handling

| Error | Cause | Fix |
|---|---|---|
| `Set JIRA_BASE_URL` / `Set JIRA_EMAIL + JIRA_API_TOKEN` | Config missing | Export the variables from the Configuration table |
| HTTP 401 | Bad or expired token, or wrong email | Create a new API token / PAT |
| HTTP 403 | Project permissions | Ask the project admin |
| HTTP 404 | Bad issue key or base URL | Verify with `search "key = X"`; check `JIRA_BASE_URL` |
| HTTP 400 | Bad field name / project / type | `field-meta` to inspect |
| `--points needs JIRA_STORY_POINTS_FIELD` | Story points field not configured | Find it with `field-meta`, then export it |
| Transition not found | Wrong status name | `transition X --list` |
| `accountId not found` | No Cloud user matches | Use their exact email |
