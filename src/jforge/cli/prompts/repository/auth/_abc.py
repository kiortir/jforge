from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from jforge.dto.config.repository import GitAuthRef, GitCredentials

if TYPE_CHECKING:
    from jforge.git.client import GitClient
    from jforge.git.keyring import CredentialKeyring


@dataclass
class AuthContext:
    url: str
    git_client: "GitClient"
    keyring: "CredentialKeyring"
    known_ssh_paths: tuple[Path, ...] = ()
    ssh_scan_dirs: tuple[Path, ...] = ()


@dataclass
class AcquiredAuth:
    credentials: GitCredentials | None
    ref: GitAuthRef | None


class AuthStrategy(ABC):
    @abstractmethod
    def try_acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        raise NotImplementedError
