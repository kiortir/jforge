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
        # Unlike LocalConfigManager's live property this returns a defensive
        # copy on purpose: mutating the result must never touch persisted
        # state without an explicit remember/revoke call.
        self._ensure_loaded()
        return self._store.model_copy(deep=True)

    def _ensure_loaded(self) -> TrustStore:
        if self._store is None:
            self._store = self._load()
        return self._store

    def _load(self) -> TrustStore:
        if self._file.exists():
            return TrustStore.model_validate_json(
                self._file.read_text(encoding="utf-8")
            )
        return TrustStore()

    def _save(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._file.write_text(
            self._ensure_loaded().model_dump_json(indent=2), encoding="utf-8"
        )

    def is_trusted(self, identity: str, plugin_hash: str) -> bool:
        return any(
            entry.identity == identity and entry.plugin_hash == plugin_hash
            for entry in self._ensure_loaded().entries
        )

    def remember(self, identity: str, plugin_hash: str) -> None:
        store = self._ensure_loaded()
        for entry in store.entries:
            if entry.identity == identity and entry.plugin_hash == plugin_hash:
                entry.created_at = datetime.now()
                break
        else:
            store.entries.append(
                TrustEntry(
                    identity=identity,
                    plugin_hash=plugin_hash,
                    created_at=datetime.now(),
                )
            )
        self._save()

    def revoke(self, identity: str) -> int:
        store = self._ensure_loaded()
        kept = [entry for entry in store.entries if entry.identity != identity]
        removed = len(store.entries) - len(kept)
        if removed:
            store.entries = kept
            self._save()
        return removed

    def list_entries(self) -> list[TrustEntry]:
        # Copies the entries for the same intentional reason as `store`:
        # returned objects must never alias the manager's live state.
        return [
            entry.model_copy(deep=True) for entry in self._ensure_loaded().entries
        ]
