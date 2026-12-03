from sqlalchemy import Column, Integer, String, Boolean, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql.expression import text
from sqlalchemy.sql.sqltypes import TIMESTAMP

from .database import Base



from sqlalchemy import (
    Column,
    String,
    Boolean,
    Integer,
    Text,
    TIMESTAMP,
    ForeignKey,
    text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship


class User(Base):
    __tablename__ = "users"

    id = Column(UUID, primary_key=True, nullable=False)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    email = Column(String, nullable=False, unique=True)
    phone_number = Column(String, nullable=True)
    password = Column(String, nullable=False)
    is_verified = Column(Boolean, server_default='FALSE', nullable=False)
    created_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text('now()')
    )

    # Relationships
    documents = relationship(
        "Document",
        back_populates="user",
        cascade="all, delete-orphan"
    )

    conversations = relationship(
        "Conversation",
        back_populates="user",
        cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"

    id = Column(UUID, primary_key=True, nullable=False)
    document_hash = Column(String, nullable=False)
    uploaded_time = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text('now()')
    )
    user_id = Column(
        UUID,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False
    )

    status = Column(
        String,
        nullable=False,
        server_default='processing'
    )
    chunk_count = Column(Integer, nullable=True)
    error_message = Column(String, nullable=True)

    # Relationship
    user = relationship(
        "User",
        back_populates="documents"
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(UUID, primary_key=True, nullable=False)

    user_id = Column(
        UUID,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False
    )

    document_id = Column(
        UUID,
        ForeignKey("documents.id", ondelete="CASCADE"),
        # Existing conversations may predate the document association migration.
        nullable=True
    )

    title = Column(String, nullable=False)

    created_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()")
    )

    updated_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()"),
        onupdate=func.now()
    )

    user = relationship("User", back_populates="conversations")

    document = relationship("Document")

    messages = relationship(
        "Messages",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Messages.created_at"
    )


class Messages(Base):
    __tablename__ = "messages"

    id = Column(UUID, primary_key=True, nullable=False)

    conversation_id = Column(
        UUID,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False
    )

    role = Column(String, nullable=False)

    content = Column(Text, nullable=False)

    # Stores citations, source references, document IDs, etc.
    # The actual database column is named "metadata".
    message_metadata = Column(
        "metadata",
        JSONB,
        nullable=False,
        server_default=text("'{}'::jsonb")
    )

    created_at = Column(
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=text("now()")
    )

    # Relationship
    conversation = relationship(
        "Conversation",
        back_populates="messages"
    )
