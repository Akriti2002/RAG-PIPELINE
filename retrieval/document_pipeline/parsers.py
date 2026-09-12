from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable


SUPPORTED_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".csv", ".docx", ".txt", ".md", ".json"}
TEXT_EXTENSIONS = {".txt", ".md"}
EMPTY_VALUES = {"", "none", "nan", "nat", "null"}


@dataclass
class RawBlock:
    source_path: str
    doc_title: str
    doc_type: str
    section_heading: str
    content_type: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


def clean_cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    text = re.sub(r"\s+", " ", text)
    if text.lower() in EMPTY_VALUES:
        return ""
    return text


def normalize_heading(text: str, fallback: str = "document") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text.strip().lower()).strip("_")
    return cleaned or fallback


def infer_doc_type(path: Path, text_hint: str = "") -> str:
    haystack = f"{path.stem} {text_hint}".lower()
    tokens = set(re.findall(r"[a-z0-9]+", haystack))
    if (
        "port read" in haystack
        or "raw packet" in haystack
        or {"packet", "antenna", "epc"} & tokens
    ):
        return "port_read"
    if (
        "tagging report" in haystack
        or "tag status" in haystack
        or {"tag", "wagon", "vehicle", "workshop"} & tokens
    ):
        return "tagging_report"
    if (
        "fixed reader" in haystack
        or "reader dashboard" in haystack
        or {"reader", "dashboard", "site", "uptime", "health"} & tokens
    ):
        return "reader_dashboard"
    return "other"


def row_to_text(headers: list[str], values: Iterable[Any]) -> str:
    parts = []
    for index, value in enumerate(values):
        clean_value = clean_cell(value)
        if not clean_value:
            continue
        header = clean_cell(headers[index]) if index < len(headers) else f"Column {index + 1}"
        if not header:
            header = f"Column {index + 1}"
        parts.append(f"{header}: {clean_value}")
    return " | ".join(parts)


def parse_pdf(path: Path) -> tuple[list[RawBlock], list[str]]:
    warnings: list[str] = []
    blocks: list[RawBlock] = []
    try:
        import pdfplumber
    except ImportError as exc:
        return [], [f"missing_dependency_pdfplumber: {exc}"]

    try:
        with pdfplumber.open(path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                page_text = clean_cell(page.extract_text() or "")
                doc_type = infer_doc_type(path, page_text[:500])
                if page_text:
                    blocks.append(RawBlock(
                        source_path=str(path),
                        doc_title=path.stem.replace("_", " ").title(),
                        doc_type=doc_type,
                        section_heading=f"page_{page_number}",
                        content_type="text",
                        text=page_text,
                        metadata={"file_type": "pdf", "page": page_number, "parser": "pdfplumber"},
                    ))
                else:
                    warnings.append(f"{path.name}: page {page_number} has no extractable text")

                try:
                    tables = page.extract_tables() or []
                except Exception as exc:
                    warnings.append(f"{path.name}: page {page_number} table extraction failed: {exc}")
                    tables = []

                for table_index, table in enumerate(tables, start=1):
                    if not table or len(table) < 2:
                        continue
                    headers = [clean_cell(cell) or f"Column {i + 1}" for i, cell in enumerate(table[0])]
                    for row_number, row in enumerate(table[1:], start=2):
                        text = row_to_text(headers, row)
                        if not text:
                            continue
                        blocks.append(RawBlock(
                            source_path=str(path),
                            doc_title=path.stem.replace("_", " ").title(),
                            doc_type=infer_doc_type(path, text),
                            section_heading=f"page_{page_number}_table_{table_index}",
                            content_type="table_row",
                            text=text,
                            metadata={
                                "file_type": "pdf",
                                "page": page_number,
                                "table_index": table_index,
                                "row_number": row_number,
                                "parser": "pdfplumber",
                            },
                        ))
    except Exception as exc:
        warnings.append(f"{path.name}: failed_to_parse_pdf: {exc}")
    return blocks, warnings


def parse_excel(path: Path) -> tuple[list[RawBlock], list[str]]:
    warnings: list[str] = []
    blocks: list[RawBlock] = []
    try:
        import pandas as pd
    except ImportError as exc:
        return [], [f"missing_dependency_pandas_openpyxl: {exc}"]

    try:
        sheets = pd.read_excel(path, sheet_name=None, dtype=str)
    except Exception as exc:
        return [], [f"{path.name}: failed_to_parse_excel: {exc}"]

    for sheet_name, df in sheets.items():
        if df.empty:
            warnings.append(f"{path.name}: sheet {sheet_name} is empty")
            continue
        headers = [clean_cell(col) or f"Column {i + 1}" for i, col in enumerate(df.columns)]
        for offset, row in enumerate(df.itertuples(index=False, name=None), start=2):
            text = row_to_text(headers, row)
            if not text:
                continue
            blocks.append(RawBlock(
                source_path=str(path),
                doc_title=path.stem.replace("_", " ").title(),
                doc_type=infer_doc_type(path, f"{sheet_name} {text}"),
                section_heading=normalize_heading(str(sheet_name), "sheet"),
                content_type="table_row",
                text=text,
                metadata={"file_type": path.suffix.lower().lstrip("."), "sheet": str(sheet_name), "row_number": offset, "parser": "pandas"},
            ))
    return blocks, warnings


def parse_csv_file(path: Path) -> tuple[list[RawBlock], list[str]]:
    warnings: list[str] = []
    blocks: list[RawBlock] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            rows = list(reader)
    except UnicodeDecodeError:
        with path.open("r", encoding="latin-1", newline="") as fh:
            reader = csv.reader(fh)
            rows = list(reader)
    except Exception as exc:
        return [], [f"{path.name}: failed_to_parse_csv: {exc}"]

    if not rows:
        return [], [f"{path.name}: csv is empty"]
    headers = [clean_cell(cell) or f"Column {i + 1}" for i, cell in enumerate(rows[0])]
    for row_number, row in enumerate(rows[1:], start=2):
        text = row_to_text(headers, row)
        if not text:
            continue
        blocks.append(RawBlock(
            source_path=str(path),
            doc_title=path.stem.replace("_", " ").title(),
            doc_type=infer_doc_type(path, text),
            section_heading="csv_rows",
            content_type="table_row",
            text=text,
            metadata={"file_type": "csv", "row_number": row_number, "parser": "csv"},
        ))
    return blocks, warnings


def parse_docx(path: Path) -> tuple[list[RawBlock], list[str]]:
    warnings: list[str] = []
    blocks: list[RawBlock] = []
    try:
        from docx import Document
    except ImportError as exc:
        return [], [f"missing_dependency_python_docx: {exc}"]

    try:
        doc = Document(path)
    except Exception as exc:
        return [], [f"{path.name}: failed_to_parse_docx: {exc}"]

    for paragraph_number, paragraph in enumerate(doc.paragraphs, start=1):
        text = clean_cell(paragraph.text)
        if not text:
            continue
        blocks.append(RawBlock(
            source_path=str(path),
            doc_title=path.stem.replace("_", " ").title(),
            doc_type=infer_doc_type(path, text),
            section_heading=f"paragraph_{paragraph_number}",
            content_type="text",
            text=text,
            metadata={"file_type": "docx", "paragraph_number": paragraph_number, "parser": "python-docx"},
        ))

    for table_index, table in enumerate(doc.tables, start=1):
        if not table.rows:
            continue
        headers = [clean_cell(cell.text) or f"Column {i + 1}" for i, cell in enumerate(table.rows[0].cells)]
        for row_number, row in enumerate(table.rows[1:], start=2):
            text = row_to_text(headers, [cell.text for cell in row.cells])
            if not text:
                continue
            blocks.append(RawBlock(
                source_path=str(path),
                doc_title=path.stem.replace("_", " ").title(),
                doc_type=infer_doc_type(path, text),
                section_heading=f"table_{table_index}",
                content_type="table_row",
                text=text,
                metadata={"file_type": "docx", "table_index": table_index, "row_number": row_number, "parser": "python-docx"},
            ))
    return blocks, warnings


def parse_text_file(path: Path) -> tuple[list[RawBlock], list[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="latin-1")
    except Exception as exc:
        return [], [f"{path.name}: failed_to_parse_text: {exc}"]

    blocks = []
    paragraphs = [clean_cell(part) for part in re.split(r"\n\s*\n", text) if clean_cell(part)]
    for index, paragraph in enumerate(paragraphs, start=1):
        blocks.append(RawBlock(
            source_path=str(path),
            doc_title=path.stem.replace("_", " ").title(),
            doc_type=infer_doc_type(path, paragraph),
            section_heading=f"paragraph_{index}",
            content_type="text",
            text=paragraph,
            metadata={"file_type": path.suffix.lower().lstrip("."), "paragraph_number": index, "parser": "plain-text"},
        ))
    return blocks, []


def parse_json_file(path: Path) -> tuple[list[RawBlock], list[str]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [], [f"{path.name}: failed_to_parse_json: {exc}"]

    records = payload if isinstance(payload, list) else payload.get("data", []) if isinstance(payload, dict) else []
    if not isinstance(records, list):
        return [], [f"{path.name}: json has no list records"]

    blocks = []
    for row_number, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            continue
        headers = list(record.keys())
        text = row_to_text(headers, [record[key] for key in headers])
        if not text:
            continue
        blocks.append(RawBlock(
            source_path=str(path),
            doc_title=path.stem.replace("_", " ").title(),
            doc_type=infer_doc_type(path, text),
            section_heading="json_records",
            content_type="table_row",
            text=text,
            metadata={"file_type": "json", "row_number": row_number, "parser": "json"},
        ))
    return blocks, []


def parse_document(path: Path) -> tuple[list[RawBlock], list[str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path)
    if suffix in {".xlsx", ".xls"}:
        return parse_excel(path)
    if suffix == ".csv":
        return parse_csv_file(path)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix in TEXT_EXTENSIONS:
        return parse_text_file(path)
    if suffix == ".json":
        return parse_json_file(path)
    return [], [f"{path.name}: unsupported_extension {suffix}"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse one document and print a compact block summary.")
    parser.add_argument("path")
    args = parser.parse_args()

    blocks, warnings = parse_document(Path(args.path))
    by_type: dict[str, int] = {}
    for block in blocks:
        by_type[block.content_type] = by_type.get(block.content_type, 0) + 1
    print(json.dumps({
        "path": args.path,
        "blocks": len(blocks),
        "by_content_type": by_type,
        "warnings": warnings,
        "sample": [asdict(block) for block in blocks[:3]],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
