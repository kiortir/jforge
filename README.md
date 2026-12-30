# jforge

`jforge` is a command-line tool for bootstrapping new projects from ready-made
templates. A template lives in a **template repository** (a git remote);
`jforge create` clones it into a local cache and renders the new project from
it.

## Installation and usage

`jforge` is packaged with `uv`; there is no need to install it into a
persistent environment first - run it straight from a checkout or a git remote
with `uvx`:

```bash
# from a local checkout of jforge itself
uvx --from . jforge --help

# straight from a git remote
uvx --from git+<url> jforge --help
```

For development on jforge, use the project environment instead:

```bash
uv sync                 # install dependencies
uv run jforge --help    # run the CLI from the project environment
uv run pytest           # run tests
uv run lint-imports     # check architecture contracts (runs in pytest too)
```

## Manifest format

Every template repository contains a manifest at its root: `manifest.yml`,
`manifest.yaml`, or `manifest.json` (exactly one of them).

```yaml
meta:
  name: my-template
  description: What this template scaffolds
variables:
  - name: service_name       # required; the jinja2 variable name
    prompt: "Service name"   # optional; question asked interactively
    default: my-service      # optional; used when no value is provided
  - name: port
    prompt: "Port"
    default: "8080"
```

- `meta.name` (required) - template name.
- `meta.description` (optional) - free-form description.
- `variables` (optional) - list of template variables:
  - `name` (required) - variable name available inside the template;
  - `prompt` (optional) - text shown when the value is asked interactively
    (defaults to the variable name);
  - `default` (optional) - value used when neither `--set` nor an interactive
    answer provides one. For text kinds (`text`, `choice`, `password`) the
    default is rendered as a jinja2 template over already-resolved variables,
    so it may derive from earlier variables (for example
    `"{{ artifact_id.split('-') | first }}"`). Literal defaults pass through
    unchanged; `int`/`float`/`confirm` defaults stay literal; `multiselect`
    defaults are lists and are never rendered. A template default may only
    reference variables declared earlier in the list; an unknown name is an
    error.

Variable values are substituted with jinja2 in **both** file contents and
file/folder names, so a template may contain paths like
`{{ service_name }}/README.md`.

### Computed, maven and choice variables

```yaml
variables:
  - name: group_id
    prompt: "GroupId"
  - name: group_path            # derived from other variables, never asked
    computed: "{{ group_id | replace('.', '/') | lower }}"
  - name: spring_web            # version fetched from a maven repository
    type: maven
    artifact: org.springframework.boot:spring-boot-starter-web
    repo: https://repo1.maven.org/maven2
    channel: release            # release | latest | snapshot (snapshot unsupported)
  - name: license               # interactive choice
    kind: choice
    options: [MIT, Apache-2.0]
    default: MIT
```

- `computed` - a jinja2 expression derived from already-collected values.
  Computed variables resolve in dependency order after collection and are
  never asked interactively (`--set` for one is an error). A computed
  expression must not reference `type: maven` names - maven variables resolve
  after computed ones.
- `type: maven` - fetches the artifact version from the declared `repo`'s
  `maven-metadata.xml` per `channel`. Requires the optional `maven` extra
  (`jforge[maven]`); a `--set` value pins the version and skips the fetch.
- `kind` - prompt style: `text` (default), `choice` (must list `options`),
  `confirm`, `int`, `float`, `password`. `--set` presets and typed-in values
  are validated against the kind; `password` values are never passed to
  plugins.

### Per-directory configuration (jforge.yml)

Any directory inside `src/` may carry a `jforge.yml` that gates its
contents on the collected variables:

```yaml
when: "'sod-messaging-rabbit-lib' in required_services"

files:                          # optional per-file gates
  RabbitProducerConfig.java:
    when: "'sod-messaging-rabbit-lib' in required_services"
```

- `when` - jinja2 expression over template variables; when falsy, the
  directory with its whole subtree is not written to the generated project.
  Nested `jforge.yml` files under a pruned directory are not evaluated.
- `files` - optional mapping of sibling file names; a falsy `when` excludes
  that file. Every entry must carry a `when`; entries referencing missing
  files and unknown keys are strict errors.
- `jforge.yml` files are template metadata and never copied to the output.
- Rule of thumb: gate whole new files and folders with `jforge.yml`; inject
  optional lines into always-present files with `{% if %}` inside the file.

### Template plugins

A template can ship executable plugin files - the only way author code runs
in jforge:

```yaml
plugins:
  - path: _jforge/ext.py
    entrypoints: [compute, before_render, after_generate]
```

Plugins are stdlib-only Python. They run in a sandboxed WASI guest that can
write only to a scratch directory - there is no network access in v1, and the
generated project itself is out of reach. Before anything executes, jforge
asks for explicit consent (Да (запомнить) / Да (один раз) / Нет); a remembered
consent is stored per repository identity plus the plugin files' content
hash, so any change to the code asks again. `jforge create --trust` approves
a single run non-interactively without storing anything, `--no-trust` aborts
plugin templates outright, and `jforge trust list` / `jforge trust revoke
<identity>` inspect and drop remembered decisions. The security model, its
honest limits and the plugin author contract are documented in
[docs/architecture/plugins.md](docs/architecture/plugins.md).

## Creating a project

The system `git` must be installed and in `PATH`. Authentication is handled
by your own git configuration (credential helpers, ssh-agent, `.ssh/config`)
- jforge never stores secrets.

```bash
# from a git URL (http, https, ssh, git:// or scp-like), `#branch` pins a branch
jforge create --template https://github.com/<user>/my-template.git#main ./my-service
jforge create --template git@github.com:<user>/my-template.git ./my-service

# pre-set variables and skip the corresponding prompts
jforge create --template https://github.com/<user>/my-template.git ./my-service --set service_name=my-service --set port=9090
```

`create` resolves the template URL, collects values for the manifest variables
(`--set` presets first, then defaults, then interactive prompts), renders the
template into the destination folder and prints its path. The destination must
not exist or must be empty; the template source is never modified.

## Cache

Template sources are cached as local clones in the platform data dir
(`<data_dir>/git/<id>`) and refreshed from the remote on every create - when
the remote is unreachable, the saved cache is used as is. Manage the cache
with:

```bash
jforge cache list                 # id, origin (url#branch) and size per entry
jforge cache clean                # drop the whole cache
jforge cache clean https://github.com/<user>/my-template.git#main   # one entry
```
