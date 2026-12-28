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
│ plugins/    sandboxed plugin execution        │
├──────────────────────────────────────────────┤
│ config/     app data dir + trust store        │
│ git/        git ops (system git CLI)          │
├──────────────────────────────────────────────┤
│ dto/   enums/   exceptions/   foundations     │
└──────────────────────────────────────────────┘
```

### Dependency direction

Dependencies flow **downward**. Foundations (`dto`, `enums`, `exceptions`)
depend on nothing domain-specific. Upper layers may depend on lower layers and
on foundations. Foundations must never import from `cli`, `service`,
`repository`, `template`, or `plugins`.

The layering is enforced by an import-linter `layers` contract in
`pyproject.toml` (`[tool.importlinter]`), checked by
`tests/test_architecture/test_import_contracts.py` as part of the pytest
suite; `uv run lint-imports` checks it standalone. The contract is
deliberately stricter than the diagram above: imports within one layer are
also forbidden, and `dto` sits above `enums`/`exceptions`/`logger` because
`dto` modules import them.

## Module responsibilities

| Package | Responsibility |
|---|---|
| `main.py` | Builds the typer app and registers commands: the `cache` and `trust` groups and `create`. |
| `cli/commands/` | Typer command implementations (`create`, `cache list/clean`, `trust list/revoke`). Thin: orchestrate prompts + services, no business logic. |
| `cli/prompts/` | Interactive `questionary` flows as standalone functions: `ask_variables` - collects template variable values from `--set` presets, defaults, and interactive prompts (by declared `kind`); `ask_consent` - the plugin trust decision (remember / once / deny). |
| `service/` | Application services: `GenerationService` (template source resolution, variable specs, value resolution - computed then maven, rendering hand-off) and `CacheManager` (template cache listing and cleanup). See [service.md](service.md). |
| `config/` | The platform data dir and the trust store: `AppDirs` (resolves the data dir) and `TrustManager` (`trust.json`). |
| `repository/template/` | `TemplateRepository` ABC + the `git` provider (`GitTemplateRepository`) + the `open_repository` factory that maps a `GitRepositoryMeta` to its provider. |
| `template/` | `ProjectTemplate`, manifest loading (`ManifestLoader`), computed/maven value resolution, and jinja2 rendering (`render_template`). |
| `plugins/` | Template plugin subsystem: `lint` (AST guardrail), `protocol` (JSON stdio contract), `runner` (consent/trust resolution, payload building, op execution), `runtime` (wasmtime WASI engine), `vendor` (pinned `python.wasm` provisioning), `hash` (plugin content hashing), `worker.py` (self-contained guest worker). See [plugins.md](plugins.md). |
| `git/` | `GitClient` - clone/refresh of template caches via the system git CLI (subprocess). |
| `dto/` | Pydantic models only. `dto/config` (git repository meta, trust entries), `dto/template` (manifest). |
| `enums/` | `StrEnum` types (e.g. `RepositoryTypeEnum`). |
| `exceptions/` | Domain-grouped exception classes. |

## Data directory

The platform user data dir holds the template cache and the trust store:

| OS | Path |
|---|---|
| Windows | `%LOCALAPPDATA%/jforge` |
| Linux | `~/.local/share/jforge` |
| macOS | `~/Library/Application Support/jforge` |

- `git/<uuid5>/` - one local clone per template source; refreshed on use,
  listed and cleaned with `jforge cache` (see [repositories.md](repositories.md)).
- `trust.json` - remembered plugin-trust decisions (see [plugins.md](plugins.md)).

## Data flow example: `jforge create`

```
create command                  (cli/commands/create.py)
  ├─ --set KEY=VALUE options    parsed into a preset dict
  ├─ --template URL[#BRANCH]    GenerationService.resolve_template_meta()
  │      git URL -> GitRepositoryMeta (id = uuid5 of url or url#branch);
  │      anything else -> InvalidTemplateSourceException
  ├─ open_repository(meta, data_dir)      (repository/template/factory.py)
  │    └─ provider __enter__: refresh cache -> copy cache to a temp dir
  │         (without .git) -> ProjectTemplate
  ├─ GenerationService.get_variable_specs(tpl)     manifest variables
  ├─ ask_variables(specs, preset)         (cli/prompts/variables)
  │      --set values -> manifest defaults -> interactive prompts
  ├─ GenerationService.resolve_values(specs, values)
  │      computed variables (topological, sandboxed jinja2)
  │      -> maven variables (maven-metadata.xml; --set pins skip the fetch)
  ├─ PluginRunner.run_pre_render(...)     (plugins/runner.py)
  │      no plugins -> no-op; otherwise lint -> consent/trust ->
  │      compute and before_render ops in the WASI guest
  ├─ GenerationService.generate(tpl.path, values, dest)
  │    └─ render_template()               (template/renderer.py)
  │         sandboxed jinja2 over file contents and path segments into dest
  ├─ PluginRunner.run_post_render(...)    after_generate ops; a failure is
  │      reported and the already generated project stays in place
  └─ provider __exit__: temp copy removed; the cache stays in the data dir
```

Two indirections keep this flow provider-agnostic:

- **`open_repository` factory** - maps the concrete `*RepositoryMeta` type to
  its `TemplateRepository` provider (currently `git`); the command never
  instantiates providers directly.
- **`render_template` renderer** - a single jinja2
  `ImmutableSandboxedEnvironment` (`StrictUndefined`, plus the `SAFE_FILTERS`
  filter set) renders both file contents and every path segment; a
  rendered name that is empty or contains `..` or `:` is rejected; `/` and `\`
  split it into nested path parts, each part must be non-empty and not `.` or
  `..`; and the manifest file itself is never copied to the destination.

Templates whose manifest declares no `plugins:` never reach lint, consent or
plugin execution - the plugin runner short-circuits and the flow stays safe
by construction. The layered security model around `plugins:` is specified in
[plugins.md](plugins.md).

## Cross-cutting concerns

- **Logging:** `loguru` via `from jforge.logger import logger`.
- **Validation:** pydantic v2 throughout (`BaseModel`, discriminated
  `Union`).
- **i18n:** User-facing strings in Russian; code identifiers/comments in
  English.
- **Exceptions:** grouped by domain, each class in its own file.
