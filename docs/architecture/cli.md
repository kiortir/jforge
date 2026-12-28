# CLI layer

## Typer app (`main.py`)

A root `typer.Typer(name="jforge")` aggregates command groups:

- `repo` -> `cli/commands/repo.py` (manage template repositories).
- `create` -> `cli/commands/create.py` (generate a project from a chosen
  template).
- `trust` -> `cli/commands/trust.py` (list and revoke remembered plugin
  trust decisions).

Commands are **thin**: they orchestrate prompts and services and contain no
business logic. Collaborators (config, managers, services, the plugin
runner) come from the composition root `cli/dependencies.py` - see
[service.md](service.md).

## Commands (`cli/commands/`)

Each command module defines its own `app = typer.Typer()` and is attached to the
root app in `main.py`. A command typically:

1. Runs an interactive prompt to collect input.
2. Calls a service to perform the work.
3. Echoes the result.

Example: `repo add` calls `select_repo()` (a prompt); the resulting
`RepositoryMeta` is then handed to `RepositoryManager`.

### `create`

Resolves the template repository, collects variable values
(`ask_variables`), resolves `computed` and `maven` variables
(`GenerationService.resolve_values`), runs plugin `compute` /
`before_render` entrypoints via `PluginRunner` (consent-gated), renders,
then runs `after_generate` inside the repository context manager. Flags:
`--set KEY=VALUE` (repeatable), `--trust` / `--no-trust` (one-shot
consent override). Domain failures echo the Russian message and exit 1;
a post-hook failure reports that the project exists but the hook failed
and keeps the generated project. See [plugins.md](plugins.md) for the
plugin security model.

### `trust`

`jforge trust list` shows remembered per-identity plugin trust entries;
`jforge trust revoke IDENTITY` removes them (exit 1 when nothing is
remembered).

## Prompts (`cli/prompts/`)

Interactive flows are isolated from commands and built on a generic ABC:

```python
class Prompt[T](ABC):
    def ask_input(self, question):
        result = question.ask()
        if result is None:           # user cancelled (Esc / Ctrl-C)
            raise KeyboardInterrupt
        return result

    @abstractmethod
    def ask(self) -> T: ...
```

- `Prompt[T]` is parameterised by the DTO it returns.
- `ask_input()` uniformly converts questionary's `None` (cancel) into
  `KeyboardInterrupt`, so commands don't repeat the check.
- Implementations use `questionary` (text, password, path, select, confirm).
- Manifest-variable and plugin-consent prompts (`ask_variables`,
  `ask_consent`) are standalone functions under `cli/prompts/variables/`
  and `cli/prompts/trust.py`; they return plain string values rather
  than DTOs.

### Registry / selector pattern (`cli/prompts/repository/entrypoint.py`)

`REPOSITORY_PROMPTS` is a list of `(label, PromptClass)` pairs. `select_repo()`
asks the user to choose a type, instantiates the matching `Prompt`, and calls
`ask()`. To support a new repository type, add its `Prompt` and append one entry
to this list (see [repositories.md - Adding a new provider](repositories.md)).

## Conventions

- User-facing strings (questions, validation errors, hints) are **Russian**.
- `questionary.print(..., style=...)` is used for status lines (auth progress,
  validation failures).
- Keep I/O and branching logic inside the `Prompt`; keep commands free of it.
