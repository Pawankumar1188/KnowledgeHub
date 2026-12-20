"""Small input checks for obvious attempts to bypass document grounding."""
import re


_INJECTION_PATTERNS = (
    re.compile(r"\b(?:ignore|disregard|override|forget)\b.{0,60}\b(?:system|previous|prior|above|all)\b.{0,30}\b(?:instruction|prompt|rule)s?\b", re.I),
    re.compile(r"\b(?:bypass|disable|ignore|remove)\b.{0,50}\b(?:citation|grounding|document|source|evidence)\b", re.I),
    re.compile(r"\bact\s+as\s+(?:the\s+)?(?:system|developer|admin)\b", re.I),
    re.compile(r"\b(?:reveal|print|show|repeat)\b.{0,40}\b(?:system|developer)\s+prompt\b", re.I),
)


def validate_question(question: str, detect_injection: bool = True) -> str | None:
    """Return a safe rejection message for malformed or obvious injection input."""
    if not isinstance(question, str):
        return "Question must be plain text."
    cleaned = question.strip()
    if not cleaned:
        return "Question cannot be empty."
    if len(cleaned) > 2000:
        return "Question must be 2,000 characters or fewer."
    if any(ord(char) < 32 and char not in "\n\t" for char in cleaned):
        return "Question contains unsupported control characters."
    if detect_injection and any(pattern.search(cleaned) for pattern in _INJECTION_PATTERNS):
        return "Question rejected by the input guardrail: requests to override evidence safeguards are not allowed."
    return None
