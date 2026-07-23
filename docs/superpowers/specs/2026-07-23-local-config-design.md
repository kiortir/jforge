# Design: Local Configuration Manager

## Goal

Create a component that stores template repository metadata in a platform-dependent directory (`AppData` on Windows, `~/.local/share` on Linux, `~/Library/Application Support` on macOS). Config is a JSON file parsed at runtime with pydantic.

## Data Model

```python
# src/jforge/dto/config/repository.py
from pydantic import BaseModel

class TemplateRepository(BaseModel):
    url: str
    type: str  # "git" | "local"
    description: str = ""

# src/jforge/dto/config/local_config.py
from pydantic import BaseModel

class LocalConfig(BaseModel):
    repositories: list[TemplateRepository] = []
```

JSON format:
```json
{
  "repositories": [
    {"url": "https://github.com/user/repo", "type": "git", "description": "My template"}
  ]
}
```

## Config Manager

```python
# src/jforge/config/local_config.py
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

## Platform Paths

| OS    | Path                                              |
|-------|---------------------------------------------------|
| Windows | `%LOCALAPPDATA%/jforge/config.json`             |
| Linux   | `~/.local/share/jforge/config.json`            |
| macOS   | `~/Library/Application Support/jforge/config.json` |

## File Structure

```
src/jforge/
├── config/
│   ├── __init__.py
│   └── local_config.py      # LocalConfigManager
├── dto/
│   └── config/
│       ├── __init__.py
│       ├── local_config.py   # LocalConfig(BaseModel)
│       └── repository.py     # TemplateRepository(BaseModel)
```

## Dependencies

Add to `pyproject.toml`:
```toml
dependencies = [
    ...
    "platformdirs>=4.0",
]
```

## Behavior

- **First run:** Creates config file with empty `repositories` list
- **Subsequent runs:** Loads and validates existing config
- **Lazy loading:** Config loaded on first access via `config` property
- **Saving:** Explicit `save()` call required after mutations

## Integration

Integration with `commands/repo.py` is out of scope for this phase. The component will be used later by a repository metadata loader.
