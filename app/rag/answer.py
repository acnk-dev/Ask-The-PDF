"""Generating the answer: the prompt, and the call to Groq."""
from groq import APIError, Groq

from app.config import settings
from app.rag.citations import clean_citations
from app.rag.search import SearchResult

# One fixed reply when the excerpts don't answer the question, so code (and
# the evaluation) can detect it instead of guessing from the wording.
NOT_FOUND = "Not in this document."

SYSTEM_PROMPT = f"""You answer questions about a document, using only the numbered excerpts you are given.

Rules:
- Use only the excerpts. Do not add outside knowledge.
- After each claim, cite the excerpt it came from with square brackets only, like [1] or [2][3]. No other citation format.
- Cite only the excerpt numbers you were given. Numbers inside the excerpt text, like (15) or Article 17, are the document's own numbering: never put them in square brackets.
- If the excerpts do not contain the answer, reply exactly: {NOT_FOUND}
- Be concise."""

# Low temperature: answers should stick to the excerpts, not be creative.
TEMPERATURE = 0.2

client = Groq(api_key=settings.groq_api_key)


class EmptyAnswerError(Exception):
    """The LLM replied, but with no text (for example, it ran out of tokens while reasoning)."""


def check_llm() -> dict:
    """For /health: can we reach Groq, and does it offer the model? Uses no tokens."""
    try:
        models = client.with_options(timeout=3, max_retries=0).models.list()
    except APIError as error:
        return {"status": "down", "error": type(error).__name__}
    if settings.groq_model not in [model.id for model in models.data]:
        return {"status": "down", "error": "model not offered by Groq"}
    return {"status": "up", "model": settings.groq_model}


def generate_answer(question: str, results: list[SearchResult]) -> str:
    response = client.chat.completions.create(
        model=settings.groq_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(question, results)},
        ],
        temperature=TEMPERATURE,
    )
    content = response.choices[0].message.content
    if not content or not content.strip():
        raise EmptyAnswerError("The LLM returned an empty answer")
    # Fixes 【2】-style citations and drops ones that aren't excerpts, like [15].
    return clean_citations(content.strip(), len(results))


def build_prompt(question: str, results: list[SearchResult]) -> str:
    """The question, after the excerpts numbered [1], [2]... with their page and section.

    Excerpts (cite them as [1] to [5]):

    [1] (page 9, D. Embedding)
    In RAG, retrieval is achieved by calculating the similarity...
    """
    excerpts = []
    for number, result in enumerate(results, start=1):
        label = f"page {result.page_number}"
        if result.section:
            label += f", {result.section}"
        excerpts.append(f"[{number}] ({label})\n{result.content}")

    header = f"Excerpts (cite them as [1] to [{len(results)}]):"
    return header + "\n\n" + "\n\n".join(excerpts) + f"\n\nQuestion: {question}"