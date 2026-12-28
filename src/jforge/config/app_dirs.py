from pathlib import Path

from platformdirs import user_data_dir


class AppDirs:
    """Resolves the application data directory in the platform user data dir."""

    def __init__(self, app_name: str = "jforge"):
        self._dir: Path = Path(user_data_dir(app_name))

    @property
    def data_dir(self) -> Path:
        return self._dir
