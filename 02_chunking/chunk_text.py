from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
VALID_DOC_TYPES = {"tagging_report", "reader_dashboard", "port_read", "other"}
VALID_CONTENT_TYPES = {"text", "table_row"}
ZONE_RE = re.compile(r"\b(CR|ER|NR|WR|SR|NCR|ECR|SECR|SER|NWR|SWR|WCR|NER|NFR|ECOR|SCR|SCOR)\b", re.I)
DATE_RE = re.compile(r"(20\d{2})[-_/](\d{1,2})[-_/](\d{1,2})")


def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def infer_zone(text: str) -> str | None:
    match = ZONE_RE.search(text or "")
    return match.group(1).upper() if match else None


def infer_date(text: str) -> str | None:
    match = DATE_RE.search(text or "")
    if not match:
        return None
    year, month, day = match.groups()
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"


def stable_chunk_id(block: dict[str, Any], ordinal: int) -> str:
    metadata = block.get("metadata") or {}
    basis = "|".join([
        str(block.get("source_path") or ""),
        str(block.get("section_heading") or ""),
        str(metadata.get("page") or ""),
        str(metadata.get("sheet") or ""),
        str(metadata.get("row_number") or ""),
        str(ordinal),
        str(block.get("text") or ""),
    ])
    return "doc_" + hashlib.sha1(basis.encode("utf-8")).hexdigest()[:18]


def trim_text(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + f"... [chunk truncated {len(text) - max_chars} chars]", True


def block_to_chunk(block: dict[str, Any], ordinal: int, max_chars: int) -> dict[str, Any]:
    text, truncated = trim_text(str(block.get("text") or "").strip(), max_chars)
    combined = " ".join([
        str(block.get("doc_title") or ""),
        str(block.get("section_heading") or ""),
        str(block.get("text") or ""),
    ])
    metadata = dict(block.get("metadata") or {})
    metadata.setdefault("parser_warnings", [])
    metadata["truncated_for_retrieval"] = truncated
    return {
        "chunk_id": stable_chunk_id(block, ordinal),
        "doc_type": block.get("doc_type") if block.get("doc_type") in VALID_DOC_TYPES else "other",
        "doc_title": block.get("doc_title") or "Untitled",
        "doc_date": infer_date(combined),
        "zone": infer_zone(combined),
        "section_heading": block.get("section_heading") or "document",
        "content_type": block.get("content_type") if block.get("content_type") in VALID_CONTENT_TYPES else "text",
        "text": text,
        "source_path": str(block.get("source_path") or "").replace("\\", "/"),
        "metadata": metadata,
    }


def build_chunks(parsed_path: Path | None = None, chunks_path: Path | None = None) -> dict[str, Any]:
    config = load_config()
    parsed_path = parsed_path or ROOT / config["paths"]["parsed_blocks_path"]
    chunks_path = chunks_path or ROOT / config["paths"]["chunks_path"]
    report_path = ROOT / config["paths"]["chunk_report_path"]
    max_chars = int(config["chunking"]["max_text_chars"])

    chunks_path.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    by_file: dict[str, int] = Counter()
    warnings: dict[str, list[str]] = defaultdict(list)

    with parsed_path.open("r", encoding="utf-8") as inp, chunks_path.open("w", encoding="utf-8") as out:
        for ordinal, line in enumerate(inp, start=1):
            if not line.strip():
                continue
            block = json.loads(line)
            chunk = block_to_chunk(block, ordinal, max_chars)
            if not chunk["text"]:
                warnings[chunk["source_path"]].append("empty_text_after_chunking")
                continue
            out.write(json.dumps(chunk, ensure_ascii=False) + "\n")
            counts["chunks"] += 1
            by_file[chunk["source_path"]] += 1

    report = {
        "generated_on": date.today().isoformat(),
        "parsed_path": str(parsed_path),
        "chunks_path": str(chunks_path),
        "max_text_chars": max_chars,
        "overlap_chars": int(config["chunking"].get("overlap_chars", 0)),
        "total_chunks": counts["chunks"],
        "chunks_by_file": dict(by_file),
        "warnings": dict(warnings),
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert parsed blocks into retrieval chunks.")
    parser.add_argument("--parsed", default=None)
    parser.add_argument("--chunks", default=None)
    args = parser.parse_args()
    build_chunks(Path(args.parsed) if args.parsed else None, Path(args.chunks) if args.chunks else None)


if __name__ == "__main__":
    main()
