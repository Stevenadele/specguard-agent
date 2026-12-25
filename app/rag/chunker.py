from __future__ import annotations

import hashlib
import io
import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class DocumentChunk:
    chunk_id: str
    doc_id: str
    section: str
    text: str
    page: int = 1
    content_hash: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> DocumentChunk:
        return cls(**data)


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _segment_body(
    doc_id: str,
    section: str,
    body: str,
    page: int,
    start_idx: int,
    max_chars: int,
    overlap_chars: int,
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    idx = start_idx
    if len(body) <= max_chars:
        full_text = f"{section}\n{body}"
        chunks.append(
            DocumentChunk(
                chunk_id=f"{doc_id}#c{idx}",
                doc_id=doc_id,
                section=section,
                text=full_text,
                page=page,
                content_hash=_hash_text(full_text),
            )
        )
        return chunks

    start = 0
    while start < len(body):
        end = min(len(body), start + max_chars)
        segment = body[start:end].strip()
        if segment:
            full_text = f"{section}\n{segment}"
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{doc_id}#c{idx}",
                    doc_id=doc_id,
                    section=section,
                    text=full_text,
                    page=page,
                    content_hash=_hash_text(full_text),
                )
            )
            idx += 1
        if end >= len(body):
            break
        start = max(0, end - overlap_chars)
    return chunks


def chunk_markdown(
    content: str,
    doc_id: str,
    *,
    max_chars: int = 750,
    overlap_chars: int = 100,
) -> list[DocumentChunk]:
    """
    Structure-aware Markdown chunker preserving section headings for verifiable citations.
    """
    lines = content.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_section = "Overview"
    current_lines: list[str] = []

    heading_re = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
    for line in lines:
        m = heading_re.match(line)
        if m:
            if current_lines and any(l.strip() for l in current_lines):
                sections.append((current_section, current_lines))
            current_section = m.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines and any(l.strip() for l in current_lines):
        sections.append((current_section, current_lines))

    chunks: list[DocumentChunk] = []
    idx = 0
    for sec_title, sec_lines in sections:
        body = "\n".join(sec_lines).strip()
        if not body:
            continue
        new_chunks = _segment_body(
            doc_id=doc_id,
            section=sec_title,
            body=body,
            page=1,
            start_idx=idx,
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )
        chunks.extend(new_chunks)
        idx += len(new_chunks)

    return chunks


def _looks_like_pdf_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 90:
        return None
    md_match = re.match(r"^#{1,4}\s+(.+?)\s*$", stripped)
    if md_match:
        return md_match.group(1).strip()
    num_match = re.match(r"^\d+(?:\.\d+)*\.?\s+([A-Z][^\n]{2,70})$", stripped)
    if num_match and not stripped.endswith("."):
        return stripped
    if len(stripped) >= 4 and stripped.isupper() and any(ch.isalpha() for ch in stripped):
        return stripped.title()
    return None


def chunk_pdf(
    pdf_bytes: bytes,
    doc_id: str,
    *,
    max_chars: int = 750,
    overlap_chars: int = 100,
) -> list[DocumentChunk]:
    """
    Page- and heading-aware PDF chunker powered by pypdf.
    Preserves accurate 1-indexed page numbers for verifiable citations.
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    chunks: list[DocumentChunk] = []
    idx = 0

    for page_num, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        lines = [line.rstrip() for line in raw_text.splitlines()]
        if not any(line.strip() for line in lines):
            continue

        current_section = f"Page {page_num}"
        current_lines: list[str] = []
        sections: list[tuple[str, list[str]]] = []

        for line in lines:
            heading = _looks_like_pdf_heading(line)
            if heading:
                if current_lines and any(l.strip() for l in current_lines):
                    sections.append((current_section, current_lines))
                current_section = heading
                current_lines = []
            else:
                current_lines.append(line)

        if current_lines and any(l.strip() for l in current_lines):
            sections.append((current_section, current_lines))

        for sec_title, sec_lines in sections:
            body = "\n".join(sec_lines).strip()
            if not body:
                continue
            new_chunks = _segment_body(
                doc_id=doc_id,
                section=sec_title,
                body=body,
                page=page_num,
                start_idx=idx,
                max_chars=max_chars,
                overlap_chars=overlap_chars,
            )
            chunks.extend(new_chunks)
            idx += len(new_chunks)

    return chunks


def load_directory(directory: Path) -> list[DocumentChunk]:
    """Load all .md, .txt, and .pdf files from a directory into structured chunks."""
    all_chunks: list[DocumentChunk] = []
    if not directory.exists():
        return all_chunks
    for path in sorted(directory.glob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in {".md", ".txt"}:
            text = path.read_text(encoding="utf-8")
            all_chunks.extend(chunk_markdown(text, doc_id=path.stem))
        elif suffix == ".pdf":
            all_chunks.extend(chunk_pdf(path.read_bytes(), doc_id=path.stem))
    return all_chunks
