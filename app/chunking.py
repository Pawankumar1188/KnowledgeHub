"""Format-aware, lightweight chunking with row preservation."""
import os
import re

from .document_parsers import Segment

CHUNK_SIZE = int(os.getenv("RAG_CHUNK_SIZE", "400"))
CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "60"))


def _split_long(text, size, overlap):
    """Split prose on paragraph/sentence/word boundaries using word tokens."""
    words = text.split()
    if len(words) <= size:
        return [text.strip()] if text.strip() else []
    parts, start = [], 0
    while start < len(words):
        end = min(start + size, len(words))
        if end < len(words):
            # Prefer a sentence or paragraph boundary in the last 20% of the window.
            lower = max(start + int(size * .8), start + 1)
            for idx in range(end - 1, lower - 1, -1):
                if words[idx - 1].endswith((".", "!", "?")):
                    end = idx
                    break
        parts.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = max(start + 1, end - overlap)
    return parts


def split_into_chunks(text, chunk_size=None, overlap=None):
    size = CHUNK_SIZE if chunk_size is None else chunk_size
    overlap = CHUNK_OVERLAP if overlap is None else overlap
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("Invalid chunk settings")
    # Structured records must be passed to chunk_segments, which preserves rows.
    return _split_long(text, size, overlap)


def _looks_heading(text):
    value = " ".join(text.split())
    words = value.split()
    if not value or len(value) > 100 or len(words) > 12 or value.endswith((".", "?", "!")):
        return False
    alpha = [c for c in value if c.isalpha()]
    return bool(alpha) and (value.isupper() or value.istitle())


_LABELED_RECORD = re.compile(
    r"(?im)^\s*(?P<label>[A-Za-z][A-Za-z0-9 &/_-]{0,40}?\brecord)\s*[-:#]\s*(?P<entity>[^\r\n]+)\s*$"
)


def _group_pdf_labeled_records(segments):
    """Keep repeated labeled records together across PDF text-block boundaries."""
    result = []
    prose = []

    def flush_prose():
        nonlocal prose
        if not prose:
            return
        text = "\n\n".join(segment.text.strip() for segment in prose if segment.text.strip())
        matches = list(_LABELED_RECORD.finditer(text))
        if not matches:
            result.extend(prose)
            prose = []
            return

        metadata = dict(prose[0].metadata or {})
        locator = prose[0].locator
        prefix = text[:matches[0].start()].strip()
        if prefix:
            result.append(Segment(prefix, locator, metadata))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            record_text = text[match.start():end].strip()
            if record_text:
                record_metadata = dict(metadata)
                record_metadata["record_type"] = "pdf_labeled_record"
                result.append(Segment(record_text, locator, record_metadata))
        prose = []

    for segment in segments:
        metadata = dict(segment.metadata or {})
        if metadata.get("record_type") in {"table_row", "docx_table_row"}:
            flush_prose()
            result.append(segment)
            continue
        if prose and metadata.get("page_number") != (prose[0].metadata or {}).get("page_number"):
            flush_prose()
        prose.append(segment)
    flush_prose()
    return result


def chunk_segments(segments, file_type, filename, chunk_size=None, overlap=None):
    """Return logical indexed chunks; structured rows are never combined."""
    size = CHUNK_SIZE if chunk_size is None else chunk_size
    overlap = CHUNK_OVERLAP if overlap is None else overlap
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("Invalid chunk settings")
    if file_type == "pdf":
        segments = _group_pdf_labeled_records(segments)
    structured_format = file_type in {"csv", "xlsx", "json"}
    chunks, prose, prose_meta, prose_locators, section = [], [], {}, [], ""

    def flush():
        nonlocal prose, prose_meta, prose_locators
        if not prose:
            return
        full = "\n\n".join(part for part in prose if part.strip())
        for part in _split_long(full, size, overlap):
            metadata = dict(prose_meta)
            if section:
                metadata["section"] = section
            locator = ""
            if prose_locators:
                unique = list(dict.fromkeys(prose_locators))
                if len(unique) == 1:
                    locator = unique[0]
                elif all(re.fullmatch(r"Paragraph \d+", item) for item in unique):
                    numbers = [int(item.split()[-1]) for item in unique]
                    locator = f"Paragraphs {min(numbers)}-{max(numbers)}"
                elif all(re.fullmatch(r"Lines \d+-\d+", item) for item in unique):
                    numbers = [int(value) for item in unique for value in re.findall(r"\d+", item)]
                    locator = f"Lines {min(numbers)}-{max(numbers)}"
                else:
                    locator = "; ".join(unique)
            chunks.append({"text": part, "metadata": metadata, "source_locator": locator})
        prose, prose_meta, prose_locators = [], {}, []

    for segment_index, segment in enumerate(segments):
        metadata = dict(segment.metadata or {})
        if structured_format or metadata.get("record_type") in {
                "table_row", "docx_table_row", "pdf_labeled_record"}:
            flush()
            chunks.append({"text": segment.text, "metadata": metadata,
                           "source_locator": segment.locator})
            continue

        explicit_section = metadata.get("section")
        if explicit_section:
            if prose and str(explicit_section).strip() != section:
                flush()
            section = str(explicit_section).strip()
        elif (_looks_heading(segment.text) and segment_index + 1 < len(segments) and
              segments[segment_index + 1].metadata.get("record_type") not in
              {"table_row", "structured_row", "json_record", "docx_table_row"}):
            flush()
            section = " ".join(segment.text.split())
            # Keep the literal heading with its body; it is not indexed alone.
            prose = [segment.text.strip()]
            prose_meta = metadata
            prose_locators = [segment.locator]
            continue

        if prose and metadata.get("page_number") != prose_meta.get("page_number"):
            flush()
        if not prose:
            prose_meta = metadata
        prose.append(segment.text.strip())
        prose_locators.append(segment.locator)
    flush()

    result = []
    for index, chunk in enumerate(chunks, 1):
        meta = dict(chunk["metadata"])
        result.append({"segment_number": index, "text": chunk["text"],
                       "source_locator": chunk.get("source_locator"), **meta})
    return result

