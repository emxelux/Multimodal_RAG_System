import uuid
import shutil
from pathlib import Path
from typing import Any
from app.routes import login, users, conversation
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
import json
import logging
from dotenv import load_dotenv
import sys


# # ===== Schemas =====
from databases.schemas import QueryIn, DocumentIn


import os

# # ===== LLM =====
from fastapi.middleware.cors import CORSMiddleware


from app.logger_config import setup_logging


# 1. Initialize configuration ONCE
setup_logging()

# 2. Grab module logger
logger = logging.getLogger(__name__)


logger.info("================== APP IS STARTING UP ====================")


from databases.database import engine
from databases import models

models.Base.metadata.create_all(bind=engine)

load_dotenv()



app = FastAPI(tags=["Main APP"])

os.environ["HF_TOKEN"] = os.getenv("HF_TOKEN")

@app.on_event("startup")
async def startup_event():
    log_memory("APPLICATION STARTUP")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"]
)

app.include_router(login.router)
app.include_router(users.router)
app.include_router(conversation.router)


# Directory to save uploaded files
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

# # =========================================================
# # SAFE FIELD ACCESSOR
# # =========================================================
def _field(r: Any, key: str, default: Any = None) -> Any:
    
    # 1) Plain dict
    if isinstance(r, dict):
        return r.get(key, default)

    # 2) LangChain-style Document: metadata dict + page_content
    metadata = getattr(r, "metadata", None)
    if key == "content":
        page_content = getattr(r, "page_content", None)
        if page_content is not None:
            return page_content
    if isinstance(metadata, dict) and key in metadata:
        return metadata[key]

    # 3) Direct attribute on the object itself (custom Pydantic model)
    if hasattr(r, key):
        return getattr(r, key)

    # 4) Pydantic model_dump() fallback (covers nested/aliased fields)
    if hasattr(r, "model_dump"):
        try:
            return r.model_dump().get(key, default)
        except Exception:
            pass

    return default


@app.get("/")
def health_check():
    return {"message": "ChatPDF backend is running"}


from databases.database import get_db
from sqlalchemy.orm import Session
from sqlalchemy import func
from databases.oauth2 import get_current_user
from databases.models import User, Document


import logging
import threading
from fastapi import BackgroundTasks
from databases.database import SessionLocal

logger = logging.getLogger(__name__)
ingestion_lock = threading.Semaphore(1)

# ── background worker ──────────────────────────────────────────
def process_document_upload(
    saved_path: Path,
    document_id: str,
    user_id: str,
    hashed_content: str,
    original_filename: str,
):
    
    from data_preprocessing.ingest import ingest_pdf, build_documents

    db = SessionLocal()
    doc_row = db.query(Document).filter(Document.id == document_id).first()
    ingestion_acquired = False

    try:
        ingestion_lock.acquire()
        ingestion_acquired = True
        logger.info(f"[{document_id}] starting ingestion")
        json_result = ingest_pdf(file_path=str(saved_path))
        if not json_result:
            raise ValueError("Parser returned no content")

        # log_memory("===========before importing libraries and upserting")
        from data_preprocessing.chunking import split_markdown_document
        from data_preprocessing.vector_db import upsert_split_documents
        # log_memory("===========after importing libraries and upserting")
        total_chunks = 0
        batch_size = 64
        pending_nodes = []

        for page in json_result:
            documents = build_documents([page], original_filename)
            for node in split_markdown_document(documents):
                pending_nodes.append(node)
                if len(pending_nodes) >= batch_size:
                    upsert_split_documents(
                        markdown_nodes=pending_nodes,
                        user_id=str(user_id),
                        source_document=document_id,
                    )
                    total_chunks += len(pending_nodes)
                    pending_nodes.clear()

            documents.clear()
            if hasattr(page, "markdown"):
                page.markdown = ""

        if pending_nodes:
            upsert_split_documents(
                markdown_nodes=pending_nodes,
                user_id=str(user_id),
                source_document=document_id,
            )
            total_chunks += len(pending_nodes)

        if total_chunks == 0:
            raise ValueError("No chunks were created from the uploaded document")

        log_memory("---------------------------- AFTER UPSERTING TO VECTORDB --------------------------------")

        doc_row.status = "completed"
        doc_row.chunk_count = total_chunks
        db.commit()
        logger.info(f"[{document_id}] completed — {total_chunks} chunks")

    except Exception as e:
        db.rollback()
        doc_row = db.query(Document).filter(Document.id == document_id).first()
        doc_row.status = "failed"
        doc_row.error_message = str(e)[:500]
        db.commit()
        logger.error(f"[{document_id}] failed: {e}")

    finally:
        if ingestion_acquired:
            ingestion_lock.release()
        db.close()
        if saved_path.exists():
            saved_path.unlink()


import os
import psutil

process = psutil.Process(os.getpid())

def log_memory(stage: str):
    memory_mb = process.memory_info().rss / (1024 * 1024)
    logger.info(f"[MEMORY] {stage}: {memory_mb:.2f} MB")

# ── upload endpoint: now returns immediately ───────────────────
@app.post("/upload")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    logger.info("============= GETTING INGESTION AND PROCESSING STARTED ======================")
    from databases.utils import hash_pdf
    # log_memory("--------------------------------------- DURING FILE UPLOAD ------------------------")
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file name provided.")

    original_filename = file.filename
    document_id = str(uuid.uuid4())
    unique_name = f"{current_user.id}_{document_id}_{original_filename}"
    saved_path = UPLOAD_DIR / unique_name
    with open(saved_path, "wb") as buffer:
        # log_memory("--------------------------------------- DURING FILE UPLOAD ------------------------")
        shutil.copyfileobj(file.file, buffer)

    hashed_content = hash_pdf(saved_path)
    # log_memory("------------------------ DURING CONTENT HASHING -------------------------------------------")
    existing_file = db.query(Document).filter(Document.document_hash == hashed_content).first()

    if existing_file:
        # log_memory("----------------------------------------------- DURING QUERYING DATABASE FOR DUPLICATE DOCUMENT  ----------------------------")
        logger.warning("=============================== UPLOADED FILE ALREADY EXISTS ==========================")
        saved_path.unlink()
        return {
            "status": existing_file.status,
            "document_id": existing_file.id,
            "chunks_indexed": existing_file.chunk_count or 0,
            "duplicated": True,
        }

    new_doc = Document(
        id=document_id,
        document_hash=hashed_content,
        user_id=current_user.id,
        status="processing",
    )
    db.add(new_doc)
    db.commit()
    logger.info("============================ ADDED DOCUMENT TO DATABASE SUCCESSFULLY ======================================")

    background_tasks.add_task(
        process_document_upload,
        saved_path,
        document_id,
        current_user.id,
        hashed_content,
        original_filename,
    )

    return {
        "status": "processing",
        "document_id": document_id,
        "duplicated": False,
    }


# ── new: poll this from the frontend ───────────────────────────
@app.get("/documents/{document_id}/status")
def get_document_status(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    return {
        "document_id": doc.id,
        "status": doc.status,
        "chunks_indexed": doc.chunk_count,
        "error": doc.error_message,
    }


# # =========================================================
# # GENERATION ENDPOINT
# # =========================================================
@app.post("/generation")
def retrieval_and_generation(
    question: QueryIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from llm.ask_llm import stream_generation

    from data_preprocessing.vector_db import (
        retrieve_context,
        rerank_results,
    )

    document = (
        db.query(Document)
        .filter(
            Document.id == question.document_id,
            Document.user_id == current_user.id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Document is not ready for conversation",
        )

    conversation = None
    if question.conversation_id:
        conversation = (
            db.query(models.Conversation)
            .filter(
                models.Conversation.id == question.conversation_id,
                models.Conversation.user_id == current_user.id,
            )
            .first()
        )
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation.document_id != document.id:
            raise HTTPException(
                status_code=409,
                detail="Conversation belongs to a different document",
            )


    history = []
    prior_retrieved_context = []
    if conversation:
        previous_messages = (
            db.query(models.Messages)
            .filter(models.Messages.conversation_id == conversation.id)
            .order_by(models.Messages.created_at.desc(), models.Messages.id.desc())
            .limit(20)
            .all()
        )
        history = [
            {"role": message.role, "content": message.content}
            for message in reversed(previous_messages)
            if message.role in {"user", "assistant"}
        ]
        previous_assistant_message = next(
            (
                message
                for message in previous_messages
                if message.role == "assistant"
            ),
            None,
        )
        if previous_assistant_message:
            stored_context = (previous_assistant_message.message_metadata or {}).get(
                "retrieved_context", []
            )
            if isinstance(stored_context, list):
                prior_retrieved_context = [
                    item
                    for item in stored_context[:3]
                    if isinstance(item, dict)
                    and isinstance(item.get("content"), str)
                ]

    previous_user_question = next(
        (
            message["content"]
            for message in reversed(history)
            if message["role"] == "user"
        ),
        None,
    )
    previous_assistant_answer = next(
        (
            message["content"]
            for message in reversed(history)
            if message["role"] == "assistant"
        ),
        None,
    )
    retrieval_query = question.query
    if previous_user_question:
        retrieval_query = (
            f"Earlier question: {previous_user_question}\n"
            f"Earlier answer: {(previous_assistant_answer or '')[:1000]}\n"
            f"Follow-up question: {question.query}"
        )

    # ── Step 1: retrieval + reranking (synchronous, happens before streaming) ──
    try:
        logger.info("QUERYING THE VECTOR DATABASE....")
        results = retrieve_context(
            retrieval_query,
            str(current_user.id),
            str(document.id),
        )
        final_context = rerank_results(retrieval_query, results)
        logger.info("============= RANKED SUCCESSFULLY ===============")
    except Exception as e:
        logger.exception("Retrieval failed")
        raise HTTPException(status_code=500, detail=f"Retrieval failed: {str(e)}")

    current_context_items = [
        {
            "source_name": _field(result, "source_name", ""),
            "page": _field(result, "page"),
            "content": _field(result, "content", ""),
        }
        for result in final_context
    ]
    context_items = current_context_items + [
        item
        for item in prior_retrieved_context
        if not any(
            item.get("content") == current.get("content")
            for current in current_context_items
        )
    ]

    doc_context = "\n\n".join([
        f"[Passage {i + 1}] Source: {item.get('source_name') or ''}, "
        f"Page: {item.get('page') or '?'}\n{item['content']}"
        for i, item in enumerate(context_items)
    ])

    citations = [
        {
            "chunk_label": f"Passage {i + 1}",
            "source_name": item.get("source_name", ""),
            "page": item.get("page"),
        }
        for i, item in enumerate(context_items)
    ]

    # Keep current retrieval results for the next turn. They are document
    # passages, not generated assistant text, and can ground references like
    # "that paragraph" if a later standalone search misses them.
    retrieved_context_for_storage = [
        {
            "source_name": item["source_name"],
            "page": item["page"],
            "content": str(item["content"])[:4000],
        }
        for item in current_context_items[:3]
        if isinstance(item["content"], str)
    ]

    if not conversation:
        conversation = models.Conversation(
            id=uuid.uuid4(),
            user_id=current_user.id,
            document_id=document.id,
            title=question.query.strip()[:80] or "New chat",
        )
        db.add(conversation)

    if not history and conversation.title == "New chat":
        conversation.title = question.query.strip()[:80] or "New chat"

    db.add(models.Messages(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        role="user",
        content=question.query,
        message_metadata={},
    ))
    db.add(conversation)
    db.commit()
    conversation_id = conversation.id

    def event_stream():
        stream_db = SessionLocal()
        answer_parts = []
        try:
            yield f"data: {json.dumps({'type': 'conversation', 'conversation_id': str(conversation_id)})}\n\n"
            yield f"data: {json.dumps({'type': 'citations', 'citations': citations, 'results_count': len(context_items)})}\n\n"

            for token in stream_generation(
                query=question.query,
                doc_context=doc_context,
                chat_history=history,
            ):
                answer_parts.append(token)
                yield f"data: {json.dumps({'type': 'token', 'token': token})}\n\n"

            stream_db.add(models.Messages(
                id=uuid.uuid4(),
                conversation_id=conversation_id,
                role="assistant",
                content="".join(answer_parts),
                message_metadata={
                    "citations": citations,
                    "results_count": len(context_items),
                    "retrieved_context": retrieved_context_for_storage,
                },
            ))
            stream_conversation = (
                stream_db.query(models.Conversation)
                .filter(models.Conversation.id == conversation_id)
                .first()
            )
            if stream_conversation:
                stream_conversation.updated_at = func.now()
            stream_db.commit()
        except Exception:
            stream_db.rollback()
            logger.exception("Conversation response generation or save failed")
            yield f"data: {json.dumps({'type': 'error', 'message': 'The response could not be completed.'})}\n\n"
        finally:
            stream_db.close()

        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        }
    )