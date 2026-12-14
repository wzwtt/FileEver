from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fileever.config import Config
from fileever.errors import SessionExpired, Transient
from fileever.hosts.base import UploadResult
from fileever.ledger import Ledger
from fileever.models import Copy, FileRecord, MISSING, OK, REPAIR_FAILED, UNKNOWN
from fileever.service import FileEverService


def make_config(data_dir: str) -> Config:
    return Config({
        "data_dir": data_dir,
        "part_size_mb": 1,
        "timeout": 5,
        "upload_workers": 1,
        "quorum": 3,
        "hosts": {"buzzheavier": {"enabled": True}},
    })


class FakeAdapter:
    name = "buzzheavier"

    def __init__(self, behavior):
        self.behavior = behavior
        self.calls: list[dict] = []

    def upload(self, source, name, size, cursor=None, on_progress=None):
        self.calls.append({"name": name, "size": size, "cursor": cursor})
        return self.behavior(source, name, size, cursor, on_progress)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.config = make_config(self.tmp)
        self.ledger = Ledger(Path(self.tmp) / "data")
        self.ledger.ensure()
        self.src = Path(self.tmp) / "hello.bin"
        self.src.write_bytes(b"hello fileever")
        self.adapter = FakeAdapter(self._ok_behavior)
        patcher = mock.patch("fileever.service.get_adapter", return_value=self.adapter)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def _ok_behavior(source, name, size, cursor, on_progress):
        return UploadResult(id="x1", url="https://h/x1", size=size)

    def test_add_file_upload_and_ledger(self):
        with FileEverService(self.config, self.ledger) as service:
            record = service.add_file(self.src, hosts=["buzzheavier"], verify=False)

        self.assertEqual(len(record.copies), 1)
        copy = record.copies[0]
        self.assertEqual(copy.status, UNKNOWN)  # verify=False skips the browser check
        self.assertEqual(copy.id, "x1")
        self.assertIsNone(copy.part_cursor)
        self.assertEqual(self.adapter.calls[0]["name"], "hello.bin")
        loaded = self.ledger.load(record.key)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.copies[0].id, "x1")
        manifest = self.ledger.rebuild_manifest()
        self.assertEqual(manifest["file_count"], 1)

    def test_failed_upload_persists_cursor_for_resume(self):
        state = {"v": 1, "part_size": 4, "part_count": 2, "done": [0]}

        def behavior(source, name, size, cursor, on_progress):
            if on_progress:
                on_progress(state)
            raise Transient("boom mid-transfer")

        self.adapter.behavior = behavior
        with FileEverService(self.config, self.ledger) as service:
            record = service.add_file(self.src, hosts=["buzzheavier"], verify=False)

        self.assertEqual(record.copies[0].status, REPAIR_FAILED)
        loaded = self.ledger.load(record.key)
        assert loaded is not None
        self.assertEqual(loaded.copies[0].part_cursor, state)

    def test_second_add_resumes_with_saved_cursor(self):
        calls = {"n": 0}
        seen_cursors = []

        def behavior(source, name, size, cursor, on_progress):
            seen_cursors.append(cursor)
            calls["n"] += 1
            if calls["n"] == 1:
                if on_progress:
                    on_progress({"v": 1, "part_size": 4, "part_count": 2, "done": [0]})
                raise Transient("boom mid-transfer")
            return UploadResult(id="x2", url="https://h/x2", size=size)

        self.adapter.behavior = behavior
        with FileEverService(self.config, self.ledger) as service:
            first = service.add_file(self.src, hosts=["buzzheavier"], verify=False)
            second = service.add_file(self.src, hosts=["buzzheavier"], verify=False)

        self.assertEqual(first.key, second.key)  # content-addressed key
        self.assertEqual(seen_cursors[0], None)
        self.assertEqual(seen_cursors[1], {"v": 1, "part_size": 4, "part_count": 2, "done": [0]})
        self.assertEqual(second.copies[0].status, UNKNOWN)
        self.assertIsNone(second.copies[0].part_cursor)
        self.assertEqual(second.copies[0].id, "x2")

    def test_session_expired_clears_cursor(self):
        def behavior(source, name, size, cursor, on_progress):
            if on_progress:
                on_progress({"v": 1, "part_size": 4, "part_count": 2, "done": [0]})
            raise SessionExpired("host forgot the session")

        self.adapter.behavior = behavior
        with FileEverService(self.config, self.ledger) as service:
            record = service.add_file(self.src, hosts=["buzzheavier"], verify=False)

        self.assertEqual(record.copies[0].status, REPAIR_FAILED)
        loaded = self.ledger.load(record.key)
        assert loaded is not None
        self.assertIsNone(loaded.copies[0].part_cursor)

    def test_repair_skipped_when_size_unknown(self):
        record = FileRecord(key="f_nosize", name="x.bin", size=0)
        record.upsert_copy(Copy(host="buzzheavier", id="a", status=MISSING))
        self.ledger.save(record)
        with FileEverService(self.config, self.ledger) as service:
            service.repair_file(record)
        self.assertIn("size unknown", record.notes)
        self.assertEqual(self.adapter.calls, [])

    def test_repair_marks_lost_when_no_healthy_source(self):
        record = FileRecord(key="f_lost", name="x.bin", size=10)
        record.upsert_copy(Copy(host="buzzheavier", id="a", status=MISSING))
        self.ledger.save(record)
        with FileEverService(self.config, self.ledger) as service:
            service.repair_file(record)
        self.assertEqual([c.status for c in record.copies], ["lost"])
        self.assertEqual(self.adapter.calls, [])


if __name__ == "__main__":
    unittest.main()
