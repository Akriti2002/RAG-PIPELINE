from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
SYSTEM_PROMPT = "You are a factual assistant for an RFID reader-monitoring system used on Indian Railways infrastructure. Answer strictly from the retrieved documents. If the retrieved documents do not answer the question, respond exactly: Not found in the available documents."


def load_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text or "")]


def load_glossary() -> dict[str, list[str]]:
    path = ROOT / load_config()["paths"]["glossary_path"]
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def expand_query(query: str) -> str:
    glossary = load_glossary()
    expanded = [query]
    query_lower = query.lower()
    for term, values in glossary.items():
        if term.lower() in query_lower:
            expanded.extend(values)
        for value in values:
            if value.lower() in query_lower:
                expanded.append(term)
                expanded.extend(values)
    return " ".join(dict.fromkeys(expanded))


def chunk_search_text(chunk: dict[str, Any]) -> str:
    metadata = chunk.get("metadata") or {}
    metadata_text = " ".join(str(value) for value in metadata.values() if value is not None)
    return " ".join([chunk.get("text") or "", chunk.get("doc_title") or "", chunk.get("doc_type") or "", chunk.get("section_heading") or "", chunk.get("source_path") or "", metadata_text])


def lexical_score(query_tokens: list[str], chunk: dict[str, Any]) -> float:
    terms = Counter(tokenize(chunk_search_text(chunk)))
    if not terms:
        return 0.0
    score = 0.0
    for token in query_tokens:
        if token in terms:
            score += 1.0 + min(3.0, terms[token] * 0.2)
    return score / max(1.0, len(set(terms)) ** 0.5)


def lexical_retrieve(query: str, chunks_path: Path, top_k: int) -> list[dict[str, Any]]:
    query_tokens = tokenize(expand_query(query))
    results = []
    if not chunks_path.exists():
        return results
    with chunks_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            chunk = json.loads(line)
            score = lexical_score(query_tokens, chunk)
            if score > 0:
                item = dict(chunk)
                item["score"] = score
                item["lexical_score"] = score
                item["vector_score"] = 0.0
                results.append(item)
    return sorted(results, key=lambda item: item["score"], reverse=True)[:top_k]


def vector_retrieve(query: str, top_k: int) -> list[dict[str, Any]]:
    config = load_config()
    db_path = ROOT / config["paths"]["chroma_path"]
    if not db_path.exists():
        return []

    from sentence_transformers import SentenceTransformer
    import chromadb

    model = SentenceTransformer(config["embedding"]["model_name"], device=config["embedding"].get("device", "cpu"))
    client = chromadb.PersistentClient(path=str(db_path))
    collection = client.get_collection(config["vectorstore"]["collection_name"])
    query_embedding = model.encode([expand_query(query)], normalize_embeddings=True).tolist()[0]
    response = collection.query(query_embeddings=[query_embedding], n_results=max(top_k * 20, 50), include=["documents", "metadatas", "distances"])
    results = []
    for chunk_id, text, metadata, distance in zip(response.get("ids", [[]])[0], response.get("documents", [[]])[0], response.get("metadatas", [[]])[0], response.get("distances", [[]])[0]):
        metadata = metadata or {}
        score = 1 / (1 + float(distance))
        results.append({
            "chunk_id": chunk_id,
            "score": score,
            "vector_score": score,
            "lexical_score": 0.0,
            "doc_type": metadata.get("doc_type"),
            "doc_title": metadata.get("doc_title"),
            "doc_date": metadata.get("doc_date") or None,
            "zone": metadata.get("zone") or None,
            "section_heading": metadata.get("section_heading"),
            "content_type": metadata.get("content_type"),
            "source_path": metadata.get("source_path"),
            "text": text,
            "metadata": metadata,
        })
    return sorted(results, key=lambda item: item["score"], reverse=True)[:top_k]


def merge_results(vector_results: list[dict[str, Any]], lexical_results: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for item in vector_results:
        merged[item["chunk_id"]] = item
    for item in lexical_results:
        existing = merged.get(item["chunk_id"])
        lexical_value = float(item.get("lexical_score", item.get("score", 0.0)))
        if existing:
            vector_value = float(existing.get("vector_score", existing.get("score", 0.0)))
            existing["lexical_score"] = lexical_value
            existing["score"] = vector_value + min(lexical_value, 2.0) * 0.55
        else:
            item["score"] = lexical_value
            merged[item["chunk_id"]] = item
    return sorted(merged.values(), key=lambda item: item["score"], reverse=True)[:top_k]


def retrieve(query: str, top_k: int | None = None) -> list[dict[str, Any]]:
    config = load_config()
    top_k = int(top_k or config["retrieval"]["top_k"])
    chunks_path = ROOT / config["paths"]["chunks_path"]
    vector_results = []
    try:
        vector_results = vector_retrieve(query, top_k)
    except Exception as exc:
        print(f"Document vector retrieval failed, using lexical only: {exc}")
    lexical_results = lexical_retrieve(query, chunks_path, max(top_k * 5, 25))
    return merge_results(vector_results, lexical_results, max(top_k * 3, top_k))[:top_k]


def format_prompt(question: str, chunks: list[dict[str, Any]]) -> list[dict[str, str]]:
    blocks = []
    for index, chunk in enumerate(chunks, start=1):
        metadata = chunk.get("metadata") or {}
        source = " | ".join(part for part in [f"title: {chunk.get('doc_title')}", f"section: {chunk.get('section_heading')}", f"source: {chunk.get('source_path')}", f"file: {metadata.get('file_type')}", f"page: {metadata.get('page')}" if metadata.get("page") else ""] if part and not part.endswith("None"))
        blocks.append(f"[Chunk {index}]\nSource: {source}\nContent: {chunk.get('text')}")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "RETRIEVED DOCUMENTS:\n" + "\n\n".join(blocks) + f"\n\nQUESTION: {question}"}]


def answer_question(question: str, top_k: int | None = None) -> dict[str, Any]:
    config = load_config()
    chunks = retrieve(question, top_k=top_k)
    threshold = float(config["retrieval"]["similarity_threshold"])
    if not chunks or float(chunks[0].get("score", 0.0)) < threshold:
        return {"answer": "Not found in the available documents.", "chunks": chunks}

    import ollama

    try:
        response = ollama.chat(model=config["generation"]["ollama_model"], messages=format_prompt(question, chunks), options={"temperature": float(config["generation"].get("temperature", 0.1))})
    except Exception as exc:
        raise SystemExit(
            "Ollama generation failed. Confirm that Ollama is installed, "
            "`ollama serve` is running, and the configured model has been pulled "
            f"({config['generation']['ollama_model']}). Original error: {exc}"
        ) from exc
    return {"answer": response["message"]["content"].strip(), "chunks": chunks}


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask a question using Chroma retrieval and local Ollama generation.")
    parser.add_argument("question")
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--show-sources", action="store_true")
    args = parser.parse_args()
    result = answer_question(args.question, top_k=args.top_k)
    print(result["answer"])
    if args.show_sources:
        print("\nSources:")
        for chunk in result["chunks"]:
            print(f"- {chunk.get('doc_title')} | {chunk.get('source_path')} | score={chunk.get('score'):.4f}")


if __name__ == "__main__":
    main()
