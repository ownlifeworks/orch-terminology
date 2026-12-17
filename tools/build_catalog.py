from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from orch_terminology.catalog import build_catalog_document, dump_json


def main() -> None:
    catalog, report = build_catalog_document(ROOT / "data")
    if not report.source_files or report.validation_errors:
        raise SystemExit("Catalog build blocked:\n" + "\n".join(report.validation_errors))
    dump_json(ROOT / "data" / "catalog.json", catalog)
    print(f"Catalog sources combined: {report.source_files}")
    print(f"Catalog entries written: {len(catalog)}")


if __name__ == "__main__":
    main()
