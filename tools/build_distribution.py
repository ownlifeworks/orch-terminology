from __future__ import annotations

import argparse
import hashlib
import gzip
import json
import sqlite3
import subprocess
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = ROOT.parent
DIST_DIR = ROOT / "dist"
CANONICAL_ICON_DIR = ROOT / "assets" / "instrument-icons"
DIST_DB_PATH = DIST_DIR / "orch.db"
DIST_MANIFEST_PATH = DIST_DIR / "orchdb-manifest.json"
DIST_ICON_DIR = DIST_DIR / "instrument-icons"
PUBLIC_DATABASE_URL = "https://ownlifeaudio.com/orchdb/"
# Embedded plug-in icons only need to cover the on-screen size at 2x; masters stay full size.
NTD_ENGINE_ICON_SIZE = 240
EMBEDDED_ICON_PALETTE_COLOURS = 256

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_sqlite import build_database  # noqa: E402
from tools.validate_terminology import validate  # noqa: E402
from orch_terminology.catalog import build_catalog_document, dump_json  # noqa: E402


@dataclass(frozen=True)
class ConsumerTarget:
    key: str
    label: str
    db_targets: tuple[Path, ...]
    manifest_targets: tuple[Path, ...]
    icon_targets: tuple[Path, ...]
    # When set, icons are downscaled to this square size and palette-quantized instead of copied.
    icon_max_size: int | None = None


CONSUMER_TARGETS = {
    "website": ConsumerTarget(
        key="website",
        label="OwnLifeAudioWebsite",
        db_targets=(
            WORKSPACE_ROOT / "OwnLifeAudioWebsite" / "src" / "data" / "terminology" / "orch.db",
            WORKSPACE_ROOT / "OwnLifeAudioWebsite" / "public" / "orchdb" / "orch.db",
        ),
        manifest_targets=(
            WORKSPACE_ROOT / "OwnLifeAudioWebsite" / "public" / "orchdb" / "manifest.json",
        ),
        icon_targets=(WORKSPACE_ROOT / "OwnLifeAudioWebsite" / "public" / "terminology" / "instrument-icons",),
    ),
    "ntd-detector": ConsumerTarget(
        key="ntd-detector",
        label="NTD Detector",
        db_targets=(
            WORKSPACE_ROOT / "NtdEngine" / "tools" / "NtdDetector" / "backend" / "assets" / "terminology" / "orch.db",
            WORKSPACE_ROOT / "NtdEngine" / "tools" / "NtdDetector" / "frontend" / "public" / "terminology" / "orch.db",
        ),
        manifest_targets=(),
        icon_targets=(),
    ),
    "ntd-engine": ConsumerTarget(
        key="ntd-engine",
        label="NtdEngine",
        db_targets=(WORKSPACE_ROOT / "NtdEngine" / "Source" / "Assets" / "terminology" / "orch.db",),
        manifest_targets=(),
        icon_targets=(WORKSPACE_ROOT / "NtdEngine" / "Source" / "Assets" / "inst",),
        icon_max_size=NTD_ENGINE_ICON_SIZE,
    ),
    "symphonic-balance": ConsumerTarget(
        key="symphonic-balance",
        label="SymphonicBalance",
        db_targets=(WORKSPACE_ROOT / "SymphonicBalance" / "Resources" / "orch.db",),
        manifest_targets=(),
        icon_targets=(WORKSPACE_ROOT / "SymphonicBalance" / "Resources" / "instrument-icons",),
        icon_max_size=240,
    ),
}


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate canonical terminology, build orch.db, and synchronize consumer mirrors."
    )
    parser.add_argument(
        "--targets",
        nargs="+",
        choices=sorted((*CONSUMER_TARGETS.keys(), "all")),
        default=["all"],
        help="Consumer mirrors to synchronize after building dist/orch.db and dist/instrument-icons.",
    )
    parser.add_argument(
        "--skip-sync",
        action="store_true",
        help="Build dist/orch.db and dist/instrument-icons without copying into consumer repositories.",
    )
    return parser.parse_args(argv)


def ensure_workspace_path(path: Path) -> None:
    resolved = path.resolve()
    try:
        resolved.relative_to(WORKSPACE_ROOT)
    except ValueError as exc:
        raise ValueError(f"Refusing to write outside workspace root: {resolved}") from exc


def replace_directory(source: Path, destination: Path) -> int:
    ensure_workspace_path(destination)
    if destination.exists():
        shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)
    return sum(1 for path in destination.rglob("*") if path.is_file())


def export_reduced_icons(source: Path, destination: Path, max_size: int) -> int:
    try:
        from PIL import Image
    except ImportError as exc:
        raise OSError("reduced icon export needs Pillow (python -m pip install Pillow)") from exc

    ensure_workspace_path(destination)
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)

    count = 0
    for icon_path in sorted(source.glob("*.png")):
        with Image.open(icon_path) as image:
            icon = image.convert("RGBA")
        if max(icon.size) > max_size:
            icon.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        icon = icon.quantize(EMBEDDED_ICON_PALETTE_COLOURS, method=Image.Quantize.FASTOCTREE)
        icon.save(destination / icon_path.name, "PNG", optimize=True)
        count += 1
    return count


def copy_file(source: Path, destination: Path) -> None:
    ensure_workspace_path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(source, destination)
    except PermissionError as exc:
        source_text = str(source).replace("'", "''")
        destination_text = str(destination).replace("'", "''")
        try:
            subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"Copy-Item -Force -LiteralPath '{source_text}' -Destination '{destination_text}'",
                ],
                check=True,
            )
        except subprocess.CalledProcessError as sub_exc:
            raise OSError(f"{destination}: copy failed after retry") from sub_exc


def build_manifest(database_path: Path, manifest_path: Path, database_url: str = PUBLIC_DATABASE_URL) -> dict[str, object]:
    connection = sqlite3.connect(f"file:{database_path.as_posix()}?mode=ro", uri=True)
    try:
        schema_info = dict(connection.execute("SELECT key, value FROM schema_info"))
    finally:
        connection.close()

    schema_version_text = schema_info.get("schema_version", "")
    data_version = schema_info.get("data_version", "")
    if not data_version:
        schema_document = json.loads((ROOT / "data" / "schema-version.json").read_text(encoding="utf-8"))
        data_version = schema_document.get("dataVersion", "")
    if not schema_version_text.isdigit():
        raise ValueError("orch.db: schema_info.schema_version must be an integer")
    if not data_version:
        raise ValueError("orch.db: schema_info.data_version is missing")

    source_hashes_text = schema_info.get("source_hashes", "{}")
    source_hashes = json.loads(source_hashes_text)
    if not isinstance(source_hashes, dict):
        raise ValueError("orch.db: schema_info.source_hashes must be a JSON object")

    raw = database_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    compressed_digest = hashlib.sha256(compressed).hexdigest()
    compressed_path = manifest_path.parent / f"orch-{digest}-{compressed_digest}.db.gz"
    compressed_path.write_bytes(compressed)
    manifest: dict[str, object] = {
        "formatVersion": 1,
        "dataVersion": data_version,
        "schemaVersion": int(schema_version_text),
        "size": database_path.stat().st_size,
        "sha256": digest,
        "url": f"{database_url}orch-{digest}.db",
        "gzip": {"url": database_url + compressed_path.name, "size": len(compressed), "sha256": compressed_digest},
        "sourceHashes": source_hashes,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def build_dist() -> tuple[object, int]:
    catalog, catalog_report = build_catalog_document(ROOT / "data")
    if not catalog_report.source_files or catalog_report.validation_errors:
        errors = catalog_report.validation_errors or ("No catalog source files found",)
        raise SystemExit("CATALOG BUILD BLOCKED\n" + "\n".join(f"- {error}" for error in errors))
    dump_json(ROOT / "data" / "catalog.json", catalog)

    problems = validate()
    if problems:
        print("TERMINOLOGY DISTRIBUTION BLOCKED")
        print("\n".join(f"- {problem}" for problem in problems))
        raise SystemExit(1)

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    report = build_database(ROOT / "data", DIST_DB_PATH)
    build_manifest(DIST_DB_PATH, DIST_MANIFEST_PATH)
    icon_count = replace_directory(CANONICAL_ICON_DIR, DIST_ICON_DIR)
    return report, icon_count


def resolved_targets(requested_targets: list[str]) -> list[ConsumerTarget]:
    if "all" in requested_targets:
        return [CONSUMER_TARGETS[key] for key in sorted(CONSUMER_TARGETS)]
    return [CONSUMER_TARGETS[key] for key in requested_targets]


def sync_consumers(targets: list[ConsumerTarget]) -> tuple[list[str], list[str]]:
    lines: list[str] = []
    errors: list[str] = []
    for target in targets:
        try:
            for db_target in target.db_targets:
                copy_file(DIST_DB_PATH, db_target)
            for manifest_target in target.manifest_targets:
                manifest = json.loads(DIST_MANIFEST_PATH.read_text(encoding="utf-8"))
                versioned_target = manifest_target.parent / ("orch-" + str(manifest["sha256"]) + ".db")
                gzip_target = manifest_target.parent / str(manifest["gzip"]["url"]).rsplit("/", 1)[-1]
                for source, destination in ((DIST_DB_PATH, versioned_target),
                                            (DIST_DIR / gzip_target.name, gzip_target)):
                    if destination.exists() and destination.read_bytes() != source.read_bytes():
                        raise OSError(f"Refusing to overwrite immutable artifact: {destination}")
                    copy_file(source, destination)
                copy_file(DIST_MANIFEST_PATH, manifest_target)
            for icon_target in target.icon_targets:
                if target.icon_max_size is None:
                    replace_directory(DIST_ICON_DIR, icon_target)
                else:
                    export_reduced_icons(DIST_ICON_DIR, icon_target, target.icon_max_size)
            lines.append(
                f"{target.label}: synced {len(target.db_targets)} db target(s), "
                f"{len(target.manifest_targets)} manifest target(s), {len(target.icon_targets)} icon target(s)"
            )
        except OSError as exc:
            errors.append(f"{target.label}: {exc}")
    return lines, errors


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    report, icon_count = build_dist()
    print("ORCH TERMINOLOGY DISTRIBUTION")
    print(f"Output DB: {DIST_DB_PATH}")
    print(f"Output manifest: {DIST_MANIFEST_PATH}")
    print(f"Output icons: {DIST_ICON_DIR} ({icon_count} files)")
    print(f"Vendors: {report.vendors}")
    print(f"Libraries: {report.libraries}")
    print(f"Instruments: {report.instruments}")
    print(f"Instrument properties: {report.instrument_properties}")
    print(f"Instrument loudness targets: {report.instrument_loudness_targets}")
    print(f"Articulations: {report.articulations}")
    print(f"Variants: {report.variants}")
    print(f"Catalog entries: {report.catalog_entries}")
    print(f"Catalog articulations: {report.catalog_articulations}")
    print(f"Catalog variants: {report.catalog_variants}")
    print(f"Catalog MIDI maps: {report.catalog_midi_maps}")

    if args.skip_sync:
        print("Consumer sync: skipped")
        return 0

    target_lines, sync_errors = sync_consumers(resolved_targets(args.targets))
    print("Consumer sync:")
    for line in target_lines:
        print(f"- {line}")
    if sync_errors:
        print("Consumer sync blocked:")
        for error in sync_errors:
            print(f"- {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
