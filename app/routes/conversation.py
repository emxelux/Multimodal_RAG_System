
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from databases import models, schemas, database
from databases.oauth2 import get_current_user


router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"]
)


# CREATE A NEW CONVERSATION
@router.post("/", response_model=schemas.ConversationOut)
def create_conversation(
    payload: schemas.ConversationCreate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    document = (
        db.query(models.Document)
        .filter(
            models.Document.id == payload.document_id,
            models.Document.user_id == current_user.id
        )
        .first()
    )

    if not document:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    if document.status != "completed":
        raise HTTPException(
            status_code=409,
            detail="Document is not ready for conversation"
        )

    conversation = models.Conversation(
        id=uuid.uuid4(),
        user_id=current_user.id,
        document_id=document.id,
        title=payload.title or "New chat"
    )

    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return conversation


# GET ALL CONVERSATIONS BELONGING TO THE LOGGED-IN USER
@router.get("/", response_model=list[schemas.ConversationOut])
def get_conversations(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    conversations = (
        db.query(models.Conversation)
        .filter(models.Conversation.user_id == current_user.id)
        .order_by(models.Conversation.updated_at.desc())
        .all()
    )

    return conversations


# GET ONE CONVERSATION
@router.get("/{conversation_id}", response_model=schemas.ConversationOut)
def get_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    conversation = (
        db.query(models.Conversation)
        .filter(
            models.Conversation.id == conversation_id,
            models.Conversation.user_id == current_user.id
        )
        .first()
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    return conversation


# GET MESSAGES IN A CONVERSATION
@router.get(
    "/{conversation_id}/messages",
    response_model=list[schemas.MessageOut]
)
def get_conversation_messages(
    conversation_id: uuid.UUID,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    conversation = (
        db.query(models.Conversation)
        .filter(
            models.Conversation.id == conversation_id,
            models.Conversation.user_id == current_user.id
        )
        .first()
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    messages = (
        db.query(models.Messages)
        .filter(models.Messages.conversation_id == conversation_id)
        .order_by(models.Messages.created_at.asc(), models.Messages.id.asc())
        .all()
    )

    return messages


# RENAME A CONVERSATION
@router.patch("/{conversation_id}", response_model=schemas.ConversationOut)
def rename_conversation(
    conversation_id: uuid.UUID,
    payload: schemas.ConversationRename,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    conversation = (
        db.query(models.Conversation)
        .filter(
            models.Conversation.id == conversation_id,
            models.Conversation.user_id == current_user.id
        )
        .first()
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    title = payload.title.strip()

    if not title:
        raise HTTPException(
            status_code=400,
            detail="Conversation title cannot be empty"
        )

    conversation.title = title
    db.commit()
    db.refresh(conversation)

    return conversation


# DELETE A CONVERSATION
@router.delete("/{conversation_id}")
def delete_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(get_current_user)
):
    conversation = (
        db.query(models.Conversation)
        .filter(
            models.Conversation.id == conversation_id,
            models.Conversation.user_id == current_user.id
        )
        .first()
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    db.delete(conversation)
    db.commit()

    return {"message": "Conversation deleted successfully"}
