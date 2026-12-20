"""Citation syntax and source mapping checks, independent of semantic grounding."""
import re

CITATION = re.compile(r"\[(S\d+)\]")


def validate_citations(labels, sources):
    valid = {source["label"] for source in sources}
    return {"used": list(dict.fromkeys(labels)),
            "unknown": list(dict.fromkeys(label for label in labels if label not in valid)),
            "valid_sources": valid}
