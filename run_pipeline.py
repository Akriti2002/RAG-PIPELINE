from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent


def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def archive_processed_files() -> list[str]:
    config = load_config()
    incoming = ROOT / config["paths"]["incoming_dir"]
    archive = ROOT / config["paths"]["archive_dir"]
    extensions = set(config["supported_extensions"])
    archive.mkdir(parents=True, exist_ok=True)
    moved = []
    for source in sorted(incoming.rglob("*")):
        if not source.is_file() or source.suffix.lower() not in extensions:
            continue
        destination = archive / source.name
        if destination.exists():
            destination = archive / f"{source.stem}_{source.stat().st_mtime_ns}{source.suffix}"
        shutil.move(str(source), str(destination))
        moved.append(str(destination.relative_to(ROOT)).replace("\\", "/"))
    return moved


def main() -> None:
    config = load_config()
    incoming = ROOT / config["paths"]["incoming_dir"]
    incoming.mkdir(parents=True, exist_ok=True)
    files = [path for path in sorted(incoming.rglob("*")) if path.is_file() and path.suffix.lower() in set(config["supported_extensions"])]
    if not files:
        print(json.dumps({"ok": True, "message": "No new supported files found in 00_data/incoming.", "incoming_dir": str(incoming)}, indent=2))
        return

    parse_mod = load_module("parse_documents", ROOT / "01_ingestion" / "parse_documents.py")
    chunk_mod = load_module("chunk_text", ROOT / "02_chunking" / "chunk_text.py")
    embed_mod = load_module("generate_embeddings", ROOT / "03_embedding" / "generate_embeddings.py")
    chroma_mod = load_module("update_chroma", ROOT / "04_vectorstore" / "update_chroma.py")

    parse_report = parse_mod.parse_incoming_documents()
    chunk_report = chunk_mod.build_chunks()
    chunks, embeddings = embed_mod.generate_embeddings()
    chroma_report = chroma_mod.update_chroma(chunks, embeddings)
    archived = archive_processed_files()
    print(json.dumps({
        "ok": True,
        "steps": ["parsed", "chunked", "embedded", "updated_chroma", "archived_sources"],
        "files_processed": len(files),
        "parsed_blocks": parse_report["parsed_blocks"],
        "chunks": chunk_report["total_chunks"],
        "collection_count": chroma_report["collection_count"],
        "archived_files": archived,
        "last_modified": config["paths"]["archive_dir"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
