from datetime import datetime

from jforge.dto.config import TrustEntry, TrustStore


def test_trust_store_defaults_to_empty():
    store = TrustStore()
    assert store.entries == []


def test_trust_entry_holds_fields():
    created_at = datetime(2026, 12, 24, 12, 30)
    entry = TrustEntry(
        identity="git|https://example.com|main",
        plugin_hash="a" * 64,
        created_at=created_at,
    )
    assert entry.identity == "git|https://example.com|main"
    assert entry.plugin_hash == "a" * 64
    assert entry.created_at == created_at


def test_trust_store_json_roundtrip():
    store = TrustStore(
        entries=[
            TrustEntry(
                identity="git|https://example.com|main",
                plugin_hash="b" * 64,
                created_at=datetime(2026, 12, 24, 12, 30),
            )
        ]
    )

    loaded = TrustStore.model_validate_json(store.model_dump_json())

    assert loaded == store
