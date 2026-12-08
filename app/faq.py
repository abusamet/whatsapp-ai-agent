"""FAQ knowledge base and matcher.

Entries live in ``data/faq.json`` (sample business data — replace it with
your own). Matching is a simple, dependency-free token-overlap score over
the entry's question + keywords, with a small bonus for exact phrase
matches. Common words (stopwords) are ignored so that generic words like
"what" or "is" cannot match an entry on their own. No embeddings, no
external service: FAQ answers work even when no LLM key is configured.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_WORD_RE = re.compile(r"[\w\u0980-\u09ff]+", re.UNICODE)  # Latin + Bengali letters

STOPWORDS = {
    # English
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
    "do", "does", "did", "doing", "can", "could", "will", "would", "should",
    "may", "might", "must", "shall", "i", "you", "he", "she", "it", "we",
    "they", "me", "him", "her", "us", "them", "my", "your", "his", "its",
    "our", "their", "this", "that", "these", "those", "there", "here",
    "am", "have", "has", "had", "having", "if", "then", "so", "very",
    "just", "about", "from", "by", "as", "and", "or", "but", "not", "no",
    "of", "in", "on", "at", "for", "with", "to", "please", "tell", "give",
    "know", "want", "like", "get", "got", "isnt", "arent", "dont", "cant",
    # Bangla
    "কি", "কী", "আমি", "তুমি", "আপনি", "এটা", "সেটা", "কোন", "কখন",
    "কোথায়", "কেন", "কিভাবে", "আর", "ও", "এবং", "হয়", "হচ্ছে", "ছিল",
    "আছে", "নেই", "করে", "করতে", "দিয়ে", "থেকে", "জন্য", "এই", "ওই",
    "যে", "যা", "তা", "তো", "না", "হ্যাঁ", "একটু", "বলুন", "জানতে",
}


def tokenize(text: str) -> set[str]:
    """Lower-case word tokens (Latin and Bengali), minus stopwords."""
    return {
        tok for tok in _WORD_RE.findall(text.lower()) if tok not in STOPWORDS
    }


def load_faq(path: str | Path) -> list[dict]:
    """Load FAQ entries from a JSON file. Returns [] when the file is missing."""
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict) and e.get("answer")]


def score_entry(query_tokens: set[str], query_text: str, entry: dict) -> float:
    """Token-overlap score in [0, 1] plus phrase bonuses.

    - Base: |query ∩ entry tokens| / |query tokens| (how much of the
      question the entry covers).
    - +0.15 when the entry's question appears verbatim inside the query.
    - +0.10 per keyword phrase that appears verbatim (capped at +0.20).
    """
    entry_tokens = tokenize(entry.get("question", ""))
    for kw in entry.get("keywords", []) or []:
        entry_tokens |= tokenize(str(kw))
    if not query_tokens or not entry_tokens:
        return 0.0
    score = len(query_tokens & entry_tokens) / len(query_tokens)
    question = entry.get("question", "").lower()
    if question and question in query_text:
        score += 0.15
    bonus = 0.0
    for kw in entry.get("keywords", []) or []:
        if str(kw).lower() in query_text:
            bonus += 0.10
    return min(1.0, score + min(bonus, 0.20))


def match_faq(
    query: str, entries: list[dict], threshold: float = 0.35
) -> tuple[dict | None, float]:
    """Return the best-matching FAQ entry and its score, or (None, score)."""
    query_tokens = tokenize(query)
    if not query_tokens:
        return None, 0.0
    query_text = query.lower()
    best: dict | None = None
    best_score = 0.0
    for entry in entries:
        score = score_entry(query_tokens, query_text, entry)
        if score > best_score:
            best, best_score = entry, score
    if best is not None and best_score >= threshold:
        return best, best_score
    return None, best_score
