from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from tools.build_sqlite import build_database


class SqliteMidiMapTests(unittest.TestCase):
    def test_maps_round_trip_from_catalog(self):
        data_dir = Path(__file__).parents[1] / "data"
        catalog = json.loads((data_dir / "catalog.json").read_text(encoding="utf-8-sig"))
        expected = {}
        for entry in catalog:
            for field, kind in (("controllerMaps", "controller"), ("keyswitchMaps", "keyswitch")):
                for midi_map in entry.get(field, []):
                    key = (entry["vendorId"], entry["libraryId"], entry["instrumentId"], kind, midi_map["productVersion"])
                    expected[key] = midi_map

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "orch.db"
            report = build_database(data_dir, path)
            with closing(sqlite3.connect(path)) as db:
                rows = db.execute("""
                    SELECT e.vendor_id, e.library_id, e.instrument_id, m.map_type,
                           m.product_version, m.map_json
                    FROM catalog_midi_maps m
                    JOIN catalog_entries e ON e.id = m.catalog_entry_id
                """).fetchall()
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            actual = {tuple(row[:5]): json.loads(row[5]) for row in rows}
            self.assertEqual(actual, expected)
            self.assertEqual(report.catalog_midi_maps, len(expected))
            controller = actual[("samplemodeling", "the-trumpet", "trumpet", "controller", "4.0")]
            keyswitch = actual[("samplemodeling", "the-trumpet", "trumpet", "keyswitch", "4.0")]
            self.assertEqual(len(controller["mappings"]), 31)
            self.assertTrue(any(len(mapping["notes"]) == 2 for mapping in keyswitch["mappings"]))


if __name__ == "__main__":
    unittest.main()
