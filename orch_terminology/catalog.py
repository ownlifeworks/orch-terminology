from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import os
import json
from pathlib import Path
import re
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CATALOG_SOURCE_DIRNAME = "catalog"
DATA_FILENAMES = {
    "vendor": "vendors.json",
    "library": "libraries.json",
    "instrument": "instruments.json",
    "articulation": "articulations.json",
    "variant": "variants.json",
}
PLURALS = {
    "vendor": "vendors",
    "library": "libraries",
    "instrument": "instruments",
    "articulation": "articulations",
    "variant": "variants",
}
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass(frozen=True)
class CatalogBuildReport:
    source_files: int
    new_catalog_entries: int
    existing_entries_updated: int
    new_articulation_relationships: int
    new_variant_relationships: int
    duplicates_removed: int
    unresolved_references: tuple[str, ...]
    validation_errors: tuple[str, ...]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        delete=False,
        dir=path.parent,
        prefix=f".{path.stem}.",
        suffix=".tmp",
    ) as handle:
        handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        temp_path = Path(handle.name)
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def load_canonical_documents(data_dir: Path) -> dict[str, dict[str, Any]]:
    documents: dict[str, dict[str, Any]] = {}
    for kind, filename in DATA_FILENAMES.items():
        documents[kind] = load_json(data_dir / filename)
    return documents


def _load_catalog_sources(data_dir: Path) -> tuple[list[dict[str, Any]], tuple[str, ...], int]:
    source_dir = data_dir / CATALOG_SOURCE_DIRNAME
    if not source_dir.exists():
        return [], (), 0

    source_files = sorted(path for path in source_dir.rglob("*.json") if path.is_file())
    if not source_files:
        return [], (f"{CATALOG_SOURCE_DIRNAME}: no source JSON files found",), 0

    catalog: list[dict[str, Any]] = []
    errors: list[str] = []
    for path in source_files:
        relative = path.relative_to(data_dir)
        payload = load_json(path)
        if not isinstance(payload, list):
            errors.append(f"{relative}: must be a JSON array")
            continue
        for index, entry in enumerate(payload):
            if not isinstance(entry, dict):
                errors.append(f"{relative}[{index}]: must be an object")
                continue
            catalog.append(entry)

    return catalog, tuple(errors), len(source_files)


def _entity_index(document: dict[str, Any], plural: str) -> dict[str, dict[str, Any]]:
    entities = document.get(plural, [])
    return {
        entity["id"]: entity
        for entity in entities
        if isinstance(entity, dict) and isinstance(entity.get("id"), str)
    }


def _normalize_entry(entry: dict[str, Any]) -> dict[str, Any]:
    articulations = []
    for articulation in sorted(entry["articulations"].items(), key=lambda item: item[0]):
        articulation_id, variant_ids = articulation
        articulations.append(
            {
                "articulationId": articulation_id,
                "variantIds": sorted(variant_ids),
            }
        )
    result = {
        "vendorId": entry["vendorId"],
        "libraryId": entry["libraryId"],
        "instrumentId": entry["instrumentId"],
        "articulations": articulations,
    }
    for field in ("controllerMaps", "keyswitchMaps"):
        if field in entry:
            result[field] = entry[field]
    return result


def _catalog_index(catalog: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in catalog:
        key = (entry["vendorId"], entry["libraryId"], entry["instrumentId"])
        bucket = index.setdefault(
            key,
            {
                "vendorId": entry["vendorId"],
                "libraryId": entry["libraryId"],
                "instrumentId": entry["instrumentId"],
                "articulations": defaultdict(set),
            },
        )
        for articulation in entry.get("articulations", []):
            bucket["articulations"][articulation["articulationId"]].update(articulation.get("variantIds", []))
        for field in ("controllerMaps", "keyswitchMaps"):
            if field in entry:
                bucket[field] = entry[field]
    return index


def _attach_maps(data_dir: Path, index: dict, errors: list[str]) -> None:
    for directory, field in (("controller-maps", "controllerMaps"), ("keyswitch-maps", "keyswitchMaps")):
        seen: set[tuple] = set()
        for path in sorted((data_dir / directory).rglob("*.json")):
            try:
                document = load_json(path)
                key = tuple(document[k] for k in ("vendorId", "libraryId", "instrumentId"))
                version = document["productVersion"]
                if not all(isinstance(value, str) and value for value in (*key, version)):
                    raise ValueError("IDs and productVersion must be nonempty strings")
                if key not in index:
                    raise ValueError(f"no matching catalog entry for {key}")
                if (*key, version) in seen:
                    raise ValueError(f"duplicate map for {key} version {version}")
                seen.add((*key, version))
                payload = {k: v for k, v in document.items() if k not in ("vendorId", "libraryId", "instrumentId")}
                index[key].setdefault(field, []).append(payload)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append(f"{path.relative_to(data_dir)}: {exc}")
        for entry in index.values():
            if field in entry:
                entry[field].sort(key=lambda item: item["productVersion"])


def _validate_maps(entry: dict[str, Any], prefix: str, errors: list[str]) -> None:
    def fail(message: str) -> None:
        errors.append(f"{prefix}: {message}")

    for field in ("controllerMaps", "keyswitchMaps"):
        if field not in entry:
            continue
        maps = entry[field]
        if not isinstance(maps, list) or not maps:
            fail(f"{field} must be a non-empty array")
            continue
        versions = set()
        for item in maps:
            if not isinstance(item, dict):
                fail(f"{field} map must be an object")
                continue
            version = item.get("productVersion")
            if not isinstance(version, str) or not version or version in versions:
                fail(f"{field} productVersion must be a unique non-empty string")
            elif isinstance(version, str):
                versions.add(version)
            if item.get("completeness") not in ("partial", "complete"):
                fail(f"{field} completeness must be partial or complete")
            if not isinstance(item.get("scope"), str) or not item["scope"]:
                fail(f"{field} scope must be a non-empty string")
            if field == "keyswitchMaps" and (not isinstance(item.get("noteNaming"), str) or not item["noteNaming"]):
                fail(f"{field} requires noteNaming")
            source = item.get("source")
            if not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source[k] for k in ("title", "location", "access", "pages")):
                fail(f"{field} requires source title, location, access and pages")
            mappings = item.get("mappings")
            if not isinstance(mappings, list) or not mappings:
                fail(f"{field} mappings must be a non-empty array")
                continue
            for mapping in mappings:
                if not isinstance(mapping, dict) or type(mapping.get("sourcePage")) is not int or mapping["sourcePage"] < 1:
                    fail(f"{field} mapping requires a positive sourcePage")
                    continue
                if field == "controllerMaps":
                    inp = mapping.get("input")
                    if not isinstance(mapping.get("parameter"), str) or not mapping["parameter"] or not isinstance(inp, dict):
                        fail(f"{field} mapping requires parameter and input")
                    elif inp.get("type") not in ("cc", "pitchBend") or (inp.get("type") == "cc" and (type(inp.get("number")) is not int or not 0 <= inp["number"] <= 127)):
                        fail(f"{field} has invalid MIDI input")
                else:
                    notes = mapping.get("notes")
                    if not isinstance(mapping.get("action"), str) or not mapping["action"] or not isinstance(mapping.get("group"), str) or not isinstance(notes, list) or not notes:
                        fail(f"{field} mapping requires action, group and notes")
                    elif any(not isinstance(n, dict) or type(n.get("number")) is not int or not 0 <= n["number"] <= 127 or not isinstance(n.get("name"), str) for n in notes):
                        fail(f"{field} has invalid MIDI notes")


def _catalog_index_to_list(index: dict[tuple[str, str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for key in sorted(index):
        entry = index[key]
        items.append(_normalize_entry(entry))
    return items


def _validate_catalog_entry(
    entry: dict[str, Any],
    *,
    vendors: dict[str, dict[str, Any]],
    libraries: dict[str, dict[str, Any]],
    instruments: dict[str, dict[str, Any]],
    articulations: dict[str, dict[str, Any]],
    variants: dict[str, dict[str, Any]],
    seen_entries: set[tuple[str, str, str]],
    errors: list[str],
    prefix: str,
) -> None:
    vendor_id = entry.get("vendorId")
    library_id = entry.get("libraryId")
    instrument_id = entry.get("instrumentId")
    articulations_value = entry.get("articulations")
    _validate_maps(entry, prefix, errors)

    if not isinstance(vendor_id, str) or not ID_RE.fullmatch(vendor_id):
        errors.append(f"{prefix}: invalid vendorId")
    elif vendor_id not in vendors:
        errors.append(f"{prefix}: unknown vendorId {vendor_id}")

    if not isinstance(library_id, str) or not ID_RE.fullmatch(library_id):
        errors.append(f"{prefix}: invalid libraryId")
    elif library_id not in libraries:
        errors.append(f"{prefix}: unknown libraryId {library_id}")
    elif isinstance(vendor_id, str) and vendor_id in vendors:
        library_vendor_id = libraries[library_id].get("vendorId")
        if library_vendor_id != vendor_id:
            errors.append(
                f"{prefix}: conflicting library/vendor relationship for {library_id}: "
                f"expected {library_vendor_id}, got {vendor_id}"
            )

    if not isinstance(instrument_id, str) or not ID_RE.fullmatch(instrument_id):
        errors.append(f"{prefix}: invalid instrumentId")
    elif instrument_id not in instruments:
        errors.append(f"{prefix}: unknown instrumentId {instrument_id}")

    key = (vendor_id, library_id, instrument_id)
    if key in seen_entries:
        errors.append(f"{prefix}: duplicate vendor/library/instrument tuple {key}")
    else:
        seen_entries.add(key)

    if not isinstance(articulations_value, list) or not articulations_value:
        errors.append(f"{prefix}: articulations must be a non-empty array")
        return

    seen_articulations: set[str] = set()
    for art_index, articulation in enumerate(articulations_value):
        art_prefix = f"{prefix}.articulations[{art_index}]"
        articulation_id = articulation.get("articulationId")
        variant_ids = articulation.get("variantIds")

        if not isinstance(articulation_id, str) or not ID_RE.fullmatch(articulation_id):
            errors.append(f"{art_prefix}: invalid articulationId")
        elif articulation_id not in articulations:
            errors.append(f"{art_prefix}: unknown articulationId {articulation_id}")
        elif articulation_id in seen_articulations:
            errors.append(f"{art_prefix}: duplicate articulationId {articulation_id}")
        else:
            seen_articulations.add(articulation_id)

        if not isinstance(variant_ids, list):
            errors.append(f"{art_prefix}: variantIds must be an array")
            continue

        seen_variants: set[str] = set()
        for variant_index, variant_id in enumerate(variant_ids):
            variant_prefix = f"{art_prefix}.variantIds[{variant_index}]"
            if not isinstance(variant_id, str) or not ID_RE.fullmatch(variant_id):
                errors.append(f"{variant_prefix}: invalid variantId")
            elif variant_id not in variants:
                errors.append(f"{variant_prefix}: unknown variantId {variant_id}")
            elif variant_id in seen_variants:
                errors.append(f"{art_prefix}: duplicate variantId {variant_id}")
            else:
                seen_variants.add(variant_id)

        if variant_ids != sorted(variant_ids):
            errors.append(f"{art_prefix}: variantIds must be sorted")


def _validate_catalog_payload(
    catalog: Any,
    *,
    vendors: dict[str, dict[str, Any]],
    libraries: dict[str, dict[str, Any]],
    instruments: dict[str, dict[str, Any]],
    articulations: dict[str, dict[str, Any]],
    variants: dict[str, dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    if not isinstance(catalog, list):
        return ["catalog: must be a JSON array"]

    seen_entries: set[tuple[str, str, str]] = set()
    for index, entry in enumerate(catalog):
        if not isinstance(entry, dict):
            errors.append(f"catalog[{index}]: must be an object")
            continue
        _validate_catalog_entry(
            entry,
            vendors=vendors,
            libraries=libraries,
            instruments=instruments,
            articulations=articulations,
            variants=variants,
            seen_entries=seen_entries,
            errors=errors,
            prefix=f"catalog[{index}]",
        )

    if all(isinstance(entry, dict) for entry in catalog):
        sort_key = lambda item: (item.get("vendorId", ""), item.get("libraryId", ""), item.get("instrumentId", ""))
        if catalog != sorted(catalog, key=sort_key):
            errors.append("catalog: entries must be sorted by vendorId, libraryId, instrumentId")

    return errors


def validate_catalog_document(data_dir: Path) -> list[str]:
    documents = load_canonical_documents(data_dir)
    vendors = _entity_index(documents["vendor"], "vendors")
    libraries = _entity_index(documents["library"], "libraries")
    instruments = _entity_index(documents["instrument"], "instruments")
    articulations = _entity_index(documents["articulation"], "articulations")
    variants = _entity_index(documents["variant"], "variants")

    catalog_path = data_dir / "catalog.json"
    if not catalog_path.exists():
        return []

    catalog = load_json(catalog_path)
    return _validate_catalog_payload(
        catalog,
        vendors=vendors,
        libraries=libraries,
        instruments=instruments,
        articulations=articulations,
        variants=variants,
    )


def build_catalog_document(data_dir: Path) -> tuple[list[dict[str, Any]], CatalogBuildReport]:
    documents = load_canonical_documents(data_dir)
    vendors = _entity_index(documents["vendor"], "vendors")
    libraries = _entity_index(documents["library"], "libraries")
    instruments = _entity_index(documents["instrument"], "instruments")
    articulations = _entity_index(documents["articulation"], "articulations")
    variants = _entity_index(documents["variant"], "variants")

    validation_errors: list[str] = []
    source_catalog, source_errors, source_file_count = _load_catalog_sources(data_dir)
    validation_errors.extend(source_errors)
    if source_file_count:
        catalog_input = source_catalog
    else:
        existing_path = data_dir / "catalog.json"
        if not existing_path.exists():
            catalog_input = []
            validation_errors.append("catalog source directory is missing and catalog.json does not exist")
        else:
            catalog_input = load_json(existing_path)
            if not isinstance(catalog_input, list):
                validation_errors.append("catalog.json must be an array when present")
                catalog_input = []

    new_catalog_entries = 0
    existing_entries_updated = 0
    new_articulation_relationships = 0
    new_variant_relationships = 0
    duplicates_removed = 0

    merged_index = _catalog_index(catalog_input)
    if source_file_count:
        _attach_maps(data_dir, merged_index, validation_errors)
    catalog = _catalog_index_to_list(merged_index)
    new_catalog_entries = len(catalog)
    for entry in catalog:
        articulation_count = len(entry["articulations"])
        unique_articulation_count = len({item["articulationId"] for item in entry["articulations"]})
        duplicates_removed += articulation_count - unique_articulation_count
        for articulation in entry["articulations"]:
            unique_variant_count = len(set(articulation["variantIds"]))
            duplicates_removed += len(articulation["variantIds"]) - unique_variant_count
            new_variant_relationships += len(articulation["variantIds"])
        new_articulation_relationships += articulation_count

    validation_errors.extend(
        _validate_catalog_payload(
            catalog,
            vendors=vendors,
            libraries=libraries,
            instruments=instruments,
            articulations=articulations,
            variants=variants,
        )
    )

    report = CatalogBuildReport(
        source_files=source_file_count,
        new_catalog_entries=new_catalog_entries,
        existing_entries_updated=existing_entries_updated,
        new_articulation_relationships=new_articulation_relationships,
        new_variant_relationships=new_variant_relationships,
        duplicates_removed=duplicates_removed,
        unresolved_references=(),
        validation_errors=tuple(validation_errors),
    )
    return catalog, report
