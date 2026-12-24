# Templates and manifests

## ProjectTemplate (`template/template.py`)

`ProjectTemplate` wraps a template's content directory and lazily loads its
manifest.

- Constructed with a `path` (the cached content dir provided by a
  `TemplateRepository`).
- `manifest` property loads the manifest on first access, guarded by a
  `threading.Lock` (safe for concurrent first-access).
- Discovery: looks for exactly one of `manifest.yml`, `manifest.yaml`,
  `manifest.json` in the template root.

### Discovery & validation flow

```
manifest property
  └─ _load_manifest
       ├─ _find_manifest         -> NoManifestException | MultipleManifestException
       ├─ ManifestLoader(path)   -> IllegalManifestExtension (NoParserFound)
       └─ TemplateManifest.model_validate(data) -> InvalidManifestException
```

## Renderer source layout (`template/renderer.py`)

The manifest sits at the template root; the rendered content lives in `src/`:

- Render root is `<template root>/src/`. A template without a `src/`
  directory (or with `src` as a file) raises `NoSourceDirException` before
  any destination checks — strict convention, no fallback to the root.
- Everything under `src/` is rendered path-segment by segment and copied
  (binary passthrough for non-UTF-8); nothing outside `src/` is copied, so
  the repository's README, docs and `plugins/` never reach generated projects.
- The template-root manifest needs no exclusion: it is outside the render
  root by construction.

Plugin manifest `path`s stay template-root-relative (`plugins/hooks.py`
next to the manifest), resolved by the plugin runner against the template
root. Plugin files are executed, not copied: being outside `src/` keeps
them out of the generated project.

## Manifest loader (`template/utils/manifest_loader/`)

`ManifestLoader` selects a parser by file extension:

| Extension | Parser |
|---|---|
| `.json` | `json.loads` |
| `.yaml`, `.yml` | `yaml.safe_load` |

- Unknown extension -> `NoParserFound`.
- Parse error (`JSONDecodeError`, `YAMLError`, `UnicodeDecodeError`) ->
  `ParsingException`, chained via `from`.

Loader exceptions are translated by `ProjectTemplate` into the domain
exceptions below.

## Manifest schema (`dto/template/manifest.py`)

```python
class TemplateManifest(BaseModel):
    meta: TemplateMetadata
    variables: list[TemplateVariable] = []
    plugins: list[PluginSpec] = []
```

`meta` carries `name` (required) and `description` (optional).

### `variables[]`

| Field | Applies to | Description |
|---|---|---|
| `name` | all | required; the jinja2 variable name; unique across all variables |
| `prompt` | plain | text shown when the value is asked interactively (defaults to the variable name) |
| `default` | plain | value used when neither `--set` nor an interactive answer provides one |
| `kind` | plain | prompt style: `text` (default), `choice`, `confirm`, `int`, `float`, `password` |
| `options` | `kind: choice` | non-empty list of allowed answers; `default` must be one of them |
| `computed` | computed | jinja2 expression; conflicts with `prompt`/`default`/`kind`/`options`/`type` |
| `type` | typed | `maven`; conflicts with `prompt`/`default`/`kind` |
| `artifact` | `type: maven` | `groupId:artifactId` coordinate (required together with `repo`) |
| `repo` | `type: maven` | repository base URL |
| `channel` | `type: maven` | `release`, `latest` or `snapshot`; valid only together with `type` |

Kind rules enforced at validation and during value collection: `kind: choice`
requires non-empty `options` and a `default` from `options`; `kind: confirm`
accepts only `'true'` / `'false'` defaults; `int` / `float` values (both
`--set` presets and interactive answers) are parsed and rejected on failure.
A computed variable is derived, never asked: it declares no interactive
fields, and a `--set` preset targeting one is an error.

### `plugins[]` (optional; the only way author code runs)

| Field | Description |
|---|---|
| `path` | posix-relative path inside the template root: no absolute paths, no `..`, no `\`; must exist at generation time and cannot be named `worker.py` (reserved for the guest worker) - the existence and name checks happen at generation time, not in the manifest DTO |
| `entrypoints` | subset of `compute`, `before_render`, `after_generate`; only declared entrypoints are called |
| `capabilities` | only `network` today; accepted by validation but unavailable in v1 |

Lint, consent and execution are specified in [plugins.md](plugins.md).

## Value resolution order

`GenerationService.resolve_values` resolves computed variables first, then
maven; plugin `compute`/`before_render` results merge afterwards
([plugins.md](plugins.md)):

```
1. collection   --set presets (validated per kind) -> defaults -> interactive
                prompts; computed variables are never asked; typed (maven)
                variables without a preset are left unresolved here
2. computed     jinja2 expressions rendered in an ImmutableSandboxedEnvironment
                (StrictUndefined; builtin filters plus `slugify` and
                `regex_replace`), in topological order of references between
                computed expressions
3. maven        GET <repo>/<group path>/<artifactId>/maven-metadata.xml;
                release -> <release>, latest -> <latest>
4. plugins      compute / before_render merge extra values
```

Notes:

- **A computed expression must not reference maven-typed variable names.**
  Computed expressions render before maven resolution, so a maven name is
  still undefined at that point (`StrictUndefined` -> error) unless it was
  pinned with `--set`.
- Cycles between computed expressions raise `ComputedCycleException` with the
  cycle path; an undefined reference or a render failure raises
  `ComputedRenderException`.
- Maven resolution needs the optional `maven` extra (`jforge[maven]`);
  without httpx it raises `MavenExtraMissingException`. `channel: snapshot`
  is rejected, and a failed fetch or unparsable metadata raises
  `MavenResolutionException` - generation aborts before any output exists.
- A `--set` preset for a maven variable pins the value and skips the network
  fetch (useful in CI / offline runs).

## Exception hierarchy (`exceptions/manifest/`)

Each exception lives in its own file and is re-exported from `__init__.py`:

- `NoManifestException` - no `manifest.*` found.
- `MultipleManifestException` - more than one manifest file present.
- `IllegalManifestExtension` - extension has no parser.
- `InvalidManifestException` - manifest parsed but failed pydantic validation.

## Resolution exceptions (`exceptions/template/`)

- `ComputedCycleException` - computed expressions form a reference cycle.
- `ComputedRenderException` - a computed expression is undefined or fails to
  render.
- `MavenExtraMissingException` - a `type: maven` variable needs httpx
  (install the `jforge[maven]` extra).
- `MavenResolutionException` - unsupported or missing `channel`, malformed
  `artifact`, failed fetch, unparsable metadata, or no version for the
  declared channel.
- `NoSourceDirException` - the template has no `src/` content directory
  (strict convention; nothing is created).

Preset collection errors live in `exceptions/prompt/`
(`UnknownVariableException`, `ComputedVariablePresetException`,
`InvalidPresetValueException`, `MissingVariableValueException`).

All user-facing messages are in Russian.
