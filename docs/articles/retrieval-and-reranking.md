# Retrieval and reranking: what we tried, what we measured, what we chose

This is the story of how AskThePDF finds the excerpts it gives the LLM: plain vector
search, then hybrid search (vector + keyword, merged with RRF), then a reranker on top.
Every number here comes from the evaluation scripts in `scripts/benchmarking/`, run on
the same 46 questions.

**Result:** the default is **vector search + the `BAAI/bge-reranker-v2-m3` reranker**.
Keyword and hybrid search stay in the code as options (`SEARCH_MODE`), but they are not
the default, for the reasons below.

---

## 1. How we measure

### Documents

| File | Document | Chunks | Why it's in the set |
|---|---|---|---|
| `test1.pdf` | RAG survey paper (Gao et al.) | 112 | Academic prose, made-up method names (HyDE, LLMLingua, Small2Big) |
| `test2.pdf` | GDPR, Regulation (EU) 2016/679 | 507 | Long legal text, numbered articles and recitals, repeated wording |
| `test3.pdf` | ESP32-S3 datasheet | 275 | Tables, numbers, pin names, units |

### Questions

46 questions in `eval_questions.json`: 40 with an answer in the document and 6
(2 per PDF) that are **not** in it and must be refused. Every expected page was checked
against the PDF text. The 40 answerable ones are labelled by type:

| Type | Count | Example |
|---|---|---|
| direct | 6 | What are the three steps of Naive RAG? |
| paraphrased | 11 | Can I read the second ADC while Wi-Fi is running? |
| rare_term | 7 | What does LLMLingua do? |
| number | 8 | What is the maximum CPU clock speed? |
| table | 8 | What is the peak current when transmitting 802.11b at 1 Mbps? |

### Two evaluations

**Search evaluation** (`python -m scripts.benchmarking.run_eval`): no LLM, so it is
free and takes about a minute. For each answerable question it finds the rank of the
first chunk from an expected page.

- **Hit@5**: that chunk is in the top 5, the excerpts the LLM actually gets.
- **Hit@20**: it is somewhere in the 20 candidates. In the top 20 but not the top 5 is an
  *ordering* problem; not in the top 20 is a *search* problem.
- **MRR@5**: 1 / rank of the first hit, 0 outside the top 5. 1.0 means always first.
- **ms**: average search time per question (RTX 5070 Ti), reranker included.

**Answer evaluation** (`--answers --mode <mode> [--rerank]`): the full pipeline with the
LLM (`openai/gpt-oss-120b` on Groq, temperature 0.2). The script checks automatically
whether the answer refuses when it should (and only then) and whether it cites an excerpt
from an expected page. Whether the answer is actually *right* needs a person: I read
every answer against the expected answer and graded it **correct**, **partial** or
**wrong**.

### Caveats

- One run per setup, 40 answerable questions. A difference of 1–2 questions is noise.
- The manual grading is one reader's judgement.
- Question numbers below (Q1–Q46) are the ones in the answer reports. The search report
  only numbers the 40 answerable questions, so its numbers differ after Q18.

---

## 2. Before reranking: vector, keyword and hybrid search

### Vector search

Each chunk is embedded once at upload with `BAAI/bge-large-en-v1.5` (1024 numbers,
normalised) and stored in pgvector. A question is embedded with BGE's search instruction
in front ("Represent this sentence for searching relevant passages: ") and pgvector
returns the 20 nearest chunks by cosine distance.

It matches **meaning**: "Can I read the second ADC while Wi-Fi is running?" finds
"ADC2 channels cannot be used when Wi-Fi is active" without sharing the exact words.
Its weakness: a whole chunk is squeezed into one vector before any question exists, so it
ranks "about the same topic" close to "answers the question".

### Keyword search

PostgreSQL full-text search over the chunk text (`english` configuration: stop words
removed, words stemmed). The question's words are joined with OR and ranked with
`ts_rank_cd`. It matches **exact words**: "LLMLingua" appears in exactly one chunk of the
survey, and keyword search returns exactly that chunk.

Its weakness is the opposite of vector search: it knows nothing about meaning, so common
words like "rights", "clock" or "pins" match everywhere.

### Hybrid search: Reciprocal Rank Fusion (RRF)

Hybrid runs both searches (20 candidates each) and merges the two ranked lists. RRF
ignores the raw scores, which are on different scales, and uses only ranks:

```
score(chunk) = 1 / (60 + rank in vector list) + 1 / (60 + rank in keyword list)
```

A chunk missing from a list gets nothing from it. A chunk ranked high in both lists wins;
one found by only one search can still make the top 5. 60 is the constant from the paper
that introduced RRF: it keeps rank 1 from dominating rank 10 too strongly. The same code
handles every mode: with only one list, RRF keeps that list's order.

The idea was that each search covers the other's weakness: vector for paraphrases,
keyword for rare terms and exact numbers.

### What we measured

| Setup | Hit@5 | Hit@20 | MRR@5 | ms |
|---|---|---|---|---|
| vector | 95% | 100% | 0.801 | 27 |
| keyword | 65% | 92% | 0.429 | 2 |
| hybrid | 90% | 100% | 0.733 | 18 |

| Answers | Correct | Partial | Wrong | Not-in-document refused |
|---|---|---|---|---|
| vector | 33 | 4 | 3 | 6 / 6 |
| hybrid | 33 | 2 | 5 | 6 / 6 |

**Hybrid was not better than vector alone; it was slightly worse.** Keyword search's
generic matches pushed good vector results out of the top 5:

- **Q22** (maximum fine): vector had the answer (page 83) at rank 1. Keyword search
  doesn't find it at all, and its matches on "rights" articles pushed it to rank 6 in
  hybrid. The LLM got five "rights" articles and refused.
- **Q38** (maximum CPU clock): vector rank 3, hybrid rank 6. Keyword search ranked the
  answer 20th and filled the top with "CPU Clock" sections that list clock *sources*,
  not the speed. Refused.
- **Q33** (number of GPIOs): vector rank 5, hybrid rank 11. Refused.

Number questions show it best: Hit@5 100% for vector, 38% for keyword, 62% for hybrid.

The important number is **Hit@20 = 100% for vector**: the right chunk was always among
the 20 candidates. Every miss was an ordering problem, not a search problem. That is
exactly what a reranker fixes.

---

## 3. Adding a reranker

### Bi-encoder vs cross-encoder

The embedding model is a **bi-encoder**: question and chunk are turned into vectors
*separately*, and search compares the vectors. Fast, because chunk vectors are computed
once at upload, but the chunk never "sees" the question.

A reranker is a **cross-encoder**: it reads **one question and one chunk together** as a
single input, compares every word of one against every word of the other inside the
model, and outputs one score from 0 to 1: does this chunk answer this question? Much more
precise, but nothing can be precomputed, so it is too slow to run on every chunk.

### Our pipeline

```
question
  -> search (vector, keyword or hybrid)        top 20 candidates      recall
  -> reranker scores each (question, chunk)    20 pairs, one batch
  -> sort by that score, keep the top 5                                precision
  -> LLM answers from those 5, cites them as [1] to [5]
```

- Implemented with sentence-transformers' `CrossEncoder` in `app/rag/reranker.py`,
  loaded once at startup like the embedding model. `search.py` does the sorting.
- Switched on and off with `RERANK` (default on); the model is `RERANK_MODEL`.
- The reranker only reorders the 20 candidates. It cannot find a chunk search missed, so
  Hit@20 never changes.
- It reads at most 512 tokens per pair. Our chunks are already capped at 512 tokens by
  `token_limit.py` (that limit comes from the embedding model), so a pair is usually
  around 200–350 tokens and nothing is cut off. The debug run below confirms it: the
  longest pair was 343 tokens.
- Each source in the API response and the UI shows its reranker score (`R0.78`) next to
  its vector and keyword ranks (`V4 · K1`).
- The model runs locally: no API cost, no rate limit.

---

## 4. First reranker: `BAAI/bge-reranker-base`

We started with the base model from the same BGE family as the embeddings: about 1.1 GB
and fast.

### Answer results (vector + base reranker)

| Answers | Correct | Partial | Wrong |
|---|---|---|---|
| vector | 33 | 4 | 3 |
| vector + base reranker | 34 | 2 | 4 |

Roughly a wash. Looking question by question:

**Helped:**

- **Q36** (802.11b peak current): the table chunk went from vector rank 6 to 1. Refusal
  became the correct 340 mA.
- **Q26** (response deadline): the Article 12 chunk went from rank 8 to 1. The answer
  now included the two-month extension and cited the right article.
- **Q17** (FactoidWiki): the answer now named both methods, DenseX and NoiseRAG.

**Broke:**

- **Q8** (LLMLingua): plain vector answered correctly; with the reranker, "Not in this
  document."
- **Q38** (maximum CPU clock): plain vector answered "240 MHz"; with the reranker, a
  refusal.

**Still wrong:** Q14 (answered with the "Memory module" instead of FLARE and Self-RAG)
and Q18 (answered with Accuracy/BLEU/ROUGE instead of RAGAS, ARES and TruLens).

### The LLMLingua question

The app's source panel showed that none of the five excerpts for "What does LLMLingua
do?" contained the word LLMLingua, while the reranker scored generic "Modular RAG"
chunks at 0.99. With reranking turned off, hybrid search had ranked the right chunk
clearly first:

```
python -m scripts.run_search "What does LLMLingua do?" --mode hybrid --no-rerank --document <test1 id>

 #     rrf  rerank  vector  keyword  page  section
 1  0.0320       -       4        1    10  A. Context Curation       <- the LLMLingua chunk
 2  0.0164       -       1        -     9  D. Embedding
```

Both searches agreed (vector #4, keyword #1, an RRF score nearly double the next one),
and the reranker threw it out of the top 5:

```
--rerank
 1  0.0147   0.992       8        -     5  C. Modular RAG    "The Memory module leverages the LLM's memory..."
 2  0.0141   0.988      11        -     4  C. Modular RAG    "Despite its distinctiveness, Modular RAG builds..."
 3  0.0154   0.908       5        -     5  C. Modular RAG
 4  0.0137   0.862      13        -     5  D. RAG vs Fine-tuning
 5  0.0143   0.614      10        -     7  A. Retrieval Source
```

Scores of 0.99 on chunks that never mention LLMLingua looked like a bug, so before
blaming the model we ruled out our own code.

### Ruling out our code: `scripts/debug_rerank.py`

The script takes the 20 candidates in search order (reranking off, so exactly what the
reranker receives) and prints, for each one, the exact (question, chunk) pair, its score
from one batched call (what the app does), its score when scored alone, the raw logit
before the 0–1 squashing, and the pair's token count. It also scores two made-up pairs
first, as a sanity check of the model itself.

Results for `bge-reranker-base`:

| Check | Result | Meaning |
|---|---|---|
| batched vs alone | identical for all 20 | no batching or padding bug |
| longest pair | 343 tokens (limit 512) | nothing cut off |
| text sent | the right chunks, the right content | our pipeline passes the correct text |
| how "LLMLingua" is tokenized | `['▁LL', 'ML', 'ingu', 'a']` | (same for both models, see below) |
| sanity: a perfect made-up answer | **0.4845** (logit −0.06) | a coin flip on a textbook answer |
| sanity: "The capital of France is Paris." | 0.0000 (logit −10.20) | fine |

And the candidates that mattered:

| Chunk | Search | base score | logit |
|---|---|---|---|
| **LLMLingua chunk, page 10 (the answer)** | V4 · K1 | **0.0169** | −4.06 |
| "The Memory module leverages the LLM's memory…" | V8 | 0.9918 | +4.80 |
| "Despite its distinctiveness, Modular RAG…" | V11 | 0.9884 | +4.44 |
| "Moreover, Modular RAG expands this flexibility…" | V5 | 0.9082 | +2.29 |

Every check on our side passed. The sanity pair settled it: given a sentence that
literally explains what LLMLingua does, `bge-reranker-base` was unsure (0.48), and on the
real chunk it was confidently wrong. The chunks it loved all repeat "the LLM's …" and are
built from "module X does Y" sentences. It reads like the model matched the "LLM" part of
the name and the "what does … do" shape of the question, and could not use the name
itself. The problem was the model, not the pipeline.

---

## 5. Second reranker: `BAAI/bge-reranker-v2-m3`

The newer, larger reranker from the same family (about 2.2 GB). Same debug script, same
question, same 20 candidates:

| | base | v2-m3 |
|---|---|---|
| Sanity: the perfect LLMLingua answer | 0.4845 | **0.9832** (logit +4.07) |
| Sanity: Paris | 0.0000 | 0.0000 |
| **LLMLingua chunk (the answer)** | 0.0169, cut from the top 5 | **0.7796, rank 1** |
| "The Memory module…" | 0.9918, rank 1 | 0.0283 |
| "Despite its distinctiveness, Modular RAG…" | 0.9884 | 0.0125 |

The right chunk now scores about 27 times higher than any other candidate. Both models
split "LLMLingua" into the same pieces (they share the XLM-RoBERTa tokenizer), so the
tokenizer was not the cause: the larger model simply does more with the same pieces.

This is also the behaviour we wanted from a reranker: when the searches were already
right, as here (vector #4, keyword #1, RRF #1), it agrees and keeps the chunk on top; it
overrules search only when it has a better reason. With base, it overruled the right
answer.

### Search results, all setups (reranker = v2-m3)

| Setup | Hit@5 | Hit@20 | MRR@5 | ms |
|---|---|---|---|---|
| vector | 95% | 100% | 0.801 | 27 |
| keyword | 65% | 92% | 0.429 | 2 |
| hybrid | 90% | 100% | 0.733 | 18 |
| **vector + rerank** | **98%** | 100% | **0.902** | 244 |
| keyword + rerank | 82% | 92% | 0.745 | 206 |
| hybrid + rerank | 98% | 100% | 0.878 | 251 |

Hit@5 by question type:

| Type | vector | hybrid | vector + rerank | hybrid + rerank |
|---|---|---|---|---|
| direct | 100% | 100% | 100% | 100% |
| paraphrased | 91% | 91% | 91% | 91% |
| rare_term | 100% | 100% | 100% | 100% |
| number | 100% | 62% | 100% | 100% |
| table | 88% | 100% | 100% | 100% |

Rank of the first chunk from an expected page, for the questions that moved:

| Question | vector | hybrid | vector + rerank | hybrid + rerank |
|---|---|---|---|---|
| Q26 response deadline | 8 | 16 | **1** | **1** |
| Q36 802.11b peak current | 6 | 4 | **1** | **1** |
| Q22 maximum fine | 1 | 6 | 1 | 1 |
| Q33 number of GPIOs | 5 | 11 | 2 | 3 |
| Q17 FactoidWiki | 4 | 2 | 1 | 1 |
| Q18 faithfulness frameworks | 4 | 3 | 1 | 1 |
| Q8 LLMLingua | 2 | 1 | 1 | 1 |
| Q38 maximum CPU clock | 3 | 6 | 4 | 5 |
| Q16 fine-tune vs retrieval | 2 | 5 | **6** | **6** |

### Answer results, all setups

| Answers | Correct | Partial | Wrong | Not-in-document refused | Auto: cites an expected page |
|---|---|---|---|---|---|
| vector | 33 | 4 | 3 | 6 / 6 | 37 |
| hybrid | 33 | 2 | 5 | 6 / 6 | 34 |
| vector + base reranker | 34 | 2 | 4 | 6 / 6 | 38 |
| **vector + v2-m3** | **37** | 3 | **0** | 6 / 6 | 39 |
| hybrid + v2-m3 | 37 | 3 | 0 | 6 / 6 | 38 |

With v2-m3 **no answerable question gets a wrong answer or a wrong refusal**, in either
search mode. Compared with the base reranker:

- **Q8 (LLMLingua)** and **Q38 (CPU clock)**, broken by base, are answered correctly.
- **Q14** now names FLARE and Self-RAG instead of the Memory module.
- **Q18** now names RAGAS, ARES and TruLens.
- What base fixed stays fixed: **Q36** 340 mA, **Q26** with the two-month extension,
  **Q17** with both methods.

### What still isn't right

- **Q16 (fine-tune vs retrieval) got worse with reranking.** Vector search had the answer
  chunk at rank 2 and gave a good answer. Both rerankers prefer other "fine-tuning"
  chunks (embedding fine-tuning, LLM fine-tuning), so the "RAG vs Fine-tuning" chunk ends
  up at rank 6. The answer is now about domain jargon and misses "for dynamic,
  up-to-date knowledge use RAG". It is the only Hit@5 miss for vector + rerank.
- **Q38 is right, but only just.** The "Clock speed: up to 240 MHz" chunk is ranked 4th
  with a low score (0.093). That chunk never says "CPU": the word is only in its section
  heading ("Features > CPU and Memory"), and the reranker reads the chunk text without
  the heading. Feeding the reranker the heading too is an easy future experiment.
- **Q3 (problems of Naive RAG)** is partial everywhere: the answers cover the retrieval
  problems but not the generation and augmentation ones.
- **Q43 (flash/PSRAM pins)** is partial everywhere. Part of it is the parser: footnote
  markers get merged into the pin numbers next to them, so answers show values like
  "pin 228" and "pin 132" that aren't in the table. A parser fix is future scope.

---

## 6. Decision

**Default: vector search + `bge-reranker-v2-m3` reranking.**

- Best ranking: Hit@5 98%, MRR@5 0.902, against 95% and 0.801 for plain vector.
- Best answers: 37 correct and no wrong answers, against 33 correct and 3 wrong.
- Cost: about +220 ms per question on a GPU, small next to the LLM's 1–3 seconds. No
  money, no rate limit: the model runs locally.

**Why not hybrid + rerank:** same Hit@5 (98%), lower MRR@5 (0.878 vs 0.902), the same
answer results (37 correct, 0 wrong) and slightly slower. Keyword search adds candidates
the reranker sometimes prefers over vector's answer (Q3 dropped from rank 1 to 4, Q27
from 1 to 3). Its occasional gains are real: on Q5 and Q14 it brought in chunks
that gave fuller answers. But they don't show up in the totals. The one case where
keyword search had seemed essential, LLMLingua, turned out to be a weak reranker, not a
weak search. So keyword and hybrid stay as options:

```
SEARCH_MODE=vector    # default; or keyword / hybrid
RERANK=true           # default; false to skip the reranker
RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

**Why not `bge-reranker-base`:** it fixed three questions and broke two that plain vector
search got right, and the debug script showed why: it could not recognise an answer
about a name it didn't know, even a perfect one. It would only be worth using on
machines without a GPU, where v2-m3 is slow.

### Lessons

1. **Measure before adding.** Hybrid search sounds better on paper and measured worse.
   Without the evaluation it would be the default.
2. **Hit@20 vs Hit@5 tells you which fix you need.** 100% Hit@20 meant every miss was an
   ordering problem, so we added a reranker rather than tuning the search.
3. **Debug the pipeline before blaming the model, then don't be afraid to blame it.**
   Batched vs alone scores, token counts and a sanity pair took ten minutes and ruled
   out our code, which made the model swap an informed decision instead of a guess.
4. **Totals hide trade-offs.** Base "improved" the totals by one question while breaking
   two. The per-question tables are where the real story is.

---

## Reproduce

```bash
# search: every mode, with and without the reranker (free, about a minute)
python -m scripts.benchmarking.run_eval

# answers: one setup per run (uses Groq; about 15 minutes each)
python -m scripts.benchmarking.run_eval --answers --mode vector --rerank
python -m scripts.benchmarking.run_eval --answers --mode hybrid --no-rerank

# one question's search results, with and without the reranker
python -m scripts.run_search "What does LLMLingua do?" --mode hybrid --no-rerank --document <id>

# what the reranker reads and the scores it gives
python -m scripts.debug_rerank "What does LLMLingua do?" --document <id>
RERANK_MODEL=BAAI/bge-reranker-base python -m scripts.debug_rerank "What does LLMLingua do?" --document <id>
```

Reports are written to `data/test-outputs/`.