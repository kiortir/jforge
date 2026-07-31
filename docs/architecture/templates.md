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

## Manifest DTO (`dto/template/manifest.py`)

```python
class TemplateMetadata(BaseModel):
    name: str

class TemplateManifest(BaseModel):
    meta: TemplateMetadata
```

> The manifest schema is intentionally minimal today; extend `TemplateManifest`
> here as templating features (variables, hooks, file rules) are added.

## Exception hierarchy (`exceptions/manifest/`)

Each exception lives in its own file and is re-exported from `__init__.py`:

- `NoManifestException` - no `manifest.*` found.
- `MultipleManifestException` - more than one manifest file present.
- `IllegalManifestExtension` - extension has no parser.
- `InvalidManifestException` - manifest parsed but failed pydantic validation.

All user-facing messages are in Russian.
