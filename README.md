# OwnLife Audio Terminology

Canonical terminology data and deterministic alias-resolution support shared by OwnLife Audio tools.

## Status

The first implementation slice is available: canonical seed data, JSON schemas, a deterministic Python resolver, validation tooling, and a generated distribution/sync pipeline for runtime consumers.

## Repository layout

- `data/` — authoritative terminology JSON files, including the generated `catalog.json`
- `data/instrument-properties.json` — canonical per-instrument pitch and loudness-reference properties; SymphonicBalance fetches this as a hosted JSON reference
- `data/catalog/` — per-library catalog source files that are combined into `catalog.json`
- `assets/instrument-icons/` — canonical instrument icon PNGs keyed by `iconKey` from `data/instruments.json`
- `schema/` — JSON Schema definitions
- `tests/` — resolver and validation fixtures
- `tools/` — validation and generation tooling

Applications such as NTD Engine and NTD Detector must consume this repository's data rather than maintaining independent terminology sources. SymphonicBalance consumes instrument identity/icon metadata from its mirrored `orch.db`, but loudness-reference targets come from the hosted `data/instrument-properties.json` file so target changes can ship without reinstalling the plugin. Instrument icon PNGs are also canonical here under `assets/instrument-icons/`; NtdEngine currently consumes that icon set at runtime, while other consumers should mirror it only if they actually render instrument icons.

```mermaid
flowchart TD
    subgraph Canonical["Canonical Terminology Source"]
        Vendors["data/vendors.json"]
        Libraries["data/libraries.json"]
        Instruments["data/instruments.json"]
        InstrumentIcons["assets/instrument-icons/*.png"]
        InstrumentProps["data/instrument-properties.json"]
        Articulations["data/articulations.json"]
        Variants["data/variants.json"]
        CatalogSources["data/catalog/*.json"]
    end

    Build["tools/build_catalog.ps1<br/>or build_catalog.py"]
    Aggregate["data/catalog.json"]
    Validate["tools/validate_terminology.py"]
    Resolver["orch_terminology/resolver.py"]
    Tests["python -m unittest discover -s tests"]

    subgraph Consumers["Consumer Applications and Mirrors"]
        Website["OwnLifeAudioWebsite"]
        Detector["NTD Detector"]
        Engine["NTD Engine"]
        SymphonicBalance["SymphonicBalance"]
    end

    CatalogSources --> Build --> Aggregate
    Vendors --> Validate
    Libraries --> Validate
    Instruments --> Validate
    InstrumentIcons --> Validate
    InstrumentProps --> Validate
    Articulations --> Validate
    Variants --> Validate
    Aggregate --> Validate

    Vendors --> Resolver
    Libraries --> Resolver
    Instruments --> Resolver
    Articulations --> Resolver
    Variants --> Resolver
    Aggregate --> Resolver

    Validate --> Tests
    Resolver --> Tests

    Aggregate --> Website
    Aggregate --> Detector
    Aggregate --> Engine
    InstrumentIcons --> Detector
    InstrumentIcons --> Engine
    InstrumentIcons --> SymphonicBalance
    InstrumentProps --> SymphonicBalance
    Aggregate --> SymphonicBalance
    Vendors --> Website
    Libraries --> Website
    Instruments --> Website
    Articulations --> Website
    Variants --> Website
```

## Editing terminology data

Edit the canonical JSON files in `data/` and the canonical instrument PNGs in `assets/instrument-icons/`. The copies in consuming applications are mirrors and can be overwritten during synchronization when those consumers actually need the icon assets.

For catalog relationships, edit the per-library source files in `data/catalog/`. `python tools/build_distribution.py` regenerates the aggregate `data/catalog.json` before building the database. To regenerate only the catalog, run `pwsh -File tools/build_catalog.ps1`.

Controller and keyswitch maps live in `data/controller-maps/` and `data/keyswitch-maps/`. The catalog builder attaches them to the matching vendor/library/instrument entry as optional `controllerMaps` and `keyswitchMaps` arrays. Their generated shapes are defined by `$defs.controllerMap` and `$defs.keyswitchMap` in `schema/catalog.schema.json`. Each array item describes one product version; select the appropriate `productVersion` before rendering. If a field is absent, its mappings are unknown, not necessarily empty.

Each map has a `completeness` flag, a `scope`, a source citation, and `mappings`. Controller entries identify a `parameter` and an `input` (`cc` with a number, or `pitchBend`); `notes` describes conditions and remapping. Keyswitch entries have an `action`, a `group`, and a `notes` array: one MIDI note denotes a single switch, multiple notes denote a simultaneous combination. Display note names using the map's `noteNaming` convention; the numeric MIDI note is authoritative. Both mapping types provide `sourcePage`, and the map's source describes where to find the manual. The source `location` may refer to a locally installed product manual rather than a public URL. Conditions and descriptions should remain visible to users, since a CC or switch can behave differently depending on mode or velocity.

These maps are also available in SQLite in `catalog_midi_maps`. Join `catalog_entry_id` to `catalog_entries.id`; `map_type` is `controller` or `keyswitch`, and `product_version` identifies the product version. `map_json` contains the complete map object in the same format as an item of the corresponding catalog JSON array. For example:

```sql
SELECT m.map_type, m.product_version, m.map_json
FROM catalog_midi_maps AS m
JOIN catalog_entries AS e ON e.id = m.catalog_entry_id
WHERE e.vendor_id = 'samplemodeling'
  AND e.library_id = 'the-trumpet'
  AND e.instrument_id = 'trumpet';
```

No row means the map is unknown, not necessarily that the instrument has no mappings. The fields are optional for backward compatibility, so consumers should tolerate missing maps and unfamiliar future mapping types. The SQLite table is additive; existing tables and schema version remain unchanged.

Keep entity IDs stable because libraries and `contexts.json` reference them directly. Aliases/abbreviations must never contain whitespace; use hyphens instead. Alias order matters: the first alias is used as the default abbreviation in the website's clipboard string. Avoid alias collisions within a category and preserve `schemaVersion: 1`. Each instrument `iconKey` identifies its preferred PNG in `assets/instrument-icons/`; consumers must fall back to `default.png` when that file is unavailable.

The canonical vocabulary now includes `variants.json` for optional articulation qualifiers. Use `variant` as a separate normalized field rather than folding qualifiers back into `articulation`.

`instrument-properties.json` is keyed by instrument ID from `instruments.json`. It currently supports pitch range, recommended measurement range, and factory loudness-reference targets for `long`, `short`, and `percussion` capture modes. Loudness targets may be scalar numbers or `[min, max]` ranges. An optional `dataQuality` field marks inferred records as `approximation`; records without that field are measured. Treat it as canonical source data; its pitch ranges and loudness targets reach SymphonicBalance and the website Balance page through the generated `orch.db` (`instrument_properties`, `instrument_loudness_targets`).

After editing, validate the data, rebuild the runtime distribution, and run the tests:

```powershell
python tools/build_distribution.py
python -m unittest discover -s tests
```

## Checks

From the repository root:

```powershell
python tools/build_distribution.py --skip-sync
python -m unittest discover -s tests
```

The resolver normalizes separators and case, prefers contextual aliases, supports longest-match filename parsing, and reports unresolved or ambiguous terms explicitly. It also resolves optional articulation variants when they are present in the canonical vocabulary.
