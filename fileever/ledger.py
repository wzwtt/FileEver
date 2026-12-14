from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable

from .anon import ledger_name
from .models import FileRecord, OK
from .util import atomic_write_json, iso, read_json, safe_name, sha256_file, file_sample_hash


class Ledger:
    """Per-file JSON records under data/files/<prefix>/<key>.json.

    A single giant JSON file becomes painful at thousands of files: every status
    change rewrites the whole file. Per-file records keep diffs small and let the
    GitHub Actions commit step merge only the records that changed.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.files_dir = self.root / "files"
        self.manifest_path = self.root / "manifest.json"

    def ensure(self) -> None:
        self.files_dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, key: str) -> Path:
        prefix = key[:2] if len(key) >= 2 else "00"
        return self.files_dir / prefix / f"{key}.json"

    def load(self, key: str) -> FileRecord | None:
        data = read_json(self.path_for(key))
        return FileRecord.from_dict(data) if data else None

    def all(self) -> list[FileRecord]:
        records: list[FileRecord] = []
        if not self.files_dir.exists():
            return records
        for path in sorted(self.files_dir.rglob("*.json")):
            data = read_json(path)
            if data:
                try:
                    records.append(FileRecord.from_dict(data))
                except Exception:
                    continue
        return records

    def save(self, record: FileRecord, changes_dir: str | Path | None = None) -> Path:
        record.updated_at = iso()
        path = self.path_for(record.key)
        atomic_write_json(path, record.to_dict())
        if changes_dir:
            atomic_write_json(Path(changes_dir) / f"{record.key}.json", record.to_dict())
        return path

    def delete(self, key: str) -> None:
        path = self.path_for(key)
        if path.exists():
            path.unlink()

    def find_by_host_id(self, host: str, file_id: str) -> FileRecord | None:
        for record in self.all():
            for copy in record.copies:
                if copy.host == host and copy.id == file_id:
                    return record
        return None

    def new_key(self, sha256: str | None = None) -> str:
        if sha256:
            return "f_" + sha256[:16]
        import secrets
        return "f_" + secrets.token_hex(8)

    def add_local(
        self,
        path: str | Path,
        name: str | None = None,
        quorum: int = 3,
        notes: str = "",
    ) -> FileRecord:
        source = Path(path)
        size = source.stat().st_size
        digest = sha256_file(source)
        key = self.new_key(digest)
        record = FileRecord(
            key=key,
            name=safe_name(name or source.name),
            size=size,
            sha256=digest,
            sample_hash=file_sample_hash(source, size),
            quorum=quorum,
            notes=notes,
        )
        # Same content re-added: keep the existing copies (including any
        # part_cursor) so an interrupted upload can resume instead of being
        # wiped by the fresh record.
        existing = self.load(key)
        if existing is not None and existing.key == key:
            record.copies = existing.copies
            if existing.sha256 == digest and not notes:
                record.notes = existing.notes
        record.plain_name = record.name
        self.save(record)
        return record

    def rebuild_manifest(self) -> dict:
        entries = []
        for record in self.all():
            entries.append({
                "key": record.key,
                "name": ledger_name(record.name),
                "size": record.size,
                "quorum": record.quorum,
                "ok_count": record.ok_count,
                "updated_at": record.updated_at,
                "copies": [
                    {"host": c.host, "status": c.status, "next_check": c.next_check}
                    for c in record.copies
                ],
            })
        payload = {
            "version": 1,
            "updated_at": iso(),
            "file_count": len(entries),
            "files": entries,
        }
        atomic_write_json(self.manifest_path, payload)
        return payload

    def summary(self) -> dict:
        records = self.all()
        ok = sum(1 for r in records if r.ok_count >= r.quorum)
        needs = sum(1 for r in records if r.needs_repair)
        return {
            "files": len(records),
            "healthy": ok,
            "needs_repair": needs,
            "copies": sum(len(r.copies) for r in records),
            "ok_copies": sum(r.ok_count for r in records),
        }

    def merge_changes(self, changes_dir: str | Path) -> int:
        """Copy per-file records from a changes directory into the ledger."""
        changed = 0
        source = Path(changes_dir)
        if not source.exists():
            return 0
        for path in source.glob("*.json"):
            data = read_json(path)
            if not data:
                continue
            try:
                record = FileRecord.from_dict(data)
            except Exception:
                continue
            self.save(record)
            changed += 1
        return changed

    def clear(self) -> None:
        if self.files_dir.exists():
            shutil.rmtree(self.files_dir)
        if self.manifest_path.exists():
            self.manifest_path.unlink()
