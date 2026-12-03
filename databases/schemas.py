from pydantic import BaseModel, EmailStr
from typing import Optional, Any
# from sqlmodel import UUID
from uuid import UUID,uuid4
from datetime import datetime
class UserBase(BaseModel):
    first_name: str
    last_name:str
    email: EmailStr
    phone_number: str
    is_verified: Optional[bool] = False


class UserCreate(UserBase):
    password: str

class UserOut(UserBase):
    created_at: Any

class UserUpdate(BaseModel):
    first_name: Optional[str]
    last_name: Optional[str]
    email:Optional[EmailStr]
    phone_number: Optional[str]


class TokenData(BaseModel):
    id:str


class QueryIn(BaseModel):
    query: str
    document_id: UUID
    conversation_id: Optional[UUID] = None


class DocumentIn(BaseModel):
    document_id: str
    documment_hash:str
    
class DocumentStatusOut(BaseModel):
    document_id: str
    status: str
    chunks_indexed: Optional[int] = None
    error: Optional[str] = None


class ConversationCreate(BaseModel):
    document_id: UUID
    title: Optional[str] = "New chat"


class ConversationRename(BaseModel):
    title: str


from pydantic import ConfigDict

class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    # Nullable for conversations created before document association was added.
    document_id: Optional[UUID]
    title: str
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    message_metadata: dict[str, Any]
    created_at: datetime