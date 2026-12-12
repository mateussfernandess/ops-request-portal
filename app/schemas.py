from pydantic import BaseModel, ConfigDict, Field

from app.models import Risk


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: str
    role: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RequestCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=5000)
    system: str = Field(min_length=2, max_length=100)
    risk: Risk = Risk.LOW


class RequestUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    system: str | None = Field(default=None, min_length=2, max_length=100)
    risk: Risk | None = None


class TransitionIn(BaseModel):
    action: str
    comment: str = Field(default="", max_length=2000)


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    system: str
    risk: str
    status: str
    requester_id: int
    decided_by_id: int | None
    created_at: str
    updated_at: str


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    request_id: int
    actor_id: int
    action: str
    from_status: str | None
    to_status: str | None
    comment: str
    created_at: str
    prev_hash: str
    hash: str
