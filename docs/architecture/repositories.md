# Repository subsystem

The repository layer is the heart of jforge. It defines how templates are
discovered, stored, cached, and consumed.

## Governing principles

1. **One template = one repository.** A single repository holds exactly one
   template (with its manifest). There is no "many templates per repository"
   concept.

2. **Repository is an abstraction.** A repository is defined by the
   `TemplateRepository` contract, not by where its content lives. Concrete
   providers - currently `LocalTemplateRepository` and (planned)
   `GitTemplateRepository` - implement that contract. New providers (archive,
   HTTP tarball, OCI, ...) can be added later without changing consumers.

3. **Repository lifecycle.** Every repository goes through four stages:
   1. **Persist metadata** - a `*RepositoryMeta` DTO is saved to `config.json`.
   2. **Cache content** - the provider copies/clones content into a local cache
      under the platform data dir.
   3. **Refresh on use (when possible)** - at use time the provider updates the
      cache if the source can be re-fetched (e.g. `git pull`). Providers whose
      source is immutable or offline skip this stage.
   4. **Consume** - the repository yields a `ProjectTemplate` via the context
      manager protocol.

4. **Added via CLI.** Repositories are registered through the `jforge repo add`
   command. Their **metadata** lives in the tool's data dir (`config.json`),
   not in the project being bootstrapped.

## Components

### Metadata DTOs (`dto/config/repository.py`)

Stored config, validated by pydantic. Polymorphic via a `type` discriminator.

- `TemplateRepositoryMeta` - base; carries `id` (UUIDv7), `description`, and an
  abstract `identity` property.
- `GitRepositoryMeta` - adds `url`, `branch`, `commit`, `credentials`.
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
symmetrically.

### Provider implementations (`repository/template/impl/`)

- `local.py` -> `LocalTemplateRepository` - reads from a cached copy at
  `<data_dir>/<namespace>/<id>`. Source is a local folder; no refresh stage.
- `git_.py` -> `GitTemplateRepository` - **planned**. Lifecycle: clone into
  cache on first use, `pull` on subsequent uses (refresh-on-use), yield
  `ProjectTemplate` from the working tree. Uses `GitClient` +
  `CredentialKeyring`.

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
(`RepositoryAlreadyExists`).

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
   four-stage lifecycle, including refresh-on-use where possible.
5. **Cache namespace** - choose a stable namespace for the provider's cache dir.
6. **Tests** - mirror the structure under `tests/`.

Because everything keys off the discriminator and the ABC, no consumer
(`RepositoryManager`, commands) needs to change.
