from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def chunk_search_text(chunk: dict[str, Any]) -> str:
    metadata = chunk.get("metadata") or {}
    metadata_text = " ".join(str(value) for value in metadata.values() if value is not None)
    return " ".join([
        chunk.get("text") or "",
        chunk.get("doc_title") or "",
        chunk.get("doc_type") or "",
        chunk.get("section_heading") or "",
        chunk.get("source_path") or "",
        metadata_text,
    ])


def load_chunks(chunks_path: Path) -> list[dict[str, Any]]:
    chunks = []
    with chunks_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chunks.append(json.loads(line))
    return chunks


def generate_embeddings(chunks_path: Path | None = None) -> tuple[list[dict[str, Any]], list[list[float]]]:
    config = load_config()
    chunks_path = chunks_path or ROOT / config["paths"]["chunks_path"]
    chunks = load_chunks(chunks_path)

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(config["embedding"]["model_name"], device=config["embedding"].get("device", "cpu"))
    embeddings = model.encode(
        [chunk_search_text(chunk) for chunk in chunks],
        normalize_embeddings=bool(config["embedding"].get("normalize_embeddings", True)),
    ).tolist()
    print(json.dumps({
        "chunks_path": str(chunks_path),
        "embedding_model": config["embedding"]["model_name"],
        "embeddings_generated": len(embeddings),
    }, indent=2))
    return chunks, embeddings


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate embeddings for chunk JSONL.")
    parser.add_argument("--chunks", default=None)
    args = parser.parse_args()
    generate_embeddings(Path(args.chunks) if args.chunks else None)


if __name__ == "__main__":
    main()
