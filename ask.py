from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_query_module():
    path = ROOT / "05_generation" / "query_ollama.py"
    spec = importlib.util.spec_from_file_location("query_ollama", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask the RFID document assistant a question.")
    parser.add_argument("question")
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--show-sources", action="store_true")
    args = parser.parse_args()
    query = load_query_module()
    result = query.answer_question(args.question, top_k=args.top_k)
    print(result["answer"])
    if args.show_sources:
        print("\nSources:")
        for chunk in result["chunks"]:
            print(f"- {chunk.get('doc_title')} | {chunk.get('source_path')} | score={chunk.get('score'):.4f}")


if __name__ == "__main__":
    main()
