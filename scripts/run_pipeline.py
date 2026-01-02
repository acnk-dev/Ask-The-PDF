"""Run the PDF pipeline on one file and save what it produced, for checking by eye.

Usage, from the project root (so `app` can be imported):

    python -m scripts.run_pipeline data/test1.pdf

Writes data/test-outputs/<date>_<time>.md: the report, then every kept page's
text exactly as the chunker will receive it.
"""

import argparse
import time
from datetime import datetime
from pathlib import Path

from app.pdf.models import Page, ParseReport
from app.pdf.reader import read_pdf

OUTPUT_DIR = Path("data/test-outputs")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the PDF pipeline and save its output.")
    parser.add_argument("pdf", help="path to the PDF, e.g. data/test1.pdf")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        raise SystemExit(f"No such file: {pdf_path}")

    started = time.perf_counter()
    pages, report = read_pdf(str(pdf_path))
    seconds = time.perf_counter() - started

    now = datetime.now()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / f"{now:%Y-%m-%d_%H-%M-%S}.md"
    output_path.write_text(build_markdown(pdf_path, now, seconds, pages, report), encoding="utf-8")

    print(f"Read {pdf_path.name} in {seconds:.1f} s: kept {len(pages)} of {report.total_pages} pages")
    print(f"Saved to {output_path}")


def build_markdown(
    pdf_path: Path,
    now: datetime,
    seconds: float,
    pages: list[Page],
    report: ParseReport,
) -> str:
    total_chars = sum(len(page.text) for page in pages)

    lines = [
        f"# {pdf_path.name}",
        "",
        f"Read on {now:%Y-%m-%d %H:%M:%S} in {seconds:.1f} s.",
        "",
        "## Report",
        "",
        "| | |",
        "|---|---|",
        f"| Pages in the PDF | {report.total_pages} |",
        f"| Pages kept | {len(pages)} |",
        f"| Characters kept | {total_chars:,} |",
        f"| Tables found | {report.tables_found} |",
        f"| Tables replaced on pages | {page_list(report.tables_replaced_on)} |",
        f"| Reading order fixed on pages | {page_list(report.order_fixed_on)} |",
        f"| Reading order uncertain on pages | {page_list(report.order_uncertain_on)} |",
        f"| Contents pages skipped | {page_list(report.contents_pages)} |",
        f"| Empty pages skipped | {page_list(report.empty_pages)} |",
        f"| References start on page | {report.references_start or 'none'} |",
        "",
    ]

    for page in pages:
        lines += [
            "---",
            "",
            f"## Page {page.number} ({len(page.text):,} characters)",
            "",
            page.text,
            "",
        ]

    return "\n".join(lines)


def page_list(numbers: list[int]) -> str:
    if not numbers:
        return "none"
    return ", ".join(str(number) for number in numbers)


if __name__ == "__main__":
    main()