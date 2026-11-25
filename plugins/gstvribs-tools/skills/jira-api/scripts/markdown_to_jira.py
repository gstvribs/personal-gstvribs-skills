#!/usr/bin/env python3
"""Convert common Markdown to Jira wiki markup.

Jira's v2 REST API stores rich text as wiki markup and renders Markdown
poorly: `## Heading` collapses into a "1." numbered item, `- bullet`
rendering is inconsistent, fenced code blocks and inline backticks are
dropped. This module converts the safe subset of
Markdown used in ticket descriptions/comments into Jira wiki markup so the
ticket renders cleanly.

Conversions:
  ## Heading           -> h2. Heading              (h1..h6)
  - item / + item      -> * item                   (existing * left alone)
  1. item              -> # item
  ```lang ... ```      -> {code:lang} ... {code}
  `inline`             -> {{inline}}
  **bold**             -> *bold*
  [text](url)          -> [text|url]

Lines inside fenced code blocks are emitted verbatim (no inline conversion).
"""

import re


_HEADING_RE = re.compile(r"^(#{1,6}) (.+)$")
_BULLET_RE = re.compile(r"^(\s*)[-+] (.+)$")
_NUMBERED_RE = re.compile(r"^(\s*)\d+\. (.+)$")
_FENCE_RE = re.compile(r"^```(\w*)\s*$")

_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def convert(text):
    """Convert Markdown text to Jira wiki markup. Returns input unchanged
    when text is None or empty."""
    if not text:
        return text

    out = []
    in_fence = False
    fence_lang = ""
    fence_buf = []

    for line in text.split("\n"):
        fence = _FENCE_RE.match(line)
        if fence:
            if in_fence:
                _flush_fence(out, fence_lang, fence_buf)
                in_fence = False
                fence_lang = ""
                fence_buf = []
            else:
                in_fence = True
                fence_lang = fence.group(1)
            continue

        if in_fence:
            fence_buf.append(line)
            continue

        h = _HEADING_RE.match(line)
        if h:
            out.append(f"h{len(h.group(1))}. {h.group(2)}")
            continue

        b = _BULLET_RE.match(line)
        if b:
            out.append(f"{b.group(1)}* {_convert_inline(b.group(2))}")
            continue

        n = _NUMBERED_RE.match(line)
        if n:
            out.append(f"{n.group(1)}# {_convert_inline(n.group(2))}")
            continue

        out.append(_convert_inline(line))

    if in_fence:
        _flush_fence(out, fence_lang, fence_buf)

    return "\n".join(out)


def _flush_fence(out, lang, buf):
    out.append(f"{{code:{lang}}}" if lang else "{code}")
    out.extend(buf)
    out.append("{code}")


def _convert_inline(text):
    text = _INLINE_CODE_RE.sub(r"{{\1}}", text)
    text = _BOLD_RE.sub(r"*\1*", text)
    text = _LINK_RE.sub(r"[\1|\2]", text)
    return text


def _cli(stdin, stdout):
    stdout.write(convert(stdin.read()))


if __name__ == "__main__":  # pragma: no cover
    import sys
    _cli(sys.stdin, sys.stdout)
