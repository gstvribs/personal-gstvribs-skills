---
name: handoff
description: Create a concise "START HERE" brief for handing off a session to a new Claude agent. Use when the user says "handoff", "create handoff", "session handoff", "handoff brief", "pass to new agent", or "create context brief".
allowed-tools: Read Glob Grep
---

# Session Handoff Skill

This skill creates a concise "START HERE" brief that captures the essential context from the current session, enabling a fresh Claude session to continue the work effectively.

## When to Use

- When context length is getting long and a fresh session would be more efficient
- When handing off work to a colleague who will use their own Claude session
- When you want to checkpoint progress before a major direction change
- When the user explicitly requests a handoff brief

## Workflow

### Step 1: Gather Session Context

Review the conversation history to identify:
- The original task or objective the user requested
- What work has been completed so far
- What work remains to be done
- Any blockers, decisions made, or important context discovered

### Step 2: Identify Critical Artifacts

Look for:
- Files that were created or modified during the session
- Key functions, classes, or code sections that are central to the task
- Commands that need to be run or re-run
- Configuration files or settings that were changed
- Test files or validation commands

### Step 3: Generate the Handoff Brief

Create a well-structured markdown brief using the following format:

```markdown
# START HERE - Session Handoff Brief

## Objective
[3-5 bullet points describing the goal and key requirements]

- Primary goal: [what the user originally asked for]
- [Additional requirement or constraint]
- [Additional requirement or constraint]

## Completed Work
[Bulleted list of what has been accomplished]

- [Completed item with brief description]
- [Completed item with brief description]

## Remaining Work
[Bulleted list of what still needs to be done]

- [ ] [Remaining task]
- [ ] [Remaining task]

## First Next Step
[One concrete, actionable step the new session should take immediately]

> Start by: [specific action, e.g., "Run `npm test` to verify the current state" or "Read `src/auth/login.ts:45-80` to understand the auth flow"]

## Critical Context

### Key Files
[List the most important files to inspect, with line numbers if relevant]

- `path/to/file.ts` - [why it's important]
- `path/to/other.ts:50-100` - [specific section and why]

### Key Functions/Classes
[List important code elements]

- `functionName()` in `file.ts` - [what it does]
- `ClassName` in `other.ts` - [what it does]

### Commands to Know
[List important commands the new session may need]

```bash
# [description of what this does]
command here
```

## Notes
[Any other critical context, gotchas, or decisions made]

- [Important note or decision]
- [Gotcha or edge case to be aware of]
```

### Step 4: Output the Brief

Present the handoff brief directly to the user. They can copy it and paste it into a new Claude session to continue the work.

## Guidelines

- **Be concise**: The brief should be scannable. Use bullets, not paragraphs.
- **Be specific**: Include file paths with line numbers, exact command syntax, and concrete next steps.
- **Prioritize**: Put the most critical information first. A new agent should understand the core task from just the Objective and First Next Step.
- **Include context, not history**: Don't recap the conversation. Focus on what a new agent needs to know to continue.
- **Validate file paths**: Ensure referenced files actually exist. Use the Read tool to verify if needed.
- **Make it actionable**: The First Next Step should be something the new agent can execute immediately.

## Example Output

```markdown
# START HERE - Session Handoff Brief

## Objective

- Add user authentication to the Express API
- Use JWT tokens with 24-hour expiration
- Store user credentials in PostgreSQL
- Include login, logout, and token refresh endpoints

## Completed Work

- Created `src/auth/` directory structure
- Implemented `src/auth/jwt.ts` with token generation/validation
- Added `src/auth/middleware.ts` for route protection
- Created `users` table migration in `migrations/003_users.sql`

## Remaining Work

- [ ] Implement login endpoint in `src/routes/auth.ts`
- [ ] Implement logout endpoint (token blacklist)
- [ ] Add token refresh endpoint
- [ ] Write tests for auth middleware
- [ ] Update API documentation

## First Next Step

> Start by: Reading `src/auth/jwt.ts` and `src/auth/middleware.ts` to understand the token handling, then implement the login endpoint in `src/routes/auth.ts`

## Critical Context

### Key Files

- `src/auth/jwt.ts` - Token generation and validation functions
- `src/auth/middleware.ts:15-40` - The `requireAuth` middleware that protects routes
- `src/routes/auth.ts` - Empty file where endpoints need to be added
- `migrations/003_users.sql` - User table schema (has password_hash column)

### Key Functions/Classes

- `generateToken(userId)` in `jwt.ts` - Creates JWT with 24h expiry
- `validateToken(token)` in `jwt.ts` - Returns decoded payload or throws
- `requireAuth` middleware in `middleware.ts` - Checks Authorization header

### Commands to Know

```bash
# Run the dev server
npm run dev

# Run migrations
npm run migrate

# Run tests
npm test -- --grep "auth"
```

## Notes

- Using bcrypt for password hashing (already in package.json)
- Decision: Using httpOnly cookies for token storage (more secure than localStorage)
- The test database uses a separate `test_` prefixed database
```

## Error Handling

- **No clear task identified**: Ask the user to summarize what they were working on before generating the brief
- **No files modified**: Note that this was a research/discussion session and focus the brief on findings and recommendations
- **Very short session**: Generate a minimal brief with just Objective and First Next Step
