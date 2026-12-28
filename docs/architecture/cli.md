# CLI layer

## Typer app (`main.py`)

A root `typer.Typer(name="jforge")` aggregates command groups:

- `cache` -> `cli/commands/cache.py` (inspect and clean the template cache).
- `create` -> `cli/commands/create.py` (generate a project from a template
  git URL).
- `trust` -> `cli/commands/trust.py` (list and revoke remembered plugin
  trust decisions).

Commands are **thin**: they orchestrate prompts and services and contain no
business logic. Collaborators (config, services, the plugin runner) come
from the composition root `cli/dependencies.py` - see
[service.md](service.md).

## Commands (`cli/commands/`)

Each command module defines its own `app = typer.Typer()` and is attached to the
root app in `main.py`. A command typically:

1. Runs an interactive prompt to collect input (when needed).
2. Calls a service to perform the work.
3. Echoes the result.

Example: `cache list` builds a `CacheManager` from the app data dir
(`build_app_dirs().data_dir`) and echoes one line per cache entry.

### `create`

Resolves the `--template` git URL (`url` or `url#branch`) into a
`GitRepositoryMeta`, collects variable values
(`ask_variables`), resolves `computed` and `maven` variables
(`GenerationService.resolve_values`), runs plugin `compute` /
`before_render` entrypoints via `PluginRunner` (consent-gated), renders,
then runs `after_generate` inside the repository context manager. Flags:
`--template URL[#BRANCH]` (required), `--set KEY=VALUE` (repeatable),
`--trust` / `--no-trust` (one-shot
consent override). Domain failures echo the Russian message and exit 1;
a post-hook failure reports that the project exists but the hook failed
and keeps the generated project. See [plugins.md](plugins.md) for the
plugin security model.

### `cache`

`jforge cache list` shows one line per cache entry: id, origin
(`url#branch`) and size. `jforge cache clean` removes the whole cache
namespace; `jforge cache clean KEY` addresses individual entries - `KEY` is
a cache id (UUID), a bare URL (removes the branchless entry plus every
entry whose marker url equals it), or `url#branch` (removes that one
entry). An unknown key echoes a "not found" message and exits 1.

### `trust`

`jforge trust list` shows remembered per-identity plugin trust entries;
`jforge trust revoke IDENTITY` removes them (exit 1 when nothing is
remembered).

## Prompts (`cli/prompts/`)

Interactive flows are standalone functions built on `questionary`, isolated
from commands:

- `ask_variables` (`cli/prompts/variables/`) collects a value for every
  manifest variable: `--set` presets first, then manifest defaults, then
  interactive prompts typed by the declared `kind` (text, choice,
  multiselect, confirm, int, float, password). Unknown preset keys and
  presets targeting computed or `when`-excluded variables are rejected.
- `ask_consent` (`cli/prompts/trust.py`) asks the plugin trust decision
  (Да (запомнить) / Да (один раз) / Нет).

`questionary`'s `None` (cancel: Esc / Ctrl-C) is converted to
`KeyboardInterrupt` in one place per flow, so commands handle a single
cancellation path.

## Conventions

- User-facing strings (questions, validation errors, hints) are **Russian**.
- Keep I/O and branching logic inside the prompt functions; keep commands
  free of it.
