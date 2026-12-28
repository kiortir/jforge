# Service Layer

The `service/` package owns application logic that is too substantial for a
CLI command but too product-specific for `template/` or `repository/`. It has
two classes and one composition-root module that feeds them to the CLI.

## Composition root: `cli/dependencies.py`

Every typer command gets its collaborators from one place instead of wiring
services by hand:

```python
def build_dependencies() -> Dependencies:
    app_dirs = build_app_dirs()
    trust_manager = TrustManager(app_dirs.data_dir)
    return Dependencies(
        app_dirs=app_dirs,
        generation_service=GenerationService(),
        trust_manager=trust_manager,
        plugin_runner=PluginRunner(PluginRuntime(), trust_manager, consent=ask_consent),
    )
```

`Dependencies` is a frozen dataclass: the whole application graph is built
once per command, and the `AppDirs`-resolved data dir flows through every
component constructed from it. Commands that need only a narrow slice (for
example the `cache` commands build just
`CacheManager(build_app_dirs().data_dir)`) take what they need and skip the
rest - building the plugin runner would pull in the wasmtime runtime for no
reason.

The wiring is pinned by `tests/test_cli/test_dependencies.py`.

## `GenerationService` (`service/generation.py`)

Stateless - no constructor dependencies. Methods, in the order `create`
calls them:

| Method | Responsibility |
|---|---|
| `resolve_template_meta(arg)` | The explicit `--template` value to a `GitRepositoryMeta` DTO: the argument is split on the last `#` into a git URL and an optional branch, and the URL must look like a git URL (`https://`, `http://`, `ssh://`, `git://`, `git@` or scp-like `user@host:path`). The meta's `id` is the deterministic uuid5 of the URL, or of `url#branch` when a branch is pinned; anything else raises `InvalidTemplateSourceException`. |
| `get_variable_specs(template)` | The manifest's declared variables, as-is. |
| `resolve_values(specs, values)` | The value-resolution pipeline, see below. |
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

## `CacheManager` (`service/cache.py`)

The maintenance face of the template cache - the `<data_dir>/git` namespace
of local clones (see [repositories.md](repositories.md)):

- `list_entries()` - one `CacheEntry` (id, url, branch, size) per cache
  directory; the origin comes from the cache marker, and stray non-UUID
  directories are skipped so listing never crashes on junk.
- `clean_all()` - removes the whole namespace (a junk-only or empty
  namespace included) and returns the removed entry count.
- `clean_one(key)` - a UUID key removes one entry; `url#branch` removes that
  one entry; a bare URL removes the branchless entry plus every entry whose
  marker url equals the URL exactly. Unknown or corrupt keys remove nothing
  and are not an error path.

The module also hosts the shared source helpers: `split_url_branch` (splits
on the last `#`, rejecting an empty branch) and `git_cache_id` (the
deterministic uuid5 cache id) - both consumed by
`GenerationService.resolve_template_meta`.

## Layering

`service` sits between `cli` and the domain packages: it may import
`repository`, `template`, `config` and foundations, and is imported by
`cli`; `plugins` never imports `service`. The boundary is enforced by the
import-linter `layers` contract (see [overview.md](overview.md)).
