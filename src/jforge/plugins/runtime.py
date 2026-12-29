"""wasmtime-backed sandboxed execution engine for template plugins.

Every operation runs in a fresh CPython wasm32-wasi guest (see
:mod:`jforge.plugins.vendor`): the staged worker and the plugin copy are
preopened read-only, the caller-provided scratch directory is the only
read-write preopen, and stdio is wired through host callbacks and a
request file. Wall-clock limits are enforced with wasmtime epoch
interruption (prompt for CPU-bound guests) plus a watchdog thread that
abandons guests still blocked in WASI syscalls after the timeout.
"""

import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from wasmtime import (
    Config,
    Engine,
    ExitTrap,
    Func,
    Linker,
    Module,
    Store,
    Trap,
    TrapCode,
    WasiConfig,
)

from jforge.exceptions.plugins import (
    PluginExecutionException,
    PluginNetworkUnavailableException,
    PluginProtocolException,
    PluginResourceLimitException,
)
from jforge.logger import logger
from jforge.plugins import aot, vendor
from jforge.plugins.protocol import (
    OpRequest,
    OpResponse,
    decode_response,
    encode_request,
)

_WORKER_NAME = "worker.py"

_PYTHON_GUEST_DIR = "/python"

_STAGE_GUEST_DIR = "/jforge"

_SCRATCH_GUEST_DIR = "/scratch"

_EPOCH_TICKS = 1

# Calibrated 2026-12-29 (scripts/probe_wasi.py stage i): a full worker
# roundtrip consumes ~2.94e9 fuel units (measured 2938629545), so the
# budget is startup × 10.
_GUEST_FUEL_BUDGET = 29386295450
# Minimal linear memory that still completes a roundtrip: 50331648 bytes
# (the guest itself declares a 640-page / 40 MiB minimum);
# × 2 headroom for legitimate plugin allocations.
_GUEST_MEMORY_LIMIT = 100663296

_STDIN_NAME = "request.json"

_ERROR_TAIL_SIZE = 500


def _is_epoch_interrupt(error: Exception) -> bool:
    """Check the epoch-deadline trap via the typed wasmtime API.

    ``Trap.trap_code`` returning :class:`TrapCode.INTERRUPT` is
    available on the pinned wasmtime floor (>=51), so no brittle
    message matching is involved.
    """
    return isinstance(error, Trap) and error.trap_code is TrapCode.INTERRUPT


def _is_out_of_fuel(error: Exception) -> bool:
    """Check the fuel-exhaustion trap via the typed wasmtime API.

    Mirrors :func:`_is_epoch_interrupt`: ``Trap.trap_code`` returning
    :class:`TrapCode.OUT_OF_FUEL` is typed on the pinned wasmtime floor
    (>=51), so no brittle message matching is involved.
    """
    return isinstance(error, Trap) and error.trap_code is TrapCode.OUT_OF_FUEL


@dataclass
class _GuestOutcome:
    """Raw result of one guest launch, filled in by the guest thread."""

    stdout: bytes = b""
    stderr: bytes = b""
    error: Exception | None = None
    done: bool = field(default=False)


class PluginRuntime:
    """Runs one plugin operation at a time inside the wasm guest."""

    def __init__(self) -> None:
        """Cache the compiled guest pair for reuse across operations of one run."""
        self._compiled: tuple[tuple[str, int, int], Engine, Module] | None = None

    def run(
        self,
        plugin_path: Path,
        request: OpRequest,
        *,
        scratch: Path,
        allow_network: bool,
        timeout: float = 30.0,
    ) -> OpResponse:
        """Execute ``request`` against ``plugin_path`` in the guest.

        The guest sees only a read-only view of the staged worker and
        plugin copies plus the read-write ``scratch`` preopen. Network
        access is refused before launch: the pinned wasm32-wasi guest
        has no working socket support on wasmtime, so
        ``allow_network=True`` always raises
        :class:`PluginNetworkUnavailableException`.
        """
        if allow_network:
            raise PluginNetworkUnavailableException(
                "Сетевые операции в плагинах недоступны: гостевое окружение "
                + "python.wasm не поддерживает сокеты"
            )
        if plugin_path.name == _WORKER_NAME:
            raise PluginExecutionException(
                f"Файл плагина не может называться '{_WORKER_NAME}': "
                + "это имя зарезервировано для воркера гостя"
            )
        if not plugin_path.is_file():
            raise PluginExecutionException(f"Файл плагина не найден: {plugin_path}")
        if not scratch.is_dir():
            raise PluginExecutionException(f"Каталог scratch плагина не найден: {scratch}")
        python_wasm = vendor.ensure_python_wasm()
        with tempfile.TemporaryDirectory(
            prefix="jforge-plugin-op-", ignore_cleanup_errors=True
        ) as staging:
            staging_path = Path(staging)
            stage_dir = self._stage_operation(staging_path, plugin_path)
            stdin_file = staging_path / _STDIN_NAME
            _ = stdin_file.write_text(encode_request(request), encoding="utf-8")
            outcome = self._execute_guest(
                python_wasm,
                stage_dir=stage_dir,
                plugin_name=plugin_path.name,
                stdin_file=stdin_file,
                scratch=scratch,
                timeout=timeout,
            )
        return self._interpret(outcome, timeout)

    def _stage_operation(self, staging_path: Path, plugin_path: Path) -> Path:
        """Copy the worker and the plugin into a per-op read-only dir."""
        stage_dir = staging_path / "op"
        _ = stage_dir.mkdir()
        _ = shutil.copyfile(plugin_path, stage_dir / plugin_path.name)
        _ = shutil.copyfile(self._worker_path(), stage_dir / _WORKER_NAME)
        return stage_dir

    def _worker_path(self) -> Path:
        return Path(__file__).with_name(_WORKER_NAME)

    def _new_engine(self) -> Engine:
        """Create the engine with epoch interruption and fuel metering on."""
        config = Config()
        config.epoch_interruption = True
        config.consume_fuel = True
        return Engine(config)

    def _engine_and_module(self, python_wasm: Path) -> tuple[Engine, Module]:
        """Return the guest (engine, module) pair, recompiled only when it changes.

        The module is bound to its engine, so the pair is cached together.
        """
        stat = python_wasm.stat()
        key = (str(python_wasm), stat.st_mtime_ns, stat.st_size)
        if self._compiled is not None and self._compiled[0] == key:
            return (self._compiled[1], self._compiled[2])
        engine = self._new_engine()
        module = aot.load_or_compile(engine, python_wasm)
        self._compiled = (key, engine, module)
        return (engine, module)

    def _execute_guest(
        self,
        python_wasm: Path,
        *,
        stage_dir: Path,
        plugin_name: str,
        stdin_file: Path,
        scratch: Path,
        timeout: float,
    ) -> _GuestOutcome:
        """Launch the guest once and return its raw outcome.

        The guest runs on its own daemon thread so a launch still stuck
        in a blocking WASI syscall can be abandoned after ``timeout``
        even though epoch interruption cannot reach it there.
        """
        engine, module = self._engine_and_module(python_wasm)
        linker = Linker(engine)
        linker.define_wasi()
        store = Store(engine)
        store.set_fuel(_GUEST_FUEL_BUDGET)
        store.set_limits(memory_size=_GUEST_MEMORY_LIMIT)

        stdout: bytearray = bytearray()
        stderr: bytearray = bytearray()
        outcome = _GuestOutcome()

        def guest() -> None:
            try:
                instance = linker.instantiate(store, module)
                start = instance.exports(store)["_start"]
                if not isinstance(start, Func):
                    raise TypeError(
                        f"Экспорт '_start' гостя не является функцией: {type(start).__name__}"
                    )
                start(store)
            except Exception as error:  # noqa: BLE001 - reported, not swallowed
                outcome.error = error
            finally:
                outcome.stdout = bytes(stdout)
                outcome.stderr = bytes(stderr)
                outcome.done = True
                store.close()

        wasi = WasiConfig()
        wasi.argv = [
            "python",
            f"{_STAGE_GUEST_DIR}/{_WORKER_NAME}",
            f"{_STAGE_GUEST_DIR}/{plugin_name}",
            _SCRATCH_GUEST_DIR,
        ]
        wasi.env = [["PYTHONHOME", _PYTHON_GUEST_DIR]]
        wasi.stdin_file = str(stdin_file)
        wasi.stdout_custom = stdout.extend
        wasi.stderr_custom = stderr.extend
        wasi.preopen_dir(str(python_wasm.parent), _PYTHON_GUEST_DIR, fs_mutable=False)
        wasi.preopen_dir(str(stage_dir), _STAGE_GUEST_DIR, fs_mutable=False)
        wasi.preopen_dir(str(scratch), _SCRATCH_GUEST_DIR, fs_mutable=True)
        store.set_wasi(wasi)
        store.set_epoch_deadline(_EPOCH_TICKS)

        logger.debug("Запуск гостя плагина: {}", plugin_name)
        timer = threading.Timer(timeout, engine.increment_epoch)
        timer.daemon = True
        timer.start()
        thread = threading.Thread(target=guest, daemon=True)
        thread.start()
        try:
            thread.join(timeout)
        finally:
            timer.cancel()
        if not outcome.done:
            raise PluginExecutionException(f"Плагин не завершился за {timeout} сек. и был прерван")
        return outcome

    def _interpret(self, outcome: _GuestOutcome, timeout: float) -> OpResponse:
        """Classify the guest outcome and decode the worker response."""
        error = outcome.error
        if isinstance(error, ExitTrap):
            line = self._response_line(outcome.stdout)
            if line is None:
                raise PluginExecutionException(
                    f"Гость плагина завершился с кодом {error.code}, "
                    + f"не вернув ответ воркера: {self._stderr_tail(outcome.stderr)}"
                ) from error
            # The worker still answers {"ok": false, ...} on plugin
            # failures, so the response stays authoritative.
            return decode_response(line)
        if error is not None and _is_out_of_fuel(error):
            raise PluginResourceLimitException(
                "Плагин превысил квоту процессорного времени и был остановлен"
            ) from error
        if error is not None and _is_epoch_interrupt(error):
            raise PluginExecutionException(
                f"Плагин не завершился за {timeout} сек. и был прерван"
            ) from error
        if error is not None:
            raise PluginExecutionException(
                f"Гость плагина аварийно завершился: {self._stderr_tail(outcome.stderr) or error}"
            ) from error
        line = self._response_line(outcome.stdout)
        if line is None:
            raise PluginProtocolException("Плагин не вернул ответ воркера")
        return decode_response(line)

    def _response_line(self, stdout: bytes) -> str | None:
        """Return the last non-empty stdout line, if any."""
        text = stdout.decode("utf-8", errors="replace")
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            return None
        return lines[-1]

    def _stderr_tail(self, stderr: bytes) -> str:
        text = stderr.decode("utf-8", errors="replace").strip()
        if not text:
            return ""
        return text[-_ERROR_TAIL_SIZE:]
