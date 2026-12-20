"""Small, dependency-light parsers for supported knowledge-base documents."""
from dataclasses import dataclass, field
import csv
import io
import json
from pathlib import Path
import re
import zipfile
from typing import Any


@dataclass
class Segment:
    text: str
    locator: str
    metadata: dict[str, Any] = field(default_factory=dict)


SUPPORTED = {"pdf", "csv", "json", "xlsx", "docx", "txt"}

def validate_document(filename: str, content: bytes, max_size: int = 10 * 1024 * 1024) -> str:
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError("Unsupported document format")
    if not content:
        raise ValueError("Uploaded file is empty")
    if len(content) > max_size:
        raise ValueError("File is too large (maximum 10 MB)")
    if ext == "pdf" and not content.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file")
    if ext in {"docx", "xlsx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                bad = archive.testzip()
                names = set(archive.namelist())
                total = sum(i.file_size for i in archive.infolist())
                if bad or total > 100 * 1024 * 1024:
                    raise ValueError("Invalid or excessively large Office document")
                required = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}[ext]
                if required not in names:
                    raise ValueError(f"Malformed {ext.upper()} document")
                if any(n.lower().endswith("vbaproject.bin") for n in names):
                    raise ValueError("Macro-enabled documents are not supported")
        except zipfile.BadZipFile as exc:
            raise ValueError(f"Malformed {ext.upper()} document") from exc
    return ext


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Text files must use UTF-8 encoding") from exc


# Page furniture: blocks in the top or bottom margin whose text, ignoring digits such as page
# numbers, repeats on several pages. Only the first occurrence is kept, so the header's
# information (for example a policy ID) stays searchable once instead of in every chunk.
MARGIN_FRACTION = 0.08


def _margin_key(block, page_height):
    x0, y0, x1, y1 = block[:4]
    if y1 > page_height * MARGIN_FRACTION and y0 < page_height * (1 - MARGIN_FRACTION):
        return None
    return re.sub(r"\d+", "#", " ".join(block[4].split()).casefold())


def _repeated_margin_keys(doc) -> set[str]:
    if doc.page_count < 2:
        return set()
    pages_with = {}
    for page in doc:
        for block in page.get_text("blocks"):
            if len(block) >= 5 and isinstance(block[4], str) and block[4].strip():
                key = _margin_key(block, page.rect.height)
                if key:
                    pages_with.setdefault(key, set()).add(page.number)
    return {key for key, pages in pages_with.items() if len(pages) >= 2}


# Wrapped table rows: borderless PDF tables can report each wrapped line of a cell as its own
# row. A row is merged into the previous one only when it sits much closer to it than rows in
# that table normally do AND it reads as a continuation (empty or lowercase first cell).
CONTINUATION_GAP_RATIO = 0.5


def _merge_wrapped_rows(rows, gaps):
    """rows: cell texts per row (header first); gaps: vertical gap before each row (None if unknown)."""
    known = sorted(g for g in gaps[1:] if g is not None)
    if len(known) < 2:
        return rows, [1] * len(rows)
    typical = known[len(known) // 2]
    merged, spans = [rows[0]], [1]
    for values, gap in zip(rows[1:], gaps[1:]):
        first = values[0].strip() if values else ""
        reads_as_continuation = not first or first[0].islower()
        if (len(merged) > 1 and gap is not None and typical > 0
                and gap < typical * CONTINUATION_GAP_RATIO and reads_as_continuation):
            merged[-1] = [" ".join(part for part in (a.strip(), b.strip()) if part)
                          for a, b in zip(merged[-1], values)]
            spans[-1] += 1
        else:
            merged.append(values)
            spans.append(1)
    return merged, spans


def _row_gaps(page, table):
    """Vertical distance between the text of consecutive table rows."""
    import pymupdf
    words = page.get_text("words")
    gaps, previous_bottom = [], None
    for row in table.rows:
        rect = pymupdf.Rect(row.bbox)
        inside = [w for w in words if rect.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))]
        if not inside:
            gaps.append(None)
            continue
        top, bottom = min(w[1] for w in inside), max(w[3] for w in inside)
        gaps.append(None if previous_bottom is None else top - previous_bottom)
        previous_bottom = bottom
    return gaps


def parse_pdf(filename: str, content: bytes) -> list[Segment]:
    import pymupdf
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
        if doc.needs_pass:
            raise ValueError("Password-protected PDF files are not supported")
        segments = []
        repeated_margins = _repeated_margin_keys(doc)
        kept_margins = set()
        for page_number, page in enumerate(doc, 1):
            tables = []
            try:
                tables = [table for table in page.find_tables().tables
                          if len(table.rows) > 1 and table.col_count > 1]
            except Exception:
                # Keep the ordinary text extraction fallback for PDFs whose
                # vector/layout content cannot be interpreted as a table.
                tables = []

            table_bounds = [pymupdf.Rect(table.bbox) for table in tables]
            page_years = set(re.findall(r"\b20\d{2}\b", page.get_text("text")))
            for table_number, table in enumerate(tables, 1):
                rows = []
                for row in table.rows:
                    rows.append([
                        " ".join(page.get_textbox(pymupdf.Rect(cell)).split()) if cell else ""
                        for cell in row.cells
                    ])
                if not rows:
                    continue
                try:
                    rows, _ = _merge_wrapped_rows(rows, _row_gaps(page, table))
                except Exception:
                    pass  # keep the rows as detected if their geometry cannot be read
                headers = [" ".join(value.split()) for value in rows[0]]
                for row_number, values in enumerate(rows[1:], 1):
                    fields = []
                    for header, raw_value in zip(headers, values):
                        if not header or not raw_value or not raw_value.strip():
                            continue
                        value = raw_value.strip()
                        if ("date" in header.casefold() and len(page_years) == 1
                                and not re.search(r"\b20\d{2}\b", value)):
                            year = next(iter(page_years))
                            value = re.sub(r"(\b\d{1,2}\s+[A-Za-z]{3,9})(?=,)",
                                           rf"\1 {year}", value, count=1)
                        fields.append(f"{header}: {value}")
                    if fields:
                        segments.append(Segment(
                            "\n".join(fields),
                            f"Page {page_number}, Table {table_number}, Row {row_number}",
                            {"page_number": page_number, "table_number": table_number,
                             "row_number": row_number, "table_row_count": len(rows) - 1,
                             "record_type": "table_row"},
                        ))

            # PyMuPDF returns text blocks in reading order. Keep paragraph
            # blocks intact and omit blocks contained by recognized table bounds;
            # the corresponding table rows above retain their headers and cells.
            for block in page.get_text("blocks"):
                if len(block) < 5 or not isinstance(block[4], str) or not block[4].strip():
                    continue
                x0, y0, x1, y1 = block[:4]
                center_x, center_y = (x0 + x1) / 2, (y0 + y1) / 2
                in_table = any(bounds.contains(pymupdf.Point(center_x, center_y))
                               for bounds in table_bounds)
                margin_key = _margin_key(block, page.rect.height)
                if margin_key in repeated_margins:
                    if margin_key in kept_margins:
                        continue
                    kept_margins.add(margin_key)
                if not in_table:
                    segments.append(Segment(block[4].strip(), f"Page {page_number}",
                                            {"page_number": page_number}))
        doc.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Could not read PDF") from exc
    if not segments:
        raise ValueError("PDF has no extractable text; image-only PDFs require OCR, which is not enabled")
    return segments


def parse_csv(filename: str, content: bytes) -> list[Segment]:
    try:
        rows = csv.reader(io.StringIO(_decode(content), newline=""), strict=True)
        headers = next(rows, None)
        if not headers or not any(h.strip() for h in headers):
            raise ValueError("CSV must contain a header row")
        result = []
        for rowno, row in enumerate(rows, 2):
            if len(row) != len(headers):
                raise ValueError(f"Malformed CSV at row {rowno}: expected {len(headers)} fields, got {len(row)}")
            fields = [f"{h.strip()}: {v.strip()}" for h, v in zip(headers, row) if h.strip() and v.strip()]
            if fields:
                result.append(Segment("\n".join(fields), f"Row {rowno}",
                                      {"row_number": rowno, "record_type": "structured_row"}))
        if not result:
            raise ValueError("CSV contains no data records")
        return result
    except (csv.Error, StopIteration) as exc:
        raise ValueError(f"Malformed CSV: {exc}") from exc


def parse_json(filename: str, content: bytes) -> list[Segment]:
    try:
        value = json.loads(_decode(content))
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Malformed JSON: {exc}") from exc
    result = []
    visited = 0
    def visit(v, path, depth=0):
        nonlocal visited
        visited += 1
        if depth > 50 or visited > 100000:
            raise ValueError("JSON exceeds supported complexity limits")
        if isinstance(v, dict):
            for k, x in v.items(): visit(x, f"{path}.{k}", depth + 1)
        elif isinstance(v, list):
            for i, x in enumerate(v): visit(x, f"{path}[{i}]", depth + 1)
        else:
            result.append((path, "null" if v is None else str(v)))
    visit(value, "$")
    # Keep each top-level record together while retaining paths.
    if isinstance(value, list): records = [(f"$[{i}]", item) for i, item in enumerate(value)]
    elif isinstance(value, dict) and any(isinstance(v, (dict, list)) for v in value.values()):
        records = [(f"$.{k}", v) for k, v in value.items()]
    else: records = [("$", value)]
    out = []
    for path, record in records:
        pairs = []
        def collect(v, p):
            if isinstance(v, dict):
                for k, x in v.items(): collect(x, f"{p}.{k}")
            elif isinstance(v, list):
                for i, x in enumerate(v): collect(x, f"{p}[{i}]")
            else: pairs.append(f"{p}: {'null' if v is None else v}")
        collect(record, path)
        if pairs:
            out.append(Segment("\n".join(pairs), path,
                               {"json_path": path, "record_type": "json_record"}))
    return out


def parse_excel(filename: str, content: bytes) -> list[Segment]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        out = []
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True); headers = next(it, ())
            for rowno, row in enumerate(it, 2):
                fields = [f"{h}: {'formula ' + v + ' (cached value unavailable)' if isinstance(v, str) and v.startswith('=') else (v.isoformat() if hasattr(v, 'isoformat') else v)}" for h, v in zip(headers, row) if h is not None and v is not None]
                if fields: out.append(Segment("\n".join(fields), f"Sheet: {ws.title}, Row: {rowno}",
                                              {"sheet_name": ws.title, "row_number": rowno,
                                               "record_type": "structured_row"}))
        wb.close(); return out
    except Exception as exc:
        raise ValueError("Could not read Excel workbook") from exc


def parse_docx(filename: str, content: bytes) -> list[Segment]:
    from docx import Document
    try:
        doc = Document(io.BytesIO(content)); out=[]; pno=0
        section = ""
        for p in doc.paragraphs:
            pno += 1
            if not p.text.strip():
                continue
            style = getattr(getattr(p, "style", None), "name", "") or ""
            is_heading = style.lower().startswith("heading") or style.lower() == "title"
            if is_heading:
                section = p.text.strip()
            out.append(Segment(p.text.strip(), f"Paragraph {pno}",
                               {"paragraph_number": pno, "section": section} if section else
                               {"paragraph_number": pno}))
        for ti, table in enumerate(doc.tables, 1):
            for ri, row in enumerate(table.rows, 1):
                fields = [f"Column {i}: {c.text.strip()}" for i,c in enumerate(row.cells,1) if c.text.strip()]
                if fields: out.append(Segment("\n".join(fields), f"Table {ti}, Row {ri}",
                                              {"table_number": ti,"row_number":ri,
                                               "record_type":"docx_table_row"}))
        return out
    except Exception as exc:
        raise ValueError("Could not read DOCX document") from exc


def parse_txt(filename: str, content: bytes) -> list[Segment]:
    text = _decode(content); out=[]; lines=text.splitlines(); start=None; buf=[]
    for i, line in enumerate(lines, 1):
        if line.strip():
            if start is None: start=i
            buf.append(line)
        elif buf:
            out.append(Segment("\n".join(buf), f"Lines {start}-{i-1}", {"line_start":start,"line_end":i-1})); buf=[]; start=None
    if buf: out.append(Segment("\n".join(buf), f"Lines {start}-{len(lines)}", {"line_start":start,"line_end":len(lines)}))
    return out


PARSERS = {"pdf":parse_pdf,"csv":parse_csv,"json":parse_json,"xlsx":parse_excel,"docx":parse_docx,"txt":parse_txt}
def parse_document(filename: str, file_type: str, content: bytes) -> list[Segment]:
    ext = Path(filename).suffix.lower().lstrip(".")
    kind = (file_type or ext).lower().split("/")[-1].lstrip(".")
    if kind not in SUPPORTED or ext != kind: raise ValueError("Unsupported or mismatched document format")
    validate_document(filename, content)
    return PARSERS[kind](filename, content)
