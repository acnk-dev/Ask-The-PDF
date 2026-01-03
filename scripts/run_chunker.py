"""Test script: read a PDF, chunk it, and save the chunks for checking by eye.

Not part of the app. Usage, from the project root:

    python -m scripts.run_chunker data/test1.pdf

Writes data/test-outputs/<date>_<time>-chunks.md: a summary, then every chunk
with its page, section and length.
"""

import argparse
import time
from datetime import datetime
from pathlib import Path

from app.chunking.chunker import make_chunks
from app.chunking.models import Chunk
from app.config import settings
from app.pdf.reader import read_pdf

OUTPUT_DIR = Path("data/test-outputs")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chunk a PDF and save the chunks.")
    parser.add_argument("pdf", help="path to the PDF, e.g. data/test1.pdf")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        raise SystemExit(f"No such file: {pdf_path}")

    started = time.perf_counter()
    pages, _ = read_pdf(str(pdf_path))
    chunks = make_chunks(pages, settings.chunk_max_chars, settings.chunk_overlap_sentences)
    seconds = time.perf_counter() - started

    now = datetime.now()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / f"{now:%Y-%m-%d_%H-%M-%S}-chunks.md"
    output_path.write_text(build_markdown(pdf_path, now, seconds, chunks), encoding="utf-8")

    print(f"{pdf_path.name}: {len(pages)} pages -> {len(chunks)} chunks in {seconds:.1f} s")
    print(f"Saved to {output_path}")


def build_markdown(pdf_path: Path, now: datetime, seconds: float, chunks: list[Chunk]) -> str:
    lengths = [len(chunk.text) for chunk in chunks]
    embedded_lengths = [len(chunk.text_for_embedding) for chunk in chunks]

    lines = [
        f"# {pdf_path.name}: chunks",
        "",
        f"Chunked on {now:%Y-%m-%d %H:%M:%S} in {seconds:.1f} s "
        f"(max {settings.chunk_max_chars} chars, overlap {settings.chunk_overlap_sentences} sentence(s)).",
        "",
        "| | |",
        "|---|---|",
        f"| Chunks | {len(chunks)} |",
        f"| Shortest chunk | {min(lengths, default=0):,} chars |",
        f"| Average chunk | {sum(lengths) // max(len(lengths), 1):,} chars |",
        f"| Longest chunk | {max(lengths, default=0):,} chars |",
        f"| Longest embedded text (with section) | {max(embedded_lengths, default=0):,} chars |",
        "",
    ]

    for chunk in chunks:
        lines += [
            "---",
            "",
            f"### Chunk {chunk.index} · page {chunk.page_number} · {len(chunk.text):,} chars",
            "",
            f"**Section:** {chunk.section or '(none)'}",
            "",
            chunk.text,
            "",
        ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()