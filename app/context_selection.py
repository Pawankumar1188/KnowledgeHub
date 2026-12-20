"""Deduplicate and budget retrieved passages while retaining their metadata."""

def select_context(candidates, limit, max_chars, cutoff=None):
    selected, seen = [], set()
    chars = 0
    for item in candidates:
        text = (item.get("text") or "").strip()
        key = " ".join(text.lower().split())
        if not key or key in seen:
            continue
        distance = float(item.get("distance", 0))
        if cutoff is not None and distance > cutoff:
            continue
        # Suppress only strong containment duplicates, retaining distinct facts.
        if any(min(len(key), len(old)) >= 80 and (key in old or old in key)
               for old in seen):
            continue
        # Preserve the evidence record intact; never clip an entity/value row.
        if chars + len(text) > max_chars:
            continue
        item = {**item, "text": text}
        selected.append(item)
        seen.add(key)
        chars += len(text)
        if len(selected) >= limit:
            break
    return selected
