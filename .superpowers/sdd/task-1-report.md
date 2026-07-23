# Task 1: Add keyring dependency

## Status: DONE

## Changes
- Added `keyring>=25.0` to `dependencies` in `pyproject.toml` (alphabetical order, line 12)
- Ran `uv sync` to install keyring and update lockfile

## Verification
- `uv run python -c "import keyring"` — imports successfully
- `uv.lock` contains keyring==25.7.0 with correct hashes

## Commit
- `0abc7d3` — `chore: add keyring dependency` (pyproject.toml + uv.lock)
