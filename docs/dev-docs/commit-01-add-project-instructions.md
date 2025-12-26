# Commit 1: Add gitignore and project instructions

**Commit Hash:** `c92be97`
**Date:** 2025-12-27 00:12 IST
**Commit Message:** chore: add gitignore and project instructions
**Phase:** 0 — Setup

## Overview

The first commit of AskThePDF. It adds no application code, only two files that set the ground rules: what git must never track, and how the project is to be built.

## Problem / Motivation

AskThePDF is a from-scratch rebuild of an older, broken RAG project (DocuChat). Before writing code, two things needed to be in place:

- A guard against committing secrets (`.env`), the virtual environment and test PDFs. Once something is in git history, deleting the file later does not remove it.
- A written set of decisions (stack, structure, RAG rules, phases) so that each step is deliberate and explainable.

## Decisions

| Choice | Alternative | Why this won |
|---|---|---|
| Add `.gitignore` in the very first commit | Add it when first needed | A secret committed once stays in history |
| Keep rules in `CLAUDE.md`, in the repo | Keep them in chat or personal notes | Versioned with the code, and loaded automatically by Claude Code |
| Ignore all of `data/` | Commit sample PDFs | PDFs are large binaries and may be copyrighted |

## Changes Made

### `.gitignore`

```gitignore
.env              # real settings and passwords
.venv/            # virtual environment, rebuilt from requirements.txt
__pycache__/      # compiled bytecode folders Python creates on import
*.pyc             # compiled bytecode files
.pytest_cache/    # pytest's cache
data/             # local test PDFs
```

(The comments are for this doc. In `.gitignore`, a comment must be on its own line.)

### `CLAUDE.md`

| Section | What it fixes in place |
|---|---|
| Commit and documentation rules | Conventional Commits, one dev-doc per commit |
| Stack | FastAPI, PostgreSQL + pgvector, psycopg 3, fastembed, Groq |
| Backend rules | Folder structure, response format, health endpoints, error handling |
| RAG rules | PDF reading, chunking, embeddings, search, answering |
| Phases | 0 Setup → 6 Reranking, with evaluation never cut |

## Concepts Introduced

**RAG (Retrieval-Augmented Generation).** A language model has not read your PDF. RAG first *retrieves* the passages most related to the question, then asks the model to answer using only those passages.

```
PDF ──► chunks ──► embeddings ──► database          (ingest, once per PDF)

question ──► search database ──► top chunks ──► LLM ──► answer + pages
```

**Virtual environment (`.venv/`).** A private folder of installed packages for one project.

## Framework Comparison

| Idea | Python | Spring Boot | Laravel | Node |
|---|---|---|---|---|
| Installed dependencies (ignored by git) | `.venv/` | `~/.m2`, `target/` | `vendor/` | `node_modules/` |
| Local secrets (ignored by git) | `.env` | `application-local.properties` | `.env` | `.env` |

## Testing Checklist

- `git check-ignore -v .env .venv data/` lists a matching rule for each.
- `git ls-files` after this commit shows only `.gitignore` and `CLAUDE.md`.
- No automated tests: there is no code yet.

## Interview Questions

**1. You committed a password by mistake and deleted it in the next commit. Is it safe?**
No. It is still in the history. Change the password first, then clean the history if needed.

**2. Why not commit the virtual environment?**
It is large, tied to one machine's OS and Python version, and can be rebuilt from `requirements.txt`.

**3. What problem does RAG solve?**
It gives a model access to text it was not trained on, and lets the answer be traced back to a source.
