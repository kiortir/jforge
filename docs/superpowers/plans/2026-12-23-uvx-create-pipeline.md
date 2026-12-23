# uvx + `jforge create` — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** jforge устанавливается и запускается через `uvx`; команда `jforge create [TEMPLATE] [DEST] [--set KEY=VALUE]` создаёт проект из шаблона (локальный путь, git URL или зарегистрированный репозиторий) во временной копии кэша с полным jinja2-рендерингом имён файлов и содержимого.

**Architecture:** слоистая (cli → service → repository/template → config/git). Провайдеры шаблонов держат кэш в data-dir и отдают `ProjectTemplate` на временной копии кэша (`.git` не копируется); рендеринг — отдельный модуль `template/renderer.py`; координация — `GenerationService` в `service/generation.py`; сбор значений переменных — промпт в `cli/prompts/variables/`.

**Tech Stack:** Python 3.14, uv, typer, questionary, pydantic v2, pygit2, jinja2, platformdirs, loguru, keyring, pyyaml.

**Spec:** `docs/superpowers/specs/2026-12-23-uvx-create-pipeline-design.md`

## Global Constraints

- Python 3.14, uv. **Новых зависимостей нет** — только стек из `pyproject.toml`.
- Слои: cli → service → repository/template; `dto/`, `enums/`, `exceptions/` — без I/O. Сервис не импортирует cli; renderer живёт в `template/`, не в `repository/`.
- Пользовательские строки — русские; идентификаторы и комментарии — английские.
- Исключения: `exceptions/<домен>/`, один класс на файл, реэкспорт из `__init__.py` домена, ре-рейз низкоуровневых ошибок с `from`.
- Секреты — только в keyring; в мете хранится auth-ref.
- Рендер: `Environment(undefined=StrictUndefined, keep_trailing_newline=True)`; исходники шаблона и кэш не изменяются; непустая `dest` → ошибка.
- Тесты зеркалят `src/`: `tests/test_<домен>/test_<модуль>.py` (+ `__init__.py` в новых каталогах).
- Команды выполняются на Windows-стороне: `uv run pytest [путь] -v`. Коммиты — Conventional Commits.

## Review Focus

1. `--set` без `=` или с пустым ключом → чистая русская ошибка + exit 1, не traceback. Тест: `test_create_malformed_set_flag` (Task 10).
2. Значение переменной с `/`, `\` или `..` → отказ рендеринга, сообщение называет файл. Тесты: `test_unsafe_segment_parent_ref`, `test_unsafe_segment_separator` (Task 6).
3. Несуществующий аргумент `TEMPLATE` (не папка и не URL) → `InvalidTemplateSourceException`, русское сообщение + exit 1. Тест: `test_resolve_invalid_raises` (Task 7).
4. Первый клон git-шаблона без сети/доступа → `RepositoryCloneException` с подсказкой про `jforge repo add`. Тест: `test_clone_failure_raises` (Task 4).
5. Невалидное для ФС имя после рендеринга (например `:` на Windows) → `TemplateRenderException`, не traceback. Тест: `test_os_error_wrapped` (Task 6).

---

### Task 1: Entry point `jforge:main`

**Files:**
- Modify: `src/jforge/main.py`
- Modify: `src/jforge/__init__.py` (сейчас пустой)
- Test: `tests/test_main.py` (новый)

**Interfaces:**
- Produces: `jforge.main.main() -> None`; пакетный реэкспорт `from jforge import main` отдаёт функцию `main` (это и делает рабочим `[project.scripts] jforge = "jforge:main"`); `jforge.main.app: typer.Typer` без изменений.

- [ ] **Step 1: Write the failing test** — `tests/test_main.py`:

```python
from typer.testing import CliRunner

from jforge import main as package_main
from jforge.main import app
from jforge.main import main as module_main


def test_package_reexports_main():
    assert callable(package_main.main)
    assert package_main.main is module_main


def test_app_help_succeeds():
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_main.py -v`
Expected: FAIL — `ImportError: cannot import name 'main' from 'jforge'`.

- [ ] **Step 3: Implement** — `src/jforge/__init__.py`: `from jforge.main import main`. В `src/jforge/main.py` после определения `app`: `def main() -> None: app()`. `pyproject.toml` не меняется.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_main.py -v` → PASS. Затем `uv run jforge --help` → exit 0.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/__init__.py src/jforge/main.py tests/test_main.py
git commit -m "feat: working jforge entry point"
```

---

### Task 2: Манифест шаблона v2 (variables)

**Files:**
- Modify: `src/jforge/dto/template/manifest.py`
- Modify: `src/jforge/template/template.py` (только тексты исключений манифеста)
- Modify: `src/jforge/exceptions/manifest/no_manifest_exception.py`, `illegal_manifest_extension.py`, `invalid_manifest_exception.py` (русские сообщения в `str`)
- Test: `tests/test_dto/test_manifest.py` (новый)

**Interfaces:**
- Produces:
  - `TemplateVariable(BaseModel)`: `name: str`, `prompt: str | None = None`, `default: str | None = None` (эффективный текст вопроса = `prompt or name`, вычисляется в Task 8).
  - `TemplateMetadata`: `name: str`, `description: str | None = None`.
  - `TemplateManifest`: `meta: TemplateMetadata`, `variables: list[TemplateVariable] = []`; `model_validator(mode="after")` проверяет уникальность `variables[].name`, дубликат → `ValueError`.
  - Старые исключения получают русский текст: `NoManifestException` — «Не найден файл манифеста шаблона (manifest.yml/.yaml/.json)»; `IllegalManifestExtension` — «Манифест должен быть файлом .yml/.yaml/.json»; `InvalidManifestException` принимает путь и строит «Некорректный файл манифеста: {path}». `MultipleManifestException` уже принимает текст — не меняется.

- [ ] **Step 1: Write the failing test** — `tests/test_dto/test_manifest.py`:

```python
import pytest
from pydantic import ValidationError

from jforge.dto.template.manifest import TemplateManifest, TemplateVariable


def test_manifest_without_variables_is_valid():
    manifest = TemplateManifest.model_validate({"meta": {"name": "t"}})
    assert manifest.variables == []


def test_variables_and_description_parsed():
    data = {
        "meta": {"name": "t", "description": "d"},
        "variables": [{"name": "a", "prompt": "A?", "default": "x"}],
    }
    manifest = TemplateManifest.model_validate(data)
    assert manifest.meta.description == "d"
    assert manifest.variables[0] == TemplateVariable(name="a", prompt="A?", default="x")


def test_duplicate_variable_names_rejected():
    with pytest.raises(ValidationError):
        TemplateManifest.model_validate(
            {"meta": {"name": "t"}, "variables": [{"name": "a"}, {"name": "a"}]}
        )


def test_variable_optional_fields_default_to_none():
    variable = TemplateVariable(name="a")
    assert variable.prompt is None
    assert variable.default is None


def test_manifest_exceptions_have_russian_messages():
    from jforge.exceptions.manifest import (
        IllegalManifestExtension,
        InvalidManifestException,
        NoManifestException,
    )
    from pathlib import Path

    assert "manifest" in str(NoManifestException())
    assert ".yml" in str(IllegalManifestExtension())
    assert "manifest.yml" in str(InvalidManifestException(Path("manifest.yml")))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_dto/test_manifest.py -v`
Expected: FAIL — `ImportError: cannot import name 'TemplateVariable'` и ошибки сообщений.

- [ ] **Step 3: Implement** — DTO по сигнатурам из Interfaces; валидатор уникальности через `model_validator(mode="after")` (`ValueError` с перечнем дубликатов). В `exceptions/manifest/*.py` — `__init__`/дефолтные сообщения; в `template/template.py` меняются только вызовы: `IllegalManifestExtension()` и `NoManifestException()` остаются без аргументов, `InvalidManifestException(manifest_path)` — как есть (класс теперь сам строит текст).

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_dto -v` → PASS. Затем `uv run pytest -v` → PASS (проверка, что правка raise-sites в `template/template.py` не сломала существующие тесты).

- [ ] **Step 5: Commit**

```bash
git add src/jforge/dto/template/manifest.py src/jforge/template/template.py src/jforge/exceptions/manifest tests/test_dto/test_manifest.py
git commit -m "feat: template manifest v2 with variables"
```

---

### Task 3: Local-провайдер: кэш + временная копия; контракт `__exit__`

**Files:**
- Modify: `src/jforge/repository/template/_abc.py`
- Modify: `src/jforge/repository/template/impl/local.py` (переписать)
- Create: `src/jforge/exceptions/repository/template_source_not_found.py`
- Modify: `src/jforge/exceptions/repository/__init__.py`
- Create: `tests/test_repository/__init__.py`, `tests/test_repository/test_local.py`

**Interfaces:**
- Produces:
  - `TemplateRepository.__exit__(self, exc_type, exc, tb) -> None` — стандартный контракт.
  - `LocalTemplateRepository(meta: LocalRepositoryMeta, app_folder_path: Path, cache_namespace: str = "local")` — сигнатура не меняется.
  - `TemplateSourceNotFoundException(path: Path)` — сообщение «Исходная папка шаблона не найдена: {path}».
- Поведение `__enter__` (закреплено тестами): 1) `meta.path` не папка → `TemplateSourceNotFoundException`; 2) refresh-on-use — кэш `<app_folder_path>/<namespace>/<id>` пересоздаётся полной копией исходника (rmtree + copytree); 3) временная папка `mkdtemp` — копия кэша **без** `.git` (`shutil.ignore_patterns(".git")`); 4) `__exit__` удаляет временную папку; 5) исходник никогда не изменяется.

- [ ] **Step 1: Write the failing test** — `tests/test_repository/test_local.py`:

```python
from pathlib import Path

import pytest

from jforge.dto.config.repository import LocalRepositoryMeta
from jforge.exceptions.repository import TemplateSourceNotFoundException
from jforge.repository.template.impl.local import LocalTemplateRepository


@pytest.fixture
def layout(tmp_path):
    source = tmp_path / "source"
    (source / "src").mkdir(parents=True)
    (source / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (source / "src" / "app.py.txt").write_text("name={{ service_name }}\n", encoding="utf-8")
    return source, tmp_path / "data"


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_first_entry_populates_cache_and_yields_temp_copy(layout):
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, data_dir) as template:
        cache = data_dir / "local" / str(meta.id)
        assert cache.is_dir()
        assert (cache / "src" / "app.py.txt").exists()
        assert template.path != cache
        assert (template.path / "src" / "app.py.txt").exists()


def test_source_untouched_after_context(layout):
    source, data_dir = layout
    before = snapshot(source)
    with LocalTemplateRepository(LocalRepositoryMeta(path=source), data_dir):
        pass
    assert snapshot(source) == before


def test_refresh_picks_up_source_changes(layout):
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, data_dir):
        pass
    (source / "src" / "app.py.txt").write_text("updated\n", encoding="utf-8")
    with LocalTemplateRepository(meta, data_dir) as template:
        assert (template.path / "src" / "app.py.txt").read_text(encoding="utf-8") == "updated\n"


def test_temp_copy_removed_after_exit(layout):
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, data_dir) as template:
        temp = template.path
    assert not temp.exists()


def test_git_directory_excluded_from_temp_copy(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / ".git").mkdir()
    (source / ".git" / "HEAD").write_text("ref\n", encoding="utf-8")
    (source / "file.txt").write_text("x", encoding="utf-8")
    meta = LocalRepositoryMeta(path=source)
    with LocalTemplateRepository(meta, tmp_path / "data") as template:
        assert not (template.path / ".git").exists()
        assert (template.path / "file.txt").exists()


def test_missing_source_raises(layout):
    source, data_dir = layout
    meta = LocalRepositoryMeta(path=data_dir / "nope")
    with pytest.raises(TemplateSourceNotFoundException):
        with LocalTemplateRepository(meta, data_dir):
            pass
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_repository/test_local.py -v`
Expected: FAIL — `ImportError: TemplateSourceNotFoundException` и падения по поведению.

- [ ] **Step 3: Implement** — по алгоритму из Interfaces (шаги 1–4); `__exit__(self, exc_type, exc, tb) -> None` также в `_abc.py`; `RuntimeError` из старого `_cache_path` удалить.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_repository/test_local.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/repository/template/_abc.py src/jforge/repository/template/impl/local.py src/jforge/exceptions/repository tests/test_repository
git commit -m "feat: local template repository cache and temp copy"
```

---

### Task 4: Git-провайдер + `branch: str | None`

**Files:**
- Modify: `src/jforge/dto/config/repository.py` (`GitRepositoryMeta.branch: str | None = None`; дедуп-identity `(type, url, branch)` не меняется)
- Modify: `tests/test_dto/test_repository.py` (добавить тест дефолта)
- Create: `src/jforge/repository/template/impl/git_.py` (сейчас пустой)
- Create: `src/jforge/exceptions/repository/repository_clone_exception.py`
- Modify: `src/jforge/exceptions/repository/__init__.py`
- Test: `tests/test_repository/test_git_.py` (новый)

**Interfaces:**
- Produces:
  - `GitTemplateRepository(meta: GitRepositoryMeta, app_folder_path: Path, cache_namespace: str = "git", git_client: GitClient | None = None)` (клиент инъекцией для тестов — как в `GitRepositoryPrompt`).
  - `RepositoryCloneException(url: str)` — сообщение «Не удалось клонировать репозиторий: {url}. Если он приватный — добавьте его через jforge repo add».
  - DTO: `GitRepositoryMeta.branch` по умолчанию `None` = «ветка по умолчанию» (прямой URL); зарегистрированные репозитории хранят ветку явно.
- Поведение (закреплено тестами): кэш отсутствует → `GitClient.clone` (сбой → `RepositoryCloneException` from exc); кэш есть → `GitClient.pull`, сбой → `logger.warning("Не удалось обновить кэш репозитория {url}, используется сохранённый кэш")` и работа из кэша; далее если `meta.branch is not None` — чекаут ветки; временная копия кэша без `.git` → `ProjectTemplate(tmp)`; `__exit__` удаляет temp. Credentials: `resolve_credentials(meta.auth, CredentialKeyring())` (при `auth=None` возвращает `None`, keyring не трогается).

- [ ] **Step 1: Write the failing tests** — `tests/test_dto/test_repository.py` добавить:

```python
def test_git_branch_defaults_to_none():
    meta = GitRepositoryMeta(url="https://example.com/repo.git")
    assert meta.branch is None
```

— и `tests/test_repository/test_git_.py` (remote — локальный bare через pygit2, без сети):

```python
from unittest.mock import Mock

import pygit2
import pytest

from jforge.dto.config.repository import GitRepositoryMeta
from jforge.exceptions.repository import RepositoryCloneException
from jforge.repository.template.impl.git_ import GitTemplateRepository


def commit_file(work, repo, rel: str, content: str) -> None:
    target = work / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    repo.index.add_all()
    repo.index.write()
    signature = pygit2.Signature("tester", "tester@example.com")
    parents = [] if repo.head_is_unborn else [repo.head.target]
    repo.create_commit("HEAD", signature, signature, f"add {rel}", repo.index.write_tree(), parents)


@pytest.fixture
def remote(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    repo = pygit2.init_repository(str(work))
    commit_file(work, repo, "app.txt", "hello={{ name }}\n")
    bare = tmp_path / "remote.git"
    pygit2.clone_repository(str(work), str(bare), bare=True)
    return work, repo, bare


def test_first_entry_clones_into_cache(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    with GitTemplateRepository(meta, data_dir) as template:
        cache = data_dir / "git" / str(meta.id)
        assert (cache / "app.txt").exists()
        assert template.path != cache
        assert (template.path / "app.txt").read_text(encoding="utf-8") == "hello={{ name }}\n"


def test_second_entry_pulls_without_reclone(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    client = provider._git_client
    client.clone = Mock(side_effect=client.clone)
    with provider:
        pass
    commit_file(work, repo, "app.txt", "hello=world\n")
    repo.remotes.create("origin", str(bare))
    repo.remotes["origin"].push([f"refs/heads/{repo.head.shorthand}"])
    with provider as template:
        assert (template.path / "app.txt").read_text(encoding="utf-8") == "hello=world\n"
    assert client.clone.call_count == 1


def test_offline_uses_cached_copy(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    data_dir = tmp_path / "data"
    provider = GitTemplateRepository(meta, data_dir)
    provider._git_client.pull = Mock(side_effect=RuntimeError("network down"))
    with provider:
        pass
    with provider as template:
        assert (template.path / "app.txt").exists()


def test_temp_copy_has_no_git(remote, tmp_path):
    work, repo, bare = remote
    meta = GitRepositoryMeta(url=str(bare))
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert not (template.path / ".git").exists()


def test_branch_checkout(remote, tmp_path):
    work, repo, bare = remote
    repo.branches.local.create("dev", repo.head.peel())
    repo.set_head("refs/heads/dev")
    commit_file(work, repo, "dev.txt", "dev content\n")
    repo.remotes.create("origin", str(bare))
    repo.remotes["origin"].push([f"refs/heads/{repo.head.shorthand}", "refs/heads/dev"])
    meta = GitRepositoryMeta(url=str(bare), branch="dev")
    with GitTemplateRepository(meta, tmp_path / "data") as template:
        assert (template.path / "dev.txt").exists()


def test_clone_failure_raises(tmp_path):
    meta = GitRepositoryMeta(url=str(tmp_path / "missing.git"))
    with pytest.raises(RepositoryCloneException):
        with GitTemplateRepository(meta, tmp_path / "data"):
            pass
```

(Механика pygit2-фикстуры — «exactly one reasonable thing»; если API pygit2 требует мелких поправок в хелперах, поведение тестов менять нельзя.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_dto/test_repository.py tests/test_repository/test_git_.py -v`
Expected: FAIL — пустой `git_.py`, `branch` по умолчанию `"main"`.

- [ ] **Step 3: Implement** — DTO: `branch: str | None = None`. `impl/git_.py`:

```python
class GitTemplateRepository(TemplateRepository):
    def __init__(self, meta: GitRepositoryMeta, app_folder_path: Path,
                 cache_namespace: str = "git", git_client: GitClient | None = None) -> None: ...
    @property
    def _cache_path(self) -> Path: ...          # app_folder_path/cache_namespace/str(meta.id)
    def __enter__(self) -> ProjectTemplate: ... # алгоритм из Interfaces
    def __exit__(self, exc_type, exc, tb) -> None: ...
    def _checkout_branch(self, cache: Path, branch: str) -> None: ...
```

`_checkout_branch` (механика на усмотрение исполнителя, поведение закреплено тестом): открыть `pygit2.Repository(cache)`; взять `origin/<branch>` (remote-ветка), создать/обновить локальную `branch` на этот коммит, `repo.checkout(...)`; ветки нет в remote — остаться на текущем head (не ошибка). `logger` — из `jforge.logger`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_repository tests/test_dto/test_repository.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/dto/config/repository.py src/jforge/repository/template/impl/git_.py src/jforge/exceptions/repository tests/test_dto/test_repository.py tests/test_repository
git commit -m "feat: git template repository with cache and branch support"
```

---

### Task 5: Фабрика провайдеров

**Files:**
- Create: `src/jforge/repository/template/factory.py`
- Test: `tests/test_repository/test_factory.py` (новый)

**Interfaces:**
- Consumes: `GitTemplateRepository` (Task 4), `LocalTemplateRepository` (Task 3).
- Produces: `open_repository(meta: RepositoryMeta, app_data_dir: Path) -> TemplateRepository` — `isinstance`-дискриминация по типу меты, namespace — дефолтный у провайдера (`"git"`/`"local"`); неизвестный тип → `TypeError`.

- [ ] **Step 1: Write the failing test** — `tests/test_repository/test_factory.py`:

```python
import pytest

from jforge.dto.config.repository import GitRepositoryMeta, LocalRepositoryMeta
from jforge.repository.template.factory import open_repository
from jforge.repository.template.impl.git_ import GitTemplateRepository
from jforge.repository.template.impl.local import LocalTemplateRepository


def test_factory_returns_local(tmp_path):
    source = tmp_path / "tpl"
    source.mkdir()
    repository = open_repository(LocalRepositoryMeta(path=source), tmp_path / "data")
    assert isinstance(repository, LocalTemplateRepository)


def test_factory_returns_git(tmp_path):
    repository = open_repository(GitRepositoryMeta(url="https://example.com/x.git"), tmp_path / "data")
    assert isinstance(repository, GitTemplateRepository)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_repository/test_factory.py -v`
Expected: FAIL — `ModuleNotFoundError: jforge.repository.template.factory`.

- [ ] **Step 3: Implement** — `factory.py` по Interfaces:

```python
def open_repository(meta: RepositoryMeta, app_data_dir: Path) -> TemplateRepository:
    if isinstance(meta, GitRepositoryMeta):
        return GitTemplateRepository(meta, app_data_dir)
    if isinstance(meta, LocalRepositoryMeta):
        return LocalTemplateRepository(meta, app_data_dir)
    raise TypeError(f"Неизвестный тип репозитория: {type(meta).__name__}")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_repository/test_factory.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/repository/template/factory.py tests/test_repository/test_factory.py
git commit -m "feat: template repository factory"
```

---

### Task 6: Рендерер

**Files:**
- Create: `src/jforge/template/renderer.py`
- Create: `src/jforge/exceptions/template/__init__.py`, `src/jforge/exceptions/template/template_render_exception.py`, `src/jforge/exceptions/template/destination_not_empty_exception.py`
- Test: `tests/test_template/__init__.py` (создать), `tests/test_template/test_renderer.py` (новый)

**Interfaces:**
- Produces:
  - `render_template(template_path: Path, dest: Path, values: dict[str, str]) -> Path` (возвращает `dest`).
  - `TemplateRenderException(message: str)`, `DestinationNotEmptyException(dest: Path)` — сообщение «Целевая папка '{dest}' не пуста».
- Поведение (закреплено тестами):
  - pre-check: `dest` существует и содержит хотя бы один элемент → `DestinationNotEmptyException`; иначе рендерим (создаём `dest` при отсутствии).
  - один общий `Environment(undefined=StrictUndefined, keep_trailing_newline=True)`.
  - обход `template_path.rglob("*")`; исключается **только** корневой `manifest.yml`/`manifest.yaml`/`manifest.json` (файл в корне `template_path`); вложенные не фильтруются.
  - каждый сегмент relative-пути рендерится отдельно; отрендеренный сегмент пуст или содержит `/`, `\`, `..` → `TemplateRenderException` («Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})»).
  - файл читается как bytes; декодируется UTF-8 → рендерится и пишется в UTF-8; `UnicodeDecodeError` → копия bytes как есть (бинарный passthrough).
  - `jinja2.exceptions.UndefinedError` → `TemplateRenderException(f"Ошибка рендеринга {rel}: {exc.message}")`; `OSError` при mkdir/записи → `TemplateRenderException` с путём.

- [ ] **Step 1: Write the failing test** — `tests/test_template/test_renderer.py`:

```python
import sys

import pytest

from jforge.exceptions.template import DestinationNotEmptyException, TemplateRenderException
from jforge.template.renderer import render_template


@pytest.fixture
def template(tmp_path):
    root = tmp_path / "template"
    (root / "{{ service_name }}").mkdir(parents=True)
    (root / "manifest.yml").write_text("meta:\n  name: t\n", encoding="utf-8")
    (root / "{{ service_name }}" / "{{ service_name }}.py").write_text(
        "print('{{ service_name }} port={{ port }}')\n", encoding="utf-8"
    )
    (root / "{{ service_name }}" / "nested").mkdir()
    (root / "{{ service_name }}" / "nested" / "manifest.yml").write_text(
        "meta:\n  name: nested\n", encoding="utf-8"
    )
    (root / "{{ service_name }}" / "blob.bin").write_bytes(b"\x00\xff{{ service_name }}")
    return root


def test_renders_names_and_content(template, tmp_path):
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert (dest / "svc" / "svc.py").read_text(encoding="utf-8") == "print('svc port=8080')\n"


def test_root_manifest_excluded_nested_kept(template, tmp_path):
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert not (dest / "manifest.yml").exists()
    assert (dest / "svc" / "nested" / "manifest.yml").exists()


def test_binary_passthrough(template, tmp_path):
    dest = tmp_path / "dest"
    render_template(template, dest, {"service_name": "svc", "port": "8080"})
    assert (dest / "svc" / "blob.bin").read_bytes() == b"\x00\xff{{ service_name }}"


def test_undefined_variable_raises(template, tmp_path):
    with pytest.raises(TemplateRenderException):
        render_template(template, tmp_path / "dest", {"service_name": "svc"})


def test_unsafe_segment_parent_ref(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    with pytest.raises(TemplateRenderException):
        render_template(root, tmp_path / "dest", {"name": "../evil"})


def test_unsafe_segment_separator(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    with pytest.raises(TemplateRenderException):
        render_template(root, tmp_path / "dest", {"name": "a/b"})


def test_dest_not_empty(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "a.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "existing.txt").write_text("old", encoding="utf-8")
    with pytest.raises(DestinationNotEmptyException):
        render_template(root, dest, {})


@pytest.mark.skipif(sys.platform != "win32", reason="нелегальное имя файла только на Windows")
def test_os_error_wrapped(template, tmp_path):
    with pytest.raises(TemplateRenderException):
        render_template(template, tmp_path / "dest", {"service_name": "bad:name", "port": "1"})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_template/test_renderer.py -v`
Expected: FAIL — `ModuleNotFoundError: jforge.template.renderer`.

- [ ] **Step 3: Implement** — структура по Interfaces; внутренние хелперы `_render_segment(segment, rel, values)` и обход — на усмотрение исполнителя, пока шаги 1–4 поведения соблюдены.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_template/test_renderer.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/template/renderer.py src/jforge/exceptions/template tests/test_template
git commit -m "feat: jinja2 template renderer with path safety"
```

---

### Task 7: GenerationService

**Files:**
- Create: `src/jforge/service/generation.py`
- Create: `src/jforge/exceptions/template/invalid_template_source_exception.py`
- Modify: `src/jforge/exceptions/template/__init__.py`
- Test: `tests/test_service/__init__.py` (создать), `tests/test_service/test_generation.py` (новый)

**Interfaces:**
- Consumes: `render_template` (Task 6), `ProjectTemplate.manifest.variables` (Task 2).
- Produces:
  - `GenerationService(repository_manager: RepositoryManager)`; `get_registered() -> tuple[RepositoryMeta, ...]` (делегат `RepositoryManager.get_list()`); `resolve_template_meta(arg: str) -> RepositoryMeta`; `get_variable_specs(template: ProjectTemplate) -> list[TemplateVariable]`; `generate(template_path: Path, values: dict[str, str], dest: Path) -> Path`.
  - `InvalidTemplateSourceException(arg: str)` — «'{arg}' не является существующей папкой или git URL».
- Правила resolve (закреплены тестами): `Path(arg).is_dir()` → `LocalRepositoryMeta(path=Path(arg))`; иначе если похоже на git URL → `GitRepositoryMeta(url=arg)` (branch=None по умолчанию); иначе `InvalidTemplateSourceException`. Эвристика URL (согласована в дизайне): префиксы `https://`, `http://`, `ssh://`, `git://`, `git@` **или** scp-подобный `^[A-Za-z0-9._~-]+@[A-Za-z0-9._~-]+:[^/].*$`.

- [ ] **Step 1: Write the failing test** — `tests/test_service/test_generation.py`:

```python
from pathlib import Path

import pytest

from jforge.config.local_config import LocalConfigManager
from jforge.dto.config.repository import GitRepositoryMeta, LocalRepositoryMeta
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.template import (
    DestinationNotEmptyException,
    InvalidTemplateSourceException,
)
from jforge.service.generation import GenerationService
from jforge.service.repository_manager import RepositoryManager
from jforge.template.template import ProjectTemplate


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir", lambda _: str(tmp_path / "data")
    )
    return GenerationService(RepositoryManager(LocalConfigManager()))


def test_resolve_local_folder(service, tmp_path):
    folder = tmp_path / "tpl"
    folder.mkdir()
    meta = service.resolve_template_meta(str(folder))
    assert isinstance(meta, LocalRepositoryMeta)
    assert meta.path == Path(str(folder))


@pytest.mark.parametrize(
    "url",
    [
        "https://host/repo.git",
        "http://host/repo.git",
        "ssh://host/repo.git",
        "git://host/repo.git",
        "git@host:user/repo.git",
        "user@host:repo.git",
    ],
)
def test_resolve_git_url_forms(service, url):
    meta = service.resolve_template_meta(url)
    assert isinstance(meta, GitRepositoryMeta)
    assert meta.url == url
    assert meta.branch is None


def test_resolve_invalid_raises(service, tmp_path):
    with pytest.raises(InvalidTemplateSourceException):
        service.resolve_template_meta(str(tmp_path / "missing"))


def test_get_variable_specs(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "manifest.yml").write_text(
        "meta:\n  name: t\nvariables:\n  - name: a\n    default: x\n", encoding="utf-8"
    )
    assert service.get_variable_specs(ProjectTemplate(root)) == [
        TemplateVariable(name="a", default="x")
    ]


def test_generate_renders(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "hi.txt").write_text("Hello {{ name }}\n", encoding="utf-8")
    dest = tmp_path / "dest"
    assert service.generate(root, {"name": "world"}, dest) == dest
    assert (dest / "hi.txt").read_text(encoding="utf-8") == "Hello world\n"


def test_generate_non_empty_dest_raises(service, tmp_path):
    root = tmp_path / "tpl"
    root.mkdir()
    (root / "hi.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "old.txt").write_text("old", encoding="utf-8")
    with pytest.raises(DestinationNotEmptyException):
        service.generate(root, {}, dest)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_service/test_generation.py -v`
Expected: FAIL — `ModuleNotFoundError: jforge.service.generation`.

- [ ] **Step 3: Implement** — `generation.py` по Interfaces; приватный `_looks_like_git_url(arg: str) -> bool` с эвристикой из Interfaces.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_service/test_generation.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/service/generation.py src/jforge/exceptions/template tests/test_service
git commit -m "feat: generation service"
```

---

### Task 8: Сбор значений переменных (`ask_variables`)

**Files:**
- Create: `src/jforge/cli/prompts/variables/__init__.py`
- Create: `src/jforge/exceptions/prompt/unknown_variable_exception.py`, `src/jforge/exceptions/prompt/missing_variable_value_exception.py`
- Modify: `src/jforge/exceptions/prompt/__init__.py`
- Test: `tests/test_cli/test_prompts/test_variables.py` (новый)

**Interfaces:**
- Consumes: `TemplateVariable` (Task 2).
- Produces: `ask_variables(specs: Sequence[TemplateVariable], preset: dict[str, str]) -> dict[str, str]`.
- Поведение (закреплено тестами): 1) ключи `preset`, которых нет среди `specs[].name` → `UnknownVariableException` («Неизвестная переменная '{key}'. Объявлены: {names}») — до любых вопросов; 2) по `specs` по порядку: имя в `preset` → значение; иначе если не TTY (`sys.stdin.isatty()`) и `default` есть → default; иначе не TTY → `MissingVariableValueException` («Переменная '{name}' не задана: укажите --set {name}=... или default в манифесте»); иначе `questionary.text(spec.prompt or spec.name, default=spec.default or "").ask()`, `None` → `KeyboardInterrupt`.

- [ ] **Step 1: Write the failing test** — `tests/test_cli/test_prompts/test_variables.py`:

```python
import questionary
import pytest

from jforge.cli.prompts.variables import ask_variables
from jforge.dto.template.manifest import TemplateVariable
from jforge.exceptions.prompt import MissingVariableValueException, UnknownVariableException


class FakeStdin:
    def __init__(self, tty: bool):
        self._tty = tty

    def isatty(self):
        return self._tty


def test_preset_skips_prompt(monkeypatch):
    monkeypatch.setattr(
        questionary, "text", lambda *a, **k: pytest.fail("prompt должен быть пропущен")
    )
    assert ask_variables([TemplateVariable(name="a")], {"a": "1"}) == {"a": "1"}


def test_unknown_preset_key_raises(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(UnknownVariableException):
        ask_variables([TemplateVariable(name="a")], {"b": "1"})


def test_nontty_uses_default(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    assert ask_variables([TemplateVariable(name="a", default="x")], {}) == {"a": "x"}


def test_nontty_missing_default_raises(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(False))
    with pytest.raises(MissingVariableValueException):
        ask_variables([TemplateVariable(name="a")], {})


def test_interactive_prompt_uses_prompt_and_default(monkeypatch):
    monkeypatch.setattr("sys.stdin", FakeStdin(True))
    captured = {}

    def fake_text(message, **kwargs):
        captured.update(message=message, **kwargs)

        class _Question:
            def ask(self):
                return "typed"

        return _Question()

    monkeypatch.setattr(questionary, "text", fake_text)
    values = ask_variables(
        [TemplateVariable(name="svc", prompt="Название", default="d")], {}
    )
    assert values == {"svc": "typed"}
    assert captured["message"] == "Название"
    assert captured["default"] == "d"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_cli/test_prompts/test_variables.py -v`
Expected: FAIL — `ModuleNotFoundError: jforge.cli.prompts.variables`.

- [ ] **Step 3: Implement** — функция по Interfaces, поведение по шагам 1–2.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_cli/test_prompts/test_variables.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/cli/prompts/variables src/jforge/exceptions/prompt tests/test_cli/test_prompts/test_variables.py
git commit -m "feat: variable collection prompt with --set preset"
```

---

### Task 9: Доделка `repo add`, удаление заглушки `init`

**Files:**
- Modify: `src/jforge/cli/commands/repo.py`
- Delete: `src/jforge/cli/commands/init.py`
- Modify: `src/jforge/main.py` (убрать импорт и регистрацию `init`; `create` появится в Task 10)
- Test: `tests/test_cli/test_repo.py` (новый)

**Interfaces:**
- Consumes: `select_repo()` (существующий), `RepositoryManager.add` (существующий, дедуп по identity → `RepositoryAlreadyExists`), `LocalConfigManager` (существующий).
- Produces: команда `jforge repo add`: `meta = select_repo()` → `RepositoryManager(LocalConfigManager()).add(meta)`; `RepositoryAlreadyExists` → `typer.echo("Такой репозиторий уже добавлен")` + `typer.Exit(1)`; успех → `typer.echo("Репозиторий добавлен")`.

- [ ] **Step 1: Write the failing test** — `tests/test_cli/test_repo.py`:

```python
import json

import pytest
from typer.testing import CliRunner

from jforge.dto.config.repository import LocalRepositoryMeta
from jforge.main import app


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir", lambda _: str(tmp_path / "data")
    )
    return tmp_path / "data"


def test_add_persists_repository(config_dir, tmp_path, monkeypatch):
    source = tmp_path / "tpl"
    source.mkdir()
    meta = LocalRepositoryMeta(path=source)
    monkeypatch.setattr("jforge.cli.commands.repo.select_repo", lambda: meta)
    result = CliRunner().invoke(app, ["repo", "add"])
    assert result.exit_code == 0, result.output
    assert "Репозиторий добавлен" in result.output
    config = json.loads((config_dir / "config.json").read_text(encoding="utf-8"))
    assert config["repositories"][0]["path"] == str(source)


def test_add_duplicate_fails(config_dir, tmp_path, monkeypatch):
    source = tmp_path / "tpl"
    source.mkdir()
    meta = LocalRepositoryMeta(path=source)
    monkeypatch.setattr("jforge.cli.commands.repo.select_repo", lambda: meta)
    CliRunner().invoke(app, ["repo", "add"])
    result = CliRunner().invoke(app, ["repo", "add"])
    assert result.exit_code == 1
    assert "уже добавлен" in result.output
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_cli/test_repo.py -v`
Expected: FAIL — конфиг не пишется, exit 0 без записи.

- [ ] **Step 3: Implement** — `repo.py` по Interfaces; в `main.py` убрать `init`; удалить `src/jforge/cli/commands/init.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_cli/test_repo.py tests/test_main.py -v` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/jforge/cli/commands/repo.py src/jforge/main.py tests/test_cli/test_repo.py
git rm src/jforge/cli/commands/init.py
git commit -m "feat: persist repositories on repo add"
```

---

### Task 10: Команда `create`

**Files:**
- Modify: `src/jforge/config/local_config.py` (добавить `@property def data_dir(self) -> Path: return self._dir`)
- Modify: `src/jforge/cli/prompts/repository/entrypoint.py` (добавить `select_registered_repository`)
- Create: `src/jforge/cli/commands/create.py`
- Modify: `src/jforge/main.py` (зарегистрировать `create`)
- Test: `tests/test_cli/test_create.py` (новый), `tests/test_cli/test_prompts/test_repository/test_entrypoint.py` (новый)

**Interfaces:**
- Consumes: `GenerationService` (Task 7), `open_repository` (Task 5), `ask_variables` (Task 8), `select_repo` (существующий), доменные исключения из Tasks 2/3/4/6/7/8.
- Produces:
  - `select_registered_repository(metas: Sequence[RepositoryMeta]) -> RepositoryMeta` — `questionary.select("Выберите репозиторий шаблона", choices=[Choice(title, meta)]...)`; заголовок = `description` если задан, иначе `url` (git) / `str(path)` (local); `None` → `KeyboardInterrupt`.
  - `create(template: Annotated[str | None, typer.Argument(help="Путь к шаблону или git URL")] = None, dest: Annotated[Path | None, typer.Argument(help="Папка нового проекта")] = None, set_values: Annotated[list[str] | None, typer.Option("--set", help="KEY=VALUE")] = None) -> None`; docstring «Создать проект из шаблона».
- Поток команды (закреплён тестами):
  1. Разбор `--set`: каждый элемент через `partition("=")`; нет `=` или пустой ключ → echo «Неверный формат --set, ожидается KEY=VALUE: '{raw}'» + `typer.Exit(1)`.
  2. `service = GenerationService(RepositoryManager(LocalConfigManager()))`; `template is None` → `registered = service.get_registered()`; пусто → echo «Нет зарегистрированных репозиториев шаблонов. Добавьте их командой: jforge repo add» + `Exit(1)`; иначе `select_registered_repository(registered)`. Иначе `service.resolve_template_meta(template)`.
  3. `config_manager = LocalConfigManager()`; `with open_repository(meta, config_manager.data_dir) as tpl:` → `specs = service.get_variable_specs(tpl)` → `values = ask_variables(specs, preset)` → `dest is None` → `questionary.path("Путь для создания проекта").ask()` (`None` → `KeyboardInterrupt`) → `result = service.generate(tpl.path, values, dest)`.
  4. Успех: echo `f"Проект создан: {result}"`.
  5. `except` кортеж доменных исключений → echo `str(exc)` + `Exit(1)`; `except KeyboardInterrupt` → echo «Отменено» + `Exit(1)`. Кортеж (импортировать точно эти): `NoManifestException, MultipleManifestException, InvalidManifestException, IllegalManifestExtension, InvalidTemplateSourceException, DestinationNotEmptyException, TemplateRenderException, TemplateSourceNotFoundException, RepositoryCloneException, UnknownVariableException, MissingVariableValueException`.
- Регистрация в `main.py`: `from jforge.cli.commands.create import create` и `app.command()(create)`.

- [ ] **Step 1: Write the failing tests** — `tests/test_cli/test_create.py`:

```python
import pytest
from typer.testing import CliRunner

from jforge.main import app


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "jforge.config.local_config.user_data_dir", lambda _: str(tmp_path / "data")
    )
    return tmp_path / "data"


@pytest.fixture
def template(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text(
        "meta:\n"
        "  name: demo\n"
        "variables:\n"
        "  - name: service_name\n"
        "    prompt: Название сервиса\n"
        "  - name: port\n"
        '    default: "8080"\n',
        encoding="utf-8",
    )
    (root / "{{ service_name }}").mkdir()
    (root / "{{ service_name }}" / "app.py").write_text("port={{ port }}\n", encoding="utf-8")
    return root


def test_create_noninteractive_success(config_dir, template, tmp_path):
    dest = tmp_path / "dest"
    result = CliRunner().invoke(
        app,
        ["create", str(template), str(dest), "--set", "service_name=svc", "--set", "port=9000"],
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=9000\n"
    assert "Проект создан" in result.output


def test_create_var_with_default_not_asked(config_dir, template, tmp_path):
    dest = tmp_path / "dest"
    result = CliRunner().invoke(app, ["create", str(template), str(dest), "--set", "service_name=svc"])
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").read_text(encoding="utf-8") == "port=8080\n"


def test_create_missing_value_without_default_fails(config_dir, tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "manifest.yml").write_text("meta:\n  name: t\nvariables:\n  - name: a\n", encoding="utf-8")
    (root / "f.txt").write_text("x", encoding="utf-8")
    result = CliRunner().invoke(app, ["create", str(root), str(tmp_path / "dest")])
    assert result.exit_code == 1
    assert "a" in result.output


def test_create_malformed_set_flag(config_dir, template, tmp_path):
    result = CliRunner().invoke(app, ["create", str(template), str(tmp_path / "dest"), "--set", "noequals"])
    assert result.exit_code == 1
    assert "KEY=VALUE" in result.output


def test_create_unknown_set_variable(config_dir, template, tmp_path):
    result = CliRunner().invoke(app, ["create", str(template), str(tmp_path / "dest"), "--set", "nope=1"])
    assert result.exit_code == 1
    assert "nope" in result.output


def test_create_without_template_and_no_registered(config_dir, tmp_path):
    result = CliRunner().invoke(app, ["create", str(tmp_path / "dest")])
    assert result.exit_code == 1
    assert "jforge repo add" in result.output


def test_create_dest_prompt_when_dest_omitted(config_dir, template, tmp_path, monkeypatch):
    import questionary

    dest = tmp_path / "dest"

    class FakePath:
        def __init__(self, message, **kwargs):
            pass

        def ask(self):
            return str(dest)

    monkeypatch.setattr(questionary, "path", lambda *a, **k: FakePath(*a, **k))
    result = CliRunner().invoke(
        app, ["create", str(template), "--set", "service_name=svc", "--set", "port=1"]
    )
    assert result.exit_code == 0, result.output
    assert (dest / "svc" / "app.py").exists()


def test_create_from_registered_repository(config_dir, template, tmp_path, monkeypatch):
    from jforge.dto.config.repository import LocalRepositoryMeta

    meta = LocalRepositoryMeta(path=template)
    monkeypatch.setattr(
        "jforge.cli.commands.create.select_registered_repository", lambda metas: meta
    )
    result = CliRunner().invoke(
        app, ["create", str(tmp_path / "dest"), "--set", "service_name=svc", "--set", "port=1"]
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "dest" / "svc" / "app.py").exists()
```

(В `CliRunner` stdin не TTY по умолчанию — неинтерактивные ветки работают без monkeypatch isatty.)

— и `tests/test_cli/test_prompts/test_repository/test_entrypoint.py`:

```python
import questionary

from jforge.cli.prompts.repository.entrypoint import select_registered_repository
from jforge.dto.config.repository import GitRepositoryMeta, LocalRepositoryMeta


def test_select_registered_repository(tmp_path, monkeypatch):
    meta = GitRepositoryMeta(url="https://x/y.git", description="My repo")
    other = LocalRepositoryMeta(path=tmp_path / "tpl")
    captured = {}

    class FakeSelect:
        def __init__(self, message, **kwargs):
            captured.update(message=message, choices=kwargs["choices"])

        def ask(self):
            return meta

    monkeypatch.setattr(questionary, "select", lambda *a, **k: FakeSelect(*a, **k))
    assert select_registered_repository([meta, other]) is meta
    assert captured["choices"][0].title == "My repo"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_cli/test_create.py tests/test_cli/test_prompts/test_repository/test_entrypoint.py -v`
Expected: FAIL — команды `create` нет.

- [ ] **Step 3: Implement** — `data_dir` property; `select_registered_repository`; `create.py` по потоку из Interfaces (разбор `--set` → resolve/выбор → context manager → specs → values → dest → generate → echo; обработка исключений); регистрация в `main.py`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_cli -v` → PASS (включая существующие тесты промптов).

- [ ] **Step 5: Commit**

```bash
git add src/jforge/config/local_config.py src/jforge/cli/prompts/repository/entrypoint.py src/jforge/cli/commands/create.py src/jforge/main.py tests/test_cli
git commit -m "feat: create command"
```

---

### Task 11: Документация + приёмка

**Files:**
- Modify: `README.md` (сейчас без раздела использования)
- Modify: `docs/architecture/overview.md`
- Modify: `docs/architecture/repositories.md`
- Modify: `AGENTS.md` (убрать «Known gap» про entry point, обновить схему layout: renderer, factory, generation, variables prompts, exceptions/template)

**Interfaces:**
- Consumes: всё выше (проверка сквозного сценария).

- [ ] **Step 1: Обновить документацию** — содержание:
  - `README.md`: раздел «Установка и использование» — `uvx --from . jforge --help`, `uvx --from git+<url> jforge …`; формат манифеста (meta.name, meta.description, variables: name/prompt/default); примеры `jforge create` (прямой путь, git URL, выбор из зарегистрированных, `--set`).
  - `docs/architecture/overview.md`: поток create (resolve → open_repository → specs → ask_variables → generate), упоминание renderer и factory.
  - `docs/architecture/repositories.md`: в 4-стадийном цикле стадия consume — `ProjectTemplate` отдаётся из временной копии кэша (кэш остаётся в data-dir, `.git` во временную копию не попадает); для local уточнить refresh — повторная копия исходника поверх кэша.
  - `AGENTS.md`: убрать блок «Known gap», обновить дерево layout.

- [ ] **Step 2: Полный прогон тестов**

Run: `uv run pytest -v`
Expected: все тесты PASS.

- [ ] **Step 3: Приёмка entry point через uvx**

Run: `uvx --from . jforge --help` и `uvx --from . jforge create --help`
Expected: exit 0, видна команда `create`.

- [ ] **Step 4: E2E create**

```bash
# fixture-шаблон во временной папке: manifest с 2 переменными (a без default, b с default),
# файл {{ a }}/b.txt с содержимым "b={{ b }}"
uvx --from . jforge create <fixture> <dest> --set a=1 --set b=2
```
Expected: exit 0; в `<dest>` дерево с отрендеренными именами и содержимым; в исходном fixture ничего не изменилось.

- [ ] **Step 5: Commit**

```bash
git add README.md docs/architecture/overview.md docs/architecture/repositories.md AGENTS.md
git commit -m "docs: uvx install and create pipeline"
```

---

## Проверка покрытия спеки (self-review)

- §1 entry point → Task 1. §2 манифест v2 → Task 2. §3 кэш+temp (local, git, factory) → Tasks 3–5. §4 рендеринг → Task 6. §5 сбор переменных → Task 8. §6 сервис → Task 7. §7 repo add + удаление init → Task 9. §8 команда create → Task 10. §9 тесты → покрыты в Tasks 1–10. §10 документация → Task 11. §11 приёмка → Task 11 (Steps 2–4).
- DTO `GitRepositoryMeta.branch: str | None` → Task 4. `LocalConfigManager.data_dir` → Task 10. Удаление заглушки `init` → Task 9. Real-export `main` → Task 1.
