"""Self-contained plugin worker: run one plugin operation in a guest process.

This script is staged next to the plugin file inside a sandboxed guest
directory, so it must stay a single stdlib-only file with no jforge
imports. The wire format mirrors the host-side models in
``jforge.plugins.protocol`` by hand (``PROTOCOL_VERSION`` included).

Contract:

- Usage: ``python worker.py <plugin_path> <scratch_dir>``.
- Reads exactly one JSON request object from stdin with the fields
  ``protocol_version``, ``op``, ``name`` and ``payload``.
- Imports the plugin file via ``importlib.util.spec_from_file_location``
  and dispatches ``op`` to its entrypoint: ``compute(values, scratch)``
  and ``before_render(values, scratch)`` return ``dict[str, str]``
  (``values`` is the request payload), ``after_generate(dest, values,
  scratch)`` returns ``None`` with ``dest`` taken from ``payload["dest"]``.
- Writes exactly one JSON line to stdout:
  ``{"ok": true, "result": {...}}`` or ``{"ok": false, "error": "..."}``.
  Tracebacks go to stderr only.
- Exit code is 0 for a successfully executed operation and for plugin
  file/runtime failures, including a plugin calling ``sys.exit()`` —
  a bare ``sys.exit()`` is reported as code 0 — and any other
  ``BaseException`` (they all still answer ``{"ok": false, ...}``);
  protocol failures (bad argv, bad stdin JSON, unknown op, wrong
  protocol version, missing/uncallable entrypoint, wrong arity) exit
  non-zero.
"""

import importlib.util
import inspect
import io
import json
import sys
import traceback
from pathlib import Path
from typing import Mapping, NoReturn, TypeIs, cast

PROTOCOL_VERSION = 1

_ALLOWED_OPS: frozenset[str] = frozenset({"compute", "before_render", "after_generate"})

_MODULE_NAME = "jforge_guest_plugin"


def _exit_code_text(code: object) -> str:
    """Render a ``SystemExit`` code for messages; a bare exit means 0."""
    return "0" if code is None else str(code)


def _is_string_map(value: object) -> TypeIs[dict[str, str]]:
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    )


def _emit(response: dict[str, object]) -> None:
    """Write the single response line to stdout."""
    sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _fail(message: str, *, protocol_failure: bool) -> NoReturn:
    """Emit an ``ok: false`` response; protocol failures exit non-zero."""
    _emit({"ok": False, "error": message})
    raise SystemExit(1 if protocol_failure else 0)


def _parse_argv(argv: list[str]) -> tuple[Path, Path]:
    if len(argv) != 2:
        _fail(
            "Использование: python worker.py <plugin_path> <scratch_dir>",
            protocol_failure=True,
        )
    return Path(argv[0]), Path(argv[1])


def _read_request() -> dict[str, object]:
    raw = sys.stdin.read()
    try:
        request = json.loads(raw)
    except json.JSONDecodeError as error:
        _fail(f"Некорректный JSON запроса: {error}", protocol_failure=True)
    if not isinstance(request, dict):
        _fail("Запрос должен быть JSON-объектом", protocol_failure=True)
    return request


def _validate_request(
    request: dict[str, object],
) -> tuple[str, Mapping[str, str | list[str]]]:
    version = request.get("protocol_version")
    if not isinstance(version, int) or isinstance(version, bool) or version != PROTOCOL_VERSION:
        _fail(
            f"Неподдерживаемая версия протокола плагина: {version!r}, ожидается {PROTOCOL_VERSION}",
            protocol_failure=True,
        )
    op = request.get("op")
    if not isinstance(op, str) or op not in _ALLOWED_OPS:
        _fail(f"Неизвестная операция плагина: {op!r}", protocol_failure=True)
    name = request.get("name")
    if not isinstance(name, str) or not name:
        _fail("Поле name должно быть непустой строкой", protocol_failure=True)
    payload = request.get("payload")
    if not _is_string_map(payload):
        _fail("Поле payload должно быть словарём строк", protocol_failure=True)
    return op, payload


def _load_entrypoint(plugin_path: Path, op: str):
    """Import the plugin file and return the entrypoint function for ``op``.

    A missing file or an import-time error is a plugin file failure: it is
    reported as ``ok: false`` but keeps the exit code at 0.
    """
    if not plugin_path.is_file():
        _fail(f"Файл плагина не найден: {plugin_path}", protocol_failure=False)
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, plugin_path)
    if spec is None or spec.loader is None:
        _fail(f"Не удалось загрузить плагин: {plugin_path}", protocol_failure=False)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except SystemExit as error:
        _fail(
            f"Плагин прервал импорт через sys.exit(): код {_exit_code_text(error.code)}",
            protocol_failure=False,
        )
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        _fail(f"Ошибка импорта плагина: {error}", protocol_failure=False)
    except BaseException as error:
        traceback.print_exc(file=sys.stderr)
        _fail(
            f"Аварийное прерывание при импорте плагина: {type(error).__name__}: {error}",
            protocol_failure=False,
        )
    entrypoint = getattr(module, op, None)
    if entrypoint is None:
        _fail(
            f"В плагине отсутствует функция точки входа '{op}'",
            protocol_failure=True,
        )
    if not callable(entrypoint):
        _fail(
            f"Точка входа '{op}' в плагине не является вызываемой",
            protocol_failure=True,
        )
    return entrypoint


def _check_arity(entrypoint, op: str, args: tuple[object, ...]) -> None:
    """Reject entrypoints whose signature cannot accept the protocol args."""
    try:
        signature = inspect.signature(entrypoint)
    except (TypeError, ValueError) as error:
        _fail(
            f"Не удалось определить сигнатуру точки входа '{op}': {error}",
            protocol_failure=True,
        )
    try:
        signature.bind(*args)
    except TypeError as error:
        _fail(f"Неверная сигнатура точки входа '{op}': {error}", protocol_failure=True)


def _run_op(op: str, entrypoint, payload: Mapping[str, str | list[str]], scratch_dir: Path) -> None:
    if op == "after_generate":
        dest = payload.get("dest")
        if dest is None:
            _fail(
                "В payload отсутствует ключ 'dest' для операции after_generate",
                protocol_failure=True,
            )
        args = (dest, payload, scratch_dir)
    else:
        args = (payload, scratch_dir)
    _check_arity(entrypoint, op, args)
    try:
        result = entrypoint(*args)
    except SystemExit as error:
        _fail(
            f"Плагин прервал выполнение через sys.exit() ({op}): код {_exit_code_text(error.code)}",
            protocol_failure=False,
        )
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        _fail(f"Ошибка выполнения плагина ({op}): {error}", protocol_failure=False)
    except BaseException as error:
        traceback.print_exc(file=sys.stderr)
        _fail(
            f"Плагин аварийно прервал выполнение ({op}): {type(error).__name__}: {error}",
            protocol_failure=False,
        )
    if op == "after_generate":
        _emit({"ok": True})
        return
    if not _is_string_map(result):
        _fail(
            f"Точка входа '{op}' вернула результат, не являющийся словарём строк",
            protocol_failure=False,
        )
    _emit({"ok": True, "result": result})


def main() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        # CPython exposes TextIOWrapper instances here; reconfigure is missing
        # from the TextIO protocol stubs.
        cast(io.TextIOWrapper, stream).reconfigure(encoding="utf-8")
    plugin_path, scratch_dir = _parse_argv(sys.argv[1:])
    request = _read_request()
    op, payload = _validate_request(request)
    entrypoint = _load_entrypoint(plugin_path, op)
    _run_op(op, entrypoint, payload, scratch_dir)


if __name__ == "__main__":
    main()
