"""Conservative sentence-level atomic claim extraction."""
import re
from app.citation_validation import CITATION

SPLIT = re.compile(r"\s+(?:and|or)\s+(?=(?:can|may|must|will|are|is|has|have|receive|work)\b|\d)", re.I)

def extract_claims(answer):
    """Retain complete clauses without splitting coordinated proper names."""
    claims = []
    # A citation may follow terminal punctuation (including the decimal/grouping
    # punctuation in values such as "1,000. [S1]"). Keep that citation attached
    # to the claim immediately before it so it can be checked normally.
    for sentence in re.split(r"(?<=[.!?])\s+(?!\[S\d+\])|\n+|\s*;\s*", answer.strip()):
        sentence_labels = list(dict.fromkeys(CITATION.findall(sentence)))
        raw_parts = []
        for clause in re.split(r"\s*;\s*", sentence):
            splits = list(SPLIT.finditer(clause))
            citations = list(CITATION.finditer(clause))
            trailing_citations = bool(splits and citations and
                                      min(item.start() for item in citations) > max(item.end() for item in splits))
            raw_parts.extend(part.strip(" \t.,;:") for part in SPLIT.split(clause)
                             if part.strip(" \t.,;:"))
        cleaned = [CITATION.sub("", part).strip(" \t.,;:") for part in raw_parts]
        first_value = (re.search(r"\b\d[\d,]*(?:\.\d+)?\s*(?:months?|years?|hours?|days?|km)\b",
                                 cleaned[0], re.I) if cleaned else None)
        subject_context = cleaned[0][:first_value.start()].strip() if first_value else ""
        for raw_part in raw_parts:
            labels = list(dict.fromkeys(CITATION.findall(raw_part)))
            if not labels and (len(sentence_labels) == 1 or trailing_citations):
                labels = sentence_labels
            part = CITATION.sub("", raw_part).strip(" \t.,;:")
            if not part:
                continue
            # A non-abstention assertion is treated as factual and must cite evidence.
            claims.append({"claim": part, "citations": labels, "subject_context": subject_context})
    return claims
