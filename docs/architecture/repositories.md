# Repository subsystem

The repository layer is the heart of jforge. It defines how templates are
discovered, stored, cached, and consumed.

## Governing principles

1. **One template = one repository.** A single repository holds exactly one
   template (with its manifest). There is no "many templates per repository"
   concept.

2. **Repository is an abstraction.** A repository is defined by the
   `TemplateRepository` contract, not by where its content lives. Concrete
   providers - currently `LocalTemplateRepository` and `GitTemplateRepository` -
   implement that contract. New providers (archive, HTTP tarball, OCI, ...) can
   be added later without changing consumers.

3. **Repository lifecycle.** Every repository goes through four stages:
   1. **Persist metadata** - a `*RepositoryMeta` DTO is saved to `config.json`.
   2. **Cache content** - the provider copies/clones content into a local cache
      under the platform data dir.
   3. **Refresh on use (when possible)** - at use time the provider updates the
      cache from its source: git providers `pull` (falling back to the saved
      cache when the remote is unreachable), the local provider rebuilds the
      cache as a full copy of the source folder.
   4. **Consume** - the repository yields a `ProjectTemplate` pointing at a
      **temporary copy** of the cache: on entry the provider copies the cache
      into a fresh temp directory (excluding `.git`), on exit that copy is
      deleted. The cache itself always stays in the data dir - rendering
      neither touches it nor the template source, and `.git` never reaches the
      generated project.

4. **Added via CLI.** Repositories are registered through the `jforge repo add`
   command. Their **metadata** lives in the tool's data dir (`config.json`),
   not in the project being bootstrapped.

## Components

### Metadata DTOs (`dto/config/repository.py`)

Stored config, validated by pydantic. Polymorphic via a `type` discriminator.

- `TemplateRepositoryMeta` - base; carries `id` (UUIDv7 for registered
  repositories; deterministic UUIDv5 for direct `create` sources - see
  "Identity & deduplication"), `description`, and an abstract `identity`
  property.
- `GitRepositoryMeta` - adds `url`, `branch`, `commit`, and `auth` - a stored
  `GitAuthRef` that references credentials without carrying the secret.
- `LocalRepositoryMeta` - adds `path`.
- `RepositoryMeta` - discriminated
  `Union[GitRepositoryMeta, LocalRepositoryMeta]` on the `type` field.

### Runtime abstraction (`repository/template/_abc.py`)

```python
class TemplateRepository(ABC):
    @abstractmethod
    def __enter__(self) -> ProjectTemplate: ...
    @abstractmethod
    def __exit__(self, *exc): ...
```

A repository is a **context manager** that yields a ready `ProjectTemplate`.
This guarantees resources (clones, temp dirs) are set up and torn down
symmetrically: the cache lives in the data dir, while the `ProjectTemplate`
served to consumers points at a temporary `.git`-free copy of that cache.

### Factory (`repository/template/factory.py`)

`open_repository(meta, app_data_dir)` maps the concrete `*RepositoryMeta` type
to its provider class and returns the not-yet-entered `TemplateRepository`.
Consumers (e.g. the `create` command) never instantiate providers directly;
adding a provider extends the factory, not its callers.

### Provider implementations (`repository/template/impl/`)

- `local.py` -> `LocalTemplateRepository` - cache at `<data_dir>/local/<id>`.
  Refresh-on-use rebuilds the cache as a full copy of the source folder (the
  source itself is only read, never modified); no git metadata is involved.
- `git_.py` -> `GitTemplateRepository` - cache at `<data_dir>/git/<id>`.
  Lifecycle: clone into the cache on first use, `pull` on subsequent uses
  (refresh-on-use; if the pull fails, the saved cache is used as is), optional
  `branch` checkout. Uses `GitClient` + `CredentialKeyring`.

Both providers yield `ProjectTemplate` from a temporary copy of the cache
without `.git`, created on `__enter__` and removed on `__exit__`.

> Each provider constructor receives its `*RepositoryMeta`, the app data dir
> path, and a cache namespace. Cache layout: `<data_dir>/<namespace>/<id>`.

### Service (`service/repository_manager.py`)

`RepositoryManager` owns the collection of registered repositories: `add`
(dedup by `identity`), `remove` (by `id`), `get`, `get_list`, `exists`. It reads
and writes through `LocalConfigManager`.

### Config (`config/local_config.py`)

`LocalConfigManager` lazily loads `LocalConfig` from
`<data_dir>/config.json`, creating defaults on first run, and persists on
explicit `save()`.

### Auth (`git/keyring.py`)

`CredentialKeyring` stores/retrieves/deletes `GitCredentials` in the system
keyring, keyed per repository URL (`git:<url>`). `GitCredentials` is a
discriminated union of `HttpCredentials` (username/password) and
`SshCredentials` (key path).

## Identity & deduplication

Each `*RepositoryMeta` exposes an `identity` tuple used to detect duplicates:

| Provider | Identity |
|---|---|
| git | `(RepositoryTypeEnum.GIT, url, branch)` |
| local | `(RepositoryTypeEnum.LOCAL, resolved_path)` |

Two registrations with the same identity are rejected by `RepositoryManager.add`
(`RepositoryAlreadyExistsException`).

### Direct-source ids (cache reuse)

A template passed directly to `jforge create` (`<path>` or `<url>`) is not
persisted in `config.json`; the service builds a transient meta for it. So that
repeated direct creates reuse one cache entry instead of leaking unreachable
cache directories, its `id` is deterministic:
`uuid.uuid5(uuid.NAMESPACE_URL, identity_string)` where `identity_string` is:

| Provider | Identity string |
|---|---|
| local | `str(resolved source path)` |
| git | `url` when `branch` is `None`, otherwise `f"{url}#{branch}"` |

Direct creates never set a `branch`, so in practice the git identity string is
the URL itself. The cache lives at `<data_dir>/<namespace>/<id>` and
refresh-on-use keeps it current; two identical direct creates therefore share
exactly one cache entry. Registered repositories keep their persisted UUIDv7
`id`.

## Adding a new provider

Touch points, in order:

1. **Enum** - add a value to `RepositoryTypeEnum` (`enums/repository/`).
2. **Meta DTO** - add a `<Name>RepositoryMeta(BaseModel)` in
   `dto/config/repository.py` with `type: Literal[<new>]`, an `identity`
   property, and add it to the `RepositoryMeta` discriminated union.
3. **Prompt** - add `<Name>RepositoryPrompt(Prompt[<Name>Meta])` under
   `cli/prompts/repository/` and register it in
   `entrypoint.REPOSITORY_PROMPTS`.
4. **Impl** - add `<name>.py` under `repository/template/impl/` implementing
   `TemplateRepository` (context manager yielding `ProjectTemplate`); honour the
   four-stage lifecycle, including refresh-on-use where possible, and serve the
   template from a temporary `.git`-free copy of the cache.
5. **Factory** - extend `open_repository` (`repository/template/factory.py`)
   with the new meta type.
6. **Cache namespace** - choose a stable namespace for the provider's cache dir.
7. **Tests** - mirror the structure under `tests/`.

Because everything keys off the discriminator and the ABC, the only wiring
point beyond the new files is the `open_repository` factory; `RepositoryManager`
and commands stay unchanged.
