# Plugins and the security model

A template whose manifest declares no `plugins:` section is **safe by
construction**: jforge only substitutes jinja2 values into file contents and
path segments (see [templates.md](templates.md)), and no author code ever
runs. The `plugins:` section is the single escape hatch, and it is wrapped in
an explicit, layered security model:

```
AST lint (guardrail)  ->  WASI execution (engine-enforced)  ->  consent (trust decision)
```

| Layer | Code | Question it answers |
|---|---|---|
| AST lint | `plugins/lint.py` | Does the code look obviously dangerous? A guardrail, **not** a security boundary. |
| WASI runtime | `plugins/runtime.py` | What can the code actually touch once it runs? Engine-enforced capabilities. |
| Consent + trust | `plugins/runner.py`, `config/trust.py` | Do you trust this author's code to run at all? |

## Layer 1: AST lint - a guardrail, not a boundary

`lint_plugin(path)` runs before any consent or execution. It parses the
plugin with `ast.parse` and rejects:

- imports outside a fixed module allowlist (relative imports are rejected
  too): `math`, `re`, `json`, `string`, `textwrap`, `datetime`, `hashlib`,
  `base64`, `secrets`, `random`, `decimal`, `statistics`, `collections`,
  `itertools`, `functools`, `operator`, `typing`, `dataclasses`, `enum`,
  `uuid`, `time`, `io`, `pathlib`, `csv`, `urllib.parse`, `urllib.request`,
  `http`, `email`, `socket`, `ssl`, `xml.etree.ElementTree`;
- calls of `eval`, `exec`, `compile`, `__import__`, `globals`, `locals`,
  `vars`, `dir`, `breakpoint`, `input`;
- access to any attribute whose name starts with `_` (`__class__`,
  `_globals`, ...);
- string constants that are dunder names (`"__class__"`).

Violations are collected and reported together - one `"{file}:{line}:
запрещено в плагине: ..."` line each - as `PluginLintException`.

Import-form asymmetry, by design: dotted `import a.b.c` forms are checked
by their full name or their top-level segment, while `from a.b import name`
forms resolve to the module `a.b` and must match the allowlist themselves -
so `import xml.etree.ElementTree` passes while
`from xml.etree import ElementTree` does not.

This layer catches accidents and the obvious escape attempts before consent
is ever asked. AST filters cannot see runtime behavior and are bypassable
through the object graph, so lint must never be presented as the reason a
plugin is safe. The boundary is layer 2.

## Layer 2: WASI execution - the actual boundary

`PluginRuntime` runs exactly one operation at a time in a fresh CPython
wasm32-wasi guest (`python.wasm` plus the bundled standard library):

- `plugins/vendor.py` provisions the guest once: a pinned CPython wasm build
  is downloaded, verified against a frozen SHA-256 and cached in the
  platform cache dir.
- The worker and a copy of the plugin file are staged per operation and
  preopened **read-only**; the caller-provided `scratch` directory is the
  only read-write preopen. There is no ambient authority and no other
  filesystem access.

| Guest path | Contents | Access |
|---|---|---|
| `/python` | bundled guest environment | read-only |
| `/jforge` | staged worker + plugin copy | read-only |
| `/scratch` | per-operation scratch directory | read-write |

Every operation is bounded by a wall-clock timeout (default 30 seconds,
enforced with wasmtime epoch interruption plus a watchdog thread for guests
still blocked in WASI syscalls). A guest trap or timeout maps to
`PluginExecutionException`; a malformed or missing worker answer maps to
`PluginProtocolException`.

**Network is declared-but-unavailable in v1.** The pinned wasm32-wasi guest
has no working socket support on wasmtime, so a declared `network`
capability validates fine but any plugin run requesting it raises
`PluginNetworkUnavailableException`. Plugins must not rely on network I/O.

The guest environment is **stdlib-only**: plugins see the bundled standard
library and nothing else.

### Honest limits

WASI enforces filesystem and network capabilities at the engine level, but
it is not a guarantee of total safety. Residual risks remain:

- bugs in the wasmtime engine itself;
- side channels;
- resource exhaustion inside the guest - mitigated by the per-operation
  timeout, not by CPU/memory quotas in v1;
- **per-operation startup cost** - every plugin operation compiles and
  starts a fresh `python.wasm` guest; v1 has no module cache or AOT cache,
  so a multi-second latency per operation is plausible;
- **a timed-out guest is abandoned, not killed** - its daemon thread stays
  alive until the blocked WASI syscall returns; the error's
  "был прерван" wording is the user-facing approximation of that moment.

The stack is layered precisely so no single layer has to be perfect: lint
catches accidents, WASI constrains what running code can touch, and consent
stays the trust decision about whose code runs.

## Layer 3: consent and the trust store

`PluginRunner` owns the whole trust decision, in this pinned order:

1. `--no-trust` aborts whenever the template declares plugins - stored
   trust and prompts never override it.
2. A stored trust decision is honoured silently.
3. An interactive session is asked for consent:
   Да (запомнить) / Да (один раз) / Нет.
4. `--trust` grants a one-shot approval for this run only - it is never
   persisted (CI passes it on every run). On an interactive terminal the
   prompt above comes first; the flag is the non-interactive path.
5. Anything else fails closed with `UntrustedPluginException` - this is
   what a non-TTY run hits when no matching trust is stored.

The consent prompt names the template, the repository identity, the plugin
files and the declared capabilities, and states that variable values except
`password` are passed to the plugin.

### What "запомнить" stores

A remembered decision is one entry in `<data_dir>/trust.json` (the same
platform data dir as `config.json`), keyed by the repository identity
string **plus a SHA-256 hash over the plugin files** (sorted relative
names; each file contributes name + NUL + bytes). Before every execution
the current hash is recomputed:

- same identity + same hash - trusted, no prompt;
- any change to the plugin set (content, a renamed file, an added or
  removed file) - the key no longer matches and consent is asked again.

Remembered consent therefore never covers new code. Within one `create`
run consent is asked at most once: the `(identity, hash)` grant is reused
between the pre-render and post-render seams.

### Inspecting and revoking

```bash
jforge trust list               # identity - hash prefix (since date)
jforge trust revoke <identity>  # drop all entries for that identity
```

After a revoke, the next run re-asks consent.

## Plugin author contract

A plugin is a **stdlib-only Python file** declared in the manifest:

```yaml
plugins:
  - path: _jforge/ext.py
    entrypoints: [compute, before_render]
    capabilities: []              # only "network" exists today; unavailable in v1
```

Declare only the entrypoints you actually define; running an entrypoint the
file does not implement is an execution error. The three entrypoints:

| Entrypoint | Signature | When it runs | Returns |
|---|---|---|---|
| `compute` | `(values, scratch)` | after computed/maven resolution | `dict[str, str]`, merged into values |
| `before_render` | `(values, scratch)` | after all `compute` ops, before rendering | `dict[str, str]`, merged into values |
| `after_generate` | `(dest, values, scratch)` | after the project is generated | `None` |

Payload semantics:

- `values` is `dict[str, str | list[str]]`: multiselect variables travel as
  native JSON arrays of strings; scalar variables as strings.
  **`password`-kind values are excluded** and never leave the host process.
- Results of `compute`/`before_render` merge into `values` and must be
  `dict[str, str]` — a plugin never returns lists (strict decoding rejects
  them). Later entrypoints and the rendering itself see the merged values
  (still without password values).
- `scratch` is a fresh per-operation directory (`pathlib.Path`) and the
  only location a plugin can write to.
- `after_generate` is **observation-only**: the destination crosses as the
  reserved payload key `dest` (a string path; it shadows any user variable
  named `dest`), and the guest has no writable preopen for it - a plugin
  can look at the path but cannot touch the generated project.
- An `after_generate` failure is reported as an error with a non-zero exit
  ("Проект создан, но пост-хук упал"); the generated project stays in
  place and is never rolled back. This includes the declared-but-unavailable
  `network` capability: on the post seam
  `PluginNetworkUnavailableException` is remapped into
  `PluginExecutionException` (original text preserved), so the same
  post-failure contract holds. Pre-render, the network error surfaces
  unchanged - no project exists yet at that point.

Authors implement no transport: the staged guest worker reads one JSON
request from stdin and writes one JSON response line to stdout (protocol
version 1). Errors inside a plugin - at import time or inside an
entrypoint - come back as `PluginExecutionException` with the plugin's
message; tracebacks go to the guest stderr. A minimal plugin:

```python
def compute(values, scratch):
    return {"greeting": f"Hello, {values['service_name']}!"}
```

## Where plugins run in `jforge create`

```
ask_variables            --set presets -> defaults -> interactive prompts
  -> computed resolution (topological, sandboxed jinja2)
  -> maven resolution (--set pins skip the fetch)
  -> [plugins] lint -> consent -> compute -> before_render
  -> render_template
  -> [plugins] after_generate
```

Templates without `plugins:` never reach lint, consent or execution.

## Exceptions (`exceptions/plugins/`)

One class per file, re-exported from `__init__.py`:

- `PluginLintException` - lint violations, one `file:line` entry per rule.
- `PluginExecutionException` - timeout, guest trap, plugin failure, unusable
  `python.wasm` asset, failed `after_generate`.
- `PluginProtocolException` - malformed or missing worker response, or a
  result that is not a map of strings.
- `PluginNetworkUnavailableException` - a run requested `network` (always,
  in v1). Pre-render it surfaces unchanged; on the post seam it is
  remapped into `PluginExecutionException`.
- `UntrustedPluginException` - the pinned trust resolution failed closed.

All user-facing messages are in Russian.
