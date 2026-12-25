# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository.
Read this first, then consult `docs/architecture/` before making changes.

## What is jforge

`jforge` is a command-line tool for bootstrapping new projects from ready-made
templates. A user registers one or more **template repositories** (local folders
or git remotes), then generates a project from a chosen template.

## Tech stack

- **Language:** Python 3.14
- **CLI:** typer (+ rich), interactive prompts via questionary
- **Data models:** pydantic v2, pydantic-settings
- **Git:** pygit2
- **Secrets:** keyring (system credential store)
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
uv run lint-imports            # check architecture contracts only
uv sync                        # install dependencies
```

## Project layout

```
src/jforge/
├── main.py                # typer app, command registration (repo group, create)
├── logger.py              # loguru logger re-export
├── cli/
│   ├── commands/          # typer commands (repo, create)
│   └── prompts/           # questionary prompts; generic Prompt[T] ABC,
│                          #   repository prompts, ask_variables
├── service/               # application services (RepositoryManager, GenerationService)
├── config/                # config managers (LocalConfigManager)
├── repository/template/   # TemplateRepository ABC + provider impls + open_repository factory
├── template/              # ProjectTemplate, manifest loader, jinja2 renderer
├── git/                   # GitClient, CredentialKeyring
├── dto/                   # pydantic data models (config, template manifest)
├── enums/                 # StrEnums (repository type, ...)
└── exceptions/            # domain-grouped exceptions (manifest, prompt, repository, template)
```

See `docs/architecture/overview.md` for responsibilities and dependency rules.

## Core principles

1. **Layered architecture.** Presentation -> service -> repository/template,
   with `dto`, `enums`, `exceptions` as dependency-free foundations. See
   [overview.md](docs/architecture/overview.md).
2. **One template = one repository.** A repository is the unit of templating.
   See [repositories.md](docs/architecture/repositories.md).
3. **Repository is an abstraction.** Providers (local, git) implement one
   contract; new providers can be added without touching consumers.
4. **Metadata vs runtime are separate.** `*Meta` pydantic models describe stored
   config; `*Repository` classes are the runtime objects. See
   [conventions.md](docs/architecture/conventions.md).
5. **DTOs are data-only.** No I/O, no side effects inside `dto/`. Validation via
   pydantic; polymorphism via discriminated unions.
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
- **Commits follow Conventional Commits** (`feat:`, `fix:`, `test:`, `docs:`,
  `chore:`, `refactor:`), matching existing history.
- **Don't commit secrets.** Credentials live only in the system keyring.
