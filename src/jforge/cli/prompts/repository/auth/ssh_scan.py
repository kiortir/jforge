from pathlib import Path

from pygit2 import GitError

from jforge.dto.config.repository import SshCredentials

from ._abc import AcquiredAuth, AuthContext, AuthStrategy

_SSH_KEY_NAMES = ("id_ed25519", "id_ecdsa", "id_rsa", "id_dsa")


class SshScanStrategy(AuthStrategy):
    """Tries SSH keys from known paths, then from configured scan directories."""

    def try_acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        for path in self._candidates(ctx):
            creds = SshCredentials(ssh_key_path=path)
            try:
                ctx.git_client.get_branches(ctx.url, creds)
            except GitError:
                continue
            return AcquiredAuth(credentials=creds, ref=creds)
        return None

    def _candidates(self, ctx: AuthContext) -> list[Path]:
        seen: set[str] = set()
        ordered: list[Path] = []
        for path in (*ctx.known_ssh_paths, *self._scan_paths(ctx)):
            key = str(path)
            if path.exists() and key not in seen:
                seen.add(key)
                ordered.append(path)
        return ordered

    def _scan_paths(self, ctx: AuthContext) -> list[Path]:
        paths: list[Path] = []
        for directory in ctx.ssh_scan_dirs:
            for name in _SSH_KEY_NAMES:
                paths.append(directory / name)
        return paths
