# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository.
Read this first, then consult `docs/architecture/` before making changes.

## What is jforge

`jforge` is a command-line tool for bootstrapping new projects from ready-made
templates. A template source is a **git URL** (`url#branch` pins a branch);
`jforge create --template <git-url>` clones it into a local cache and
generates a project from it.

## Tech stack

- **Language:** Python 3.14
- **CLI:** typer (+ rich), interactive prompts via questionary
- **Data models:** pydantic v2, pydantic-settings
- **Git:** the user's system `git` CLI (invoked via `subprocess`; authentication
  is delegated to the user's git - credential helpers, ssh-agent, `.ssh/config`)
- **Secrets:** none - jforge stores no credentials
- **Paths:** platformdirs (OS-correct data dirs)
- **Logging:** loguru
- **Templating:** jinja2
- **Config parsing:** pyyaml
- **Packaging:** uv (uv_build backend)
- **Tests:** pytest

## Common commands

```bash
uv run jforge                  # run the CLI
uv run python -m jforge.main   # run via module entry point
uvx --from . jforge            # run without installing into the project environment
uv run pytest                  # run tests, incl. import-linter architecture contracts
uv run pytest --cov            # same, with a coverage report (opt-in)
uv run lint-imports            # check architecture contracts only
uv run ruff check .            # lint (append --fix for autofixes)
uv run ruff format .           # formatting (single command, no config file)
uv run basedpyright            # type checker #1 (CLI gate: 0 errors)
uv run ty check                # type checker #2 (second opinion)
uv run pre-commit run --all-files  # run every quality gate at once
uv sync                        # install dependencies
```

## Project layout

```
src/jforge/
├── main.py                # typer app, command registration (cache, trust groups; create)
├── logger.py              # loguru logger re-export
├── cli/
│   ├── commands/          # typer commands (create, cache, trust)
│   └── prompts/           # questionary prompts: ask_variables, ask_consent
├── service/               # application services (GenerationService, CacheManager
│                          #   + split_url_branch / git_cache_id helpers)
├── config/                # AppDirs (platform data dir), TrustManager (trust.json)
├── repository/template/   # TemplateRepository ABC + git provider + open_repository factory
├── template/              # ProjectTemplate, manifest loader, jinja2 renderer
├── git/                   # GitClient (system git CLI via subprocess)
├── dto/                   # pydantic data models (config: git repo meta, trust; template manifest)
├── enums/                 # StrEnums (repository type, ...)
└── exceptions/            # domain-grouped exceptions (manifest, prompt, plugins, repository, template)
```

See `docs/architecture/overview.md` for responsibilities and dependency rules.

## Core principles

1. **Layered architecture.** Presentation -> service -> repository/template,
   with `dto`, `enums`, `exceptions` as dependency-free foundations. See
   [overview.md](docs/architecture/overview.md).
2. **One template = one repository.** A repository is the unit of templating.
   See [repositories.md](docs/architecture/repositories.md).
3. **Repository is an abstraction.** A single git provider implements the
   `TemplateRepository` contract; new providers can be added without touching
   consumers.
4. **Metadata vs runtime are separate.** `*Meta` pydantic models describe stored
   config; `*Repository` classes are the runtime objects. See
   [conventions.md](docs/architecture/conventions.md).
5. **DTOs are data-only.** No I/O, no side effects inside `dto/`. Validation via
   pydantic; constrained values via `Literal`/enum fields.
6. **Resource lifecycle uses context managers.** `TemplateRepository` yields a
   `ProjectTemplate` through `__enter__` / `__exit__`.

## Working agreements

- **Read before editing.** Open the relevant `docs/architecture/*.md` before
  changing a subsystem; follow existing patterns rather than inventing new ones.
- **User-facing strings are in Russian.** Prompts, validation messages, and
  exception messages shown to users are Russian. Identifiers and code comments
  are English.
- **DTOs stay pure.** Keep I/O out of `dto/`. Put behavior in services or the
  runtime classes.
- **Exceptions are domain-grouped** under `exceptions/<domain>/`, each class in
  its own file and re-exported from `__init__.py`. Re-raise low-level errors
  with `from`.
- **Tests mirror `src/`.** Unit tests under `tests/` replicate the package
  structure; run `uv run pytest` before considering work done. The suite
  includes the architecture contract check (tests/test_architecture/).
- **Lint configs are split by tool.** Ruff settings live in `pyproject.toml`
  (`[tool.ruff]`); ty settings live in `pyproject.toml` (`[tool.ty.src]`);
  basedpyright settings live ONLY in `pyrightconfig.json` — it is the single
  source for both the editor plugin and the CLI; never duplicate them into
  `pyproject.toml`. The basedpyright CLI gate falls on 0 errors
  (`failOnWarnings: false`); the editing discipline is stricter: files you
  touch should end at 0 errors AND 0 warnings. Tests run under the strict
  rule list of the `tests` execution environment. All gates run as local
  pre-commit hooks (`.pre-commit-config.yaml`).
- **Commits follow Conventional Commits** (`feat:`, `fix:`, `test:`, `docs:`,
  `chore:`, `refactor:`), matching existing history.
- **Don't commit secrets.** jforge never stores credentials; authentication is
  delegated to the user's system git (credential helpers, ssh-agent,
  `.ssh/config`).
