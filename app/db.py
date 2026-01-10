"""Everything about the database: the connection pool, the tables, and the SQL.

Plain SQL through psycopg 3, no ORM. %s placeholders send values separately
from the SQL (like JDBC's PreparedStatement), so they are never run as SQL.
"""

import time
from collections.abc import Iterator
from dataclasses import asdict

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout

from app.chunking.models import Chunk
from app.config import settings
from app.pdf.models import ParseReport

pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=10,
    timeout=5,
    open=False,
    check=ConnectionPool.check_connection,
    # Autocommit: every statement is saved the moment it runs, and conn.transaction()
    # saves its whole block when the block ends. Without it, the commit waited for
    # get_conn to finish, which FastAPI runs after the response has been sent.
    kwargs={"autocommit": True},
)


def get_conn() -> Iterator[psycopg.Connection]:
    with pool.connection() as conn:
        yield conn


def check_database() -> dict:
    start = time.perf_counter()
    try:
        with pool.connection(timeout=2) as conn:
            row = conn.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            ).fetchone()
    except (psycopg.OperationalError, PoolTimeout) as exc:
        return {"status": "down", "error": type(exc).__name__}

    stats = pool.get_stats()
    return {
        "status": "up" if row else "down",
        "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        "pgvector": row[0] if row else "missing",
        "pool": {"size": stats["pool_size"], "idle": stats["pool_available"]},
    }


# --- Tables -------------------------------------------------------------------

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    filename     TEXT NOT NULL,
    sha256       TEXT NOT NULL UNIQUE,          -- the same file is stored once
    page_count   INTEGER NOT NULL,              -- pages in the PDF
    chunk_count  INTEGER NOT NULL,
    parse_report JSONB NOT NULL,                -- what the PDF pipeline fixed or skipped
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id  UUID NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    chunk_index  INTEGER NOT NULL,              -- position in the document, from 0
    page_number  INTEGER NOT NULL,
    section      TEXT NOT NULL DEFAULT '',      -- e.g. 'III. RETRIEVAL > D. Embedding'
    content      TEXT NOT NULL,
    embedding    VECTOR(1024) NOT NULL,         -- BGE-large, from section + content
    -- Keyword search: Postgres fills this in on every insert.
    search       TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', section || ' ' || content)) STORED,

    UNIQUE (document_id, chunk_index)           -- also serves as the index for "chunks of a document"
);

-- An inverted index for keyword search: word -> rows that contain it.
CREATE INDEX IF NOT EXISTS chunks_search_idx ON chunks USING GIN (search);

-- No vector index on purpose: exact search over a few thousand chunks takes
-- milliseconds and is always correct. See docs/dev-docs/chunking-decisions.md.
"""


def create_tables(conn: psycopg.Connection) -> None:
    """Create the tables if they don't exist yet; does nothing if they do."""
    conn.execute(SCHEMA)


# --- Documents ----------------------------------------------------------------

# The columns returned for a document. id::text turns the UUID into a string.
DOCUMENT_COLUMNS = "id::text AS id, filename, page_count, chunk_count, created_at"


def find_document_by_hash(conn: psycopg.Connection, sha256: str) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE sha256 = %s", (sha256,))
        return cur.fetchone()


def insert_document(
    conn: psycopg.Connection,
    filename: str,
    sha256: str,
    report: ParseReport,
    chunks: list[Chunk],
    vectors: list[list[float]],
) -> dict:
    """Save a document with all its chunks, all or nothing."""
    with conn.transaction():  # if any insert fails, none of them are kept
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"""
                INSERT INTO documents (filename, sha256, page_count, chunk_count, parse_report)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING {DOCUMENT_COLUMNS}
                """,
                (filename, sha256, report.total_pages, len(chunks), Jsonb(asdict(report))),
            )
            document = cur.fetchone()

            rows = []
            for chunk, vector in zip(chunks, vectors):
                rows.append(
                    (
                        document["id"],
                        chunk.index,
                        chunk.page_number,
                        chunk.section,
                        chunk.text,
                        to_vector_literal(vector),
                    )
                )
            # One statement, many rows: psycopg sends them together, not one round trip each.
            cur.executemany(
                """
                INSERT INTO chunks (document_id, chunk_index, page_number, section, content, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                """,
                rows,
            )
    return document


def get_document(conn: psycopg.Connection, document_id: str) -> dict | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = %s", (document_id,))
        return cur.fetchone()


def list_documents(conn: psycopg.Connection) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents ORDER BY created_at DESC")
        return cur.fetchall()


def delete_document(conn: psycopg.Connection, document_id: str) -> str | None:
    """Delete a document; its chunks go with it (ON DELETE CASCADE).

    Returns the deleted file's hash (its upload is named after it), or None if not found.
    """
    with conn.cursor() as cur:
        cur.execute("DELETE FROM documents WHERE id = %s RETURNING sha256", (document_id,))
        row = cur.fetchone()
    return row[0] if row else None


# --- Search -------------------------------------------------------------------

CHUNK_COLUMNS = "id, chunk_index, page_number, section, content"


def vector_search(
    conn: psycopg.Connection, document_id: str, query_vector: list[float], limit: int
) -> list[dict]:
    """The chunks closest in meaning to the question, closest first.

    <=> is pgvector's cosine distance: 0 means the same direction.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT {CHUNK_COLUMNS}, 1 - (embedding <=> %s::vector) AS similarity
            FROM chunks
            WHERE document_id = %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (to_vector_literal(query_vector), document_id, to_vector_literal(query_vector), limit),
        )
        return cur.fetchall()


def keyword_search(conn: psycopg.Connection, document_id: str, question: str, limit: int) -> list[dict]:
    """The chunks sharing the most words with the question, best first.

    plainto_tsquery turns the question into stemmed words joined with AND
    ('queri' & 'rewrit'); replacing & with | turns it into OR, so a chunk
    needs any of the words, and ts_rank_cd ranks chunks with more of them,
    close together, higher.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"""
            SELECT {CHUNK_COLUMNS}, ts_rank_cd(search, query) AS rank
            FROM chunks,
                 to_tsquery('english', replace(plainto_tsquery('english', %s)::text, ' & ', ' | ')) AS query
            WHERE document_id = %s AND search @@ query
            ORDER BY rank DESC
            LIMIT %s
            """,
            (question, document_id, limit),
        )
        return cur.fetchall()


def to_vector_literal(vector: list[float]) -> str:
    """pgvector's text format, '[0.1,0.2,...]', so no extra driver package is needed."""
    return "[" + ",".join(str(value) for value in vector) + "]"