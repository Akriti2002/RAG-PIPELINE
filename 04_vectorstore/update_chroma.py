from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def scalar_metadata(chunk: dict[str, Any]) -> dict[str, str]:
    metadata = {
        "doc_type": chunk.get("doc_type"),
        "doc_title": chunk.get("doc_title"),
        "doc_date": chunk.get("doc_date"),
        "zone": chunk.get("zone"),
        "section_heading": chunk.get("section_heading"),
        "content_type": chunk.get("content_type"),
        "source_path": chunk.get("source_path"),
    }
    for key, value in (chunk.get("metadata") or {}).items():
        metadata[key] = value
    return {key: "" if value is None else str(value) for key, value in metadata.items()}


def update_chroma(chunks: list[dict[str, Any]], embeddings: list[list[float]], reset: bool | None = None) -> dict[str, Any]:
    config = load_config()
    db_path = ROOT / config["paths"]["chroma_path"]
    reset = bool(config["vectorstore"].get("reset_on_pipeline_run", False)) if reset is None else reset

    if reset and db_path.exists():
        resolved = db_path.resolve()
        expected = (ROOT / "04_vectorstore" / "chroma_db").resolve()
        if resolved != expected:
            raise SystemExit(f"Refusing to reset unexpected Chroma path: {resolved}")
        shutil.rmtree(db_path)

    db_path.mkdir(parents=True, exist_ok=True)

    import chromadb

    client = chromadb.PersistentClient(path=str(db_path))
    collection = client.get_or_create_collection(config["vectorstore"]["collection_name"])
    if chunks:
        collection.upsert(
            ids=[chunk["chunk_id"] for chunk in chunks],
            documents=[chunk["text"] for chunk in chunks],
            metadatas=[scalar_metadata(chunk) for chunk in chunks],
            embeddings=embeddings,
        )

    report = {
        "indexed_chunks": len(chunks),
        "collection_count": collection.count(),
        "db": str(db_path),
        "collection": config["vectorstore"]["collection_name"],
    }
    print(json.dumps(report, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed chunks and upsert them into ChromaDB.")
    parser.add_argument("--chunks", default=None)
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    embedding_path = ROOT / "03_embedding" / "generate_embeddings.py"
    spec = importlib.util.spec_from_file_location("generate_embeddings", embedding_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {embedding_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    chunks, embeddings = module.generate_embeddings(Path(args.chunks) if args.chunks else None)
    update_chroma(chunks, embeddings, reset=args.reset)


if __name__ == "__main__":
    main()
