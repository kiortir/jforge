import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import jforge.plugins

WORKER_PATH = Path(jforge.plugins.__file__).parent / "worker.py"


def _run_worker(
    tmp_path: Path, plugin_source: str, request: dict[str, object]
) -> subprocess.CompletedProcess[str]:
    plugin_path = tmp_path / "plugin.py"
    plugin_path.write_text(plugin_source, encoding="utf-8")
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    return subprocess.run(
        [sys.executable, str(WORKER_PATH), str(plugin_path), str(scratch_dir)],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _parse_response(process: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    lines = process.stdout.splitlines()
    assert len(lines) == 1, f"expected one stdout line, got: {process.stdout!r}"
    return json.loads(lines[0])


def test_worker_compute_returns_values(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "\n".join(
            [
                "def compute(values, scratch):",
                "    (scratch / 'seen.txt').write_text(values['greeting'], encoding='utf-8')",
                "    return {'greeting': values['greeting'].upper()}",
            ]
        ),
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"greeting": "hello"},
        },
    )

    assert process.returncode == 0, process.stderr
    response = _parse_response(process)
    assert response == {"ok": True, "result": {"greeting": "HELLO"}}
    assert (tmp_path / "scratch" / "seen.txt").read_text(encoding="utf-8") == "hello"
    assert "Traceback" not in process.stderr


def test_worker_plugin_error_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "\n".join(
            [
                "def compute(values, scratch):",
                "    raise ValueError('взрыв')",
            ]
        ),
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"greeting": "hello"},
        },
    )

    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "взрыв" in response["error"]
    assert "Traceback" in process.stderr


def test_worker_missing_entrypoint_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "def other(values):\n    return values\n",
        {
            "protocol_version": 1,
            "op": "before_render",
            "name": "vars",
            "payload": {"a": "1"},
        },
    )

    assert process.returncode != 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "before_render" in response["error"]


def test_plugin_system_exit_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "\n".join(
            [
                "import sys",
                "",
                "",
                "def compute(values, scratch):",
                "    sys.exit(3)",
            ]
        ),
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"greeting": "hello"},
        },
    )

    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "sys.exit" in response["error"]
    assert "3" in response["error"]


def test_plugin_import_system_exit_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "import sys\n\nsys.exit(2)\n\n\ndef compute(values, scratch):\n    return {}\n",
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"a": "1"},
        },
    )

    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "sys.exit" in response["error"]
    assert "2" in response["error"]


def test_plugin_bare_system_exit_reports_code_zero(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "\n".join(
            [
                "import sys",
                "",
                "",
                "def compute(values, scratch):",
                "    sys.exit()",
            ]
        ),
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"greeting": "hello"},
        },
    )

    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "sys.exit" in response["error"]
    # A bare sys.exit() means a clean exit; rendering the code as None is a leak.
    assert "код 0" in response["error"]
    assert "None" not in response["error"]


def test_plugin_import_bare_system_exit_reports_code_zero(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "import sys\n\nsys.exit()\n\n\ndef compute(values, scratch):\n    return {}\n",
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"a": "1"},
        },
    )

    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "sys.exit" in response["error"]
    assert "код 0" in response["error"]
    assert "None" not in response["error"]


def test_plugin_base_exception_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "\n".join(
            [
                "def compute(values, scratch):",
                "    raise KeyboardInterrupt",
            ]
        ),
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"greeting": "hello"},
        },
    )

    # The worker must still answer exactly one ok:false line instead of
    # dying silently on a non-SystemExit BaseException.
    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "варийн" in response["error"]
    assert "KeyboardInterrupt" in response["error"]
    assert "Traceback" in process.stderr


def test_plugin_import_base_exception_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "raise KeyboardInterrupt\n\n\ndef compute(values, scratch):\n    return {}\n",
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"a": "1"},
        },
    )

    assert process.returncode == 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "варийн" in response["error"]
    assert "KeyboardInterrupt" in response["error"]
    assert "Traceback" in process.stderr


def test_worker_wrong_arity_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "def compute(values):\n    return values\n",
        {
            "protocol_version": 1,
            "op": "compute",
            "name": "vars",
            "payload": {"a": "1"},
        },
    )

    assert process.returncode != 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "compute" in response["error"]


def test_worker_after_generate_receives_dest(tmp_path: Path) -> None:
    dest = tmp_path / "out.txt"
    process = _run_worker(
        tmp_path,
        "\n".join(
            [
                "from pathlib import Path",
                "",
                "",
                "def after_generate(dest, values, scratch):",
                "    Path(dest).write_text(values['marker'], encoding='utf-8')",
            ]
        ),
        {
            "protocol_version": 1,
            "op": "after_generate",
            "name": "vars",
            "payload": {"dest": str(dest), "marker": "done"},
        },
    )

    assert process.returncode == 0, process.stderr
    response = _parse_response(process)
    assert response == {"ok": True}
    assert dest.read_text(encoding="utf-8") == "done"


def test_worker_version_mismatch_reports_ok_false(tmp_path: Path) -> None:
    process = _run_worker(
        tmp_path,
        "def compute(values, scratch):\n    return {}\n",
        {
            "protocol_version": 99,
            "op": "compute",
            "name": "vars",
            "payload": {"a": "1"},
        },
    )

    assert process.returncode != 0
    response = _parse_response(process)
    assert response["ok"] is False
    assert "99" in response["error"]
