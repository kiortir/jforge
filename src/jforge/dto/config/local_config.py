from pydantic import BaseModel, Field

from jforge.dto.config.repository import RepositoryMeta


class LocalConfig(BaseModel):
    repositories: list[RepositoryMeta] = Field(default_factory=list)
