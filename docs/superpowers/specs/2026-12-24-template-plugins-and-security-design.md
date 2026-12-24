# Design: Template-author extensions and the layered security model

- **Date:** 2026-12-24
- **Status:** draft, awaiting owner approval
- **Scope:** project (new manifest capabilities, new `plugins/` subsystem, trust model)

## Intent and why

Template authors need more than the current string variables:

1. **Computed values** derived from user input — e.g. `group_id` → path
   segments — without `.replace()` boilerplate in every template file.
2. **Maven repository integration**: fetch actual artifact versions to insert
   into generated documents (requires httpx).
3. **(In theory)** custom prompts not covered by the manifest model.

Today jforge is *safe by construction*: the manifest is only `meta` + string
variables, rendering is a single jinja2 `Environment` (`StrictUndefined`)
substituting values into file contents and path segments, and rendered path
segments are sanitized (no `..`, `:`, empty parts). No template can execute
code. Granting authors code execution removes that property, so the security
model must become explicit instead of implicit.

## Goals

- Authors can declare computed variables via jinja expressions evaluated in a
  sandboxed environment.
- A built-in `maven` variable type (network metadata fetch, **no author code**).
- Built-in declarative prompt kinds: choice, confirm, int/float, password.
- An explicitly declared plugin escape hatch (manifest `plugins:` section) for
  logic the core cannot express.
- Honest, layered security for plugins: AST lint (guardrail) → WASI/wasmtime
  execution (engine-enforced capabilities) → explicit consent persisted per
  repository identity plus plugin content hash (`jforge trust`).
- Templates without `plugins:` stay safe-by-construction: zero code execution,
  zero consent friction.

## Non-goals (v1)

- Plugin-provided interactive prompt kinds — prompts stay declarative in v1.
- Container / microVM isolation (Docker on the user's machine is unacceptable).
- Plugin signing, marketplace, cross-template dependencies.
- A subprocess fallback runtime: the WASI runtime is the only execution path
  in v1 (the JSON stdio protocol and the worker boundary stay
  runtime-agnostic, so a plain-subprocess dev mode can be added later without
  protocol changes).

## Anti-goals (failure even if it "works")

- Executing any author code without explicit consent and per-identity trust
  persistence.
- Presenting AST lint or a "restricted interpreter" as a security boundary.
  (`rexec`/`Bastion` were removed from the stdlib for this reason; `pysandbox`
  was abandoned by its author; `RestrictedPython` documents itself as not a
  security boundary; escapes go through the object graph —
  `().__class__.__base__.__subclasses__()`, `gc.get_objects()`, shared
  `sys.modules` — not through `import`.)
- Breaking safe-by-construction for templates that declare no plugins.

## Constraints

- Layered architecture per `docs/architecture/overview.md`: `dto`, `enums`,
  `exceptions` stay dependency-free; dependencies flow cli → service →
  repository/template/plugins → foundations.
- User-facing strings in Russian; identifiers and comments in English.
- pydantic v2 for manifest validation; exceptions grouped by domain, one class
  per file; tests mirror `src/`; uv + pytest; Conventional Commits.
- httpx enters only as an optional dependency (extra), keeping the core lean.
- The WASI runtime stack (wasmtime-py + `python.wasm` + stdlib) ships as a
  core dependency; the tens-of-MB size increase is accepted (owner decision).
- Windows-first for the primary user; must stay cross-platform for git
  repository providers.

## Approaches considered

**A. Declarative-only core (no author code at all).** Computed values via
jinja expressions, `maven` as a built-in variable type, declarative prompt
kinds. Maximum security; every new author need becomes a jforge release.
Chosen — as *the core* that covers the owner's three use cases without any
code — but not as the whole answer: an escape hatch is still needed for logic
the core cannot anticipate.

**B. In-process hooks à la cookiecutter/copier.** Import author modules into
the jforge process, call them through a narrow API. Full flexibility, zero
isolation: shared interpreter state, monkeypatching, host crashes, silent
arbitrary code. Rejected as the execution model.

**C. Two-layer model (chosen).** Declarative core as the main path; an
explicitly declared plugin subsystem as the escape hatch, executed with the
layered stack below.

Execution-runtime sub-decision inside C (discussed at length with the owner):

| Option | Verdict |
|---|---|
| "Own interpreter" / restricted-import VM in CPython | Rejected as a security boundary (rexec/pysandbox/RestrictedPython dead ends; AST filters are bypassed via the object graph, and cannot see DoS). Kept only as the AST-lint guardrail layer. |
| Subprocess + capability IPC | Superseded: its protocol and worker boundary are kept (runtime-agnostic), but it is no longer an execution path. Cannot enforce network/fs restrictions. |
| WASI (wasmtime + `python.wasm`) | **Chosen, in v1 scope** (owner decision; originally the v2 target): real engine-enforced capabilities under the same manifest contract. Recon (2026-12): `wasi:sockets` is fully implemented in wasmtime with deny-by-default grants; CPython targets wasm32-wasi at tier 2 with packaging helpers for `python.wasm` distribution. |
| Containers / microVMs | Rejected: requires Docker on the user machine, painful on Windows, overkill for a scaffolding CLI. |

## The design

### 1. Manifest schema (`dto/template/manifest.py`)

```yaml
meta:
  name: my-template
  description: ...
variables:
  - name: group_id
    prompt: "GroupId проекта"
  - name: group_path                  # computed variable — derived, never asked
    computed: "{{ group_id | replace('.', '/') | lower }}"
  - name: spring_web                  # built-in typed variable — no author code
    type: maven
    artifact: org.springframework.boot:spring-boot-starter-web
    repo: https://repo1.maven.org/maven2
    channel: release                  # release | latest | snapshot
  - name: license                     # declarative prompt kinds
    kind: choice                      # text | choice | confirm | int | float | password
    options: [MIT, Apache-2.0]
    default: MIT
plugins:                              # optional; the only way code ever runs
  - path: _jforge/ext.py
    entrypoints: [compute, before_render, after_generate]
    capabilities: [network]
```

DTO validation rules (shape only; expression analysis lives outside the DTO):

- `computed` is mutually exclusive with `type` and `kind`, and with the
  interactive fields (`prompt`, `default`): a computed variable is derived, not
  asked.
- Variable `name` uniqueness across all entries (existing validator, extended).
- Plugin `path` must be relative, stay inside the template root (no `..`, no
  absolute paths), and declared `entrypoints` come from the fixed set.
- DTOs stay pure: no I/O, no AST parsing, no expression walking.

### 2. Computed variables (core, safe)

- Evaluated with `ImmutableSandboxedEnvironment` (`StrictUndefined`) after
  `ask_variables` collects the plain values, in dependency order (topological
  over references between computed expressions); cycles are reported as a
  manifest error (cycle detection happens in `template/` or service code, not
  in the DTO).
- Results join `values` and are usable in file contents, path segments, and
  other computed expressions.
- Core ships a documented allow-list of safe filters (jinja builtin filters
  plus a small set such as `slugify`/`regex_replace` — exact set is a builder
  decision).
- All template rendering (not only computed) switches to a sandboxed
  environment class — defense in depth; `StrictUndefined` and
  `keep_trailing_newline` semantics are preserved, existing templates render
  identically.

### 3. Maven variable type (core, no author code)

- After other variables are collected, jforge fetches `maven-metadata.xml`
  from the declared `repo` via httpx and resolves the version per `channel`
  (`release` → `<release>`, `latest` → `<latest>`; snapshot semantics are a
  builder decision, documented).
- The resolved version string becomes the variable value, usable as
  `{{ spring_web }}`.
- httpx lives behind an extra (`jforge[maven]`); if absent → clear Russian
  error telling the user to install it.
- The fetch logs an informational line naming the URL (the URL comes from the
  user's own manifest, so no trust decision is needed — this is data, not
  code).
- Network failure, timeout or missing artifact → explicit error, generation
  aborts. No silent fallback versions.

### 4. Declarative prompt kinds (core)

- `kind` selects a `Prompt[T]` implementation in `cli/prompts/` via the
  existing registry pattern (one new implementation per kind).
- `--set` presets still bypass interactive prompting; preset values are
  validated against the kind (e.g. `int` parse, choice membership) with
  Russian error messages.
- `--set` name-space rules: computed variables are **reserved** — a preset
  targeting a computed variable is a validation error (a value is either
  derived or explicitly given, never both). `type: maven` variables accept a
  preset, which pins the value and skips the network fetch (useful in
  CI/offline runs).

### 5. Plugin subsystem (the escape hatch)

New package `src/jforge/plugins/`:

- `lint.py` — the AST layer. Runs before consent: `ast.parse`, then reject
  dangerous constructs (imports outside an allow-list, dunder attribute
  access, `eval`/`exec`, etc. — exact ruleset is a builder decision) with
  precise Russian errors (file, line). The docs must state plainly: lint is a
  guardrail and diagnostics layer, **not** a security boundary.
- `protocol.py` — JSON messages over stdio between jforge and the plugin
  worker: request `{op, name, payload}`, response `{ok, result | error}`;
  versioned (`protocol_version`) so the same contract is reused by any
  runtime — the WASI guest worker speaks it unchanged. Ops map to entrypoints:
  - `compute(values) -> dict` — derive extra values;
  - `before_render(values) -> dict` — mutate/augment values before rendering;
  - `after_generate(dest, values) -> None` — post-generation actions.
- `runtime.py` — WASI execution via `wasmtime-py`, in v1 scope (owner
  decision; see Approaches): the plugin worker module runs inside a bundled
  CPython `python.wasm` (wasm32-wasip2 preferred, WASI 0.2; the builder pins
  an upstream/community build and its version). The same `protocol.py` JSON
  stdio messages are used; the worker code is identical to what a plain
  subprocess would run, so a subprocess dev mode can be added later without
  protocol changes.
  - **Enforced capabilities** — this is what makes WASI the security
    boundary: filesystem = only the scratch dir preopened read-write (plus
    the plugin dir read-only); network = `wasi:sockets` granted only when
    `network` is declared, otherwise socket creation fails inside the
    sandbox; no ambient authority.
  - Per-op timeouts; a guest trap or abort → `PluginExecutionException`.
  - Wasmtime AOT/module cache in the platform cache dir to keep per-op
    startup acceptable (builder decides details).
  - The guest environment is ours: **plugins are stdlib-only in v1** (the
    bundled stdlib; upstream packaging already strips test suite, tkinter,
    curses, multiprocessing). Vendoring popular libraries is a future
    decision. Note: `type: maven` resolution runs in the host process with
    real httpx and does not depend on guest sockets.
  - WASI level: 0.2 (wasip2) is the target because `wasi:sockets` is a
    Preview 2 API. If the bundled CPython build turns out to be wasip1-only,
    v1 ships with `network` declared-but-unavailable (clear error at plugin
    run time); the builder verifies the exact triple during implementation.
  - Weight accepted by the owner during design: jforge grows by the wasmtime
    engine, `python.wasm` and the stdlib — tens of MB, shipped as a core
    dependency (an opt-in extra would create half-installed states for a
    core feature).
- Trust persistence (see §6) lives in `config/` or `plugins/trust.py` —
  builder decides.

**Honest limits (must appear in user docs):** WASI enforces filesystem and
network capabilities at the engine level, but it is not a guarantee of total
safety: bugs in wasmtime itself, side channels, and resource exhaustion
inside the guest (mitigated by per-op timeouts; CPU/memory limits are a
builder decision) remain residual risks. Lint stays a guardrail; consent
stays the trust decision about *whose code* runs. The v1 stack is: lint
(accidents + diagnostics) → WASI (engine-enforced capabilities) → consent
(trust in the author).

**Payload contract:** `values` remain `dict[str, str]`. Password-kind values
are **excluded** from plugin payloads in v1 (documented in the consent UI: the
plugin receives all values *except* secrets); a future `secrets` capability
may expose them explicitly, probably only to `after_generate`.

### 6. Trust and consent (the v1 security model)

`create` flow when the manifest declares plugins:

1. lint the plugin files — failures abort with author-directed Russian
   messages;
2. consent prompt: "Шаблон '<name>' из '<repo identity>' содержит исполняемый
   код: <files>. Возможности: network. Доверять и выполнить?" with options
   Да (запомнить) / Да (один раз) / Нет;
3. a remembered decision is persisted in the platform data dir (same dir as
   `config.json`; separate `trust.json` or a config section — builder
   decides), keyed by the repository identity tuple that `RepositoryManager`
   already uses for dedup **plus a content hash of the plugin files**
   (SHA-256 over the sorted, concatenated plugin file bytes);
4. before every plugin execution the current hash is recomputed; a mismatch
   (the code changed on the branch) invalidates the stored trust and
   re-triggers consent — remembered consent never covers new code. This
   follows directly from the anti-goal "no execution of author code without
   explicit consent": consent to old bytes is not consent to new ones.

- `--trust` is a **one-shot** approval for the current run only; it never
  writes to the trust store (CI passes `--trust` on every run). `--no-trust`
  aborts if plugins are present.
- Non-TTY runs are fail-closed: plugins present, no stored matching trust and
  no `--trust` → abort with `UntrustedPluginException`.
- New `jforge trust` command: `list`, `revoke <identity>`; Russian output
  (`list` shows the identity and when the hash was remembered).
- Templates without `plugins:` never reach any of this.
- v1 note: `create <url>` without a branch yields identity `(git, url, None)`,
  so the same repo registered with an explicit branch forms a separate trust
  key; acceptable for v1 (builder may normalize).

### 7. Exceptions

`exceptions/plugins/`, one class per file, re-exported from `__init__.py`:
`PluginLintException`, `PluginExecutionException`, `PluginProtocolException`,
`UntrustedPluginException`. Low-level errors re-raised with `from`.

### 8. Service orchestration

`GenerationService.generate` seam order:
variable specs → `ask_variables` (presets → defaults → prompts) → computed
resolution → maven resolution → (if plugins: lint → consent → `compute` /
`before_render`) → `render_template` → (if plugins: `after_generate`).

Failure semantics: a maven resolution failure aborts generation before any
output exists (staging cleanup as today). An `after_generate` failure happens
when the project is already fully generated and moved into `dest`; it is
reported as an error with a non-zero exit code, and the generated project
**stays in place** — the message states explicitly that generation succeeded
but the post-hook failed. Rollback of a completed generation is deliberately
not attempted.

Exact internal seams are left to the builder.

### 9. Testing

Unit tests mirror `src/`:

- manifest validation: computed exclusivity, cycles, plugin path safety;
- lint: positive and negative fixtures, including known escape attempts
  (dunder chains, `getattr` string-assembly, `eval`);
- protocol round-trip and error paths;
- computed resolution order and cycle detection;
- maven resolution with a mocked httpx transport (incl. offline and bad
  metadata);
- WASI runtime: scratch-dir preopen visibility, network denial without the
  capability vs success with it (loopback fixture), timeout and guest-trap
  handling, stdlib-only import environment, protocol over guest stdio.
- trust store and consent flow (questionary stubs);
- renderer parity after the sandboxed-environment switch.

A fixtures tree with sample templates (safe; lint-failing; plugin-using).

### 10. Docs

- Update `docs/architecture/overview.md` (module table, `create` flow) and
  `templates.md` (manifest reference).
- New `docs/architecture/plugins.md`: the security model, the honest limits,
  the WASI execution model, and the plugin author contract (entrypoint
  signatures, protocol, stdlib-only guest environment).
- Author-facing README section in the repo's existing language/style.

### 11. Compatibility

Existing manifests (`meta` + plain `variables`) validate and generate exactly
as before. No `plugins:` section → no new behavior except the (invisible)
sandboxed environment class swap.

## What's left to the builder

- Exact lint ruleset and the builtins allow-list.
- Exact filter allow-list for computed expressions.
- Trust storage shape (`trust.json` vs config section).
- Maven snapshot-channel semantics; httpx timeout defaults.
- Choice and version pinning of the bundled CPython wasm32-wasi build
  (upstream vs community; wasip2 vs wasip1 availability), wasmtime engine
  limits (memory/CPU) and AOT cache configuration.
- Worker packaging details (worker module layout inside the guest).
- Seam placement for computed/maven resolution inside `GenerationService`.
- Prompt registry wiring details.
