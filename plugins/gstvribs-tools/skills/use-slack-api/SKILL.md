---
name: use-slack-api
description: Authenticate via browser session and call any Slack API endpoint with curl. Use when the user says "read slack messages", "post to slack", "search slack", "get channel history", "export slack conversations", "reply in thread", "resolve slack user", or any call to a Slack API endpoint. Also use when another skill needs Slack data (e.g., summarizing activity, triaging channels, exporting conversations). Covers auth via Chrome DevTools MCP and direct curl calls.
---

# Slack API

Authenticate via browser session credentials, then call any Slack API endpoint with curl.

## Authentication

`<TEAM_ID>` is your workspace ID (starts with `T` or `E`). It is the first path segment after `/client/` when you open Slack in the browser. If the user gave a Slack URL, take it from there.

### Step 1: Navigate to Slack

Use Chrome DevTools MCP. Call `navigate_page` directly — do NOT call `list_pages` first (the MCP auto-selects a page).

```
Tool: mcp__chrome-devtools__navigate_page
type: "url"
url: "https://app.slack.com/client/<TEAM_ID>/"
```

If redirected to an SSO login, inform the user and wait for authentication.

### Step 2: Extract Credentials (parallel)

Once Slack loads, it makes API requests automatically. Run these two calls **in parallel**:

**Call A** — `evaluate_script` to get the xoxc token:

```javascript
() => {
  const localConfig = JSON.parse(localStorage.getItem('localConfig_v2'));
  return localConfig?.teams?.['<TEAM_ID>']?.token;
}
```

**Call B** — `list_network_requests` (filter `fetch`) to find any Slack API request's `reqid`.

### Step 3: Extract Cookie

Use `get_network_request` with the `reqid` from Call B. Extract the `d=xoxd-...` value from the `cookie` request header.

The `d` cookie is HTTPOnly (invisible to JavaScript) — network request inspection is the only way to read it.

### Done — Use curl

Store both credentials in shell variables. **You are done with the browser.**

```bash
SLACK_TOKEN="xoxc-..."
SLACK_COOKIE="d=xoxd-..."

curl -s -X POST "https://slack.com/api/<METHOD>" \
  -H "Authorization: Bearer $SLACK_TOKEN" \
  -H "Cookie: $SLACK_COOKIE" \
  -d "channel=C12345&limit=200"
```

## API Quick Reference

All endpoints use POST. Pass params as form-encoded body (`-d`). Parse responses with `python3 -m json.tool` or `python3 -c "import json,sys; ..."`.

| Endpoint | Key Params | Notes |
|----------|-----------|-------|
| `auth.test` | _(none)_ | Verify credentials |
| `conversations.list` | `types`, `limit`, `cursor`, `exclude_archived` | Paginated. No name filter — match client-side |
| `conversations.history` | `channel`, `oldest`, `latest`, `limit`, `cursor` | Timestamps in **seconds**. Returns newest-first |
| `conversations.replies` | `channel`, `ts`, `limit`, `cursor` | `ts` = parent message timestamp. First reply is parent — use `.slice(1)` |
| `users.info` | `user` | Returns `real_name`, `name`, etc. |
| `chat.postMessage` | `channel`, `text`, `thread_ts` | Post a message. Use `thread_ts` to reply in thread |
| `search.messages` | `query`, `count`, `sort`, `sort_dir` | Full-text search across channels |
| `reactions.add` | `channel`, `timestamp`, `name` | Add emoji reaction |

### Pagination

Many endpoints return paginated results. Check `has_more` and use `response_metadata.next_cursor`:

```bash
# First page
curl -s -X POST "https://slack.com/api/conversations.history" \
  -H "Authorization: Bearer $SLACK_TOKEN" \
  -H "Cookie: $SLACK_COOKIE" \
  -d "channel=C12345&limit=200&oldest=$OLDEST&latest=$LATEST"

# Subsequent pages (if has_more=true)
curl -s -X POST "https://slack.com/api/conversations.history" \
  -H "Authorization: Bearer $SLACK_TOKEN" \
  -H "Cookie: $SLACK_COOKIE" \
  -d "channel=C12345&limit=200&cursor=$NEXT_CURSOR"
```

### Rate Limiting

- Process thread replies in batches of 15-20 with 200ms delays between batches
- If rate limited (HTTP 429), back off and retry after `Retry-After` header value
- Cache user resolutions (`users.info`) to avoid duplicate lookups

### Resolving Channel Names to IDs

There is no direct name-to-ID lookup endpoint. Two approaches:

1. **Search**: Use `search.messages` or `search.all` with the channel name — results include channel metadata
2. **List**: Paginate `conversations.list` and match on `name` field (slow for large workspaces)
3. **URL**: If user provides a Slack URL like `https://app.slack.com/client/<TEAM_ID>/C0123456789`, extract the channel ID directly

## Common Patterns

### Export Channel Conversations to JSON

For each channel:
1. Resolve channel name to ID
2. `conversations.history` with `oldest`/`latest` timestamps (paginate)
3. For messages with `reply_count > 0`, fetch `conversations.replies`
4. Resolve user IDs via `users.info` (cache across channels)
5. Assemble JSON and write with `Write` tool

Output to `~/slack_conversations/<YYYY-MM-DD>-slack-conversations.json`.

### Post a Reply in a Thread

```bash
curl -s -X POST "https://slack.com/api/chat.postMessage" \
  -H "Authorization: Bearer $SLACK_TOKEN" \
  -H "Cookie: $SLACK_COOKIE" \
  -H "Content-Type: application/json" \
  -d '{"channel":"C12345","thread_ts":"1234567890.123456","text":"Reply text here"}'
```

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `invalid_auth` | Credentials expired. Re-run authentication steps 1-3 |
| Token not in localStorage | User may need to reload Slack page |
| SSO redirect | Ask user to complete MFA, then retry |
| Rate limited (429) | Add delays between requests, reduce batch size |
| Empty messages | Check timestamps are in **seconds** not milliseconds |
| No fetch requests in network tab | Reload the Slack page — it always makes API calls on load |
