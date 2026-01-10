"""The app's HTTP endpoints."""

from uuid import UUID

import groq
import psycopg
from fastapi import APIRouter, Depends, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app import db, rag_pipeline
from app.config import settings
from app.embeddings import embeddings
from app.helpers.responses import api_response
from app.rag.answer import EmptyAnswerError, check_llm

router = APIRouter()


class AskRequest(BaseModel):
    """The JSON body of an ask request, validated by FastAPI (like a Spring @RequestBody DTO)."""

    question: str = Field(min_length=1, max_length=1000)


@router.get("/ping")
def ping():
    """Liveness: the app is running. Touches nothing else."""
    return api_response(200, "pong")


@router.get("/health")
def health():
    """Readiness: every service the app depends on is reachable."""
    checks = {
        "database": db.check_database(),
        "embedding_model": embeddings.check_model(),
        "llm": check_llm(),
    }
    healthy = all(check["status"] == "up" for check in checks.values())

    if healthy:
        return api_response(200, "All services are healthy", {"checks": checks})
    return api_response(503, "One or more services are down", {"checks": checks})


@router.post("/documents")
def upload_document(file: UploadFile, conn: psycopg.Connection = Depends(db.get_conn)):
    content = file.file.read()

    if len(content) > settings.max_upload_mb * 1024 * 1024:
        return api_response(413, f"File is larger than {settings.max_upload_mb} MB")
    if not content.startswith(b"%PDF-"):  # every PDF file starts with these bytes
        return api_response(400, "Not a PDF file")

    try:
        document, created, seconds = rag_pipeline.ingest_pdf(conn, file.filename or "upload.pdf", content)
    except (rag_pipeline.UnreadablePdfError, rag_pipeline.NoTextError) as error:
        return api_response(422, str(error))

    # jsonable_encoder turns values JSON can't hold (UUIDs, datetimes) into strings.
    if not created:
        return api_response(200, "This PDF was already uploaded", jsonable_encoder({"document": document}))
    return api_response(201, "Document stored", jsonable_encoder({"document": document, "seconds": seconds}))


@router.get("/documents")
def list_documents(conn: psycopg.Connection = Depends(db.get_conn)):
    documents = db.list_documents(conn)
    return api_response(200, f"{len(documents)} document(s)", jsonable_encoder({"documents": documents}))


@router.delete("/documents/{document_id}")
def delete_document(document_id: UUID, conn: psycopg.Connection = Depends(db.get_conn)):
    if not rag_pipeline.delete_document(conn, str(document_id)):
        return api_response(404, "Document not found")
    return api_response(200, "Document deleted")


@router.post("/documents/{document_id}/ask")
def ask(document_id: UUID, request: AskRequest, conn: psycopg.Connection = Depends(db.get_conn)):
    try:
        result = rag_pipeline.ask_question(conn, str(document_id), request.question)
    except rag_pipeline.DocumentNotFoundError:
        return api_response(404, "Document not found")
    except groq.RateLimitError:
        return api_response(429, "The LLM's rate limit was reached, try again in a minute")
    except (groq.APIError, EmptyAnswerError):
        return api_response(502, "The LLM could not answer right now")
    return api_response(200, "Answered", result)