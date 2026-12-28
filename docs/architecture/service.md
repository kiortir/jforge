# Service Layer

The `service/` package owns application logic that is too substantial for a
CLI command but too product-specific for `template/` or `repository/`. It has
two classes and one composition-root module that feeds them to the CLI.

## Composition root: `cli/dependencies.py`

Every typer command gets its collaborators from one place instead of wiring
managers and services by hand:

```python
def build_dependencies() -> Dependencies:
    config_manager = build_config_manager()
    repository_manager = RepositoryManager(config_manager)
    trust_manager = TrustManager(config_manager.data_dir)
    return Dependencies(
        config_manager=config_manager,
        repository_manager=repository_manager,
        generation_service=GenerationService(repository_manager),
        trust_manager=trust_manager,
        plugin_runner=PluginRunner(PluginRuntime(), trust_manager, consent=ask_consent),
    )
```

`Dependencies` is a frozen dataclass: the whole application graph is built
once per command, and one `LocalConfigManager` instance flows through every
component constructed from it. Commands that need only a narrow slice (for
example `repo add` builds just `RepositoryManager(build_config_manager())`)
take what they need and skip the rest - building the plugin runner would pull
in the wasmtime runtime for no reason.

The wiring is pinned by `tests/test_cli/test_dependencies.py`.

## `GenerationService` (`service/generation.py`)

Constructed with a `RepositoryManager`. Methods, in the order `create` calls
them:

| Method | Responsibility |
|---|---|
| `resolve_template_meta(arg)` | Explicit CLI argument to a meta DTO: an existing directory becomes `LocalRepositoryMeta` (identity = uuid5 of the resolved path); a string that looks like a git URL (`https://`, `http://`, `ssh://`, `git://`, `git@` or scp-like `user@host:path`) becomes `GitRepositoryMeta` (identity = uuid5 of the URL); anything else raises `InvalidTemplateSourceException`. |
| `get_variable_specs(template)` | The manifest's declared variables, as-is. |
| `resolve_values(specs, values)` | The value-resolution pipeline, see below. |
| `ensure_dest_not_in_source(meta, dest)` | Local sources only: the destination must not equal the source and must not be nested inside it (`DestinationInsideTemplateSourceException` otherwise). |
| `generate(template_path, values, dest)` | Hand-off to `template.renderer.render_template`. |

### Value resolution order: computed -> when -> maven

```
resolve_computed(specs, values)   topological order, sandboxed jinja2
        values.update(...)
filter_when(specs, values)        falsy `when` drops the spec entirely
resolve_maven(active_specs, ...)  maven-metadata.xml fetches; --set pins skip
```

Computed results merge into `values` before maven resolution, so a computed
variable may reference another computed variable but not a maven one. `when`
gating sits between the two phases: a variable whose condition evaluates
falsy is removed from the spec list before maven resolution, which means no
network request is ever made for a gated-out variable. Preset keys (`--set`
pins) are kept as-is by both resolvers - a pinned value never triggers a
fetch or a recompute.

## `RepositoryManager` (`service/repository_manager.py`)

The CRUD face of the registered template repositories: `add`, `remove`,
`get_list`, `exists`. Dedup is by the meta's identity (see
[repositories.md](repositories.md)); adding an identity that already exists
raises `RepositoryAlreadyExistsException`. Persistence goes through the
injected `LocalConfigManager` (`config.json` in the platform data dir).

## Layering

`service` sits between `cli` and the domain packages: it may import
`repository`, `template`, `config` and foundations, and is imported by
`cli`; `plugins` never imports `service`. The boundary is enforced by the
import-linter `layers` contract (see [overview.md](overview.md)).
