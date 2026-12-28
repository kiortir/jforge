# Coding conventions

Cross-cutting rules that apply across all subsystems. Domain-specific rules live
in the matching `docs/architecture/<domain>.md`.

## Naming

- **Classes** - `PascalCase`.
- **Modules/files** - `snake_case.py`.
- **Metadata DTOs** - suffixed `Meta` (e.g. `GitRepositoryMeta`) when they
  describe *stored config* consumed by a runtime class of the same root
  (`GitTemplateRepository`).
- **Runtime classes** - no suffix; named by role (`GitClient`,
  `LocalConfigManager`, `ProjectTemplate`).
- **Enums** - `StrEnum`, suffixed `Enum` (`RepositoryTypeEnum`).

## Layering

- Dependencies flow downward:
  `cli -> service -> repository/template -> config/git`, with `dto`, `enums`,
  `exceptions` as foundations.
- Foundations must not import upper layers.
- Commands hold no business logic; services hold no presentation.

## DTOs (`dto/`)

- Pydantic `BaseModel` only. **No I/O, no side effects.**
- Polymorphic config uses discriminated unions with a `type` field, plus a
  `TypeAdapter` where runtime (de)serialization is needed (see
  `GitCredentialsAdapter`).
- Default factories for mutable defaults (`Field(default_factory=list)`).

## Abstract types

- One ABC per abstraction, in `_abc.py`, re-exported from the package
  `__init__.py`.
- Implementations live in an `impl/` subpackage, one file per implementation.
- Prefer the context-manager protocol for anything with setup/teardown
  (`TemplateRepository`).

## Exceptions (`exceptions/`)

- Grouped by domain in their own subpackage (`manifest/`, `prompt/`,
  `repository/`).
- One exception class per file; all re-exported from the domain `__init__.py`
  with an `__all__` tuple.
- Every exception inherits `JForgeException` (the package root base in
  `base.py`), never a bare builtin — enforced by
  `tests/test_architecture/test_exception_base.py`.
- Names end with the `Exception` suffix; the module file matches the class
  name in `snake_case` (`RepositoryNotFoundException` in
  `repository_not_found_exception.py`).
- Re-raise underlying errors with `raise ... from exc`.
- User-facing messages in Russian.

## Imports

- Absolute imports from the `jforge` package
  (`from jforge.dto.config import ...`).
- Stdlib, then third-party, then `jforge` - grouped with blank lines.

## Logging

- Use `from jforge.logger import logger` (loguru). Don't configure logging ad
  hoc in libraries.

## Testing

- `pytest`, mirroring the `src/jforge` structure under `tests/`.
- Unit-test logic in services, DTOs, loaders, and providers (use fakes for I/O).
- Run `uv run pytest` before declaring work complete.

## Version control

- Conventional Commits: `feat:`, `fix:`, `test:`, `docs:`, `chore:`,
  `refactor:`.
- Never commit secrets; credentials are stored only in the system keyring.
