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
| `main.py` | Builds the typer app and registers commands: the `repo` group and `create`. |
| `cli/commands/` | Typer command implementations (`repo add`, `create`). Thin: orchestrate prompts + services, no business logic. |
| `cli/prompts/` | Interactive `questionary` flows. Generic `Prompt[T]` ABC; one impl per interactive task. Also `ask_variables` - collects template variable values from `--set` presets, defaults, and interactive prompts. |
| `service/` | Application services that coordinate repositories/config. Owns business rules: `RepositoryManager` (add/remove/lookup, dedup) and `GenerationService` (template source resolution, variable specs, rendering hand-off). |
| `config/` | Managers that load/validate/persist user data to the platform data dir. |
| `repository/template/` | `TemplateRepository` ABC + per-provider implementations (`local`, `git`) + the `open_repository` factory that maps a `RepositoryMeta` to its provider. |
| `template/` | `ProjectTemplate`, manifest loading (`ManifestLoader`), and jinja2 rendering (`render_template`). |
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

Metadata is persisted as JSON in the OS-specific data dir:

| OS | Path |
|---|---|
| Windows | `%LOCALAPPDATA%/jforge/config.json` |
| Linux | `~/.local/share/jforge/config.json` |
| macOS | `~/Library/Application Support/jforge/config.json` |

## Data flow example: `jforge create`

```
create command                  (cli/commands/create.py)
  ├─ --set KEY=VALUE options    parsed into a preset dict
  ├─ resolve the source
  │    ├─ explicit argument: GenerationService.resolve_template_meta()
  │    │      local dir -> LocalRepositoryMeta; git URL -> GitRepositoryMeta
  │    └─ no argument: interactive pick from the registered repositories
  │           (cli/prompts/repository/entrypoint.select_registered_repository)
  ├─ open_repository(meta, data_dir)      (repository/template/factory.py)
  │    └─ provider __enter__: refresh cache -> copy cache to a temp dir
  │         (without .git) -> ProjectTemplate
  ├─ GenerationService.get_variable_specs(tpl)     manifest variables
  ├─ ask_variables(specs, preset)         (cli/prompts/variables)
  │      --set values -> manifest defaults -> interactive prompts
  ├─ GenerationService.generate(tpl.path, values, dest)
  │    └─ render_template()               (template/renderer.py)
  │         jinja2 over file contents and path segments into dest
  └─ provider __exit__: temp copy removed; the cache stays in the data dir
```

Two indirections keep this flow provider-agnostic:

- **`open_repository` factory** - maps the concrete `*RepositoryMeta` type to
  its `TemplateRepository` provider (`local` or `git`); the command never
  instantiates providers directly.
- **`render_template` renderer** - a single jinja2 `Environment`
  (`StrictUndefined`) renders both file contents and every path segment; a
  rendered name that is empty or contains `..` or `:` is rejected; `/` and `\`
  split it into nested path parts, each part must be non-empty and not `.` or
  `..`; and the manifest file itself is never copied to the destination.

## Cross-cutting concerns

- **Logging:** `loguru` via `from jforge.logger import logger`.
- **Validation:** pydantic v2 throughout (`BaseModel`, `TypeAdapter`,
  discriminated `Union`).
- **i18n:** User-facing strings in Russian; code identifiers/comments in
  English.
- **Exceptions:** grouped by domain, each class in its own file.
