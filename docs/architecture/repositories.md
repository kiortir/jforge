# Repository subsystem

The repository layer defines how template sources are resolved, cached, and
consumed. A template source is a **git URL** — `url` or `url#branch`. There
is no registration step and no other transport.

## Governing principles

1. **One template = one repository.** A single repository holds exactly one
   template (with its manifest). There is no "many templates per repository"
   concept.

2. **Repository is an abstraction.** A repository is defined by the
   `TemplateRepository` contract, not by where its content lives. The only
   provider is `GitTemplateRepository`; a new provider can be added later
   without changing consumers.

3. **Repository lifecycle.** Every repository goes through three stages:
   1. **Cache content** - on first use the provider clones the source into a
      local cache under the platform data dir.
   2. **Refresh on use** - at use time the provider updates the cache from
      its origin (`fetch` + `reset --hard @{upstream}`); when the remote is
      unreachable the saved cache is used as is.
   3. **Consume** - the repository yields a `ProjectTemplate` pointing at a
      **temporary copy** of the cache: on entry the provider copies the cache
      into a fresh temp directory (excluding `.git`), on exit that copy is
      deleted. The cache itself always stays in the data dir - rendering
      neither touches it nor the remote, and `.git` never reaches the
      generated project.

## Components

### Metadata DTOs (`dto/config/repository.py`)

Validated by pydantic.

- `TemplateRepositoryMeta` - base; carries `id` (a deterministic UUIDv5 for
  direct `create` sources, see "Cache ids" below) and `description`, plus an
  abstract `identity` property and its `identity_string` rendering.
- `GitRepositoryMeta` - the concrete meta: `url`, `branch` (optional), and a
  discriminating `type` field (`RepositoryTypeEnum.GIT`). `identity` is
  `(RepositoryTypeEnum.GIT, url, branch)`; `identity_string` joins the parts
  and keys plugin-trust decisions (see [plugins.md](plugins.md)).

### Runtime abstraction (`repository/template/_abc.py`)

```python
class TemplateRepository(ABC):
    @abstractmethod
    def __enter__(self) -> ProjectTemplate: ...
    @abstractmethod
    def __exit__(self, *exc): ...
```

A repository is a **context manager** that yields a ready `ProjectTemplate`.
This guarantees resources (caches, temp dirs) are set up and torn down
symmetrically: the cache lives in the data dir, while the `ProjectTemplate`
served to consumers points at a temporary `.git`-free copy of that cache.

### Factory (`repository/template/factory.py`)

`open_repository(meta, app_data_dir)` maps the concrete `*RepositoryMeta`
type to its provider class and returns the not-yet-entered
`TemplateRepository`. Consumers (e.g. the `create` command) never instantiate
providers directly; adding a provider extends the factory, not its callers.
A `GitRepositoryMeta` produces `GitTemplateRepository`; anything else is a
programming error (`TypeError`).

### Provider (`repository/template/impl/git_.py`)

`GitTemplateRepository` - cache at `<data_dir>/git/<id>`. Lifecycle:

- **First use** - `GitClient.clone(url, cache_path, branch)`, i.e.
  `git clone [--branch <branch>] url <cache>`; the cache marker is written
  after a successful clone. A failed or interrupted clone leaves no partial
  directory behind: it is removed so the next run re-clones fresh.
- **Subsequent uses** - refresh-on-use: `GitClient.refresh(cache_path)`,
  i.e. `git fetch origin` followed by `git reset --hard @{upstream}` inside
  the cache. On failure the saved cache remains valid and is used as is (a
  warning is logged); a cache cloned before markers existed gets its marker
  backfilled after the first successful refresh.
- A cache directory without `.git` (e.g. left by an interrupted clone) is
  not usable: it is removed and cloned fresh.

All paths serve `ProjectTemplate` from a temporary copy of the cache without
`.git`, created on `__enter__` and removed on `__exit__`.

### Transport (`git/client.py`)

`GitClient` shells out to the **system `git` CLI** via `subprocess`. Non-zero
exits raise `RepositoryCloneException` / `RepositoryRefreshException`
carrying the stderr tail; a missing `git` binary surfaces as the same
failures with a dedicated detail message. Authentication is delegated to the
user's own git configuration (credential helpers, ssh-agent, `.ssh/config`)
- jforge never handles or stores credentials.

## Cache ids and marker

### Cache ids

A cache entry's `id` is deterministic:
`uuid.uuid5(uuid.NAMESPACE_URL, identity_string)` where `identity_string` is
the bare `url`, or `f"{url}#{branch}"` when a branch is pinned. Repeated
creates from the same source therefore reuse exactly one cache entry instead
of leaking unreachable cache directories, and `jforge cache clean
<url>#<branch>` can address an entry without a lookup.

### Marker file

Each cache carries a marker at `<cache>/.git/jforge/meta.json`:

```json
{"url": "...", "branch": null}
```

The marker links a cache entry back to its origin: `jforge cache list` reads
it to show human-readable entries, and bare-URL cleanup cascades over it. It
is written on clone and backfilled after the first successful refresh of a
pre-marker cache. Listing and cleanup are owned by `CacheManager`
(`service/cache.py`) - see [service.md](service.md).

## Adding a new provider

Touch points, in order:

1. **Meta DTO** - add a `<Name>RepositoryMeta(BaseModel)` in
   `dto/config/repository.py` with a discriminating `type` field and an
   `identity` property.
2. **Impl** - add `<name>.py` under `repository/template/impl/` implementing
   `TemplateRepository` (context manager yielding `ProjectTemplate`); honour
   the lifecycle, including refresh-on-use where possible, and serve the
   template from a temporary `.git`-free copy of the cache.
3. **Factory** - extend `open_repository`
   (`repository/template/factory.py`) with the new meta type.
4. **Resolution** - teach `GenerationService.resolve_template_meta`
   (`service/generation.py`) to recognize the new source form.
5. **Cache namespace** - choose a stable namespace for the provider's cache
   dir, and extend `CacheManager` if the new namespace needs `cache`
   commands too.
6. **Tests** - mirror the structure under `tests/`.

Because everything keys off the discriminator and the ABC, the only wiring
point beyond the new files is the `open_repository` factory; commands stay
unchanged.
