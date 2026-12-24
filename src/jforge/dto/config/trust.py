from datetime import datetime

from pydantic import BaseModel, Field


class TrustEntry(BaseModel):
    identity: str
    plugin_hash: str
    created_at: datetime


class TrustStore(BaseModel):
    entries: list[TrustEntry] = Field(default_factory=list)
