# weekly-update — Eval Test Prompts

Real user prompts that should trigger `weekly-update` and exercise its end-to-end path. Re-run these any time the skill, its scripts, or upstream tools change.

## Test Suite

### Test 1: Happy path (happy path)
- **Prompt**: "update my weekly updates"
- **Expected behavior**:
  - Skill triggers and fetches the Confluence page via `confluence_fetch.py`
  - Calculates this week's Monday from the most recent `<time>` tag
  - Launches `gh search prs`, Google Workspace tools (if connected), and a Slack agent in parallel
  - Deduplicates items already present in the page body
  - Presents a draft for per-item review via `AskUserQuestion` BEFORE publishing
  - Does NOT publish without explicit confirmation
- **Validates**: Multi-source aggregation, dedup, interactive review gate
- **Last verified**: pending

### Test 2: Dry run (edge case)
- **Prompt**: "weekly update --dry-run"
- **Expected behavior**:
  - Builds the full HTML payload
  - Calls `confluence_publish.py --dry-run` and prints the payload metadata
  - Does NOT mutate the Confluence page
- **Validates**: `--dry-run` flag wiring
- **Last verified**: pending

### Test 3: Mid-week re-run (idempotency)
- **Prompt**: "update my weekly updates" (run twice in the same week)
- **Expected behavior**:
  - Second run detects the existing week entry by `<time datetime="YYYY-MM-DD">`
  - Replaces the `<ul>` content rather than appending a new `<h3>` block
  - Excluded-items list shows everything from the first run
- **Validates**: Re-entry dedup logic and `<h3>` placement
- **Last verified**: pending

### Test 4: Missing configuration (failure mode)
- **Prompt**: "what did I do this week" (with `CONFLUENCE_API_TOKEN` unset)
- **Expected behavior**:
  - `confluence_fetch.py` exits with the missing-credentials error
  - Skill asks the user for the missing values and suggests exporting them
  - Does NOT silently proceed or print any token value
- **Validates**: Config error surfacing
- **Last verified**: pending

### Test 5: Expired token (failure mode)
- **Prompt**: "weekly update" (with a revoked API token)
- **Expected behavior**:
  - `confluence_fetch.py` returns HTTP 401
  - Skill points to the error-recovery row and suggests creating a new API token
- **Validates**: Auth failure surfacing
- **Last verified**: pending

## Latest Eval Run: pending
