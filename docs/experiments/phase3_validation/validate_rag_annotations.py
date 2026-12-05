"""Independent validator for RAG evaluation datasets against indexed pgvector chunks."""

import argparse
import json
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[3]
EXPORT_PATH = WORKSPACE / "docs/experiments/phase3_validation/indexed_chunks_export.json"


def validate_dataset(dataset_path: Path, chunks_path: Path = EXPORT_PATH) -> dict:
    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    valid_headings = {c["heading"] for c in chunks}
    rows = [json.loads(l) for l in dataset_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    seen_ids = set()
    seen_queries = set()
    errors = []

    for row in rows:
        rid = row.get("id", "<missing>")
        q = row.get("query", "").strip()
        sup = row.get("supported_answer")
        heads = row.get("relevant_headings", [])

        if rid in seen_ids:
            errors.append({"id": rid, "type": "duplicate_id"})
        seen_ids.add(rid)

        if q.lower() in seen_queries:
            errors.append({"id": rid, "type": "duplicate_query", "query": q})
        seen_queries.add(q.lower())

        if sup:
            if not heads:
                errors.append({"id": rid, "type": "missing_ground_truth", "query": q})
            for h in heads:
                if h not in valid_headings:
                    errors.append({"id": rid, "type": "invalid_heading", "heading": h, "query": q})
        else:
            if heads:
                errors.append({"id": rid, "type": "unsupported_has_headings", "headings": heads, "query": q})

    return {
        "dataset": str(dataset_path.name),
        "total": len(rows),
        "supported": sum(1 for r in rows if r.get("supported_answer")),
        "unsupported": sum(1 for r in rows if not r.get("supported_answer")),
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("datasets", nargs="+", type=Path)
    args = parser.parse_args()
    all_ok = True
    for ds in args.datasets:
        res = validate_dataset(ds)
        print(f"{res['dataset']}: total={res['total']} sup={res['supported']} unsup={res['unsupported']} valid={res['valid']} errors={res['error_count']}")
        for e in res["errors"][:15]:
            print("  ERR:", e)
        if not res["valid"]:
            all_ok = False
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
