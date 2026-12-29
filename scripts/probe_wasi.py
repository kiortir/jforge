"""Throwaway probe spike for Task 8 (WASI runtime), kept for reference.

Stages:
  A. download + unpack the pinned periareon python.wasm asset (vendor.py)
  B. bare guest start: argv/env semantics, sys.path, stdlib discovery
  C. hello worker on the stdout "pipe" (stdout_custom) via stdin_file
  D. socket support inside the wasip1 guest
  E. epoch-interruption timeout while the guest sleeps
  F. guest exit code semantics (sys.exit(3))
  G. preopen permission enforcement (read-only vs read-write)
  I. fuel/memory calibration for guest quotas (opt-in, ~13 guests)

Run with:  uv run python scripts/probe_wasi.py [stage ...]
"""

import tempfile
import threading
import time
from pathlib import Path

from wasmtime import Config, Engine, Linker, Module, Store, WasiConfig

from jforge.plugins import vendor

PYTHON_GUEST_DIR = "/python"
RO_DIR = "/jforge"
RW_DIR = "/scratch"


def new_engine(*, consume_fuel: bool = False) -> Engine:
    config = Config()
    config.epoch_interruption = True
    if consume_fuel:
        config.consume_fuel = True
    return Engine(config)


def _arm_timeout(
    engine: Engine,
    store: Store,
    epoch_deadline: int | None,
    increment_after: float | None,
) -> threading.Timer | None:
    """Arm the store deadline and the epoch increment timer; return the timer."""
    timer = None
    if epoch_deadline is None:
        # With epoch_interruption enabled every store must carry an
        # explicit deadline: the default traps immediately.
        store.set_epoch_deadline(10**18)
    else:
        store.set_epoch_deadline(epoch_deadline)
    if increment_after is not None:
        timer = threading.Timer(increment_after, engine.increment_epoch)
        timer.daemon = True
        timer.start()
    return timer


def run_guest(
    engine: Engine,
    python_wasm: Path,
    *,
    argv: list[str],
    stdin_file: str | None = None,
    env: list[tuple[str, str]] | None = None,
    preopens: list[tuple[str, str, bool]] | None = None,
    epoch_deadline: int | None = None,
    increment_after: float | None = None,
    fuel: int | None = None,
    memory_size: int | None = None,
    stats: dict[str, int] | None = None,
) -> tuple[int, bytes, bytes, Exception | None]:
    """Instantiate and run the guest once; return (ms, stdout, stderr, error)."""
    linker = Linker(engine)
    linker.define_wasi()
    store = Store(engine)
    if fuel is not None:
        store.set_fuel(fuel)
    if memory_size is not None:
        store.set_limits(memory_size=memory_size)
    module = Module.from_file(engine, str(python_wasm))

    stdout: bytearray = bytearray()
    stderr: bytearray = bytearray()

    wasi = WasiConfig()
    wasi.argv = argv
    if env:
        wasi.env = env
    if stdin_file is not None:
        wasi.stdin_file = stdin_file
    wasi.stdout_custom = stdout.extend
    wasi.stderr_custom = stderr.extend
    for host_path, guest_path, mutable in preopens or []:
        wasi.preopen_dir(str(host_path), guest_path, fs_mutable=mutable)
    store.set_wasi(wasi)

    timer = _arm_timeout(engine, store, epoch_deadline, increment_after)

    started = time.perf_counter()
    error = None
    try:
        instance = linker.instantiate(store, module)
        start = instance.exports(store)["_start"]
        start(store)
    except Exception as exc:  # noqa: BLE001 - probe wants the raw type/message
        error = exc
    finally:
        if timer is not None:
            timer.cancel()
        if stats is not None:
            stats["fuel_left"] = store.get_fuel()
        # Release preopened host directory handles (they block temp-dir
        # cleanup on Windows while the store stays alive).
        store.close()
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return elapsed_ms, bytes(stdout), bytes(stderr), error


def report(title: str, *, ms: int, stdout: bytes, stderr: bytes, error) -> None:
    print(f"=== {title} ===")
    print(f"  elapsed: {ms} ms")
    print(f"  error: {type(error).__name__ if error else None}: {error}")
    if stdout:
        print(f"  stdout: {stdout[:600]!r}")
    if stderr:
        print(f"  stderr: {stderr[:600]!r}")
    print()


def stage_a() -> Path:
    started = time.perf_counter()
    python_wasm = vendor.ensure_python_wasm()
    ms = int((time.perf_counter() - started) * 1000)
    layout = sorted(p.name for p in python_wasm.parent.iterdir())
    lib = python_wasm.parent / "lib"
    lib_layout = sorted(p.name for p in lib.iterdir()) if lib.is_dir() else None
    lib_sub = sorted(p.name for p in (lib / "python3.14").iterdir())[:15] if lib_layout else None
    print("=== A. asset ===")
    print(f"  ensure_python_wasm: {ms} ms -> {python_wasm}")
    print(f"  layout: {layout}; lib: {lib_layout}; lib/python3.14[:15]: {lib_sub}")
    print()
    return python_wasm


def stage_b(engine: Engine, python_wasm: Path) -> None:
    with tempfile.TemporaryDirectory():
        python_dir = python_wasm.parent
        # B1: no PYTHONHOME - observe the default sys.path handling.
        ms, out, err, err_exc = run_guest(
            engine,
            python_wasm,
            argv=["python.wasm", "-c", "import sys; print(sys.version); print(sys.path)"],
            preopens=[(python_dir, PYTHON_GUEST_DIR, False)],
        )
        report("B1 guest start (no PYTHONHOME)", ms=ms, stdout=out, stderr=err, error=err_exc)
        # B2: PYTHONHOME=/python
        ms, out, err, err_exc = run_guest(
            engine,
            python_wasm,
            argv=["python.wasm", "-c", "import sys; print(sys.version); print(sys.path)"],
            env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
            preopens=[(python_dir, PYTHON_GUEST_DIR, False)],
        )
        report("B2 guest start (PYTHONHOME=/python)", ms=ms, stdout=out, stderr=err, error=err_exc)


def stage_c(engine: Engine, python_wasm: Path) -> None:
    import json

    from jforge.plugins import worker as worker_module  # noqa: F401 - path via package

    worker_src = (Path(worker_module.__file__)).read_text(encoding="utf-8")
    plugin_src = "def compute(values, scratch):\n    return {'x': '1'}\n"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        op_dir = tmp_path / "op"
        op_dir.mkdir()
        (op_dir / "worker.py").write_text(worker_src, encoding="utf-8")
        (op_dir / "plugin.py").write_text(plugin_src, encoding="utf-8")
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        stdin_path = tmp_path / "request.json"
        stdin_path.write_text(
            json.dumps(
                {
                    "protocol_version": 1,
                    "op": "compute",
                    "name": "vars",
                    "payload": {"a": "1"},
                }
            ),
            encoding="utf-8",
        )
        ms, out, err, err_exc = run_guest(
            engine,
            python_wasm,
            # CPython treats argv[0] as the program name and argv[1] as
            # the script; remaining entries become sys.argv[1:].
            argv=["python", f"{RO_DIR}/worker.py", f"{RO_DIR}/plugin.py", RW_DIR],
            stdin_file=str(stdin_path),
            env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
            preopens=[
                (python_wasm.parent, PYTHON_GUEST_DIR, False),
                (op_dir, RO_DIR, False),
                (scratch, RW_DIR, True),
            ],
        )
        report("C worker roundtrip", ms=ms, stdout=out, stderr=err, error=err_exc)


def stage_d(engine: Engine, python_wasm: Path) -> None:
    code = (
        "import socket\n"
        "try:\n"
        "    s = socket.socket()\n"
        "    print('SOCKET-OK', s)\n"
        "except Exception as e:\n"
        "    print('SOCKET-FAIL', type(e).__name__, e)\n"
    )
    ms, out, err, err_exc = run_guest(
        engine,
        python_wasm,
        argv=["python.wasm", "-c", code],
        env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
        preopens=[(python_wasm.parent, PYTHON_GUEST_DIR, False)],
    )
    report("D socket support", ms=ms, stdout=out, stderr=err, error=err_exc)


def stage_e(engine: Engine, python_wasm: Path) -> None:
    ms, out, err, err_exc = run_guest(
        engine,
        python_wasm,
        argv=["python.wasm", "-c", "import time; time.sleep(30); print('done')"],
        env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
        preopens=[(python_wasm.parent, PYTHON_GUEST_DIR, False)],
        epoch_deadline=1,
        increment_after=2.0,
    )
    report(
        "E epoch timeout (sleep 30, increment after 2s)",
        ms=ms,
        stdout=out,
        stderr=err,
        error=err_exc,
    )


def stage_f(engine: Engine, python_wasm: Path) -> None:
    ms, out, err, err_exc = run_guest(
        engine,
        python_wasm,
        argv=["python.wasm", "-c", "import sys; sys.exit(3)"],
        env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
        preopens=[(python_wasm.parent, PYTHON_GUEST_DIR, False)],
    )
    report("F exit code 3", ms=ms, stdout=out, stderr=err, error=err_exc)


def stage_g(engine: Engine, python_wasm: Path) -> None:
    code = (
        "from pathlib import Path\n"
        "try:\n"
        "    Path('/jforge/blocked.txt').write_text('nope')\n"
        "    print('RO-WRITE-OK')\n"
        "except Exception as e:\n"
        "    print('RO-WRITE-FAIL', type(e).__name__, e)\n"
        "Path('/scratch/allowed.txt').write_text('yes')\n"
        "print('RW-WRITE-OK')\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        op_dir = tmp_path / "op"
        op_dir.mkdir()
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        ms, out, err, err_exc = run_guest(
            engine,
            python_wasm,
            argv=["python.wasm", "-c", code],
            env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
            preopens=[
                (python_wasm.parent, PYTHON_GUEST_DIR, False),
                (op_dir, RO_DIR, False),
                (scratch, RW_DIR, True),
            ],
        )
        report("G preopen permissions", ms=ms, stdout=out, stderr=err, error=err_exc)
        print(f"  host scratch contents: {sorted(p.name for p in scratch.iterdir())}")
        print(f"  host op dir contents: {sorted(p.name for p in op_dir.iterdir())}")
        print()


def stage_h(engine: Engine, python_wasm: Path) -> None:
    ms, out, err, err_exc = run_guest(
        engine,
        python_wasm,
        argv=["python", "-c", "x = 0\nwhile True:\n    x += 1\n"],
        env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
        preopens=[(python_wasm.parent, PYTHON_GUEST_DIR, False)],
        epoch_deadline=1,
        increment_after=2.0,
    )
    report(
        "H epoch timeout (cpu loop, increment after 2s)",
        ms=ms,
        stdout=out,
        stderr=err,
        error=err_exc,
    )


def stage_i(engine: Engine, python_wasm: Path) -> None:
    """Calibrate guest fuel consumption and minimal working memory.

    The engine must be fuel-capable (``new_engine(consume_fuel=True)``):
    ``store.set_fuel`` errors on an epoch-only engine, and stages B-H must
    not share it because a fuel store starts at zero.
    """
    import json

    from jforge.plugins import worker as worker_module  # noqa: F401 - path via package

    worker_src = (Path(worker_module.__file__)).read_text(encoding="utf-8")
    plugin_src = "def compute(values, scratch):\n    return {'x': '1'}\n"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        op_dir = tmp_path / "op"
        op_dir.mkdir()
        (op_dir / "worker.py").write_text(worker_src, encoding="utf-8")
        (op_dir / "plugin.py").write_text(plugin_src, encoding="utf-8")
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        stdin_path = tmp_path / "request.json"
        stdin_path.write_text(
            json.dumps(
                {
                    "protocol_version": 1,
                    "op": "compute",
                    "name": "vars",
                    "payload": {"a": "1"},
                }
            ),
            encoding="utf-8",
        )

        def roundtrip(**kwargs: object) -> tuple[int, bytes, bytes, Exception | None]:
            return run_guest(
                engine,
                python_wasm,
                argv=["python", f"{RO_DIR}/worker.py", f"{RO_DIR}/plugin.py", RW_DIR],
                stdin_file=str(stdin_path),
                env=[["PYTHONHOME", PYTHON_GUEST_DIR]],
                preopens=[
                    (python_wasm.parent, PYTHON_GUEST_DIR, False),
                    (op_dir, RO_DIR, False),
                    (scratch, RW_DIR, True),
                ],
                **kwargs,
            )

        budget = 10**12
        stats: dict[str, int] = {}
        consumed: list[int] = []
        for _ in range(3):
            _, out, err, error = roundtrip(fuel=budget, epoch_deadline=10**18, stats=stats)
            if error is not None:
                print(f"  fuel run failed: {error}; stderr: {err[:300]!r}")
                continue
            if b'"ok": true' not in out:
                print(f"  fuel run not ok: {out[:300]!r}")
                continue
            consumed.append(budget - stats["fuel_left"])
        fuel_max = max(consumed) if consumed else -1

        minimal: int | None = None
        for size in [
            2**30,
            2**29,
            2**28,
            2**27,
            96 * 2**20,
            64 * 2**20,
            48 * 2**20,
            32 * 2**20,
            24 * 2**20,
            16 * 2**20,
        ]:
            _, out, err, error = roundtrip(memory_size=size, epoch_deadline=10**18, fuel=budget)
            if error is None and b'"ok": true' in out:
                # Descending ladder: remember each success; the smallest
                # success before the first failure is the minimal size.
                minimal = size
                continue
            print(f"  memory {size} failed: error={error}; out={out[:200]!r}")
            break

        print("=== I. calibration ===")
        print(f"  fuel_max: {fuel_max}")
        print(f"  minimal memory: {minimal}")
        if fuel_max > 0 and minimal is not None:
            print(f"  recommended _GUEST_FUEL_BUDGET: {fuel_max * 10}")
            print(f"  recommended _GUEST_MEMORY_LIMIT: {minimal * 2}")
        print()


def main() -> None:
    import sys

    stages = sys.argv[1:] or ["a", "b", "c", "d", "e", "f", "g"]
    python_wasm = stage_a() if "a" in stages else vendor.ensure_python_wasm()
    engine = new_engine()
    if "b" in stages:
        stage_b(engine, python_wasm)
    if "c" in stages:
        stage_c(engine, python_wasm)
    if "d" in stages:
        stage_d(engine, python_wasm)
    if "e" in stages:
        stage_e(engine, python_wasm)
    if "f" in stages:
        stage_f(engine, python_wasm)
    if "g" in stages:
        stage_g(engine, python_wasm)
    if "h" in stages:
        stage_h(engine, python_wasm)
    if "i" in stages:
        # Opt-in only: launches ~13 guests (~a minute). Fuel-capable engine,
        # because set_fuel errors on an epoch-only one.
        stage_i(new_engine(consume_fuel=True), python_wasm)


if __name__ == "__main__":
    main()
