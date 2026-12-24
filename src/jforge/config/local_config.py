from pathlib import Path

from platformdirs import user_data_dir

from jforge.dto.config import LocalConfig


class LocalConfigManager:
    def __init__(self, app_name: str = "jforge"):
        self._dir = Path(user_data_dir(app_name))
        self._file = self._dir / "config.json"
        self._config: LocalConfig | None = None

    @property
    def data_dir(self) -> Path:
        return self._dir

    @property
    def config(self) -> LocalConfig:
        if self._config is None:
            self._config = self._load_or_create()
        return self._config

    def _load_or_create(self) -> LocalConfig:
        if self._file.exists():
            return LocalConfig.model_validate_json(
                self._file.read_text(encoding="utf-8")
            )
        return self._create_defaults()

    def _create_defaults(self) -> LocalConfig:
        cfg = LocalConfig()
        self.save(cfg)
        return cfg

    def save(self, config: LocalConfig) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._file.write_text(config.model_dump_json(indent=2), encoding="utf-8")
