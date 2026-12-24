# Template Plugins & Layered Security Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let template authors declare computed variables, Maven-resolved variables, declarative prompt kinds, and (explicitly declared, consent-gated) Python plugins executed inside a WASI sandbox.

**Architecture:** Two layers per the spec. Declarative core (computed via jinja in `ImmutableSandboxedEnvironment`, built-in `maven` type, declarative prompt kinds) covers common needs without author code. The `plugins:` manifest section is the only way author code runs: AST lint → engine-enforced WASI execution (wasmtime + `python.wasm`) → consent persisted per repo identity + plugin content hash.

**Tech Stack:** Python 3.14, typer, pydantic v2, jinja2 (sandbox), httpx (extra `maven`), wasmtime-py + CPython `python.wasm` (WASI 0.2), pytest, uv.

**Spec:** `docs/superpowers/specs/2026-12-24-template-plugins-and-security-design.md`

## Global Constraints

- User-facing strings in Russian; identifiers/comments in English.
- `dto/` stays pure: no I/O, no AST parsing, no network. Validation only.
- Exceptions: domain-grouped `exceptions/<domain>/`, one class per file, re-exported from `__init__.py`; re-raise low-level errors with `from`.
- Dependencies flow cli → service → plugins/repository/template → foundations (`dto`, `enums`, `exceptions`). Foundations never import upper layers. `template/` must not import `cli/`.
- httpx is an optional extra: `[project.optional-dependencies] maven = ["httpx>=0.28"]`.
- `wasmtime` is a core dependency (owner decision).
- Unit tests never touch the real network: maven via `httpx.MockTransport`, network-capability tests via loopback fixtures only.
- Values are strings everywhere: `dict[str, str]` until render.
- Conventional Commits; run `uv run pytest` before considering a task done.

## Review Focus

1. **Plugin code changed after consent** — the remembered trust must not cover new bytes; expect a re-prompt. → test `test_hash_mismatch_reprompts` (Task 11).
2. **Non-TTY run of a plugin template without `--trust`** — must abort with `UntrustedPluginException`, zero code execution. → test `test_non_tty_fail_closed` (Task 11).
3. **`--set` on a computed variable** — must be a validation error, never a silent override. → test `test_preset_on_computed_raises` (Task 3).
4. **Password values leaking to plugins** — payload must exclude password-kind values. → test `test_password_values_excluded_from_payload` (Task 11).
5. **Cyclic computed expressions** (`a` refs `b` refs `a`) — manifest-stage error, not a hang. → test `test_computed_cycle_raises` (Task 3).

---

### Task 1: Manifest DTO extension

**Files:**
- Modify: `src/jforge/dto/template/manifest.py`
- Test: `tests/test_dto/test_manifest.py`

**Interfaces:**
- Produces (used by tasks 3–12):
  - `TemplateVariable` fields: `kind: Literal["text","choice","confirm","int","float","password"] | None = None`, `options: list[str] | None = None`, `computed: str | None = None`, `type: Literal["maven"] | None = None`, `artifact: str | None = None`, `repo: str | None = None`, `channel: Literal["release","latest","snapshot"] | None = None`
  - `PluginSpec(BaseModel)`: `path: str`, `entrypoints: list[Literal["compute","before_render","after_generate"]] = []`, `capabilities: list[Literal["network"]] = []`
  - `TemplateManifest.plugins: list[PluginSpec] = []`
- Validators (all messages Russian):
  - variable `name` uniqueness (existing) — now across all entries;
  - exclusivity: `computed` XOR `type` XOR `kind`-ish (a variable is derived, typed, or asked — never two); `computed` forbids `prompt`/`default`/`kind`/`options`; `type` forbids `prompt`/`default`/`kind`/`computed`;
  - `type == "maven"` requires `artifact` and `repo`;
  - `kind == "choice"` requires non-empty `options`, and `default` (if set) ∈ `options`;
  - `channel` only allowed together with `type`;
  - `PluginSpec.path` shape: non-empty, not absolute, posix relative path, no `..` part (existence is checked later, not here — DTO is pure).

- [ ] **Step 1: Write failing tests** in `tests/test_dto/test_manifest.py` (follow its existing style): `test_computed_variable_valid`, `test_computed_with_prompt_rejected`, `test_maven_requires_artifact_and_repo`, `test_choice_requires_options_and_default_in_options`, `test_duplicate_names_still_rejected`, `test_plugin_path_rejects_absolute_and_dotdot`, `test_channel_requires_type`.
- [ ] **Step 2: Run** `uv run pytest tests/test_dto/test_manifest.py -v` → expect FAIL (new fields rejected/absent).
- [ ] **Step 3: Implement** the fields and `model_validator(mode="after")` checks in `manifest.py`.
- [ ] **Step 4: Run** same command → PASS; then `uv run pytest` → no regressions.
- [ ] **Step 5: Commit** `feat: extend manifest dto with computed, maven, prompt kinds and plugins`

### Task 2: Sandboxed rendering + safe filters

**Files:**
- Modify: `src/jforge/template/renderer.py` (module-level `_ENV`)
- Create: `src/jforge/template/filters.py`
- Test: `tests/test_template/test_renderer.py`, `tests/test_template/test_filters.py`

**Interfaces:**
- Produces: `filters.SAFE_FILTERS: dict[str, Callable[..., str]]` with `"slugify"` (`str → lower, non [a-z0-9]+ → "-", strip "-"`) and `"regex_replace"` (args `value, pattern, replacement`).
- renderer `_ENV` becomes `ImmutableSandboxedEnvironment(undefined=StrictUndefined, keep_trailing_newline=True)`; behavior otherwise unchanged.

- [ ] **Step 1: Failing tests**: `test_slugify_basic` (`"My.App v2!" → "my-app-v2"`), `test_regex_replace` (`regex_replace("a.b", r"\.", "/") == "a/b"`), renderer parity `test_render_parity_after_sandbox` (render a fixture template with `{{ name | upper }}` and a path segment; assert same output as before) and `test_sandbox_blocks_dangerous_expr` (template content `{{ ''.__class__ }}` raises `TemplateRenderException`, not `SandboxedError` — existing try/except must map it).
- [ ] **Step 2: Run** `uv run pytest tests/test_template -v` → FAIL.
- [ ] **Step 3: Implement** `filters.py` and swap `_ENV` (import from `jinja2.sandbox`); extend the exception tuple in `_render_file`/`_render_segment` if the sandbox raises a new exception type not covered (`SecurityError`).
- [ ] **Step 4: Run** `uv run pytest tests/test_template tests/test_service -v` → PASS.
- [ ] **Step 5: Commit** `feat: render templates in immutable sandboxed environment with safe filters`

### Task 3: Computed variables

**Files:**
- Create: `src/jforge/template/computed.py`
- Create: `src/jforge/exceptions/template/computed_cycle_exception.py`, `computed_render_exception.py`; update `src/jforge/exceptions/template/__init__.py`
- Create: `src/jforge/exceptions/prompt/computed_preset_exception.py`, update `src/jforge/exceptions/prompt/__init__.py`
- Modify: `src/jforge/cli/prompts/variables/__init__.py`
- Test: `tests/test_template/test_computed.py`, `tests/test_cli/test_prompts/test_variables.py`

**Interfaces:**
- Produces:
  - `template.computed.resolve_computed(specs: Sequence[TemplateVariable], values: dict[str, str]) -> dict[str, str]` — topological order over references between `computed` expressions (regex-extract `{{ var }}` names or render-and-detect via `StrictUndefined`; implementer picks one), each expression rendered once in `ImmutableSandboxedEnvironment` with `SAFE_FILTERS`; raises `ComputedCycleException` (cycle, Russian message listing the cycle) and `ComputedRenderException` (render/undefined error, message `Ошибка вычисления '{name}': {detail}`).
  - `ask_variables` contract change: specs with `computed` set are skipped entirely (never asked, never required); a preset key targeting a computed variable raises `ComputedVariablePresetException` (`Переменная '{name}' вычисляется автоматически и не задаётся через --set`); maven specs (`type` set) are also skipped (resolved later) — preset on maven is recorded into `values` as-is (pin semantics, Task 4 consumes absence vs presence).

- [ ] **Step 1: Failing tests**: `test_computed_resolves_chain` (`group_id="a.b"` → `computed "{{ group_id | replace('.', '/') | lower }}"` → `"a/b"`), `test_computed_of_computed`, `test_computed_cycle_raises` (`a: "{{ b }}"`, `b: "{{ a }}"` → `ComputedCycleException`), `test_computed_render_error_raises` (`"{{ group_id | missing_filter }}"` → `ComputedRenderException`), `test_preset_on_computed_raises`, `test_maven_skipped_without_prompt`, `test_maven_preset_recorded`.
- [ ] **Step 2: Run** `uv run pytest tests/test_template/test_computed.py tests/test_cli/test_prompts/test_variables.py -v` → FAIL.
- [ ] **Step 3: Implement** `computed.py` and the `ask_variables` branch changes.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: computed variables resolved in sandboxed jinja`

### Task 4: Maven variable type

**Files:**
- Create: `src/jforge/template/maven.py`
- Create: `src/jforge/exceptions/template/maven_resolution_exception.py`, `maven_extra_missing_exception.py`; update `src/jforge/exceptions/template/__init__.py`
- Modify: `pyproject.toml` (`[project.optional-dependencies] maven = ["httpx>=0.28"]`)
- Test: `tests/test_template/test_maven.py`

**Interfaces:**
- Consumes: `TemplateVariable` (task 1).
- Produces: `template.maven.resolve_maven(specs: Sequence[TemplateVariable], values: dict[str, str], transport: "httpx.BaseTransport | None" = None) -> dict[str, str]` — for every maven spec whose `name` is absent from `values`: build metadata URL `{repo}/{group.replace('.','/')}/{artifact_id}/maven-metadata.xml`, GET with timeout 10 s, parse XML, `channel == "release"` → `<release>` text, `"latest"` → `<latest>` text, `"snapshot"` → `MavenResolutionException("Канал 'snapshot' пока не поддерживается")`; fills `values[name] = version`. Missing artifact/bad XML/non-200 → `MavenResolutionException`. `httpx` import error → `MavenExtraMissingException("Установите extra: uv add jforge[maven]")`. Network failures → `MavenResolutionException`. Tests pass `httpx.MockTransport`.

- [ ] **Step 1: Failing tests** with `MockTransport` fixtures: `test_release_channel_resolved`, `test_latest_channel_resolved`, `test_preset_skips_fetch` (transport assert not called), `test_snapshot_unsupported`, `test_http_error_raises`, `test_missing_extra_raises` (monkeypatch builtins/import to hide httpx).
- [ ] **Step 2: Run** `uv run pytest tests/test_template/test_maven.py -v` → FAIL.
- [ ] **Step 3: Implement** `maven.py` (stdlib `xml.etree.ElementTree` for parsing); add the extra to `pyproject.toml`; `uv sync`.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: maven variable type resolves versions via httpx`

### Task 5: Declarative prompt kinds

**Files:**
- Modify: `src/jforge/cli/prompts/variables/__init__.py`
- Create: `src/jforge/exceptions/prompt/invalid_preset_value_exception.py`, update `exceptions/prompt/__init__.py`
- Test: `tests/test_cli/test_prompts/test_variables.py`

**Interfaces:**
- Consumes: `kind`/`options` (task 1); existing `ask_variables` contract.
- Produces: kind dispatch inside `ask_variables` (interactive TTY branch): `text` → `questionary.text`; `choice` → `questionary.select(options=spec.options)`; `confirm` → `questionary.confirm`, stored as `"true"`/`"false"`; `int`/`float` → `questionary.text` + parse; `password` → `questionary.password`. Preset values are validated against the kind: `int`/`float` parse, `choice` membership, `confirm` ∈ `{"true","false"}`; failure → `InvalidPresetValueException` (`Некорректное значение --set {name}=...: {причина}`). Defaults: `confirm` default parsed from `"true"/"false"`; non-TTY semantics unchanged (default or `MissingVariableValueException`). `password` values live in `values` like any string (payload exclusion is Task 11's job).

- [ ] **Step 1: Failing tests** (questionary `ask()` monkeypatched as in existing tests): `test_choice_prompt_selects_option`, `test_confirm_stores_true_false`, `test_int_preset_parses`, `test_int_preset_invalid_raises` (`InvalidPresetValueException`), `test_choice_preset_not_in_options_raises`, `test_confirm_preset_membership`, `test_password_prompt_used`, `test_kind_default_in_non_tty`.
- [ ] **Step 2: Run** `uv run pytest tests/test_cli/test_prompts/test_variables.py -v` → FAIL.
- [ ] **Step 3: Implement** the dispatch (a small `if/elif` chain inside the interactive branch; no new Prompt classes needed — the repository `Prompt[T]` ABC stays for repository flows).
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: declarative prompt kinds for manifest variables`

### Task 6: Plugin lint (AST guardrail)

**Files:**
- Create: `src/jforge/exceptions/plugins/__init__.py`, `plugin_lint_exception.py`, `plugin_execution_exception.py`, `plugin_protocol_exception.py`, `untrusted_plugin_exception.py`, `plugin_network_unavailable_exception.py` (each: `class X(Exception)` with English docstring, like `exceptions/template/template_render_exception.py`)
- Create: `src/jforge/plugins/__init__.py`, `src/jforge/plugins/lint.py`
- Test: `tests/test_plugins/__init__.py`, `tests/test_plugins/test_lint.py`

**Interfaces:**
- Produces:
  - `_ALLOWED_MODULES: frozenset[str]` = `{"math","re","json","string","textwrap","datetime","hashlib","base64","secrets","random","decimal","statistics","collections","itertools","functools","operator","typing","dataclasses","enum","uuid","time","io","pathlib","csv","urllib.parse","urllib.request","http","email","socket","ssl","xml.etree.ElementTree"}` (guardrail only — the engine enforces the real boundary).
  - `lint_plugin(path: Path) -> None` — parses with `ast.parse`; collects ALL violations then raises `PluginLintException` once, message = lines `"{path.name}:{lineno}: запрещено в плагине: {что}"` joined by `\n`. Rules:
    1. `import X` / `from X import ...`: top module ∈ `_ALLOWED_MODULES`; relative import (`level > 0`) denied;
    2. any `Attribute.attr` starting with `_` (covers dunders, `_protected`);
    3. call of names `{"eval","exec","compile","__import__","globals","locals","vars","dir","breakpoint","input"}`;
    4. any string constant matching `^__\w+__$` (kills `getattr` assembly);
    5. `ast.Attribute` on `__builtins__` covered by rule 2; nothing else.

- [ ] **Step 1: Failing tests**: `test_clean_plugin_passes` (uses `math`, `json`, defines functions), `test_bad_import_rejected` (`import os`), `test_dunder_attribute_rejected` (`x.__class__`), `test_dunder_string_constant_rejected` (`getattr(obj, "__class__")`), `test_eval_rejected`, `test_relative_import_rejected`, `test_all_violations_reported` (two violations → both lines in message), `test_syntax_error_rejected` (`SyntaxError` → `PluginLintException`).
- [ ] **Step 2: Run** `uv run pytest tests/test_plugins/test_lint.py -v` → FAIL.
- [ ] **Step 3: Implement** `lint.py` (one `ast.NodeVisitor` subclass; rule table as above).
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: ast lint guardrail for template plugins`

### Task 7: Protocol + self-contained worker

**Files:**
- Create: `src/jforge/plugins/protocol.py`, `src/jforge/plugins/worker.py`
- Test: `tests/test_plugins/test_protocol.py`, `tests/test_plugins/test_worker.py`

**Interfaces:**
- Produces (this is the plugin-author contract; also used by runtime Task 8 and runner Task 11):
  - `protocol.PROTOCOL_VERSION = 1`; pydantic models `OpRequest(protocol_version: int, op: Literal["compute","before_render","after_generate"], name: str, payload: dict[str, str])` and `OpResponse(ok: bool, result: dict[str, str] | None = None, error: str | None = None)` with `encode_request(request) -> str` / `decode_response(raw: str) -> OpResponse` (strict `model_validate_json`; malformed → `PluginProtocolException`).
  - `worker.py` — **self-contained single-file script** (stdlib only, no jforge imports) so it can be staged into any guest dir: usage `python worker.py <plugin_path> <scratch_dir>`; reads ONE JSON request from stdin, imports the plugin file via `importlib.util.spec_from_file_location`, dispatches by `op` to the plugin entrypoint:
    - `compute(values, scratch) -> dict[str, str]`
    - `before_render(values, scratch) -> dict[str, str]`
    - `after_generate(dest, values, scratch) -> None` (`dest` from `payload["dest"]`)
    - writes `{"ok": true, "result": {...}}` / `{"ok": false, "error": "<message>"}` to stdout; tracebacks go to stderr only; exit 0 unless the protocol itself fails (then non-zero).
  - Entry signature validation: plugin entrypoint must be callable; wrong arity → `ok: false` with Russian error.

- [ ] **Step 1: Failing tests**: protocol round-trip `test_request_roundtrip`, `test_bad_json_raises` (`PluginProtocolException`); worker end-to-end via real subprocess: fixture plugin file written to tmp, `subprocess.run([sys.executable, worker_path, plugin_path, scratch], input=request_json)` → `test_worker_compute_returns_values`, `test_worker_plugin_error_reports_ok_false`, `test_worker_missing_entrypoint_ok_false`.
- [ ] **Step 2: Run** `uv run pytest tests/test_plugins -v` → FAIL.
- [ ] **Step 3: Implement** `protocol.py` and `worker.py`.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: plugin json stdio protocol and self-contained worker`

### Task 8: WASI runtime (wasmtime + python.wasm)

**Files:**
- Modify: `pyproject.toml` (dependencies += `"wasmtime>=36"`; exact floor pinned by probe)
- Create: `src/jforge/plugins/runtime.py`, `src/jforge/plugins/vendor.py`
- Test: `tests/test_plugins/test_runtime.py`

**Interfaces:**
- Consumes: `OpRequest`/`OpResponse`/`decode_response` (Task 7); `worker.py` (Task 7); `PluginLintException` etc. (Task 6).
- Produces: `class PluginRuntime:` with
  `run(self, plugin_path: Path, request: OpRequest, *, scratch: Path, allow_network: bool, timeout: float = 30.0) -> OpResponse`.
  Design: stage a per-op temp dir; copy `plugin_path` and the worker script into it; locate/prepare the guest:
  - `vendor.ensure_python_wasm() -> Path` — the `python.wasm` + stdlib tree is NOT committed to the repo. Pinned source: `periareon/cpython-wasi-build` release zip (stock variant), URL + expected SHA-256 frozen in `vendor.py`; downloaded once into `platformdirs.user_cache_dir("jforge")/python-wasm/`, hash-verified. Missing/mismatched hash → `PluginExecutionException` with Russian message.
  - Execution via `wasmtime` API with: scratch preopened read-write, worker/plugin dir read-only, stdio pipes for the one request/response, argv `[worker.py, plugin_copy, scratch]`, network granted only if `allow_network` (else socket creation fails inside the guest), epoch/limit-based timeout; guest trap or malformed response → `PluginExecutionException` / `PluginProtocolException`.
  - `allow_network=True` + runtime lacking socket support (wasip1 guest) → `PluginNetworkUnavailableException` (Russian message; checked before launch).

- [ ] **Step 1: Probe spike (do first, no tests yet).** Run a scratch script `uv run python -c` snippet that: downloads the pinned zip (hash check), starts wasmtime with a hello worker printing to the stdout pipe. **Decision point:** confirm wasmtime-py API for (a) preopens, (b) stdio pipes, (c) network grant / epoch deadline on the pinned version; if the pinned build is wasip1-only, record that and keep Task-8 network behavior as `PluginNetworkUnavailableException` for `allow_network=True`. Adjust `pyproject` floor to what the probe pins. This spike is throwaway code (may live in `scripts/probe_wasi.py`, kept for reference).
- [ ] **Step 2: Failing tests** (each skips with `pytest.skip("python.wasm asset not prepared")` when `vendor.ensure_python_wasm()` raises or env `JFORGE_SKIP_WASI=1`): `test_compute_op_roundtrip_in_guest` (fixture plugin with `compute` returning `{"x": "1"}`), `test_timeout_raises`, `test_network_denied_without_capability` (guest `socket.socket()` → response `ok=False`), `test_network_allowed_with_capability` (loopback connect fixture, marked `network`), `test_missing_asset_message` (monkeypatch cache dir to tmp → `PluginExecutionException`).
- [ ] **Step 3: Implement** `vendor.py` (download + SHA-256 + cache) and `runtime.py`.
- [ ] **Step 4: Run** `uv run pytest tests/test_plugins -v` → PASS (skips allowed when asset absent; prepare the asset once locally so the happy path actually runs).
- [ ] **Step 5: Commit** `feat: wasi plugin runtime via wasmtime with enforced capabilities`

### Task 9: Trust store

**Files:**
- Create: `src/jforge/dto/config/trust.py`, update `src/jforge/dto/config/__init__.py`
- Create: `src/jforge/config/trust.py`
- Test: `tests/test_dto/test_trust.py`, `tests/test_config/test_trust.py`

**Interfaces:**
- Produces:
  - `dto/config/trust.py`: `TrustEntry(identity: str, plugin_hash: str, created_at: datetime)`, `TrustStore(entries: list[TrustEntry] = [])`.
  - `config.trust.TrustManager(data_dir: Path)` — reads/writes `trust.json` in `data_dir` (same dir as `config.json`; `model_validate_json` like `LocalConfigManager`):
    `is_trusted(identity: str, plugin_hash: str) -> bool` (exact identity AND hash match),
    `remember(identity: str, plugin_hash: str) -> None` (upsert),
    `revoke(identity: str) -> int` (removes all entries with that identity, returns count),
    `list_entries() -> list[TrustEntry]`.
  - `plugins.hash.hash_plugin_files(tpl_path: Path, plugin_paths: Sequence[str]) -> str` — SHA-256 over entries sorted by relative posix name: `name.encode() + b"\0" + bytes`. Lives in `src/jforge/plugins/hash.py` (used by consent resolution and the runner).

- [ ] **Step 1: Failing tests**: `test_roundtrip_persist` (remember → new manager → is_trusted), `test_hash_mismatch_not_trusted`, `test_identity_mismatch_not_trusted`, `test_revoke_removes_all_and_counts`, `test_hash_stable_and_content_sensitive` (same files → equal; touching one file → different).
- [ ] **Step 2: Run** `uv run pytest tests/test_config/test_trust.py tests/test_dto/test_trust.py -v` → FAIL.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: trust store persisting consent per identity and plugin hash`

### Task 10: Consent prompt + create flags

**Files:**
- Create: `src/jforge/cli/prompts/trust.py`
- Modify: `src/jforge/cli/commands/create.py` (options only; wiring lands in Task 12)
- Test: `tests/test_cli/test_prompts/test_consent.py`

**Interfaces:**
- Produces:
  - `cli/prompts/trust.py`: `ask_consent(template_name: str, identity: str, plugin_files: Sequence[str], capabilities: Sequence[str]) -> str` — questionary.select with the exact prompt: `"Шаблон '{template_name}' из '{identity}' содержит исполняемый код: {files}. Возможности: {caps or 'нет'}. Плагину передаются значения переменных (кроме password). Доверять и выполнить?"`, options `"Да (запомнить)"`, `"Да (один раз)"`, `"Нет"`; returns `"remember"` / `"once"` / `"deny"`; `None` answer → `KeyboardInterrupt`. (Resolution logic — trust check, flags, non-TTY — lives in the runner, Task 11; the CLI layer only prompts.)
  - `create` gets `trust: Annotated[bool | None, typer.Option("--trust/--no-trust", help="Одноразовое согласие на исполняемый код шаблона")] = None` (unused until Task 12).

- [ ] **Step 1: Failing tests** (questionary stubbed as in existing prompt tests): `test_ask_consent_remember`, `test_ask_consent_once`, `test_ask_consent_deny`, `test_ask_consent_cancel_interrupts`.
- [ ] **Step 2: Run** `uv run pytest tests/test_cli/test_prompts/test_consent.py -v` → FAIL.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: consent prompt and one-shot trust flag for plugin templates`

### Task 11: Plugin runner

**Files:**
- Create: `src/jforge/plugins/runner.py`
- Test: `tests/test_plugins/test_runner.py`

**Interfaces:**
- Consumes: lint (6), protocol (7), runtime (8), hash (9), consent prompt (10), `PluginSpec` (1).
- Produces: `class PluginRunner:` — owns the whole consent *resolution* (trusted-silent, interactive prompt, flags, fail-closed), so no cli imports happen below the cli layer.
  `__init__(self, runtime: PluginRuntime, trust_manager: TrustManager, consent: Callable[..., str] | None)` — `consent` is the cli `ask_consent` (or a test double) returning `"remember"`/`"once"`/`"deny"`; `None` means non-interactive.
  - `run_pre_render(self, specs: Sequence[TemplateVariable], identity: str, template_name: str, tpl_path: Path, values: dict[str, str], *, trust_flag: bool | None, interactive: bool) -> dict[str, str]`:
    1. no `manifest.plugins` → return `values` unchanged (zero overhead path);
    2. resolve plugin files (missing file → `InvalidManifestException(manifest_path, f"Файл плагина '{p}' не найден")`);
    3. `lint_plugin` each (fail → abort);
    4. `plugin_hash = hash_plugin_files(...)`; resolve consent in order: `trust_manager.is_trusted(identity, plugin_hash)` → proceed silently; elif `interactive and consent` → decision = `consent(...)`, `"deny"` → `UntrustedPluginException`, `"remember"` → `trust_manager.remember(identity, plugin_hash)`; elif `trust_flag is True` → proceed (one-shot); else → `UntrustedPluginException("Шаблон содержит исполняемый код, но доверие не выдано: запустите в терминале или передайте --trust")`; the resolved decision is cached on the instance for `run_post_render`;
    5. build `payload = {k: v for k, v in values.items() if spec_kind_of(k) != "password"}` (spec: password values never reach plugins); scratch dir per op;
    6. for each plugin spec with entrypoint `compute` → `runtime.run(..., op="compute")`, merge `result` into values; then `before_render` similarly. Malformed result (non-`{ok}` or non-str values) → `PluginProtocolException`.
  - `run_post_render(self, specs, identity, template_name, tpl_path, values, *, trust_flag: bool | None, interactive: bool, dest: Path) -> None` — if the instance already resolved consent for this identity+hash, reuse it; otherwise resolve as above (e.g. only-post plugin); `after_generate` entrypoint with `payload["dest"] = str(dest)`; password exclusion applies; any `runtime.run` failure here is raised as `PluginExecutionException` — **the project on disk is NOT touched** (spec §8).

- [ ] **Step 1: Failing tests** using a `FakeRuntime(sys.executable + worker.py)` test double (real subprocess — validates the runtime-agnostic worker): `test_no_plugins_noop`, `test_missing_plugin_file_invalid_manifest`, `test_lint_failure_aborts_before_consent` (consent stub asserts NOT called), `test_trusted_silent_once` (no prompt call), `test_non_tty_fail_closed` (no consent, no flag → `UntrustedPluginException`), `test_non_tty_with_trust_flag_once`, `test_consent_remember_persists`, `test_consent_deny_raises`, `test_hash_mismatch_reprompts` (remember hash H1 → change plugin bytes → new runner call re-prompts), `test_compute_and_before_render_merge_results`, `test_password_values_excluded_from_payload` (fixture plugin `compute` echoes received keys → assert password key absent), `test_post_render_noop_without_plugins`, `test_post_render_failure_raises_execution`.
- [ ] **Step 2: Run** `uv run pytest tests/test_plugins/test_runner.py -v` → FAIL.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: plugin runner with consent, lint and capability-gated execution`

### Task 12: `jforge trust` command + identity string

**Files:**
- Modify: `src/jforge/dto/config/repository.py` (add `identity_string` property), `src/jforge/main.py`, create `src/jforge/cli/commands/trust.py`
- Test: `tests/test_cli/test_trust.py`, extend `tests/test_dto/test_repository.py`

**Interfaces:**
- Produces:
  - `TemplateRepositoryMeta.identity_string -> str`: `"|".join(str(p) for p in self.identity)` (pure property; `LocalRepositoryMeta` uses the resolved path — matching its `identity`).
  - `cli/commands/trust.py`: typer sub-app `trust`:
    - `list` → per entry: `{identity} — {plugin_hash[:8]} (с {created_at:%Y-%m-%d})`; empty → `"Доверенных шаблонов нет"`; exit 0.
    - `revoke identity: str` → `TrustManager.revoke`; removed > 0 → `"Доверие отозвано: {identity} (записей: {n})"`, else `"Доверие не найдено: {identity}"` + exit 1.
  - `main.py`: `app.add_typer(trust.app, name="trust", help="Управлять доверием к шаблонам с кодом")`.

- [ ] **Step 1: Failing tests** (CliRunner, temp data dir as in `tests/test_config/test_local_config.py`): `test_identity_string_local` (`"local|<resolved>"`), `test_identity_string_git` (`"git|url|branch"`), `test_trust_list_empty`, `test_trust_list_shows_entry`, `test_trust_revoke_ok`, `test_trust_revoke_missing_exits_1`.
- [ ] **Step 2: Run** `uv run pytest tests/test_cli/test_trust.py -v` → FAIL.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: jforge trust command to inspect and revoke remembered consent`

### Task 13: Orchestration — `create` end-to-end

**Files:**
- Modify: `src/jforge/service/generation.py` (add `resolve_values`), `src/jforge/cli/commands/create.py`
- Test: `tests/test_service/test_generation.py`, `tests/test_cli/test_create.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `GenerationService.resolve_values(self, specs: list[TemplateVariable], values: dict[str, str]) -> dict[str, str]` — `values.update(resolve_computed(specs, values))` then `values = resolve_maven(specs, values)` (transport `None`; maven tests inject via `template.maven` directly).
  - `create` seam order (spec §8): `specs` → `ask_variables(specs, preset)` → `service.resolve_values(specs, values)` → `runner.run_pre_render(...)` → `dest_path = _resolve_dest(dest)` → `service.ensure_dest_not_in_source` → `service.generate(...)` → `runner.run_post_render(...)`.
  - Post-render failure handling: `runner.run_post_render` wrapped in its own `except PluginExecutionException as exc:` → `typer.echo(f"Проект создан, но пост-хук упал: {exc}")` + `typer.Exit(1)` — the generated project stays (spec §8).
  - `_DOMAIN_EXCEPTIONS` += all new exception types (tasks 3–6, 9–11).
  - Runner construction in `create`: `PluginRunner(PluginRuntime(), TrustManager(config_manager.data_dir), consent=ask_consent)`; both runner calls receive `interactive=sys.stdin.isatty()` and `trust_flag=trust`.
- [ ] **Step 1: Failing tests**: `test_create_computed_and_render` (fixture template with computed var + path segment; CliRunner `create <dir> dest --set group_id=a.b`; assert `dest/group/a/b/...` exists and `--set group_path=x` exits 1), `test_create_maven_pinned_skips_network` (maven var + `--set spring_web=1.2.3`; assert rendered content contains `1.2.3`), `test_create_plugin_end_to_end` (fixture plugin template `compute` adds a value used in template; monkeypatch `PluginRuntime` if needed for asset-free CI — the runner tests already cover the worker path; here assert consent called once and result rendered), `test_create_plugin_non_tty_aborts` (`UntrustedPluginException` message echoed, exit 1, dest absent), `test_post_hook_failure_keeps_project` (plugin `after_generate` raising → exit 1, project exists, message contains "пост-хук").
- [ ] **Step 2: Run** `uv run pytest tests/test_service tests/test_cli/test_create.py -v` → FAIL.
- [ ] **Step 3: Implement** the seam rewire.
- [ ] **Step 4: Run** `uv run pytest` → PASS.
- [ ] **Step 5: Commit** `feat: wire computed, maven and plugin flow into create`

### Task 14: Documentation

**Files:**
- Modify: `docs/architecture/overview.md` (module table: `plugins/`; `create` flow), `docs/architecture/templates.md` (manifest reference: computed/maven/kind/plugins; note: computed must not reference maven names — resolution order), `README.md` (author section in the repo's existing language/style)
- Create: `docs/architecture/plugins.md`
- Test: none (docs task; verified by review)

**Interfaces:**
- Consumes: final behavior of tasks 1–13.

- [ ] **Step 1:** Write `docs/architecture/plugins.md`: security model (lint guardrail → WASI enforced capabilities → consent + hash-bound trust), honest limits (spec §5), plugin author contract (entrypoint signatures, payload semantics incl. password exclusion, stdlib-only guest), `jforge trust` usage.
- [ ] **Step 2:** Update `overview.md` and `templates.md` (exact field tables from Task 1; resolution order from Task 13).
- [ ] **Step 3:** `README.md` author section: minimal manifest example (computed + maven + choice), one paragraph on plugins and consent.
- [ ] **Step 4:** `uv run pytest` still green; **Commit** `docs: plugin security model and manifest reference`

---

## Dependency order

1 → (2, 3, 4, 5) → 6 → 7 → 8 → 9 → 10 → 11 → 12 → 13 → 14.
Tasks 2–5 are independent of each other after 1; 6–8 are independent of 9–10.
