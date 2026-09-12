# RFID Document Q&A Handoff

This system is an automated document Q&A tool. You drop supported RFID-related files into one folder, run one command to make those files searchable knowledge, then ask questions and receive answers from a local AI model through Ollama. In the intended local setup, document text stays on your machine/server and is stored in a local ChromaDB vector database.

## 1. Prerequisites

Install these before using the system:

1. Python 3.10 or newer.
2. Python packages from `requirements.txt`.
3. Ollama installed from `https://ollama.com/download`.
4. The local Ollama model pulled:

```bash
ollama pull qwen2.5:7b
```

5. No separate Poppler or Tesseract install is required by the current code. PDF parsing uses `pdfplumber`, so scanned image-only PDFs may not produce useful text.

## 2. One-Time Setup

Run these commands from the project root:

```bash
python -m venv venv
```

```bash
venv\Scripts\activate
```

```bash
python -m pip install -r requirements.txt
```

Start Ollama in a separate terminal:

```bash
ollama serve
```

Confirm the model exists:

```bash
ollama list
```

Confirm the ChromaDB folder exists:

```bash
dir 04_vectorstore\chroma_db
```

## 3. Where Do I Add a New Document?

Add new files to **`00_data/incoming/`**.

Example:

```text
00_data/incoming/monthly_reader_health.pdf
```

Supported file types in the actual parser are:

```text
.pdf, .csv, .xlsx, .xls, .txt, .md, .docx, .json
```

Use normal file names without special control characters. Just drop the file here - do not edit ChromaDB or embeddings manually.

## 4. How Do I Process the New Document?

Run:

```bash
python run_pipeline.py
```

This performs parsing, chunking, embedding, and ChromaDB update.

Plain meaning:

- Parsing extracts readable text and table rows from the source file.
- Chunking prepares the extracted blocks for search. The current code creates one chunk per parsed text block or table row and trims long chunks at 3500 characters; it does not use overlapping sliding windows.
- Embedding converts each chunk into a numeric vector so similar text can be searched.
- The vector database is the local ChromaDB folder at `04_vectorstore/chroma_db/`.

Success looks like JSON output ending with:

```json
{
  "ok": true,
  "steps": ["parsed", "chunked", "embedded", "updated_chroma", "archived_sources"]
}
```

After successful processing, the source file is moved from `00_data/incoming/` to `00_data/archive/` so it is not processed again on the next run.

Small documents usually finish in under a minute after the embedding model has been downloaded once. The first run can take longer because the embedding model may download/load.

## 5. How Do I Ask a Question?

Make sure Ollama is running:

```bash
ollama serve
```

Then run:

```bash
python ask.py "What is the ADRA reader status?"
```

To show retrieved source chunks:

```bash
python ask.py "What is the ADRA reader status?" --show-sources
```

## 6. Configuration Reference

| Setting | Current value | What it controls |
|---|---:|---|
| `paths.incoming_dir` | `00_data/incoming` | Folder where new documents are dropped. |
| `paths.processed_dir` | `00_data/processed` | Folder for parsed blocks and chunk files. |
| `paths.archive_dir` | `00_data/archive` | Folder where processed source files are moved. |
| `paths.chroma_path` | `04_vectorstore/chroma_db` | Local ChromaDB vector database folder. |
| `chunking.max_text_chars` | `3500` | Maximum characters kept in a chunk. |
| `chunking.overlap_chars` | `0` | Existing code does not use overlapping windows. |
| `embedding.model_name` | `sentence-transformers/all-MiniLM-L6-v2` | Embedding model loaded from Hugging Face by `sentence-transformers`. |
| `embedding.device` | `cpu` | Runs embeddings on CPU. |
| `vectorstore.collection_name` | `rfid_document_chunks` | ChromaDB collection name. |
| `vectorstore.distance_metric` | `default_chromadb_hnsw` | ChromaDB default HNSW distance behavior. |
| `retrieval.top_k` | `8` | Number of chunks retrieved for answering. |
| `retrieval.similarity_threshold` | `0.5` | Below this score, the system returns "Not found in the available documents." |
| `generation.ollama_model` | `qwen2.5:7b` | Local Ollama model used for answers. |
| `generation.ollama_host` | `http://localhost:11434` | Default Ollama server address. |

Do not change these unless your technical team specifically asks you to.

## 7. Troubleshooting

| Problem | Likely cause | Fix |
|---|---|---|
| `ollama` is not recognized | Ollama is not installed or not on PATH. | Install Ollama, restart the terminal, then run `ollama list`. |
| `Failed to connect to Ollama` | Ollama server is not running. | Start it with `ollama serve`. |
| Model not found | `qwen2.5:7b` was not pulled. | Run `ollama pull qwen2.5:7b`. |
| PDF produces no text | The PDF may be scanned images with no text layer. | Use an OCR process first; the current code does not run OCR. |
| ChromaDB locked or corrupted | Another process may be using the DB, or files were interrupted. | Close running Python/Streamlit processes. Restore from backup or rebuild the index. |
| Out of memory on large documents | Embedding many chunks can use significant RAM. | Process fewer/lighter files at a time, then rerun. |

## 8. Maintenance Notes

Back up this folder regularly:

```text
04_vectorstore/chroma_db/
```

Do not hand-edit anything inside `04_vectorstore/chroma_db/`.

To fully reset the vector store, stop all running Python/Ollama-related app processes, delete `04_vectorstore/chroma_db/`, recreate it, and re-run `python run_pipeline.py` after placing the source documents back into `00_data/incoming/`. Only do this when you intentionally want to rebuild the searchable knowledge base.

## 9. What This System Does Not Do

This is a document Q&A tool over the files that have been ingested. It is not a live database query engine. If the team later needs real-time structured queries against an operational RFID database, that would require a separate middleware/database integration layer and is outside this deliverable.
