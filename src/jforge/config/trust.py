from datetime import datetime
from pathlib import Path

from jforge.dto.config import TrustEntry, TrustStore


class TrustManager:
    """Persists per-identity plugin trust decisions in ``trust.json``.

    The file lives in the same data dir as ``config.json`` and is written
    only when the store changes; a missing file is an empty store.
    """

    def __init__(self, data_dir: Path):
        self._dir = Path(data_dir)
        self._file = self._dir / "trust.json"
        self._store: TrustStore | None = None

    @property
    def store(self) -> TrustStore:
        if self._store is None:
            self._store = self._load()
        return self._store

    def _load(self) -> TrustStore:
        if self._file.exists():
            return TrustStore.model_validate_json(self._file.read_text())
        return TrustStore()

    def _save(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._file.write_text(self.store.model_dump_json(indent=2))

    def is_trusted(self, identity: str, plugin_hash: str) -> bool:
        return any(
            entry.identity == identity and entry.plugin_hash == plugin_hash
            for entry in self.store.entries
        )

    def remember(self, identity: str, plugin_hash: str) -> None:
        for entry in self.store.entries:
            if entry.identity == identity and entry.plugin_hash == plugin_hash:
                entry.created_at = datetime.now()
                break
        else:
            self.store.entries.append(
                TrustEntry(
                    identity=identity,
                    plugin_hash=plugin_hash,
                    created_at=datetime.now(),
                )
            )
        self._save()

    def revoke(self, identity: str) -> int:
        kept = [entry for entry in self.store.entries if entry.identity != identity]
        removed = len(self.store.entries) - len(kept)
        if removed:
            self.store.entries = kept
            self._save()
        return removed

    def list_entries(self) -> list[TrustEntry]:
        return list(self.store.entries)
