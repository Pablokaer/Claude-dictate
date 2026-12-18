"""Smart Clean: decide whether a transcript needs Claude, and tidy it locally when it doesn't.

Whisper already punctuates well; in real use about 40% of dictations came back from Claude
unchanged, each costing ~3 s. Claude is only worth calling when the transcript shows signs of
spoken mess: fillers, hesitations, self-corrections, repeated words, or a long text.
"""

from __future__ import annotations

import re

# Hesitations and fillers (Portuguese + English). Deliberately conservative: plain words like
# "é" or "tipo" are real words too, so only their filler uses are matched.
_FILLER_PATTERNS = [
    r"\b[eé]{2,}h*\b",            # éé, eee
    # "um" is also the Portuguese article ("um botão"), so only the drawn-out "umm" counts
    r"\b(?:ah+|ahn+|ãh+|hã+|hum+|hm+|uh+|uhm+|umm+|erm*|eh+)\b",
    r"\btipo assim\b",
    r"\btipo,",                    # "tipo," used as a filler
    r"(?:^|[\s,])né[\s,?.!]",      # tag question "né"
    r"\bsabe[?,]",
    r"\bentendeu[?,]",
    r"\bentão assim\b",
    r"\bi mean\b",
    r"\byou know\b",
    r"\bkind of like\b",
]
# The speaker corrected themselves: only Claude can keep just the final version.
_CORRECTION_PATTERNS = [
    r"\bquer dizer\b",
    r"\bou melhor\b",
    r"\bdigo,",
    r"\bnão,\s*não\b",
    r"\bcorrigindo\b",
    r"\bespera,",
    r"\bscratch that\b",
    r"\bno wait\b",
    r"\bactually,? no\b",
]
_FILLERS = re.compile("|".join(_FILLER_PATTERNS), re.IGNORECASE)
_CORRECTIONS = re.compile("|".join(_CORRECTION_PATTERNS), re.IGNORECASE)
_REPEATED_WORD = re.compile(r"\b(\w{2,})(?:[\s,]+\1\b)+", re.IGNORECASE)
_ELLIPSIS = re.compile(r"\.\.\.|…")
_SPACES = re.compile(r"[ \t]+")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")

# Repetitions that are normal Portuguese ("que que", "o que que é") shouldn't count.
_ALLOWED_REPEATS = {"que", "muito", "bem", "não", "nao", "já", "ja", "sim"}


def needs_claude(text: str, max_chars: int = 300) -> tuple[bool, str]:
    """(True, reason) if the transcript looks like it needs Claude's clean-up."""
    stripped = text.strip()
    if not stripped:
        return False, "empty"
    if len(stripped) > max_chars:
        return True, f"long ({len(stripped)} chars)"
    if _CORRECTIONS.search(stripped):
        return True, "self-correction"
    if _FILLERS.search(" " + stripped + " "):
        return True, "fillers"
    if _ELLIPSIS.search(stripped):
        return True, "hesitation"
    for match in _REPEATED_WORD.finditer(stripped):
        if match.group(1).lower() not in _ALLOWED_REPEATS:
            return True, f"repeated word '{match.group(1)}'"
    return False, "clean"


def light_clean(text: str) -> str:
    """Safe local tidy-up: spacing, first capital letter, final punctuation."""
    out = _SPACES.sub(" ", text.strip())
    out = _SPACE_BEFORE_PUNCT.sub(r"\1", out)
    if not out:
        return out
    first = out[0]
    if first.isalpha() and first.islower():
        out = first.upper() + out[1:]
    if out[-1].isalnum():
        out += "."
    return out
