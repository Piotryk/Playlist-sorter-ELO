"""Shared text wrapping and search-normalization helpers for the UI."""

import unicodedata

TITLE_MAX_LINES = 2
TITLE_ELLIPSIS = "[...]"


def normalize_search_text(text) -> str:
    """Normalize text for searching (NFC, case-insensitive, commas as spaces)."""
    clean = " ".join(str(text or "").replace(",", " ").split())
    return unicodedata.normalize("NFC", clean).casefold()


def search_word_left_boundary(text: str, cursor: int) -> int:
    """Start of the word to the left of the cursor (skipping spaces before the cursor)."""
    index = max(0, min(int(cursor), len(text)))
    while index > 0 and text[index - 1].isspace():
        index -= 1
    while index > 0 and not text[index - 1].isspace():
        index -= 1
    return index


def search_word_right_boundary(text: str, cursor: int) -> int:
    """End of the word to the right of the cursor plus following spaces."""
    index = max(0, min(int(cursor), len(text)))
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    while index < length and not text[index].isspace():
        index += 1
    while index < length and text[index].isspace():
        index += 1
    return index


def _line_with_ellipsis(line: str, ellipsis: str, max_width: int, measure) -> str:
    """Shorten `line` so that after adding ` [...]` it fits in `max_width`."""
    suffix = f" {ellipsis}" if line else ellipsis
    if measure(line + suffix) <= max_width:
        return line + suffix

    words = line.split(" ") if line else []
    while words and measure(" ".join(words) + suffix) > max_width:
        words.pop()
    if words:
        return " ".join(words) + suffix

    base = line
    while base and measure(base + suffix) > max_width:
        base = base[:-1]
    base = base.rstrip()
    return f"{base}{suffix}" if base else ellipsis


def fit_title_lines(
    text: str,
    max_width: int,
    measure,
    max_lines: int = TITLE_MAX_LINES,
    ellipsis: str = TITLE_ELLIPSIS,
) -> str:
    """Wrap a title into at most `max_lines` lines; overflow ends with `[...]`.

    Every returned line (except in an extremely narrow container) has width
    <= `max_width` according to `measure`. Returns lines separated by a newline.
    """
    clean = " ".join(str(text or "").split())
    if not clean:
        return ""
    if max_lines <= 0:
        return ""
    if measure(clean) <= max_width:
        return clean

    words = clean.split(" ")
    lines = []
    current = ""
    truncated = False
    index = 0
    while index < len(words):
        word = words[index]
        candidate = word if not current else f"{current} {word}"
        if measure(candidate) <= max_width:
            current = candidate
            index += 1
            continue
        if current:
            lines.append(current)
            current = ""
            if len(lines) >= max_lines:
                truncated = True
                break
            continue

        # A single word wider than the line — split it into chunks.
        cut = len(word)
        while cut > 1 and measure(word[:cut]) > max_width:
            cut -= 1
        prefix, rest = word[:cut], word[cut:]
        if not rest:
            current = prefix
            index += 1
            continue
        lines.append(prefix)
        if len(lines) >= max_lines:
            truncated = True
            break
        words[index] = rest

    if not truncated:
        if current:
            lines.append(current)
        return "\n".join(lines[:max_lines])

    # After truncation `lines` has `max_lines` full lines — the last gets `[...]`.
    last = lines[-1] if lines else ""
    kept = lines[:-1] if lines else []
    kept.append(_line_with_ellipsis(last, ellipsis, max_width, measure))
    return "\n".join(kept[:max_lines])
