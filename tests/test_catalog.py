from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from orch_terminology.catalog import build_catalog_document, dump_json, validate_catalog_document


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data_dir = Path(__file__).parents[1] / "data"

    def test_build_catalog_from_repository_data(self):
        catalog, report = build_catalog_document(self.data_dir)
        self.assertFalse(report.validation_errors)
        self.assertEqual(catalog, sorted(catalog, key=lambda item: (item["vendorId"], item["libraryId"], item["instrumentId"])))
        for entry in catalog:
            self.assertIn("articulations", entry)
            self.assertGreater(len(entry["articulations"]), 0)
            self.assertEqual(
                entry["articulations"],
                sorted(entry["articulations"], key=lambda item: item["articulationId"]),
            )

    def test_trumpet_maps_are_embedded_in_catalog(self):
        catalog, report = build_catalog_document(self.data_dir)
        self.assertFalse(report.validation_errors)
        trumpet = next(e for e in catalog if (e["vendorId"], e["libraryId"], e["instrumentId"]) == ("samplemodeling", "the-trumpet", "trumpet"))
        for field, directory in (("controllerMaps", "controller-maps"), ("keyswitchMaps", "keyswitch-maps")):
            sources = []
            for filename in ("the-trumpet-v3-trumpet.json", "the-trumpet-v4.json"):
                source = json.loads((self.data_dir / directory / "samplemodeling" / filename).read_text(encoding="utf-8"))
                for identity in ("vendorId", "libraryId", "instrumentId"):
                    source.pop(identity)
                sources.append(source)
            self.assertEqual(trumpet[field], sources)
        generated = json.loads((self.data_dir / "catalog.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(catalog, generated)

    def test_maps_with_invalid_notes_or_unknown_catalog_entry_are_rejected(self):
        from orch_terminology.catalog import _attach_maps, _validate_maps
        errors = []
        _validate_maps({"keyswitchMaps": [{"productVersion": "4", "completeness": "complete", "scope": "test", "source": {"title": "x", "location": "x", "access": "x", "pages": "x"}, "mappings": [{"notes": [{"number": 128, "name": "x"}], "action": "x", "group": "x", "sourcePage": 1}]}]}, "entry", errors)
        self.assertTrue(any("invalid MIDI notes" in error for error in errors))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "controller-maps" / "map.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"vendorId": "missing", "libraryId": "missing", "instrumentId": "missing", "productVersion": "4"}), encoding="utf-8")
            errors = []
            _attach_maps(Path(tmp), {}, errors)
            self.assertTrue(any("no matching catalog entry" in error for error in errors))

    def test_bbcso_controller_maps_distinguish_editions(self):
        catalog, report = build_catalog_document(self.data_dir)
        self.assertFalse(report.validation_errors)
        entries = {e['instrumentId']: e for e in catalog if e['vendorId'] == 'spitfire-audio' and e['libraryId'] == 'bbcso'}
        versions = lambda instrument: {m['productVersion'] for m in entries[instrument].get('controllerMaps', [])}
        self.assertEqual(versions('violins-i'), {'Discover (manual v2.0)', 'Core (manual v2.0)', 'Professional (manual v2.0)'})
        self.assertEqual(versions('bass-clarinet'), {'Professional (manual v2.0)'})
        self.assertEqual(versions('tuba'), {'Discover (manual v2.0)', 'Professional (manual v2.0)'})

    def test_infinite_brass_numbered_players_retain_family_maps(self):
        catalog, report = build_catalog_document(self.data_dir)
        self.assertFalse(report.validation_errors)
        entries = {e['instrumentId']: e for e in catalog if e['vendorId'] == 'aaron-venture' and e['libraryId'] == 'infinite-brass'}
        families = {'trumpet': ('trumpet', 4), 'horn': ('horn', 6), 'bass-trumpet': ('bass-trumpet', 2),
                    'tenor-trombone': ('trombone', 3), 'bass-trombone': ('bass-trombone', 3),
                    'contrabass-trombone': ('contrabass-trombone', 3), 'cimbasso': ('cimbasso', 3),
                    'euphonium': ('euphonium', 2)}
        self.assertEqual(len(entries), 37)
        for family, (prefix, count) in families.items():
            for number in range(1, count + 1):
                player = entries[f'{prefix}-{number}']
                for field in ('controllerMaps', 'keyswitchMaps'):
                    self.assertEqual(player[field][0]['mappings'], entries[family][field][0]['mappings'])
        self.assertNotIn(31, {m['input'].get('number') for m in entries['trumpet-1']['controllerMaps'][0]['mappings']})
        self.assertIn(31, {m['input'].get('number') for m in entries['trombone-1']['controllerMaps'][0]['mappings']})

    def test_numbered_woodwinds_and_acousticsamples_players(self):
        catalog, report = build_catalog_document(self.data_dir)
        self.assertFalse(report.validation_errors)
        entries = {(e['vendorId'], e['libraryId'], e['instrumentId']): e for e in catalog}
        families = [
            ('aaron-venture', 'infinite-woodwinds', 'flute', 'flute', 3),
            ('aaron-venture', 'infinite-woodwinds', 'oboe', 'oboe', 3),
            ('aaron-venture', 'infinite-woodwinds', 'clarinet', 'clarinet', 3),
            ('aaron-venture', 'infinite-woodwinds', 'bassoon', 'bassoon', 3),
            ('aaron-venture', 'infinite-woodwinds', 'soprano-saxophone', 'soprano-saxophone', 2),
            ('aaron-venture', 'infinite-woodwinds', 'alto-saxophone', 'alto-saxophone', 2),
            ('aaron-venture', 'infinite-woodwinds', 'tenor-saxophone', 'tenor-saxophone', 2),
            ('aaron-venture', 'infinite-woodwinds', 'baritone-saxophone', 'baritone-saxophone', 2),
            ('acousticsamples', 'vbrass-french-horns', 'horn', 'horn', 4),
            ('acousticsamples', 'vhorns-brass-section', 'trumpet', 'trumpet', 2),
            ('acousticsamples', 'vhorns-brass-section', 'flugelhorn', 'flugelhorn', 2),
            ('acousticsamples', 'vhorns-brass-section', 'tenor-trombone', 'trombone', 2),
            ('acousticsamples', 'vwinds-flutes', 'flute', 'flute', 2),
            ('acousticsamples', 'vwinds-flutes', 'alto-flute', 'alto-flute', 2),
            ('acousticsamples', 'vwinds-flutes', 'bass-flute', 'bass-flute', 2),
            ('acousticsamples', 'vwinds-flutes', 'piccolo', 'piccolo', 2),
            ('acousticsamples', 'vwinds-clarinets', 'clarinet', 'clarinet', 2),
            ('acousticsamples', 'vwinds-clarinets', 'bass-clarinet', 'bass-clarinet', 2),
            ('acousticsamples', 'vwinds-double-reeds', 'oboe', 'oboe', 3),
            ('acousticsamples', 'vwinds-double-reeds', 'english-horn', 'english-horn', 2),
            ('acousticsamples', 'vwinds-double-reeds', 'bassoon', 'bassoon', 2),
        ]
        for vendor, library, family, prefix, count in families:
            base = entries[(vendor, library, family)]
            for number in range(1, count + 1):
                player = entries[(vendor, library, f'{prefix}-{number}')]
                for field in ('controllerMaps', 'keyswitchMaps'):
                    self.assertEqual(bool(player.get(field)), bool(base.get(field)))
                    if field in base:
                        self.assertEqual(player[field][0]['mappings'], base[field][0]['mappings'])

    def test_samplemodeling_brass_and_strings_map_coverage(self):
        catalog, report = build_catalog_document(self.data_dir)
        self.assertFalse(report.validation_errors)
        libraries = {"the-trumpet", "the-trombone", "french-horn-tuba", "solo-chamber-ensemble-strings"}
        entries = [e for e in catalog if e["vendorId"] == "samplemodeling" and e["libraryId"] in libraries]
        self.assertEqual(len(entries), 22)
        for entry in entries:
            self.assertIn("controllerMaps", entry)
            self.assertIn("keyswitchMaps", entry)
            if entry["libraryId"] == "french-horn-tuba":
                version4 = next(m for m in entry["controllerMaps"] if m["productVersion"] == "4.0")
                cc_numbers = {m["input"].get("number") for m in version4["mappings"]}
                self.assertNotIn(25, cc_numbers)
                self.assertEqual(30 in cc_numbers, entry["instrumentId"] in {"horn", "wagner-tuba"})
        for entry in entries:
            if entry["libraryId"] == "solo-chamber-ensemble-strings":
                notes = entry["keyswitchMaps"][0]["mappings"]
                solo = next(m for m in notes if m["action"] == "Solo mode / reset")
                self.assertEqual(solo["notes"][0]["number"], 24 if entry["instrumentId"] in {"cello", "celli", "doublebass", "basses"} else 36)

    def test_build_catalog_from_split_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for filename in [
                "vendors.json",
                "libraries.json",
                "instruments.json",
                "articulations.json",
                "variants.json",
            ]:
                dump_json(tmp_path / filename, json.loads((self.data_dir / filename).read_text(encoding="utf-8")))

            source_dir = tmp_path / "catalog" / "spitfire-audio"
            source_dir.mkdir(parents=True, exist_ok=True)
            dump_json(
                source_dir / "bbcso.json",
                [
                    {
                        "vendorId": "spitfire-audio",
                        "libraryId": "bbcso",
                        "instrumentId": "trumpet",
                        "articulations": [
                            {"articulationId": "legato", "variantIds": []}
                        ],
                    }
                ],
            )
            dump_json(
                source_dir / "bbcso-extra.json",
                [
                    {
                        "vendorId": "spitfire-audio",
                        "libraryId": "bbcso",
                        "instrumentId": "horn",
                        "articulations": [
                            {"articulationId": "staccato", "variantIds": []}
                        ],
                    }
                ],
            )

            catalog, report = build_catalog_document(tmp_path)
            self.assertFalse(report.validation_errors)
            self.assertEqual(report.source_files, 2)
            self.assertEqual(
                [(entry["instrumentId"], entry["articulations"][0]["articulationId"]) for entry in catalog],
                [("horn", "staccato"), ("trumpet", "legato")],
            )

    def test_library_sources_consolidate_articulations_per_instrument(self):
        source_dir = self.data_dir / "catalog"
        for source_path in source_dir.rglob("*.json"):
            for entry in json.loads(source_path.read_text(encoding="utf-8")):
                articulation_ids = [item["articulationId"] for item in entry["articulations"]]
                self.assertEqual(
                    len(articulation_ids),
                    len(set(articulation_ids)),
                    f"{source_path.name}: duplicate articulation for {entry['instrumentId']}",
                )

    def test_catalog_validation_rejects_unknown_variant(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for filename in [
                "vendors.json",
                "libraries.json",
                "instruments.json",
                "articulations.json",
                "variants.json",
                "catalog.json",
            ]:
                dump_json(tmp_path / filename, json.loads((self.data_dir / filename).read_text(encoding="utf-8")))

            dump_json(
                tmp_path / "catalog.json",
                [
                    {
                        "vendorId": "spitfire-audio",
                        "libraryId": "bbcso",
                        "instrumentId": "trumpet",
                        "articulations": [
                            {"articulationId": "legato", "variantIds": ["unknown-variant"]}
                        ],
                    }
                ],
            )
            errors = validate_catalog_document(tmp_path)
            self.assertTrue(any("unknown variantId" in error for error in errors))

    def test_catalog_validation_rejects_duplicate_tuples(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for filename in [
                "vendors.json",
                "libraries.json",
                "instruments.json",
                "articulations.json",
                "variants.json",
                "catalog.json",
            ]:
                dump_json(tmp_path / filename, json.loads((self.data_dir / filename).read_text(encoding="utf-8")))

            dump_json(
                tmp_path / "catalog.json",
                [
                    {
                        "vendorId": "spitfire-audio",
                        "libraryId": "bbcso",
                        "instrumentId": "trumpet",
                        "articulations": [
                            {"articulationId": "legato", "variantIds": []}
                        ],
                    },
                    {
                        "vendorId": "spitfire-audio",
                        "libraryId": "bbcso",
                        "instrumentId": "trumpet",
                        "articulations": [
                            {"articulationId": "staccato", "variantIds": []}
                        ],
                    },
                ],
            )
            errors = validate_catalog_document(tmp_path)
            self.assertTrue(any("duplicate vendor/library/instrument tuple" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
