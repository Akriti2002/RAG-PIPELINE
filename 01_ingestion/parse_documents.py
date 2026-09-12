from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def load_legacy_parsers():
    parser_path = ROOT / "retrieval" / "document_pipeline" / "parsers.py"
    spec = importlib.util.spec_from_file_location("rfid_legacy_parsers", parser_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load parser module from {parser_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def iter_input_files(input_dir: Path, extensions: set[str]) -> list[Path]:
    return [
        path
        for path in sorted(input_dir.rglob("*"))
        if path.is_file() and path.suffix.lower() in extensions
    ]


def parse_incoming_documents(input_dir: Path | None = None, output_path: Path | None = None) -> dict[str, Any]:
    config = load_config()
    input_dir = input_dir or ROOT / config["paths"]["incoming_dir"]
    output_path = output_path or ROOT / config["paths"]["parsed_blocks_path"]
    extensions = set(config["supported_extensions"])
    parsers = load_legacy_parsers()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    files = iter_input_files(input_dir, extensions)
    total_blocks = 0
    warnings: dict[str, list[str]] = {}

    with output_path.open("w", encoding="utf-8") as out:
        for source in files:
            blocks, file_warnings = parsers.parse_document(source)
            if file_warnings:
                warnings[str(source)] = file_warnings
            for block in blocks:
                payload = asdict(block)
                try:
                    payload["source_path"] = str(source.resolve().relative_to(input_dir.resolve())).replace("\\", "/")
                except ValueError:
                    payload["source_path"] = str(source)
                out.write(json.dumps(payload, ensure_ascii=False) + "\n")
                total_blocks += 1

    report = {
        "input_dir": str(input_dir),
        "output_path": str(output_path),
        "files_seen": len(files),
        "parsed_blocks": total_blocks,
        "warnings": warnings,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse incoming documents into raw text/table blocks.")
    parser.add_argument("--input", default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    parse_incoming_documents(
        Path(args.input) if args.input else None,
        Path(args.output) if args.output else None,
    )


if __name__ == "__main__":
    main()
