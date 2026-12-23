# jforge

`jforge` is a command-line tool for bootstrapping new projects from ready-made
templates. A user registers one or more **template repositories** (local folders
or git remotes), then generates a project from a chosen template.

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
```

## Registering template repositories

A template lives in a **template repository** - one template per repository,
with a manifest at its root. Register the repositories you use so `jforge
create` can offer them for interactive selection:

```bash
jforge repo add         # interactive: pick "git" or "local folder" and answer the prompts
```

Repository metadata is persisted as JSON in the platform data dir
(`<data_dir>/config.json`); git credentials, when needed, are stored in the
system keyring - never in the config file.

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
    answer provides one.

Variable values are substituted with jinja2 in **both** file contents and
file/folder names, so a template may contain paths like
`{{ service_name }}/README.md`.

## Creating a project

```bash
# from a local template folder
jforge create C:/templates/my-template ./my-service

# from a git URL (http, https, ssh, git:// or scp-like)
jforge create https://github.com/<user>/my-template.git ./my-service
jforge create git@github.com:<user>/my-template.git ./my-service

# interactively pick one of the registered repositories
jforge create

# pre-set variables and skip the corresponding prompts
jforge create C:/templates/my-template ./my-service --set service_name=my-service --set port=9090
```

`create` resolves the source (a local path, a git URL, or an interactive pick
from the registered repositories), collects values for the manifest variables
(`--set` presets first, then defaults, then interactive prompts), renders the
template into the destination folder and prints its path. The destination must
not exist or must be empty; the template source is never modified.
