"""Test script: measure search and answers on the questions in scripts/benchmarking/eval_questions.json.

Not part of the app. Usage, from the project root:

    python -m scripts.benchmarking.run_eval                           # search only: vector, keyword, hybrid
    python -m scripts.benchmarking.run_eval --pdf test2.pdf           # search only, one PDF's questions
    python -m scripts.benchmarking.run_eval --answers --mode hybrid   # answers from the LLM, one search mode
    python -m scripts.benchmarking.run_eval --answers --mode vector --pdf test1.pdf

Search only: no LLM, so no rate limit; all questions in every mode take seconds.
Answers: asks Groq in batches of 3 with a minute's pause between them (free tier:
about 8,000 tokens a minute), so 46 questions take about 15 minutes.

PDFs are found by filename, so upload test1.pdf, test2.pdf and test3.pdf first.
Writes data/test-outputs/<date>_<time>-eval-search.md or -eval-answers-<mode>.md.
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import groq
import psycopg

from app import db
from app.config import settings
from app.embeddings import embeddings
from app.rag.answer import EmptyAnswerError, generate_answer
from app.rag.search import CANDIDATES, SEARCH_MODES, TOP_K, SearchResult, search_chunks
from scripts.benchmarking.eval_metrics import ERROR_PREFIX, answer_verdict, cited_pages, first_hit_rank, reciprocal_rank

QUESTIONS_FILE = Path("scripts/benchmarking/eval_questions.json")
OUTPUT_DIR = Path("data/test-outputs")

BATCH_SIZE = 3  # questions per batch when asking the LLM
PAUSE_SECONDS = 60  # between batches
MAX_ATTEMPTS = 3  # if Groq still says "rate limited", wait as long as it asks and retry
DEFAULT_WAIT_SECONDS = 30

VERDICTS = [
    "cites an expected page",
    "correct refusal",
    "cites other pages only",
    "wrongly refused",
    "answered, should have refused",
    "error",
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate search (and optionally answers).")
    parser.add_argument("--answers", action="store_true", help="also ask the LLM (slow, uses Groq)")
    parser.add_argument("--mode", choices=SEARCH_MODES, default=settings.search_mode, help="search mode for --answers")
    parser.add_argument("--pdf", help="only this PDF's questions, e.g. test1.pdf")
    args = parser.parse_args()

    questions = load_questions(args.pdf)
    now = datetime.now()
    embeddings.load_model()

    with psycopg.connect(settings.database_url) as conn:
        document_ids = find_documents(conn, questions)
        if args.answers:
            markdown = evaluate_answers(conn, questions, document_ids, args.mode, now)
            path = OUTPUT_DIR / f"{now:%Y-%m-%d_%H-%M-%S}-eval-answers-{args.mode}.md"
        else:
            markdown = evaluate_search(conn, questions, document_ids, now)
            path = OUTPUT_DIR / f"{now:%Y-%m-%d_%H-%M-%S}-eval-search.md"

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    print(f"\nWrote {path}")


def load_questions(pdf: str | None) -> list[dict]:
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    if pdf:
        questions = [question for question in questions if question["document"] == pdf]
        if not questions:
            raise SystemExit(f"No questions for {pdf} in {QUESTIONS_FILE}")
    return questions


def find_documents(conn: psycopg.Connection, questions: list[dict]) -> dict[str, str]:
    """Filename -> document id, using the newest upload of each filename."""
    ids = {}
    for document in db.list_documents(conn):  # newest first
        if document["filename"] not in ids:
            ids[document["filename"]] = document["id"]

    needed = sorted({question["document"] for question in questions})
    missing = [filename for filename in needed if filename not in ids]
    if missing:
        raise SystemExit(f"Upload these PDFs first: {', '.join(missing)}")
    return ids


# --- Search ---------------------------------------------------------------------


def evaluate_search(conn: psycopg.Connection, questions: list[dict], document_ids: dict, now: datetime) -> str:
    """Where each mode ranks the first chunk from an expected page. No LLM."""
    rows = []  # one per question that has an answer: the question and its rank in each mode
    for question in questions:
        if question["type"] == "not_in_document":
            continue  # nothing to find
        ranks = {}
        for mode in SEARCH_MODES:
            results = search_chunks(
                conn, document_ids[question["document"]], question["question"], mode, top_k=CANDIDATES
            )
            ranks[mode] = first_hit_rank(results, question["expected_pages"])
        rows.append({"question": question, "ranks": ranks})

    print(f"\n{len(rows)} questions with an expected page\n")
    print(f"{'mode':<8}  {'Hit@5':>6}  {'Hit@20':>6}  {'MRR@5':>6}")
    for mode in SEARCH_MODES:
        scores = mode_scores(rows, mode)
        print(f"{mode:<8}  {scores['hit5']:>6.0%}  {scores['hit20']:>6.0%}  {scores['mrr5']:>6.3f}")

    return search_markdown(rows, now)


def mode_scores(rows: list[dict], mode: str) -> dict:
    """Hit@5, Hit@20 and MRR@5 of one mode, as fractions of the questions."""
    hit5 = 0
    hit20 = 0
    mrr5 = 0.0
    for row in rows:
        rank = row["ranks"][mode]
        if rank is not None and rank <= TOP_K:
            hit5 += 1
        if rank is not None and rank <= CANDIDATES:
            hit20 += 1
        mrr5 += reciprocal_rank(rank, TOP_K)
    count = len(rows)
    return {"hit5": hit5 / count, "hit20": hit20 / count, "mrr5": mrr5 / count}


def search_markdown(rows: list[dict], now: datetime) -> str:
    lines = [
        f"# Search evaluation, {now:%Y-%m-%d %H:%M}",
        "",
        f"{len(rows)} questions with an expected page. No LLM involved. A hit means a chunk from "
        "one of the expected pages was found.",
        "",
        "- **Hit@5**: in the top 5, the excerpts the LLM gets",
        "- **Hit@20**: in the top 20 candidates (a reranker could still move it up)",
        "- **MRR@5**: 1 / rank of the first hit, 0 outside the top 5 (1.0 = always first)",
        "",
        "| Mode | Hit@5 | Hit@20 | MRR@5 |",
        "|---|---|---|---|",
    ]
    for mode in SEARCH_MODES:
        scores = mode_scores(rows, mode)
        lines.append(f"| {mode} | {scores['hit5']:.0%} | {scores['hit20']:.0%} | {scores['mrr5']:.3f} |")

    lines += ["", "## Hit@5 by question type", "", "| Type | Questions | " + " | ".join(SEARCH_MODES) + " |"]
    lines.append("|---|---|" + "---|" * len(SEARCH_MODES))
    for question_type in question_types(rows):
        rows_of_type = [row for row in rows if row["question"]["type"] == question_type]
        cells = []
        for mode in SEARCH_MODES:
            cells.append(f"{mode_scores(rows_of_type, mode)['hit5']:.0%}")
        lines.append(f"| {question_type} | {len(rows_of_type)} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "## Every question",
        "",
        f"Rank of the first chunk from an expected page; - means not in the top {CANDIDATES}.",
        "",
        "| # | PDF | Type | Question | Pages | " + " | ".join(SEARCH_MODES) + " |",
        "|---|---|---|---|---|" + "---|" * len(SEARCH_MODES),
    ]
    for number, row in enumerate(rows, start=1):
        question = row["question"]
        pages = ", ".join(str(page) for page in question["expected_pages"])
        cells = []
        for mode in SEARCH_MODES:
            rank = row["ranks"][mode]
            cells.append("-" if rank is None else str(rank))
        lines.append(
            f"| {number} | {question['document']} | {question['type']} | {question['question']} | {pages} | "
            + " | ".join(cells)
            + " |"
        )
    return "\n".join(lines) + "\n"


def question_types(rows: list[dict]) -> list[str]:
    """The question types in the order they first appear."""
    types = []
    for row in rows:
        if row["question"]["type"] not in types:
            types.append(row["question"]["type"])
    return types


# --- Answers --------------------------------------------------------------------


def evaluate_answers(
    conn: psycopg.Connection, questions: list[dict], document_ids: dict, mode: str, now: datetime
) -> str:
    """Ask every question through search + LLM, paced for Groq's free tier."""
    entries = []
    for number, question in enumerate(questions, start=1):
        if number > 1 and (number - 1) % BATCH_SIZE == 0:
            print(f"   pausing {PAUSE_SECONDS} s for Groq's rate limit")
            time.sleep(PAUSE_SECONDS)

        results = search_chunks(conn, document_ids[question["document"]], question["question"], mode)
        answer = generate_with_retries(question["question"], results)
        cited = cited_pages(answer, results)
        verdict = answer_verdict(question["type"], answer, cited, question["expected_pages"])
        print(f"{number:>2}/{len(questions)}  {verdict:<30} {question['question'][:60]}")
        entries.append(
            {"question": question, "results": results, "answer": answer, "cited": cited, "verdict": verdict}
        )

    return answers_markdown(entries, mode, now)


def generate_with_retries(question: str, results: list[SearchResult]) -> str:
    """The LLM's answer; waits and retries on a rate limit. Failures come back as "(ERROR) ..."."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return generate_answer(question, results)
        except groq.RateLimitError as error:
            # Groq sends retry-after (in seconds) with every 429 response.
            wait = float(error.response.headers.get("retry-after", DEFAULT_WAIT_SECONDS))
            print(f"   rate limited (attempt {attempt}/{MAX_ATTEMPTS}), waiting {wait:.0f} s")
            time.sleep(wait)
        except (groq.APIError, EmptyAnswerError) as error:
            return f"{ERROR_PREFIX} {error}"
    return f"{ERROR_PREFIX} Still rate limited after {MAX_ATTEMPTS} attempts"


def answers_markdown(entries: list[dict], mode: str, now: datetime) -> str:
    lines = [
        f"# Answer evaluation ({mode} search), {now:%Y-%m-%d %H:%M}",
        "",
        f"{len(entries)} questions. Checked automatically: whether it refused when it should "
        "(and only then), and whether it cited an excerpt from an expected page. "
        "Whether the answer itself is right: read below.",
        "",
        "| Result | Questions |",
        "|---|---|",
    ]
    for verdict in VERDICTS:
        count = 0
        for entry in entries:
            if entry["verdict"] == verdict:
                count += 1
        if count:
            lines.append(f"| {verdict} | {count} |")

    for number, entry in enumerate(entries, start=1):
        question = entry["question"]
        expected_pages = ", ".join(str(page) for page in question["expected_pages"]) or "none"
        cited = ", ".join(str(page) for page in entry["cited"]) or "none"
        lines += [
            "",
            f"## {number}. {question['question']}",
            "",
            f"`{question['document']}` · {question['type']} · **{entry['verdict']}**",
            "",
            f"**Expected** (pages {expected_pages}): {question['expected_answer']}",
            "",
            f"**Answer** (cites pages {cited}): {entry['answer']}",
            "",
            "| # | Page | Vector | Keyword | Section |",
            "|---|---|---|---|---|",
        ]
        for result_number, result in enumerate(entry["results"], start=1):
            vector = result.vector_rank or "-"
            keyword = result.keyword_rank or "-"
            lines.append(f"| {result_number} | {result.page_number} | {vector} | {keyword} | {result.section} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()