"""Provisioning of the pinned CPython wasm32-wasi guest for plugin runs.

The ``python.wasm`` binary together with its standard-library tree is
not committed to the repository: it is downloaded once from the pinned
periareon release, verified against the frozen SHA-256 and unpacked
into ``platformdirs.user_cache_dir("jforge")/python-wasm/``. Any
download, archive or hash failure raises
:class:`PluginExecutionException` so callers can treat an unprepared
asset as a plugin-runtime failure.
"""

import hashlib
import io
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from platformdirs import user_cache_dir

from jforge.exceptions.plugins import PluginExecutionException
from jforge.logger import logger

WASM_ASSET_URL = (
    "https://github.com/periareon/cpython-wasi-build/releases/download/"
    "v3.14.9/python-3.14.9-wasi_sdk-24.zip"
)

WASM_ASSET_SHA256 = (
    "162f1342b2a7f3a569a7bc6646ad662aecf527573db5af39c0510937160463ca"
)

_DOWNLOAD_CHUNK_SIZE = 1 << 20

_MARKER_NAME = "asset.sha256"

_PYTHON_WASM_NAME = "python.wasm"


def _cache_dir() -> Path:
    """Return the cache directory holding the unpacked wasm guest."""
    return Path(user_cache_dir("jforge")) / "python-wasm"


def _download_and_verify(url: str, expected_sha256: str) -> bytes:
    """Download the pinned asset and return its verified raw bytes.

    Raises :class:`PluginExecutionException` when the asset cannot be
    fetched or its SHA-256 does not match the pinned value.
    """
    logger.info("Скачивание окружения python.wasm: {}", url)
    digest = hashlib.sha256()
    chunks: list[bytes] = []
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            while True:
                chunk = response.read(_DOWNLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                digest.update(chunk)
                chunks.append(chunk)
    except (urllib.error.URLError, OSError) as error:
        raise PluginExecutionException(
            f"Не удалось скачать окружение python.wasm с {url}: {error}"
        ) from error
    actual_sha256 = digest.hexdigest()
    if actual_sha256 != expected_sha256:
        raise PluginExecutionException(
            "Хеш скачанного окружения python.wasm не совпадает с ожидаемым: "
            f"получен {actual_sha256}, ожидается {expected_sha256}"
        )
    return b"".join(chunks)


def _unpack(asset_bytes: bytes, cache_dir: Path) -> None:
    """Unpack the verified zip archive into ``cache_dir`` atomically."""
    unpacked = Path(tempfile.mkdtemp(prefix="jforge-python-wasm-"))
    try:
        with zipfile.ZipFile(io.BytesIO(asset_bytes)) as archive:
            archive.extractall(unpacked)
        python_wasm = unpacked / _PYTHON_WASM_NAME
        if not python_wasm.is_file():
            names = sorted(item.name for item in unpacked.iterdir())
            raise PluginExecutionException(
                f"В скачанном окружении python.wasm отсутствует файл "
                f"{_PYTHON_WASM_NAME}: {names}"
            )
        cache_dir.mkdir(parents=True, exist_ok=True)
        _remove_stale(cache_dir)
        for item in unpacked.iterdir():
            # shutil.move also works when the cache lives on another
            # volume than the system temp dir (plain rename would fail).
            shutil.move(str(item), str(cache_dir / item.name))
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)


def _remove_stale(cache_dir: Path) -> None:
    """Drop the previous unpacked asset before replacing it."""
    for item in cache_dir.iterdir():
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink()


def ensure_python_wasm() -> Path:
    """Return the path to the cached ``python.wasm``, preparing it once.

    The pinned archive is downloaded and hash-verified on first use and
    the unpacked tree is reused afterwards. Failures raise
    :class:`PluginExecutionException` with a Russian user-facing
    message.
    """
    cache_dir = _cache_dir()
    python_wasm = cache_dir / _PYTHON_WASM_NAME
    marker = cache_dir / _MARKER_NAME
    marker_matches = marker.is_file() and marker.read_text(
        encoding="utf-8"
    ).strip() == WASM_ASSET_SHA256
    if python_wasm.is_file() and marker_matches:
        return python_wasm
    asset_bytes = _download_and_verify(WASM_ASSET_URL, WASM_ASSET_SHA256)
    try:
        _unpack(asset_bytes, cache_dir)
    except zipfile.BadZipFile as error:
        raise PluginExecutionException(
            f"Скачанное окружение python.wasm повреждено: {error}"
        ) from error
    marker.write_text(WASM_ASSET_SHA256, encoding="utf-8")
    logger.info("Окружение python.wasm подготовлено: {}", python_wasm)
    return python_wasm
