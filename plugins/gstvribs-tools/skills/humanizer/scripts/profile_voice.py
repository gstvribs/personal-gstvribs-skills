#!/usr/bin/env python3
"""Recompute the voice profile numbers in VOICE.md from Claude Code prompt history.

Usage:
    python3 profile_voice.py [--history ~/.claude/history.jsonl]

Prints a markdown table of measured habits plus the top openers, so the table in
VOICE.md can be refreshed as the corpus grows.
"""
import argparse
import collections
import json
import os
import re

DEFAULT_HISTORY = os.path.expanduser("~/.claude/history.jsonl")

# Each entry: label, regex, whether it is measured over whole messages.
MARKERS = [
    ("Starts lowercase", lambda m: m[0].islower()),
    ("Ends with no terminal punctuation", lambda m: m.rstrip()[-1] not in ".?!:"),
    ("Ends with a period", lambda m: m.rstrip().endswith(".")),
    ("Em dash or en dash", lambda m: bool(re.search(r"[—–]", m))),
    ("Spaced hyphen ` - ` as connector", lambda m: bool(re.search(r"\S\s-\s\S", m))),
    ('"please"', lambda m: bool(re.search(r"\bplease\b", m, re.I))),
    ('"can you"', lambda m: bool(re.search(r"\bcan you\b", m, re.I))),
    ('"let\'s" / "lets"', lambda m: bool(re.search(r"\b(let's|lets)\b", m, re.I))),
    ('"i think"', lambda m: bool(re.search(r"\bi think\b", m, re.I))),
    ('"actually"', lambda m: bool(re.search(r"\bactually\b", m, re.I))),
    ('"just"', lambda m: bool(re.search(r"\bjust\b", m, re.I))),
    ('"maybe"', lambda m: bool(re.search(r"\bmaybe\b", m, re.I))),
    ("Semicolon", lambda m: ";" in m),
    ("Curly quotes", lambda m: bool(re.search(r"[“”’]", m))),
    ("Exclamation mark", lambda m: "!" in m),
    (
        "Comma-chained compound asks",
        lambda m: bool(
            re.search(
                r",\s*(please|make sure|do not|also|and then|i need|use|update|add|remove|keep)\b",
                m,
                re.I,
            )
        ),
    ),
]


def load(path):
    """Return user-typed prompts, skipping slash commands and empty lines."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = (rec.get("display") or rec.get("text") or "").strip()
            if text and not text.startswith("/"):
                out.append(text)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history", default=DEFAULT_HISTORY)
    ap.add_argument("--openers", type=int, default=20)
    args = ap.parse_args()

    msgs = load(args.history)
    if not msgs:
        raise SystemExit(f"no prompts found in {args.history}")

    lengths = sorted(len(m) for m in msgs)
    median = lengths[len(lengths) // 2]
    mean = sum(lengths) // len(lengths)
    print(f"corpus: {len(msgs)} prompts, median {median} chars, mean {mean}\n")

    print("| Habit | Rate |")
    print("|---|---|")
    for label, test in MARKERS:
        hits = sum(1 for m in msgs if test(m))
        print(f"| {label} | {100 * hits / len(msgs):.1f}% |")

    print("\nTop openers:")
    counts = collections.Counter(
        m.split()[0].lower().strip(",.:") for m in msgs if m.split()
    )
    for word, n in counts.most_common(args.openers):
        print(f"  {word:14}{n}")


if __name__ == "__main__":
    main()
