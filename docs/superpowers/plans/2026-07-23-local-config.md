# Local Config Manager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a component that stores template repository metadata in a platform-dependent JSON config file, parsed at runtime with pydantic.

**Architecture:** Single `LocalConfigManager` class handles path resolution (via `platformdirs`), reading/writing JSON, and lazy validation with pydantic models. Config created with defaults on first run.

**Tech Stack:** pydantic, platformdirs, Python 3.14+

## Global Constraints

- Python >=3.14 (from pyproject.toml)
- pydantic >=2.13.4 (existing dependency)
- platformdirs >=4.0 (new dependency)
- Config path: platform-dependent via `user_data_dir("jforge")`
- Config file: `config.json`

---

## File Structure

```
src/jforge/
├── config/
│   ├── __init__.py              # Re-exports LocalConfigManager
│   └── local_config.py          # LocalConfigManager class
├── dto/
│   └── config/
│       ├── __init__.py          # Re-exports models
│       ├── local_config.py      # LocalConfig(BaseModel)
│       └── repository.py        # TemplateRepository(BaseModel)
tests/
└── test_config/
    ├── __init__.py
    └── test_local_config.py     # Unit tests for LocalConfigManager
```

---

### Task 1: Add platformdirs dependency

**Files:**
- Modify: `pyproject.toml:10-18`

**Interfaces:**
- Consumes: None
- Produces: None (dependency setup only)

- [ ] **Step 1: Add platformdirs to dependencies**

Edit `pyproject.toml` to add `platformdirs>=4.0`:

```toml
dependencies = [
    "jinja2>=3.1.6",
    "loguru>=0.7.3",
    "platformdirs>=4.0",
    "pydantic>=2.13.4",
    "pydantic-settings>=2.14.2",
    "pygit>=0.1",
    "pyyaml>=6.0.3",
    "typer>=0.27.0",
]
```

- [ ] **Step 2: Install dependency**

Run: `uv sync`

Expected: `platformdirs` installed successfully

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add platformdirs dependency"
```

---

### Task 2: Create DTO models

**Files:**
- Create: `src/jforge/dto/config/__init__.py`
- Create: `src/jforge/dto/config/repository.py`
- Create: `src/jforge/dto/config/local_config.py`

**Interfaces:**
- Consumes: None
- Produces: `TemplateRepository`, `LocalConfig`

- [ ] **Step 1: Create repository.py with TemplateRepository**

Create `src/jforge/dto/config/repository.py`:

```python
from pydantic import BaseModel


class TemplateRepository(BaseModel):
    url: str
    type: str
    description: str = ""
```

- [ ] **Step 2: Create local_config.py with LocalConfig**

Create `src/jforge/dto/config/local_config.py`:

```python
from pydantic import BaseModel

from jforge.dto.config.repository import TemplateRepository


class LocalConfig(BaseModel):
    repositories: list[TemplateRepository] = []
```

- [ ] **Step 3: Create __init__.py with re-exports**

Create `src/jforge/dto/config/__init__.py`:

```python
from jforge.dto.config.local_config import LocalConfig
from jforge.dto.config.repository import TemplateRepository

__all__ = ["LocalConfig", "TemplateRepository"]
```

- [ ] **Step 4: Verify imports work**

Run: `python -c "from jforge.dto.config import LocalConfig, TemplateRepository; print('OK')"`

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add src/jforge/dto/config/
git commit -m "feat: add config DTO models (TemplateRepository, LocalConfig)"
```

---

### Task 3: Create LocalConfigManager

**Files:**
- Create: `src/jforge/config/__init__.py`
- Create: `src/jforge/config/local_config.py`

**Interfaces:**
- Consumes: `LocalConfig` from Task 2
- Produces: `LocalConfigManager` class

- [ ] **Step 1: Create local_config.py with LocalConfigManager**

Create `src/jforge/config/local_config.py`:

```python
from pathlib import Path

from platformdirs import user_data_dir

from jforge.dto.config import LocalConfig


class LocalConfigManager:
    def __init__(self, app_name: str = "jforge"):
        self._dir = Path(user_data_dir(app_name))
        self._file = self._dir / "config.json"
        self._config: LocalConfig | None = None

    @property
    def config(self) -> LocalConfig:
        if self._config is None:
            self._config = self._load_or_create()
        return self._config

    def _load_or_create(self) -> LocalConfig:
        if self._file.exists():
            return LocalConfig.model_validate_json(self._file.read_text())
        return self._create_defaults()

    def _create_defaults(self) -> LocalConfig:
        cfg = LocalConfig()
        self.save(cfg)
        return cfg

    def save(self, config: LocalConfig) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._file.write_text(config.model_dump_json(indent=2))
```

- [ ] **Step 2: Create __init__.py with re-export**

Create `src/jforge/config/__init__.py`:

```python
from jforge.config.local_config import LocalConfigManager

__all__ = ["LocalConfigManager"]
```

- [ ] **Step 3: Commit**

```bash
git add src/jforge/config/
git commit -m "feat: add LocalConfigManager for platform-specific config"
```

---

### Task 4: Write unit tests

**Files:**
- Create: `tests/__init__.py`
- Create: `tests/test_config/__init__.py`
- Create: `tests/test_config/test_local_config.py`

**Interfaces:**
- Consumes: `LocalConfigManager`, `LocalConfig`, `TemplateRepository`
- Produces: Test suite

- [ ] **Step 1: Create test directory structure**

Create empty `__init__.py` files:
- `tests/__init__.py`
- `tests/test_config/__init__.py`

- [ ] **Step 2: Write test_local_config.py**

Create `tests/test_config/test_local_config.py`:

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from jforge.config import LocalConfigManager
from jforge.dto.config import LocalConfig, TemplateRepository


@pytest.fixture
def temp_dir():
    with TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def manager(temp_dir, monkeypatch):
    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir",
        lambda _: str(temp_dir),
    )
    return LocalConfigManager()


def test_config_creates_file_with_defaults(manager, temp_dir):
    config = manager.config
    assert config.repositories == []
    assert (temp_dir / "config.json").exists()


def test_config_loads_existing_file(temp_dir, monkeypatch):
    existing = LocalConfig(
        repositories=[TemplateRepository(url="https://example.com", type="git")]
    )
    (temp_dir / "config.json").write_text(existing.model_dump_json())

    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir",
        lambda _: str(temp_dir),
    )
    manager = LocalConfigManager()
    config = manager.config

    assert len(config.repositories) == 1
    assert config.repositories[0].url == "https://example.com"


def test_save_persists_changes(manager, temp_dir):
    manager.config.repositories.append(
        TemplateRepository(url="https://github.com/test", type="git", description="Test")
    )
    manager.save(manager.config)

    loaded = LocalConfig.model_validate_json((temp_dir / "config.json").read_text())
    assert len(loaded.repositories) == 1
    assert loaded.repositories[0].description == "Test"


def test_config_lazy_loaded(manager):
    assert manager._config is None
    _ = manager.config
    assert manager._config is not None
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_config/test_local_config.py -v`

Expected: All 4 tests PASS

- [ ] **Step 4: Commit**

```bash
git add tests/
git commit -m "test: add unit tests for LocalConfigManager"
```

---

### Task 5: Integration smoke test

**Files:**
- None (manual verification)

**Interfaces:**
- Consumes: All previous tasks
- Produces: Verified working component

- [ ] **Step 1: Verify module import**

Run: `python -c "from jforge.config import LocalConfigManager; m = LocalConfigManager(); print(m.config)"`

Expected: `repositories=[]`

- [ ] **Step 2: Verify file created**

Check that `config.json` was created in platform data directory with `repositories: []`.

- [ ] **Step 3: Run full test suite**

Run: `pytest tests/ -v`

Expected: All tests PASS

- [ ] **Step 4: Final commit (if needed)**

```bash
git add -A
git status
```

Only commit if there are uncommitted changes.
