from typing import Literal, override
from uuid import UUID, uuid7

from pydantic import BaseModel, Field

from jforge.enums.repository import RepositoryTypeEnum


class TemplateRepositoryMeta(BaseModel):
    id: UUID = Field(default_factory=uuid7)
    description: str = ""

    @property
    def identity(self) -> tuple[object, ...]:
        # ty rejects a bare `...` body with a non-None return type; concrete
        # metas always override this, the base is never queried directly.
        raise NotImplementedError

    @property
    def identity_string(self) -> str:
        return "|".join(str(part) for part in self.identity)


class GitRepositoryMeta(TemplateRepositoryMeta):
    type: Literal[RepositoryTypeEnum.GIT] = RepositoryTypeEnum.GIT

    url: str
    branch: str | None = None

    @property
    @override
    def identity(self) -> tuple[RepositoryTypeEnum, str, str | None]:
        return (self.type, self.url, self.branch)
