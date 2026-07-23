from abc import abstractmethod
from pathlib import Path
from typing import Annotated, Any, Literal, Union
from uuid import UUID, uuid7

from pydantic import BaseModel, Field, RootModel, TypeAdapter

from jforge.enums.repository import RepositoryTypeEnum


class TemplateRepositoryMeta(BaseModel):
    id: UUID = Field(default_factory=uuid7)
    description: str = ""

    @property
    @abstractmethod
    def identity(self) -> tuple: ...


class HttpCredentials(BaseModel):
    auth_type: Literal["https"] = "https"
    username: str
    password: str


class SshCredentials(BaseModel):
    auth_type: Literal["ssh"] = "ssh"
    ssh_key_path: Path


GitCredentials = Annotated[
    Union[HttpCredentials, SshCredentials],
    Field(discriminator="auth_type")
]

GitCredentialsAdapter = TypeAdapter(GitCredentials)


class GitRepositoryMeta(TemplateRepositoryMeta):
    type: Literal[RepositoryTypeEnum.GIT] = RepositoryTypeEnum.GIT

    url: str
    branch: str = "main"
    commit: str | None = None
    credentials: GitCredentials | None = None

    @property
    def identity(self) -> tuple:
        return (self.type, self.url, self.branch)


class LocalRepositoryMeta(TemplateRepositoryMeta):
    type: Literal[RepositoryTypeEnum.LOCAL] = RepositoryTypeEnum.LOCAL

    path: Path

    @property
    def identity(self) -> tuple:
        return (
            self.type,
            self.path.resolve(),
        )


RepositoryMeta = Annotated[
    Union[GitRepositoryMeta, LocalRepositoryMeta], Field(discriminator="type")
]
