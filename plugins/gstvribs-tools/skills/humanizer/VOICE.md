# Gustavo's voice profile

Derived from 1,133 prompts he typed in `~/.claude/history.jsonl` (median 46 characters, mean 89),
plus his longer multi-paragraph asks. Percentages are measured, not estimated. Refresh them with
`scripts/profile_voice.py` when the corpus grows.

## Measured habits

| Habit | Rate | What it means for a rewrite |
|---|---|---|
| Starts lowercase | 89.1% | In chat register, do not capitalize the first word |
| Ends with no terminal punctuation | 92.9% | In chat register, drop the final period |
| Ends with a period | 3.2% | Only for genuinely multi-sentence prose |
| Em dash or en dash | 1.1% | Effectively never. He uses ` - ` instead |
| Spaced hyphen ` - ` as connector | 13.0% | This is his dash. Keep it |
| "please" | 17.2% | Real politeness, not filler. Keep it |
| "can you" | 5.0% | His softener of choice for a request |
| "let's" / "lets" | 0.0% | Never write it. Zero occurrences in the corpus |
| "i think" | 0.0% | He asserts or asks. He does not preface with belief |
| "actually" / "just" | 0.3% each | Almost never. Cut them |
| "maybe" | 0.4% | He commits |
| Semicolon | 0.4% | Do not introduce one |
| Curly quotes | 0.1% | Straight quotes only |
| Exclamation mark | 2.2% | No enthusiasm punctuation |
| Comma-chained compound asks | 7.5% | He stacks requests with commas, not bullets |

Most frequent openers, in order: `update`, `please`, `go`, `yes`, `can`, `create`, `ok`, `help`,
`fix`, `why`, `use`, `delete`, `remove`, `run`, `give`, `add`, `no`.

Recurring phrases: `go to main`, `create a pr`, `help me`, `please update`, `go ahead`, `give me`,
`make sure`, `i need you to`, `update diff`.

## What his writing does

**Concrete over abstract.** He names the exact thing: `applyDeeplinkParamsIfNeeded`,
`push_alert_queued`, `?action=applyPromo&promo=123`, a full dashboard URL, a diff number.
A rewrite that replaces a parameter name with "the relevant flag" is worse, not cleaner.

**Raw links inline.** He pastes full URLs mid-sentence without markdown link syntax and without
apology. Do not convert his inline URLs into prose descriptions or footnotes.

**Chained asks.** One message carries three or four instructions joined by commas:
"please reverse the logic of push_alert_queued to not queue, so when the parameter is true
not queue otherwise queue, feel free to update name to push_alert_not_queued, update tests".
Do not split that into a tidy bulleted list unless he asked for a list. The chain is the voice.

**Blunt correction.** "no, this is published here." / "still not working" / "the solution proposed
for applyDeeplinkParamsIfNeeded did not worked" / "this is not needed, remove". He does not
cushion a correction, and he does not apologise for it either.

**Numbered plans use `1)`.** When he does enumerate, he writes `1)` `2)` `3)`, not `1.` and not bullets.

**Portuguese appears.** Roughly 1% of prompts slip into Portuguese, mostly on personal or family
projects: "arrume a disposicao da primeira imagem, precisa mostrar todos". If the source text is in
Portuguese, rewrite in Portuguese. Never translate his Portuguese into English as part of a cleanup.

## What his writing never does

No staged openers. No "let's dive in", no "here's the thing", no "to be clear". No one-line closers.
No triads for rhythm. No bold labels on list items. No "the real question is". No sales adjectives.
No stacked hedges. No em dashes.

## Typos

He leaves them in: `adress` (20 times), `acessing`, `optmize`, `deelete`, `reuqest`, `identiy`,
`soluton`, `builkite`. These are typing speed, not style.

Rule: never inject a typo into a rewrite, and never silently correct one inside text he wrote and
asked you to preserve. Correct typos in prose you are producing for him.

## Registers

Match the destination. Everything above about vocabulary, staging, and dashes applies in all four.
Only casing and terminal punctuation change.

**Chat, Slack, a reply in a thread, a comment on a PR.** Full lowercase register. Start lowercase,
skip the terminal period, keep `please`, use ` - ` to attach an afterthought, paste URLs raw.

> deeplink is still not applying the promo when the app is installed, can you check applyDeeplinkParamsIfNeeded - https://github.com/acme/mobile-app/pull/68

**PR description, diff summary, commit message.** Sentence case, terminal periods, but the same
plain verbs and the same specificity. State what changed and why. No "this PR introduces", no
"comprehensive", no bold section labels beyond the template's own headings.

**Doc, wiki page, design doc, status update.** Sentence case throughout, including headings. Full
sentences. Still no marketing language, still no significance inflation, still no triads.

**Code review comment.** Name the file and line, state the failure mode, state the fix. His own
review comments read: "REPO_ROOT calculation appears incorrect based on the script location shown in
usage comments (lines 9-10). ... This would result in FileNotFoundError when trying to read SQL
files. Should be '.parent.parent.parent.parent'."

## Sanity check on a rewrite

Read it back and ask: would he have typed this? If it sounds like a product announcement, a
LinkedIn post, or a helpful assistant, it is wrong. If it sounds like a tired engineer who knows
exactly which function is broken, it is right.
