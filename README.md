# RFID Knowledge Assistant

A student RAG (Retrieval-Augmented Generation) chatbot project for Indian Railways RFID data.

This project is now **fully implemented and integrated**:
*   **Person A** built the document-parser retrieval pipeline (PDF parsing, chunking, ChromaDB indexing, and query expansion).
*   **Person B** built the generation layer and the Streamlit UI, integrating a local Ollama model (with a Google Gemini fallback) and abstention logic to handle unanswerable questions gracefully.

---

## Folder Structure

```text
rfid-chatbot/
├── README.md                           ← you are here
├── docs/                               ← documentation and reports
│   ├── archive/
│   ├── development/                    ← build guides (Person B guide, original guide)
│   ├── prompts/
│   ├── reports/                        ← audit summaries and phase reports
│   └── setup/                          ← environment and Gemini setup guides
├── retrieval/                          ← ACTIVE pipeline (document-parser)
│   ├── common/                         ← glossary.json for query expansion
│   ├── docs/                           ← handoff and pipeline reference docs
│   ├── document_artifacts/             ← sample corpus (37 chunks + Chroma index)
│   ├── document_artifacts_pdf/         ← PDF corpus (1,577 chunks + Chroma index) ← ACTIVE INDEX
│   ├── document_pipeline/              ← parsers, chunker, indexer, retrieval API, tests
│   ├── document_samples/               ← sample RFID docs (multi-format)
│   ├── output/                         ← 25 generated PDF reports
│   └── requirements.txt                ← retrieval dependencies
├── generation/                         ← ACTIVE generation layer & UI
│   ├── assets/                         
│   ├── data/                           
│   ├── logs/                           
│   ├── tests/                          ← comprehensive generation and e2e test suite
│   ├── app.py                          ← Streamlit UI main application
│   ├── chat_store.py                   
│   ├── config.py                       ← generation configuration & backend toggle
│   ├── errors.py                       
│   ├── generation.py                   ← LLM interaction (Ollama/Gemini)
│   ├── ui_helpers.py                   
│   └── requirements.txt                ← generation dependencies
└── archive/
    ├── old_json_pipeline/              ← retired JSON/API pipeline (kept for reference)
    └── raw_json_sources/               ← 31 raw scraped RFID JSON files (~2 GB)
```

---

## Active Pipeline: `retrieval/`

The document-parser pipeline in `retrieval/` is the **primary retrieval backend**. It parses real RFID report PDFs and other document formats into a ChromaDB vector index, providing a hybrid (vector + lexical + intent boost) retrieval API. 

It is aligned with the original document-based problem statement, has full PDF/Excel/CSV/DOCX support, and contains **1,577 validated chunks from 25 real generated RFID PDFs with 0 validation errors**.

---

## Generation & UI: `generation/`

The `generation/` directory contains the completed Streamlit chatbot UI and the RAG generation logic. 
It seamlessly connects to the `retrieval/` pipeline using a direct import of `retrieve()` and handles abstention automatically via the `is_low_confidence()` check (returning "Not found in the available documents." when retrieval quality is too low). 

The system operates primarily on a fully local `qwen2.5:7b` model via Ollama, but also supports a seamless cloud fallback to Google Gemini.

---

## Running the Application

To run the chatbot locally, follow these steps from the project root:

1. **Start Ollama** (make sure you've pulled the model first with `ollama pull qwen2.5:7b`):
   ```bash
   ollama run qwen2.5:7b
   ```

2. **Activate your Virtual Environment**:
   ```bash
   # Windows
   venv\Scripts\activate
   # macOS/Linux
   source venv/bin/activate
   ```
   *(If you haven't set up the environment yet, install dependencies from both `retrieval/requirements.txt` and `generation/requirements.txt`.)*

3. **Launch the Streamlit UI**:
   ```bash
   streamlit run generation/app.py
   ```
   The app will automatically open in your default browser.

---

## Verification & Tests

Both halves of the project have comprehensive test suites.

**Test the Retrieval Pipeline** (from the `retrieval/` directory):
```bash
cd retrieval
# 1. Full pipeline test (parses samples, builds chunks, validates, tests retrieval)
python document_pipeline/test_document_pipeline.py

# 2. PDF corpus test (validates 1,577-chunk index, tests 5 real retrieval queries)
python document_pipeline/test_pdf_corpus.py
cd ..
```
*(Both should return `"ok": true`)*

**Test the Generation Layer** (from the project root):
```bash
pytest generation/tests/
```
*(This includes unit tests, regression tests, and end-to-end integration tests.)*

---

## Gemini Backend

The application supports a Google Gemini cloud backend, either as the primary LLM or as an automatic fallback if Ollama fails.

**Quick setup:**
1. Get a free key at [aistudio.google.com](https://aistudio.google.com)
2. Add `GEMINI_API_KEY=your_key` to `.env` (project root)
3. Run `python generation/verify_gemini_setup.py` to confirm it works
4. Switch the backend in `.env` by setting `GENERATION_BACKEND=gemini` or enable fallback with `ENABLE_BACKEND_FALLBACK=true`.

For full instructions, fallback configuration, and troubleshooting, see: **[docs/setup/gemini_setup.md](docs/setup/gemini_setup.md)**

---

## Archived Pipeline: `archive/old_json_pipeline/`

The original JSON/API retrieval pipeline (113,250 chunks from scraped Indian Railways RFID API data) has been **retired from active use** but is preserved in the `archive/` folder. It was superseded by the document-parser pipeline which is better aligned with the project's requirements.
