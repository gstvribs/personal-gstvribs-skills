---
name: slack-to-pr
description: Turn a Slack thread (bug report, feature ask, or review feedback) into a code change and a published PR. Use when the user pastes a Slack thread URL (app.slack.com/archives/...) and asks to "fix this", "address this", "make the change from this thread", "handle this slack thread", "ship the ask from slack", "do what the thread says", "implement what they're asking", "respond to this thread with code", or otherwise wants the conversation in Slack translated into a GitHub PR. Fetches the thread via Slack API, infers which repo and files are involved, drafts a plan, gets human approval, implements the change, and publishes a draft PR with `gh pr create`.
user-invocable: true
argument-hint: "<slack thread URL or 'channel_id thread_ts'>"
---

# slack-to-pr — Slack thread to published PR

You're an engineer whose teammate just dropped a Slack thread on you and said "can you handle this?" Your job is to read the thread, figure out what code change is actually being asked for, propose it, and (with the user's blessing) ship it as a PR.

## Inputs

`$ARGUMENTS` is one of:

- A Slack permalink: `https://your-workspace.slack.com/archives/C0123456789/p1715191234567890` (preferred — contains both channel ID and ts in the URL path)
- A workspace URL: `https://app.slack.com/client/T0123456789/C0123456789/thread/C0123456789-1715191234.567890`
- A `channel_id thread_ts` pair: `C0123456789 1715191234.567890`

If `$ARGUMENTS` is missing or unparseable, ask the user with `AskUserQuestion` for the thread URL before doing anything else.

## Workflow overview

1. **Fetch the thread** via the `use-slack-api` skill
2. **Read the conversation** — figure out who asked for what, what the constraints are, what's already been tried
3. **Identify the target repo and area** — from links, file paths, service names, error messages in the thread
4. **Draft a plan** — files to touch, approach, test plan, open questions
5. **Get approval** — show the plan, wait for an explicit OK before editing anything
6. **Implement** — make the edits, run whatever validations make sense locally
7. **Publish** — open a draft PR with `gh pr create` and a body that links back to the Slack thread

Each step is described below. Don't skip steps — especially the approval step. A bad PR from a misread thread wastes more time than the 30 seconds it takes to confirm.

## Step 1: Fetch the thread

Parse `$ARGUMENTS` to extract `channel_id` and `thread_ts`:

- Permalink: `archives/<CHANNEL_ID>/p<TIMESTAMP>` — the timestamp has no dot; insert one 6 digits from the right (e.g., `p1715191234567890` → `1715191234.567890`).
- Workspace URL `thread/<CHANNEL>-<TS>` — split on `-`.
- Pair form: split on whitespace.

Invoke the `gstvribs-tools:use-slack-api` skill to authenticate and call:

- `conversations.replies` with `channel=<CHANNEL_ID>&ts=<THREAD_TS>&limit=200` — returns the parent message + all replies.
- `users.info` for each unique `user` ID in the replies (cache results — a thread of 30 messages usually has 3-5 unique users). Resolve to `real_name`.

If the thread has more than 200 messages, paginate with `cursor`.

Render the thread as readable text — `[<real_name> at <human time>]: <text>` — and keep it in memory for the next steps. Don't paste the full thread back at the user; just summarize it.

## Step 2: Read the conversation

A Slack thread is not a spec. It's people working out a problem in real time. Read it like one:

- **What's the ask?** Sometimes it's the first message, sometimes it's buried 20 messages deep after the team has narrowed things down. Look for the most recent concrete statement of what should change.
- **Who's authoritative?** A bug report from a user describing symptoms is different from a tech lead saying "let's just rip out the retry logic." If a senior person in the thread has overruled an earlier suggestion, follow the overruling.
- **What's already been ruled out?** "We tried X but it doesn't work because Y" — don't propose X.
- **What's the scope?** "Just patch it for now, real fix later" means small surgical change, not a refactor.

Classify the thread into one of:

- **Bug**: there's a broken behavior and a fix is needed. Look for stack traces, error messages, repro steps.
- **Feature**: someone wants new behavior. Look for "can we add", "would be great if".
- **Review**: reviewer left comments in Slack instead of on a PR/diff. Look for references to specific files/lines or to a PR URL — those comments are your todo list.
- **Ambiguous**: no concrete code change is being asked for, or the team is still debating tradeoffs, or two contributors are pointing in different directions with no resolution. **In this case stop. Do not edit code.** Write a short note summarizing what you read, list the specific questions you'd need answered to proceed, and ask the user how to interpret the thread. Half the value of this skill is recognizing when the thread isn't actionable yet.

The classification shapes the plan: a bug needs a test that reproduces the issue, a feature needs an interface decision, a review just needs the requested changes.

**Special case — review thread on an existing PR:** if the thread references a PR/diff that someone else already authored (e.g., "looking at your PR #12345"), you may be about to step on the original author's update. Before creating a new PR, surface this in your plan: "Should this land as new commits pushed to PR #12345 by the original author, or a fresh PR from me?" The default for code-review feedback is usually the former.

## Step 3: Identify the target repo and area

The thread usually tells you which codebase, often implicitly. Look in this order:

1. **Explicit links** — `github.com/<org>/<repo>/...`, `github.com/<org>/<repo>/pull/123`, GitLab/Bitbucket URLs, Go import paths like `example.com/services/...`.
2. **File paths or service names** — `services/foo/bar/baz.go`, `MobileApp/...`, a service name like `payment-gateway` that's a directory in a monorepo.
3. **Error messages / stack traces** — these usually carry file paths.
4. **Context from current working directory** — if the user invoked the skill from inside a repo, check whether the thread is talking about something in that repo (grep for service names, function names mentioned in the thread).

If the target repo is not the current working directory, tell the user where you think the work belongs and ask them to confirm or `cd` there before continuing — do not silently clone or switch.

If the thread mentions specific files or symbols, use `Grep` / `Glob` to confirm they exist at the expected paths before planning. If a path doesn't exist, the thread may be stale or you may have the wrong repo.

## Step 4: Draft a plan

Write a plan as a single message to the user. Keep it scannable. Use this shape:

```
**From thread:** <1-2 sentence summary, naming the asker and — if different — whoever scoped or resolved it. Attribution matters: a fix shaped by the TL overruling the original asker is different from a fix done exactly as requested.>

**Classification:** bug | feature | review feedback | ambiguous

**Target:** <repo> — <list of files you expect to touch>

**Approach:**
- <step 1>
- <step 2>
- <step 3>

**Test plan:** <how you'll verify this works>

**Out of scope:** <anything the thread mentioned but you're explicitly NOT doing>

**Open questions:** <anything you'd like the user to confirm before you start>
```

Why this shape: the "From thread" line forces you to commit to your interpretation so the user can correct it before you waste effort. Naming the asker and the scoper separately makes it obvious when you're following an override rather than the literal first ask. "Out of scope" prevents the user from being surprised when you don't fix the adjacent thing the thread also mentioned. "Open questions" is the place to surface ambiguity instead of guessing.

After writing the plan, ask the user to approve with `AskUserQuestion`. Options should be roughly:
- "Looks good, implement it"
- "Adjust the plan first" (with a notes field)
- "Cancel"

Do not start editing files until you get an approval.

## Step 5: Implement

Standard tools — `Read`, `Edit`, `Write`. Things to keep in mind:

- **Match the codebase's style.** Read a couple of neighboring files before writing new code.
- **For bugs, add a test that fails without the fix.** Even if the thread didn't ask for one. A bug fix without a regression test is half a fix.
- **For reviews, address each comment.** Make a checklist of what the reviewer asked for and tick them off as you go.
- **Run local validation** — formatter, unit tests for the package you touched, type checker. Don't ship a PR you haven't even compiled.
- **Don't expand scope.** If you notice unrelated cleanup that would be nice, leave it. The thread didn't ask for it.

## Step 6: Publish

If the repo has its own PR tooling or a PR template (`.github/pull_request_template.md`, a `CONTRIBUTING.md` workflow, a project skill), follow it. Otherwise create a branch, commit, push, and open a draft PR:

```bash
git checkout -b <short-branch-name>
git add <files> && git commit -m "<title>"
git push -u origin HEAD
gh pr create --draft --title "<title>" --body-file /tmp/pr_body.md
```

- **Title:** terse, present-tense, what the change does. Not "Fix slack ask" — be specific (e.g., "Handle empty user_id in payment_gateway retry path").
- **Body:** structured with Intent / Changes / Test Plan / Revert Plan. **Always include a "Slack context" section** at the bottom with the thread permalink and a 1-line summary of the ask. Reviewers will want to see where the change came from.
- **Jira/Linear:** if the thread mentions a ticket ID (e.g., `PROJ-1234`), include it so the PR links back.

If `gh` is not installed or not authenticated, stop after committing, and surface the title + body you would have used so the user can open the PR themselves.

## After the PR exists

Optionally, post a reply in the original Slack thread with the PR link, using `chat.postMessage` via the `gstvribs-tools:use-slack-api` skill. Only do this if the user explicitly asks — don't auto-post, since the thread may be sensitive or the user may want to phrase the reply themselves.

## Common failure modes to avoid

- **Misreading the ask.** If you're not sure what the thread is asking for, surface it in "Open questions" rather than guessing. A 30-second clarification beats a wrong PR.
- **Wrong repo.** Slack threads rarely say "in repo X" explicitly — confirm before editing.
- **Skipping approval.** "It seemed obvious" is not a reason. The user wants to see the plan.
- **Refactoring on the side.** Stay scoped. The thread is the spec.
- **Empty test plan.** "Tested locally" is not a test plan. Say what you ran and what you observed.
