"""Persistent content-hash lookup, including legacy uploads without a manifest."""
import hashlib
import json
from pathlib import Path


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def find_duplicate(content: bytes, upload_dir: Path, metadata_dir: Path):
    key = digest(content)
    manifest = metadata_dir / "content_hashes.json"
    stored = {}
    if manifest.exists():
        try: stored = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): stored = {}
    if key in stored:
        return stored[key]
    # Historical documents predate the hash manifest. Index them in place;
    # no duplicate is removed or rewritten.
    for path in upload_dir.glob("*"):
        if path.is_file():
            try:
                data = path.read_bytes()
                old_id = path.stem
                stored[digest(data)] = old_id
                if digest(data) == key:
                    metadata_dir.mkdir(parents=True, exist_ok=True)
                    manifest.write_text(json.dumps(stored, indent=2), encoding="utf-8")
                    return old_id
            except OSError:
                continue
    return None


def remember(content: bytes, document_id: str, metadata_dir: Path):
    metadata_dir.mkdir(parents=True, exist_ok=True)
    path = metadata_dir / "content_hashes.json"
    try: entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError): entries = {}
    entries[digest(content)] = document_id
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    tmp.replace(path)
