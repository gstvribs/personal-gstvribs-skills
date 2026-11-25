# personal-gstvribs-skills

Personal Claude Code plugin marketplace for Gustavo Miranda.

## Installation

```bash
# Add as a marketplace
/plugin marketplace add gstvribs/personal-gstvribs-skills

# Install the plugin
/plugin install gstvribs-tools@personal-gstvribs-skills
```

## Plugins

### gstvribs-tools

Weekly updates, Confluence and Jira automation, Slack-to-PR, writing, planning, and productivity skills.

#### Skills

| Skill | Description | Invoke |
|-------|-------------|--------|
| **weekly-update** | Gathers GitHub PRs, Slack messages, Google docs/slides, and calendar events, deduplicates against the page, and publishes a formatted weekly update to a Confluence page. Configured with `CONFLUENCE_*` and `WEEKLY_UPDATE_*` env vars. | `/gstvribs-tools:weekly-update [--dry-run]` |
| **slack-to-pr** | Turn a Slack thread (bug report, feature ask, or in-Slack review comments) into a structured plan and a draft PR. Fetches the thread via `use-slack-api`, classifies it, infers the target repo, gets approval on the plan, implements, and opens the PR with `gh pr create`. Refuses to ship code when the thread is ambiguous. | `/gstvribs-tools:slack-to-pr <slack thread URL>` |
| **confluence-editor** | Read and edit Confluence pages over the REST API: storage-format round-tripping, find/replace with one version bump per page, batch edits across a page tree or CQL query, CQL search, attachments, page moves, and Mermaid diagram embedding. | "edit confluence page" |
| **jira-api** | Create, update, search (JQL), comment, transition, assign, and link Jira issues, plus sprints, comment edit/delete, field metadata, and bulk create. Converts Markdown to Jira wiki markup. | "create jira ticket" |
| **humanizer** | Rewrite AI-sounding text so it reads like Gustavo wrote it, without changing what it says. Ships a `VOICE.md` profile measured from his own prompts (lowercase openers, no em dashes, ` - ` as connector, no "let's"), a four-register map (chat / PR / doc / review comment), and the full 25-pattern catalog. | "humanize this" |
| **grill-me** | Interview the user relentlessly about a plan or design until a shared understanding is reached | "grill me" |
| **grill-with-docs** | Grill the user against the project's `CONTEXT.md` glossary and ADRs, updating docs inline as decisions crystallise | "grill me with docs" |
| **caveman** | Ultra-compressed response mode that cuts token usage ~75% while preserving technical accuracy | "caveman mode" |
| **handoff** | Create a concise "START HERE" brief for handing a session off to a new agent | "handoff" |
| **use-slack-api** | Authenticate via Chrome DevTools and call any Slack API endpoint with curl - search, read, post, export conversations | `/gstvribs-tools:use-slack-api` |

> `grill-me`, `grill-with-docs`, and `caveman` are vendored (MIT) from [mattpocock/skills](https://github.com/mattpocock/skills).
> `humanizer` is adapted (MIT) from [blader/humanizer](https://github.com/blader/humanizer), with the voice profile derived locally.

## Configuration

The Atlassian skills read credentials from environment variables. On Cloud one API token (https://id.atlassian.com/manage-profile/security/api-tokens) works for both.

```bash
export CONFLUENCE_BASE_URL=https://<your-site>.atlassian.net/wiki
export CONFLUENCE_EMAIL=you@example.com
export CONFLUENCE_API_TOKEN=...          # or CONFLUENCE_PAT on Server/Data Center
export WEEKLY_UPDATE_PAGE_ID=...         # weekly-update only
export JIRA_BASE_URL=https://<your-site>.atlassian.net
export JIRA_EMAIL=you@example.com
export JIRA_API_TOKEN=...                # or JIRA_PAT on Server/Data Center
```

See each skill's `SKILL.md` for optional settings (Jira custom field IDs, default project).

## Structure

```
.claude-plugin/
  marketplace.json              # Marketplace registry
plugins/
  gstvribs-tools/
    .claude-plugin/
      plugin.json               # Plugin metadata
    skills/
      weekly-update/
        SKILL.md
        scripts/                # Confluence fetch/publish (stdlib only)
      slack-to-pr/
        SKILL.md
        evals/                  # Thread fixtures + mock repos
      confluence-editor/
        SKILL.md
        references/
        scripts/                # confluence.py, batch_update.py, mermaid_embedder.py + tests
      jira-api/
        SKILL.md
        scripts/                # jira.py, markdown_to_jira.py, parse_jira_id.py + tests
      humanizer/
        SKILL.md
        VOICE.md                # Measured voice profile
        references/patterns.md
        scripts/profile_voice.py
      grill-me/SKILL.md
      grill-with-docs/
      caveman/SKILL.md
      productivity/handoff/SKILL.md
      use-slack-api/SKILL.md
```
