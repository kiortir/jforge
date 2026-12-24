"""Content hash of plugin files, used as part of the trust-store key."""

import hashlib
from collections.abc import Sequence
from pathlib import Path


def hash_plugin_files(tpl_path: Path, plugin_paths: Sequence[str]) -> str:
    """Return the SHA-256 hex digest over the given plugin files.

    Entries are processed sorted by their relative posix name; each
    contributes ``name.encode() + b"\\0" + file bytes`` to the digest,
    so a renamed, reordered or changed plugin yields a different hash.
    """
    digest = hashlib.sha256()
    for name in sorted(plugin_paths, key=lambda p: Path(p).as_posix()):
        posix_name = Path(name).as_posix()
        digest.update(posix_name.encode())
        digest.update(b"\0")
        digest.update((tpl_path / name).read_bytes())
    return digest.hexdigest()
