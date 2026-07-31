# Architecture Overview

## Layers

```
┌──────────────────────────────────────────────┐
│ cli/        presentation (typer + questionary)│
├──────────────────────────────────────────────┤
│ service/    application logic                 │
├──────────────────────────────────────────────┤
│ repository/  template providers (the unit of  │
│ template/    templating) + template loading   │
├──────────────────────────────────────────────┤
│ config/     persistence of user data          │
│ git/        git ops + credential store        │
├──────────────────────────────────────────────┤
│ dto/   enums/   exceptions/   foundations     │
└──────────────────────────────────────────────┘
```

### Dependency direction

Dependencies flow **downward**. Foundations (`dto`, `enums`, `exceptions`)
depend on nothing domain-specific. Upper layers may depend on lower layers and
on foundations. Foundations must never import from `cli`, `service`,
`repository`, or `template`.

## Module responsibilities

| Package | Responsibility |
|---|---|
| `main.py` | Builds the typer app and registers command groups (`repo`, `init`). |
| `cli/commands/` | Typer command implementations. Thin: orchestrate prompts + services, no business logic. |
| `cli/prompts/` | Interactive `questionary` flows. Generic `Prompt[T]` ABC; one impl per interactive task. |
| `service/` | Application services that coordinate repositories/config. Owns business rules (e.g. `RepositoryManager`: add/remove/lookup, dedup). |
| `config/` | Managers that load/validate/persist user data to the platform data dir. |
| `repository/template/` | `TemplateRepository` ABC + per-provider implementations (`local`, `git`). |
| `template/` | `ProjectTemplate` and manifest loading (`ManifestLoader`). |
| `git/` | `GitClient` (clone/pull/branches via pygit2) and `CredentialKeyring`. |
| `dto/` | Pydantic models only. `dto/config` (repo metadata, local config), `dto/template` (manifest). |
| `enums/` | `StrEnum` types (e.g. `RepositoryTypeEnum`). |
| `exceptions/` | Domain-grouped exception classes. |

## Data flow example: `jforge repo add`

```
repo.add command            (cli/commands/repo.py)
  └─ select_repo()          (cli/prompts/repository/entrypoint.py)
       ├─ select_repository_prompt()   chooses a Prompt class from a registry
       └─ <Prompt>.ask()    collects a *RepositoryMeta DTO
            └─ (git) GitClient / CredentialKeyring   remote probing / auth

RepositoryManager.add(meta) (service/repository_manager.py)
  ├─ exists(meta.identity)  dedup by identity tuple
  └─ LocalConfigManager.save(...)   (config/local_config.py)
       └─ writes <platform data dir>/config.json
```

> Today `repo add` collects the metadata and echoes it; wiring it into
> `RepositoryManager` is pending.

Metadata is persisted as JSON in the OS-specific data dir:

| OS | Path |
|---|---|
| Windows | `%LOCALAPPDATA%/jforge/config.json` |
| Linux | `~/.local/share/jforge/config.json` |
| macOS | `~/Library/Application Support/jforge/config.json` |

## Cross-cutting concerns

- **Logging:** `loguru` via `from jforge.logger import logger`.
- **Validation:** pydantic v2 throughout (`BaseModel`, `TypeAdapter`,
  discriminated `Union`).
- **i18n:** User-facing strings in Russian; code identifiers/comments in
  English.
- **Exceptions:** grouped by domain, each class in its own file.
