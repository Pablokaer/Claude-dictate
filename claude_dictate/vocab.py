"""Vocabulary suggestions from dictation history.

Whisper's typical misses are names and English technical terms spoken inside another
language (ESP32-C3, fetch, commit, Port Batchers). Adding them to Vocabulary gives Whisper a
hint and tells Claude the exact spelling. This finds candidates in what was dictated before.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Any, Iterable

_TOKEN = re.compile(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9\-_.]*[A-Za-zÀ-ÿ0-9]|[A-Za-z0-9]")
_TECH = [
    re.compile(r"^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9\-_.]{3,}$"),   # ESP32-C3, v2, GPT-4
    re.compile(r"^[A-Z][a-z]+[A-Z][A-Za-z]+$"),                  # SmartPlug, PortBatchers
    re.compile(r"^[A-Z]{2,6}$"),                                 # API, USB, PR
]
# Common words that show up capitalised at sentence starts; never suggested.
_STOP = {
    "a", "o", "e", "é", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas", "um", "uma", "que",
    "eu", "você", "nós", "ele", "ela", "isso", "esta", "este", "essa", "esse", "para", "por", "com", "se",
    "na", "mas", "então", "quero", "dentro", "depois", "antes", "verifique", "acesse", "identifique",
    "the", "and", "for", "with", "this", "that", "i", "we", "you", "it", "is", "to", "of", "in", "on",
}


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text or "")


def _is_tech(token: str) -> bool:
    return any(p.match(token) for p in _TECH)


def suggest(entries: Iterable[dict[str, Any]], existing: Iterable[str] = (), limit: int = 25) -> list[tuple[str, str]]:
    """[(term, reason)] most frequent first."""
    have = {w.lower() for w in existing}
    counts: Counter[str] = Counter()
    reasons: dict[str, str] = {}

    for e in entries:
        raw, final = e.get("raw") or "", e.get("final") or ""
        for text in (final, raw):
            for tok in _tokens(text):
                if _is_tech(tok):
                    counts[tok] += 1
                    reasons.setdefault(tok, "technical term")
        # capitalised words in the middle of a sentence (names, products)
        for sentence in re.split(r"[.!?]\s+", final):
            for tok in _tokens(sentence)[1:]:
                if tok[:1].isupper() and tok.lower() not in _STOP and len(tok) > 2:
                    counts[tok] += 1
                    reasons.setdefault(tok, "name or product")
        # words Claude corrected: a strong hint that Whisper misheard them
        a, b = _tokens(raw), _tokens(final)
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [t.lower() for t in a],
                                                          [t.lower() for t in b]).get_opcodes():
            if tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1:
                src, tok = a[i1], b[j1]
                # a fixed misspelling ("Comit" -> "Commit"), not a synonym ("real" -> "verdade")
                similar = difflib.SequenceMatcher(None, src.lower(), tok.lower()).ratio() >= 0.6
                if similar and tok.lower() not in _STOP and len(tok) > 2:
                    counts[tok] += 2
                    reasons[tok] = f"Claude corrected '{src}'"

    out = []
    seen = set()
    for tok, _n in counts.most_common():
        key = tok.lower()
        if key in have or key in seen or key in _STOP:
            continue
        seen.add(key)
        out.append((tok, reasons.get(tok, "")))
        if len(out) >= limit:
            break
    return out
