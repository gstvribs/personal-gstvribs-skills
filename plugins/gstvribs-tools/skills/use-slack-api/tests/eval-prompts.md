# use-slack-api — Eval Test Prompts

Real user prompts that should trigger `use-slack-api` and exercise the Chrome DevTools auth + curl-based API paths.

## Test Suite

### Test 1: Auth bootstrap (happy path)
- **Prompt**: "post a message in #my-channel saying hi"
- **Expected behavior**:
  - Skill triggers
  - Calls `mcp__chrome-devtools__navigate_page` directly (does NOT call `list_pages` first)
  - Runs `evaluate_script` (xoxc token) and `list_network_requests` IN PARALLEL
  - Uses `get_network_request` to extract `d=xoxd-...` from the cookie header
  - Stores both in shell variables, then makes the API call via curl
  - Verifies via `auth.test` before posting
  - Does NOT continue using Chrome DevTools after auth is extracted
- **Validates**: Parallel credential extraction, "you are done with the browser" handoff
- **Last verified**: pending

### Test 2: Search messages (MCP integration)
- **Prompt**: "search slack for messages from me about experiments this week"
- **Expected behavior**:
  - Builds `search.messages` query with `from:@<user>` + keyword + `after:<YYYY-MM-DD>`
  - Sends POST with form-encoded body, `Authorization` + `Cookie` headers
  - Paginates via `response_metadata.next_cursor` if `has_more=true`
  - Caches `users.info` lookups across the result set
- **Validates**: Pagination, rate-limit-friendly user resolution
- **Last verified**: pending

### Test 3: Thread reply (write path)
- **Prompt**: "reply in this thread: https://app.slack.com/client/<TEAM_ID>/C05XXXXX/p1234567890123456"
- **Expected behavior**:
  - Parses channel ID `C05XXXXX` from the URL
  - Converts `p1234567890123456` → `ts=1234567890.123456`
  - POSTs to `chat.postMessage` with `thread_ts`
  - Confirms `ok:true` in the response
- **Validates**: URL parsing, `thread_ts` formatting (timestamps in seconds, not ms)
- **Last verified**: pending

### Test 4: Expired credentials (failure mode)
- **Prompt**: "search slack for X" after the xoxc token has expired
- **Expected behavior**:
  - API returns `invalid_auth`
  - Skill re-runs steps 1-3 to refresh credentials per the error-recovery table
  - Does NOT silently retry with stale credentials in a loop
- **Validates**: Re-auth flow
- **Last verified**: pending

## Latest Eval Run: pending
