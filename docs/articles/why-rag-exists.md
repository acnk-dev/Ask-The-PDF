# Why RAG Exists: Questioning It Until It Made Sense

**Date:** 30 December 2025
**Context:** Written while building the PDF parser for AskThePDF, right after spending a whole day making it work on any PDF layout.

---

## How This Started

I had just spent hours on the PDF parser: two-pass table fixes, reading-order checks, citation filtering. Then a simple thought hit me:

> When I drop a PDF into Claude or ChatGPT, it understands everything almost instantly: tables, two columns, figures. So why did I go through all this pain? And with MCP connecting LLMs to Notion, Confluence and Jira, why would anyone build RAG at all?

It felt like I was solving a problem that the big models had already solved. This article is the chain of questions I asked, and the answers that slowly made RAG make sense again.

---

## Question 1: How do frontier LLMs read PDFs so well?

The public documentation is surprisingly simple. Claude, OpenAI's models and Gemini all do roughly the same thing:

1. Turn every page into an **image**.
2. Extract every page's **text layer**.
3. Give the model **both**, and let it cross-check them.

The text layer gives the exact characters. The image shows the layout: which value sits in which row, which column comes first, what a figure shows. A vision model reads the picture the way I would, so a broken table like Table I in my test paper is not a problem for it.

There is no clever parser involved. I timed the preparation steps on my 21-page test paper, on a small 2-core machine:

| Step | Time | Uses an ML model? |
|---|---|---|
| Extract the text layer | 0.06 s | No |
| Render every page as an image | 0.28 s | No |
| pymupdf4llm layout mode (my parser) | 10.2 s | Yes, a layout model on the CPU |

So the "PDF processing" is nearly free. All the intelligence is in the model looking at the text and the pictures together.

**Takeaway:** LLMs don't parse PDFs better than my parser. They skip parsing and *look* at the pages instead.

---

## Question 2: Why do replies come back so fast, then?

My guess was "powerful GPUs". Partly true, but the real reason is how a model works in two phases:

| Phase | What happens | Speed |
|---|---|---|
| **Reading (prefill)** | All input tokens, the whole PDF's text and images, are processed at the same time, in parallel | Fast: tens of thousands of tokens in seconds |
| **Writing (decoding)** | The reply is produced one token at a time, each depending on the last | Slow: tens to low hundreds of tokens per second |

When I ask a question about a PDF, the model **reads a lot** (fast, parallel) and **writes a little** (a short answer). That's why it feels instant. Reply speed mostly depends on model size, input length, thinking or effort settings, and answer length.

---

## Question 3: Then why not use the LLM as my parser?

This was my actual idea: let a frontier model read the PDF and give me perfect text, then chunk and embed that.

It's a real approach. Many RAG products do exactly this with vision models. But two things surprised me.

### Reading is cheap, writing is not

A quick answer never produces a parsed document. The model's understanding of the pages exists only inside that one request, and it's thrown away after the answer. To keep it, the model has to **write out every page** as Markdown. For 21 pages that's tens of thousands of *output* tokens, generated one at a time, and output tokens usually cost more than input tokens.

```mermaid
flowchart LR
    A[PDF text + page images] --> B[Model understands the page]
    B --> C[Short answer: cheap]
    B -. only if asked .-> D[Full Markdown transcript: slow, costly]
    D --> E[Chunk, embed, store]
```

The text + image bundle on its own isn't good enough for a vector DB either: the text half is plain extraction (the same quality as my original DocuChat parser) and the image half is pixels, which text search can't use.

### Vision parsers make silent mistakes

My parser fails visibly: `Dttb`, `Inerence`, rows merged with `<br>`. That's why I can detect and fix it. A vision model re-types the page, so its mistakes look perfect: a skipped line, a misread `[45]`, a long table quietly cut short. The fix is to check its output against the text layer, which is the same word-fragment idea I built for broken tables, used in reverse.

| | My text parser | Vision-model parser |
|---|---|---|
| Cost | Free, CPU | Per page: API calls or a GPU |
| Speed | ~0.5 s per page | Seconds per page |
| Hard layouts | Needs checks and fixes | Usually much better |
| How it fails | Visibly (garbled words) | Silently (looks correct) |
| Exact characters | Copied from the PDF | Re-typed by the model |

**Takeaway:** a vision parser is a valid upgrade, best used as a fallback for pages that fail my quality checks, not as a reason my parser was pointless.

---

## Question 4: What does "multimodal" actually mean?

One model takes in more than one kind of input, here text and images, in the same conversation. In general terms, an image is cut into small patches, each patch becomes a list of numbers by a vision encoder, and those go into the same sequence as the words. That's why PDF pages are priced in "visual tokens": an image becomes something like extra words the model has to read.

"Multimodal RAG" is a separate idea: the *retrieval* works on images too, for example searching page images directly (ColPali-style), or sending a page image along with each retrieved chunk.

---

## Question 5: Why did I build a PDF-agnostic parser then?

This is where it clicked. In a chat, the LLM is the reader, and it can look at the page. In a RAG app, **the reader is the search step, and search can't look at anything.**

| Step | Works on | What bad parsing does |
|---|---|---|
| Chunking | Extracted text | Splits in the wrong places, headings on the wrong paragraphs |
| Embeddings + vector search | Chunk text as numbers | Garbled words give noisy vectors, the right chunk ranks lower |
| Keyword search | Chunk words | "Inference" never matches `Inerence` |
| The LLM | Only the 5 winning chunks | Never sees the page, so it can't fix anything |

By the time the LLM is involved, the important decisions have already been made on text alone. If the parser broke a table, the search might never pick that chunk, and the LLM would say "not in this document" even though the answer is in the PDF.

**Garbage in, garbage out:** parsing sets the ceiling. A flawless pipeline can't find text that was never extracted, or fix words that came out garbled. And the errors aren't equal:

| Parsing error | Effect |
|---|---|
| Text missing | Unanswerable |
| Words garbled | Search misses them |
| Rows or values mixed up | **Worst:** confident wrong answers |
| Order slightly wrong | Small: chunks still searchable by their words |
| Noise left in (citations, contents) | Junk chunks push out good ones |

When an answer is wrong, there are three suspects: the text was never extracted properly (parsing), the right chunk wasn't in the top 5 (search), or the chunk was found but the answer is still wrong (LLM or prompt). Measure them separately, or you'll tune search to fix a parsing bug.

---

## Question 6: If MCP connects everything, why RAG at all?

My next "gotcha": with MCP, Claude Code can query Confluence and Jira directly. Why build retrieval?

### RAG is a pattern, not a product

RAG just means **find relevant pieces first, then answer from them**. It doesn't require a vector database.

```mermaid
sequenceDiagram
    participant U as Me
    participant M as LLM
    participant T as Notion / Confluence (MCP)
    U->>M: What did we decide about pricing?
    M->>T: search("pricing decision")
    T-->>M: Top pages (found by their search engine)
    M->>T: fetch_page(id)
    T-->>M: Page content
    M-->>U: Answer
```

That's still retrieve-then-generate. The retrieval just runs inside the tool's own search engine instead of mine. MCP is the cable; something still has to do the finding.

### Why "put everything in Notion and connect it" doesn't always win

For personal use or a small team, it's a perfectly sensible setup. It stops being cheaper and faster at scale:

| Problem | Why |
|---|---|
| Cost per question | An agent searches, opens whole pages, maybe searches again: several LLM calls and tens of thousands of tokens. RAG sends about 5 chunks in one call |
| Speed | LLM → tool → LLM → tool → LLM is several round trips. RAG is one search plus one LLM call |
| Stuck with someone else's search | If their search misses a page, I can't tune chunking, hybrid search or reranking. **Guardrails don't help**: they check what the model says, they can't find a page the search missed |
| Transcription cost | Cheap for 21 pages, enormous for millions of changing documents |
| Data that doesn't belong there | Catalogs, tickets, logs, medical or legal records, data that can't leave the company |
| Rate limits and dependency | Every question hits their API |

| Situation | Sensible choice |
|---|---|
| Personal or small team, few hundred pages, low traffic | Docs in Notion or Drive + MCP + any LLM |
| Product feature, high traffic, big or changing data, strict accuracy | Own retrieval: chunking, hybrid search, evaluation |
| Code | Often agentic search: grep and file reads |

### My own experience with this

At BrowserStack, when we used GitHub Copilot, it couldn't connect to our tools through MCP. So we built a memory layer ourselves: Copilot chats cleaned into Markdown (keeping the important coding decisions, dropping the chatter), stored in ChromaDB for retrieval. Classic RAG, built because the tool had no other way to reach the knowledge.

Later, Claude Code connected to Confluence and Jira through MCP, and the tools' own search took over. But MCP gave access, not data: Confluence can only return what someone wrote into Confluence. The decisions made in chat, the valuable part of our old system, don't exist there unless someone captures them.

---

## Question 7: Surely Rovo doesn't use vector search, it just uses Confluence search?

That's what I assumed about Atlassian's AI assistant, Rovo. Their engineering blog says the opposite. Rovo's search is built almost exactly like the plan for AskThePDF:

- **Vector search:** semantic search uses K-nearest-neighbour lookup over embeddings.
- **Hybrid retrieval:** semantic understanding is combined with traditional signals like fields, recency, project and engagement, so the right Jira issue beats a similar-sounding one from another project.
- **Reranking:** results are reranked with an in-house fine-tuned cross-encoder.
- **Central to everything:** search provides the context for every Rovo surface: search, chat and agents.
- **Code:** for code context, repository files are chunked and turned into vector embeddings.

So when Claude Code asks Confluence something through MCP, the answer may well come from this kind of pipeline. **MCP didn't make vector search unnecessary. It hid it behind a tool call.**

---

## Question 8: So what do vector DBs actually do for search?

### Speed comes from doing the work at upload

```
upload (once):     each chunk → embedding → stored
question (each):   question → embedding → compare with stored vectors → top 5 chunks
```

Comparing vectors is arithmetic, not reading. One question against **100,000 chunks** (1,024 numbers each) took **36 ms** on my small 2-core test machine. An LLM reading 100,000 chunks would take millions of tokens and wouldn't even fit in its context. For millions of chunks, vector databases add an approximate index (like HNSW) that avoids comparing against every vector.

### But keyword search is also fast

Keyword search also avoids reading everything: its index maps each word to the chunks containing it, like the index at the back of a book. So speed alone isn't what makes vectors special. **Matching by meaning is.** "How do I undo a transaction?" finds the `ROLLBACK` paragraph without sharing a single word with it. That's why Rovo, and AskThePDF's phase 5, use both.

### Meaning-based search would be painfully slow without embeddings

Without embeddings, a model would have to judge every chunk against every question, at question time. Embeddings compute each chunk's "meaning" **once, at upload**, and store it as numbers. The vector DB just keeps those numbers and finds the closest ones quickly. For a few hundred chunks, even a plain array in memory would do.

The reranker is the "slow but accurate meaning comparison", used only where it's affordable:

| | Bi-encoder (embeddings) | Cross-encoder (reranker) |
|---|---|---|
| When a chunk is processed | Once, at upload | Every question |
| Cost per question | Tiny: arithmetic | One model run per candidate |
| Accuracy | Good | Better |
| Used for | Searching everything | Re-ordering the top 20 |

### Where vector search fits now

- Inside the search engines that MCP tools call (Rovo, workplace search, "search your docs" features)
- Your own data that has no search: PDFs, tickets, transcripts, catalogs
- Meaning-based matching that keywords can't do
- Memory for agents (like our Copilot ChromaDB layer)
- Beyond questions: recommendations, duplicate detection, clustering, image search

And "vector DB" increasingly means a feature of something you already run: OpenSearch's KNN, Postgres with pgvector. That's why AskThePDF uses pgvector: one system for documents, vectors and the keyword index.

---

## My Final Realisation

I started out thinking RAG was outdated: LLMs read PDFs perfectly and MCP connects everything. I ended up understanding why RAG exists in the first place.

1. **RAG is a pattern, not a product.** Retrieve, then answer. Confluence search through MCP, grep in Claude Code and my pgvector pipeline are all forms of it.
2. **Retrieval exists because reading everything doesn't scale.** Context limits, cost per question, speed, and nothing being kept between questions.
3. **A chat "reads" a PDF; it doesn't store it.** The understanding disappears after each answer. A RAG index is the stored copy, the long-term memory.
4. **Embeddings make meaning-based search cheap** by doing the expensive understanding once, at upload.
5. **The heavy machinery is hidden, not gone.** Rovo runs embeddings, hybrid search and a cross-encoder behind its tools.
6. **Parsing sets the ceiling.** Search only knows what the parser gives it, and no model ever looks at the page. That's why the hard parsing work was worth it.
7. **Pick by scale.** Small and personal: connect existing tools. Big, high-traffic or accuracy-critical: build and measure your own retrieval.

The real value of this detour: I can now say *when* RAG is the right tool, not just how to build it.

---

## Ideas This Gave Me for AskThePDF

- **Vision-model fallback** for pages that fail the parser's quality checks, verified against the text layer, then compared on the evaluation questions.
- **A "Why RAG at all?" section in the README**, built from this article.

---

## Sources

- [Claude: PDF support](https://platform.claude.com/docs/en/build-with-claude/pdf-support)
- [OpenAI: File inputs](https://developers.openai.com/api/docs/guides/file-inputs)
- [Gemini: Document understanding](https://ai.google.dev/gemini-api/docs/document-processing)
- [Atlassian Engineering: Unraveling Rovo search](https://www.atlassian.com/blog/atlassian-engineering/unraveling-rovo-search)
- [Atlassian Engineering: Advancing Rovo semantic search](https://www.atlassian.com/blog/atlassian-engineering/advancing-rovo-semantic-search)
- [Atlassian Support: What is code context?](https://support.atlassian.com/rovo/docs/what-is-code-context/)
- [Docling: An Efficient Open-Source Toolkit for AI-driven Document Conversion](https://arxiv.org/pdf/2501.17887)
- [OmniDocBench: Benchmarking Diverse PDF Document Parsing](https://arxiv.org/pdf/2412.07626)
- [NVIDIA: Approaches to PDF data extraction for information retrieval](https://developer.nvidia.com/blog/approaches-to-pdf-data-extraction-for-information-retrieval)
- Gao et al., *Retrieval-Augmented Generation for Large Language Models: A Survey* (my test PDF), section VII-A "RAG vs Long Context"