from pathlib import Path
from typing import Annotated, Any, Literal, Union
from uuid import UUID, uuid7

from pydantic import BaseModel, Field, TypeAdapter

from jforge.enums.repository import RepositoryTypeEnum


class TemplateRepositoryMeta(BaseModel):
    id: UUID = Field(default_factory=uuid7)
    description: str = ""

    @property
    def identity(self) -> tuple[Any, ...]:
        # ty rejects a bare `...` body with a non-None return type; concrete
        # metas always override this, the base is never queried directly.
        raise NotImplementedError

    @property
    def identity_string(self) -> str:
        return "|".join(str(part) for part in self.identity)


# --- runtime credentials (in-memory; carry the secret) ---


class SshCredentials(BaseModel):
    auth_type: Literal["ssh"] = "ssh"
    ssh_key_path: Path


class TokenCredentials(BaseModel):
    auth_type: Literal["token"] = "token"
    username: str
    token: str


GitCredentials = Annotated[
    Union[SshCredentials, TokenCredentials], Field(discriminator="auth_type")
]

GitCredentialsAdapter: TypeAdapter[GitCredentials] = TypeAdapter(GitCredentials)


# --- stored auth reference (NO secret; lives in Meta) ---


class TokenAuthRef(BaseModel):
    auth_type: Literal["token"] = "token"
    credential_id: str


# SshCredentials doubles as its own stored ref (the path is not secret).
GitAuthRef = Annotated[Union[SshCredentials, TokenAuthRef], Field(discriminator="auth_type")]


class GitRepositoryMeta(TemplateRepositoryMeta):
    type: Literal[RepositoryTypeEnum.GIT] = RepositoryTypeEnum.GIT

    url: str
    branch: str | None = None
    commit: str | None = None
    auth: GitAuthRef | None = None

    @property
    def identity(self) -> tuple[RepositoryTypeEnum, str, str | None]:
        return (self.type, self.url, self.branch)


class LocalRepositoryMeta(TemplateRepositoryMeta):
    type: Literal[RepositoryTypeEnum.LOCAL] = RepositoryTypeEnum.LOCAL

    path: Path

    @property
    def identity(self) -> tuple[RepositoryTypeEnum, Path]:
        return (self.type, self.path.resolve())


RepositoryMeta = Annotated[
    Union[GitRepositoryMeta, LocalRepositoryMeta], Field(discriminator="type")
]
