from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fileever.anon import is_redacted, ledger_name, redact
from fileever.ledger import Ledger
from fileever.models import FileRecord

ENV = {"FILEEVER_NAME_KEY": "unit-test-key"}


class AnonUnitTests(unittest.TestCase):
    def test_no_key_passthrough(self):
        with mock.patch.dict("os.environ", {"FILEEVER_NAME_KEY": ""}):
            self.assertEqual(ledger_name("secret.bin"), "secret.bin")
            self.assertEqual(redact("secret.bin"), "secret.bin")

    @mock.patch.dict("os.environ", ENV)
    def test_deterministic_pseudonym(self):
        first = ledger_name("secret.bin")
        second = ledger_name("secret.bin")
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("anon:"))
        self.assertNotEqual(first, ledger_name("other.bin"))
        self.assertEqual(len(first), len("anon:") + 16)

    @mock.patch.dict("os.environ", ENV)
    def test_idempotent_for_pseudonyms(self):
        pseudonym = ledger_name("secret.bin")
        self.assertEqual(ledger_name(pseudonym), pseudonym)
        self.assertTrue(is_redacted(pseudonym))
        self.assertFalse(is_redacted("plain.bin"))

    @mock.patch.dict("os.environ", ENV)
    def test_empty_and_none(self):
        self.assertEqual(ledger_name(None), "")
        self.assertEqual(ledger_name(""), "")


class AnonLedgerTests(unittest.TestCase):
    def _ledger(self, tmp: str) -> Ledger:
        ledger = Ledger(Path(tmp) / "data")
        ledger.ensure()
        return ledger

    @mock.patch.dict("os.environ", ENV)
    def test_record_serializes_pseudonym(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger(tmp)
            record = FileRecord(key="f_anon", name="secret.bin", size=1)
            # plain_name mirrors the in-memory plaintext; to_dict must redact it.
            record.plain_name = record.name
            data = record.to_dict()
            self.assertTrue(data["name"].startswith("anon:"))
            ledger.save(record)
            loaded = ledger.load("f_anon")
            assert loaded is not None
            self.assertTrue(loaded.name.startswith("anon:"))
            self.assertIsNone(loaded.plain_name)

    @mock.patch.dict("os.environ", ENV)
    def test_manifest_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger(tmp)
            record = FileRecord(key="f_anon", name="secret.bin", size=1)
            ledger.save(record)
            manifest = ledger.rebuild_manifest()
            self.assertTrue(manifest["files"][0]["name"].startswith("anon:"))

    def test_plaintext_without_key(self):
        with mock.patch.dict("os.environ", {"FILEEVER_NAME_KEY": ""}):
            with tempfile.TemporaryDirectory() as tmp:
                ledger = self._ledger(tmp)
                record = FileRecord(key="f_plain", name="secret.bin", size=1)
                ledger.save(record)
                loaded = ledger.load("f_plain")
                assert loaded is not None
                self.assertEqual(loaded.name, "secret.bin")

    @mock.patch.dict("os.environ", ENV)
    def test_pseudonym_survives_reload_without_churn(self):
        """A saved pseudonym re-saved under the same key stays byte-identical."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger(tmp)
            record = FileRecord(key="f_churn", name="secret.bin", size=1)
            ledger.save(record)
            first = ledger.load("f_churn")
            assert first is not None
            first_data = first.to_dict()
            ledger.save(first)
            second = ledger.load("f_churn")
            assert second is not None
            self.assertEqual(first_data["name"], second.to_dict()["name"])


if __name__ == "__main__":
    unittest.main()
