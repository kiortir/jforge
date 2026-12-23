# Тестовый темплейт jforge + многосегментный рендер — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Разрешить в рендерере jforge безопасный многосегментный рендер сегментов пути и сделать «по соседству» тестовый темплейт Java-сервиса (скелет из `~/sod/xml-render-service`), использующий эту возможность.

**Architecture:** Два деливерабла. (A) `_render_segment` в `src/jforge/template/renderer.py` вместо запрета `/` и `\` пересплитует отрендеренный сегмент и валидирует каждую часть; возвращает `list[str]`, `render_template` собирает плоский список частей → `Path(*parts)`. (B) Отдельный репозиторий-темплейт `C:\Users\kiortir\Documents\py_projects\sod\jforge-test-template`: ~25 файлов из донора, 5 переменных, пути пакетов через `{{ group_id | replace('.', '/') }}`.

**Tech Stack:** Python 3.14, jinja2 (StrictUndefined), pytest, typer CLI; донор — Java 17 / Spring Boot / liquibase.

**Spec:** `docs/superpowers/specs/2026-12-23-jforge-test-template-design.md`

## Global Constraints

- Репозитории `~/sod` — только чтение; копирование донора через WSL-инструменты (`wsl -d Debian`); без смены веток и правок донора.
- User-facing строки — на русском; идентификаторы и комментарии — на английском.
- Коммиты — Conventional Commits.
- Формат сообщения об ошибке валидации сохранить: `Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})`.
- jinja2 Environment не менять (`StrictUndefined`, `keep_trailing_newline=True`); сплит по `/` и `\` детерминированный на всех ОС (`\` — разделитель и на POSIX).
- `..` запрещён подстрокой целиком; `:` запрещён подстрокой целиком; части после сплита — непустые и не `.`/`..`.
- Темплейт — ровно один `manifest.yml` в корне; корневой манифест не копируется в dest, вложенные копируются.
- Не-цель: Maven-сборка сгенерированного проекта (parent-pom во внутреннем Nexus).
- Проверочные пути: темп — `C:\Users\kiortir\AppData\Local\Temp\opencode`; скрипты WSL кладём туда же и зовём `wsl -d Debian bash /mnt/c/Users/kiortir/AppData/Local/Temp/opencode/<script>.sh` (PowerShell искажает кавычки в `bash -lc`).
- Запуск тестов: `uv run pytest` из корня jforge.

## Review Focus

Входы, которые тесты задач закрепляют (в скобках — тест):

1. `group_id` без точек (один сегмент, напр. `single`) — путь без вложенности должен работать как раньше (`test_single_segment_group_renders_flat`).
2. Пустой рендер переменной — отклонение с «Небезопасное имя '' …», dest не тронут (`test_empty_render_rejected`).
3. `:` в значении — отклонение валидацией до any disk write, кроссплатформенно (`test_colon_rejected`).
4. Хвостовая точка (`svc.`) — легальна по нашим правилам, падает на уровне OS на Windows; ожидание: обёрнутое `TemplateRenderException` «Не удалось создать папку» (`test_windows_trailing_dot_os_error`, skipif win32).
5. Пустые части (`com//sample`, `/com`, `com/`, `a/.`) — отклонение, а не молчаливый пропуск (`test_empty_parts_rejected`).

---

### Task 1: Многосегментный рендер в `render_template`

**Files:**
- Modify: `src/jforge/template/renderer.py:36-48` (цикл построения `rendered_rel`), `:97-106` (`_render_segment`)
- Modify: `tests/test_template/test_renderer.py` (3 замены, 3 новых теста)
- Modify: `docs/architecture/overview.md:94-97` (строка правила)

**Interfaces:**
- Consumes: ничего нового.
- Produces: `_render_segment(segment: str, rel: Path, values: dict[str, str]) -> list[str]` — список проверенных частей; `render_template(template_path: Path, dest: Path, values: dict[str, str]) -> Path` — сигнатура не меняется. Этим пользуется Task 2 через CLI.

- [ ] **Step 1: Переписать/добавить тесты в `tests/test_template/test_renderer.py`**

Заменить `test_unsafe_segment_separator` (строки 62-68) на:

```python
def test_multi_segment_render_creates_nested_dirs(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"name": "a/b"})
    assert (dest / "a" / "b.txt").read_text(encoding="utf-8") == "x"
    dest2 = tmp_path / "dest2"
    render_template(root, dest2, {"name": "a\\b"})
    assert (dest2 / "a" / "b.txt").read_text(encoding="utf-8") == "x"


def test_single_segment_group_renders_flat(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ pkg }}" / "Main.txt").mkdir(parents=True)
    (root / "{{ pkg }}" / "Main.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    render_template(root, dest, {"pkg": "single"})
    assert (dest / "single" / "Main.txt").read_text(encoding="utf-8") == "x"
```

Заменить win32-тест `test_os_error_wrapped` (строки 83-89) на два теста:

```python
def test_colon_rejected(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    message = "Небезопасное имя 'bad:name.txt' из сегмента '{{ name }}.txt' ({{ name }}.txt)"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, dest, {"name": "bad:name"})
    assert not dest.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="хвостовая точка нелегальна только на Windows")
def test_windows_trailing_dot_os_error(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    dest = tmp_path / "dest"
    with pytest.raises(
        TemplateRenderException, match=re.escape(f"Не удалось создать папку {dest}")
    ):
        render_template(root, dest, {"name": "svc."})
```

Добавить в конец файла:

```python
@pytest.mark.parametrize(
    "value", ["com//sample", "/com", "com/", "a/."]
)
def test_empty_parts_rejected(tmp_path, value):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ pkg }}.txt").write_text("x", encoding="utf-8")
    message = f"Небезопасное имя '{value}' из сегмента '{{ pkg }}.txt' ({{ pkg }}.txt)"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, tmp_path / "dest", {"pkg": value})


def test_empty_render_rejected(tmp_path):
    root = tmp_path / "template"
    root.mkdir()
    (root / "{{ name }}.txt").write_text("x", encoding="utf-8")
    message = "Небезопасное имя '' из сегмента '{{ name }}.txt' ({{ name }}.txt)"
    with pytest.raises(TemplateRenderException, match=re.escape(message)):
        render_template(root, tmp_path / "dest", {"name": ""})
```

Примечание: в `test_empty_parts_rejected` значение `"a\\b"` не включаем — `\` теперь разделитель; `"a/."` отклоняется правилом части `.`.

- [ ] **Step 2: Прогнать тесты — новые падают**

Run: `uv run pytest tests/test_template/test_renderer.py -v`
Expected: FAIL — `test_multi_segment_render_creates_nested_dirs` (сейчас `a/b` отклоняется), `test_colon_rejected` (сейчас OSError на Windows / создаётся файл на POSIX), `test_empty_parts_rejected` (сейчас `com//sample` отклоняется — но с другим путём отказа? нет: отклоняется тем же сообщением... проверить: `com//sample` содержит `/` → отклоняется с тем же сообщением → PASS; `/com` — тоже). Критерий падения: минимум `test_multi_segment_render_creates_nested_dirs` и `test_colon_rejected` FAIL; остальные могут PASS.

- [ ] **Step 3: Реализовать в `src/jforge/template/renderer.py`**

Добавить `import re` наверх. Заменить `_render_segment` (строки 97-106):

```python
def _render_segment(segment: str, rel: Path, values: dict[str, str]) -> list[str]:
    try:
        rendered = _ENV.from_string(segment).render(**values)
    except (UndefinedError, TemplateSyntaxError) as exc:
        raise TemplateRenderException(f"Ошибка рендеринга {rel}: {exc.message}") from exc
    if not rendered or ".." in rendered or ":" in rendered:
        raise TemplateRenderException(
            f"Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})"
        )
    parts = re.split(r"[/\\]", rendered)
    if any(not part or part in (".", "..") for part in parts):
        raise TemplateRenderException(
            f"Небезопасное имя '{rendered}' из сегмента '{segment}' ({rel})"
        )
    return parts
```

В `render_template` заменить построение `rendered_rel` (строки 40-42):

```python
rendered_parts: list[str] = []
for segment in rel.parts:
    rendered_parts.extend(_render_segment(segment, rel, values))
rendered_rel = Path(*rendered_parts)
```

- [ ] **Step 4: Обновить правило в `docs/architecture/overview.md:94-97`**

Заменить: «a rendered name that is empty or contains `/`, `\`, or `..` is rejected, and the manifest file itself is never copied to the destination» на: «a rendered name that is empty or contains `..` or `:` is rejected; `/` and `\` split it into nested path parts, each part must be non-empty and not `.` or `..`; and the manifest file itself is never copied to the destination».

- [ ] **Step 5: Прогнать весь набор тестов**

Run: `uv run pytest`
Expected: PASS полностью.

- [ ] **Step 6: Commit**

```bash
git add src/jforge/template/renderer.py tests/test_template/test_renderer.py docs/architecture/overview.md
git commit -m "feat: allow multi-segment path rendering with per-part validation"
```

---

### Task 2: Темплейт `jforge-test-template`

**Files:**
- Create: дерево `C:\Users\kiortir\Documents\py_projects\sod\jforge-test-template\` (см. Step 4)
- Create (одноразовые, НЕ коммитятся): `C:\Users\kiortir\AppData\Local\Temp\opencode\copy_donor.sh`, `C:\Users\kiortir\AppData\Local\Temp\opencode\build_template.py`

**Interfaces:**
- Consumes: `render_template` с поведением Task 1 (многосегментные пути); CLI `jforge create <template> <dest> --set KEY=VALUE ...` (полный пресет = неинтерактивно; полный список переменных обязателен, иначе промпт).
- Produces: готовый репозиторий-темплейт с манифестом на 5 переменных.

- [ ] **Step 1: Скопировать keep-set донора через WSL**

Написать `copy_donor.sh` (команды `mkdir -p` + `cp` из `/home/kiortir/sod/xml-render-service` в `/mnt/c/Users/kiortir/AppData/Local/Temp/opencode/donor-out/`, источник только читается). Keep-set (источник → relative path в donor-out):

- `pom.xml`, `README.md`, `.gitignore`, `.gitlab-ci.yml`, `docker-compose.yml`, `docker/Dockerfile`
- `api/pom.xml`, `api/src/main/java/com/gaskar/sod/xml/render/rest/v1/constant/UrlsV1.java`, `api/src/main/java/com/gaskar/sod/xml/render/rest/v1/controller/abstraction/AbstractApiV1.java`, `api/src/main/java/lombok.config`
- `rest-api/pom.xml`, `rest-api/src/main/java/com/gaskar/sod/xml/renderapi/impl/rest/client/v1/XmlRenderFeignClientV1.java`, `rest-api/src/main/java/com/gaskar/sod/xml/renderapi/config/XmlRenderApiFeignClientConfig.java`, `rest-api/src/main/java/com/gaskar/sod/xml/renderapi/config/XmlRenderApiRestConfig.java`
- `service/pom.xml`, `service/src/main/java/com/gaskar/sod/xml/render/XmlRenderServiceApplication.java`, `service/src/main/java/com/gaskar/sod/xml/render/config/ApplicationConfig.java`, `service/src/main/java/com/gaskar/sod/xml/render/config/LiquibaseConfiguration.java`, `service/src/main/java/com/gaskar/sod/xml/render/config/BeanAwareSpringLiquibase.java`, `service/src/main/java/com/gaskar/sod/xml/render/exceptions/AppException.java`
- `service/src/main/resources/application.properties`, `service/src/main/resources/application-dev.properties`, `service/src/main/resources/liquibase/db.changelog.xml`
- `service/src/test/java/com/gaskar/sod/xml/render/XmlRenderServiceApplicationTest.java`, `service/src/test/resources/application-test.properties`
- `static_analysis/pmd_rules.xml`, `static_analysis/sod_google_checks.xml`, `static_analysis/spotbugs_include.xml`

Run: `wsl -d Debian bash /mnt/c/Users/kiortir/AppData/Local/Temp/opencode/copy_donor.sh`
Expected: все файлы лежат в `donor-out` (если точный путь какого-то файла в доноре другой — найти `wsl -d Debian find ... -name` и поправить скрипт; состав фиксирован).

- [ ] **Step 2: Написать и выполнить `build_template.py` (uv run python, из корня jforge)**

Скрипт читает `donor-out`, пишет итог в `C:\Users\kiortir\Documents\py_projects\sod\jforge-test-template`. Перемещения/переименования путей:

- `api/src/main/java/com/gaskar/sod/xml/render/…` → `api/src/main/java/{{ group_id | replace('.', '/') }}/{{ service_slug }}/…`
- `rest-api/src/main/java/com/gaskar/sod/xml/renderapi/…` → `rest-api/src/main/java/{{ group_id | replace('.', '/') }}/{{ service_slug }}api/…`
- `service/src/main/java/com/gaskar/sod/xml/render/XmlRenderServiceApplication.java` → `service/src/main/java/{{ group_id | replace('.', '/') }}/{{ service_slug }}/service/{{ main_class }}Application.java`
- `service/src/main/java/com/gaskar/sod/xml/render/config/…` → `service/src/main/java/{{ group_id | replace('.', '/') }}/{{ service_slug }}/service/config/…`
- `service/src/main/java/com/gaskar/sod/xml/render/exceptions/…` → `…/{{ service_slug }}/service/exceptions/…`
- `service/src/test/java/com/gaskar/sod/xml/render/XmlRenderServiceApplicationTest.java` → `service/src/test/java/{{ group_id | replace('.', '/') }}/{{ service_slug }}/{{ main_class }}ApplicationTest.java`
- `rest-api/…/XmlRenderFeignClientV1.java` → `ServiceFeignClientV1.java`; `XmlRenderApiFeignClientConfig.java` → `ServiceApiFeignClientConfig.java`; `XmlRenderApiRestConfig.java` → `ServiceApiRestConfig.java`
- `README.md` — не копировать, написать заново (Step 3).

Замены содержимого (порядок важен — сначала классы/пакеты, потом токен `xml-render-service`):

1. `com.gaskar.sod.xml.render` → `{{ group_id }}.{{ service_slug }}` (пакеты и импорты api/service)
2. `com.gaskar.sod.xml.renderapi` → `{{ group_id }}.{{ service_slug }}api` (пакеты и импорты rest-api; в т.ч. `basePackages`/`clients` в конфигах)
3. `XmlRenderFeignClientV1` → `ServiceFeignClientV1`; `XmlRenderApiFeignClientConfig` → `ServiceApiFeignClientConfig`; `XmlRenderApiRestConfig` → `ServiceApiRestConfig`
4. `XmlRenderServiceApplication` → `{{ main_class }}Application` (в т.ч. ссылка в тесте)
5. `xml-render-service` → `{{ artifact_id }}` (artifactId помников, `spring.application.name`, ключи свойств feign/compose/Dockerfile/gitlab-ci)
6. `com.gaskar.sod` (остатки в pom'ах: groupId, parent groupId) → `{{ group_id }}`

Ликвидibase: `db.changelog.xml` (master) оставить с include на `db/changelog/2026/01/001-initialize-db.xml`; создать этот файл заново — минимальный валидный чейнджсет:

```xml
<databaseChangeLog ...> <!-- та же шапка/namespace, что в donor-out master -->
  <changeSet id="1-initialize-db" author="jforge">
    <createTable tableName="{{ service_slug }}_bootstrap">
      <column name="id" type="bigint"><constraints primaryKey="true"/></column>
    </createTable>
  </changeSet>
</databaseChangeLog>
```

`README.md` — короткий, на русском: что это темплейт jforge, таблица 5 переменных (из манифеста, с дефолтами), как генерировать (`jforge create`).

- [ ] **Step 3: Создать `manifest.yml` в корне темплейта**

```yaml
meta:
  name: sod-sample-java-service
  description: Тестовый шаблон Java-сервиса (скелет на базе xml-render-service)
variables:
  - name: artifact_id
    prompt: "ArtifactId сервиса"
    default: sod-sample-service
  - name: group_id
    prompt: "GroupId (pom и пакеты Java)"
    default: com.gaskar.sod
  - name: service_slug
    prompt: "Идентификатор сервиса (одно слово, нижний регистр)"
    default: sample
  - name: main_class
    prompt: "Имя главного класса (без суффикса Application)"
    default: SampleService
  - name: service_name
    prompt: "Название сервиса для README"
```

- [ ] **Step 4: Проверка отсутствия остатков донора**

Run: `Get-ChildItem -Recurse -File C:\Users\kiortir\Documents\py_projects\sod\jforge-test-template | Select-String -Pattern "xml[.-]render|XmlRender"`
Expected: 0 совпадений. Если есть — починить и повторить.

- [ ] **Step 5: Генерация №1 — полный пресет с дефолтами**

Run: `uv run jforge create C:\Users\kiortir\Documents\py_projects\sod\jforge-test-template C:\Users\kiortir\AppData\Local\Temp\opencode\gen-check-1 --set artifact_id=sod-sample-service --set group_id=com.gaskar.sod --set service_slug=sample --set main_class=SampleService --set service_name=Sample`
Expected: «Проект создан: …», без исключений. Проверка дерева: `Get-ChildItem -Recurse C:\Users\kiortir\AppData\Local\Temp\opencode\gen-check-1 -Name` — есть `api/src/main/java/com/gaskar/sod/sample/rest/v1/constant/UrlsV1.java`, `service/src/main/java/com/gaskar/sod/sample/service/SampleServiceApplication.java`, `…/SampleServiceApplicationTest.java`, `service/src/main/resources/liquibase/db/changelog/2026/01/001-initialize-db.xml`; в `SampleServiceApplication.java` — `package com.gaskar.sod.sample.service;`; в корневом `pom.xml` — `<artifactId>sod-sample-service</artifactId>`.

- [ ] **Step 6: Генерация №2 — другой group_id (доказательство многосегментности)**

Run: `uv run jforge create …\jforge-test-template …\gen-check-2 --set artifact_id=acme-svc --set group_id=com.example.acme --set service_slug=demo --set main_class=AcmeApp --set service_name=Acme`
Expected: дерево `rest-api/src/main/java/com/example/acme/demoapi/…`, `service/src/main/java/com/example/acme/demo/service/AcmeAppApplication.java`, пакеты в файлах `com.example.acme.demo…`.

- [ ] **Step 7: git init + начальный коммит темплейта**

```bash
cd C:\Users\kiortir\Documents\py_projects\sod\jforge-test-template
git init
git add -A
git commit -m "feat: sod sample java service template"
```

- [ ] **Step 8: Прогнать тесты jforge ещё раз**

Run: `uv run pytest`
Expected: PASS полностью (темплейт — внешний репозиторий, на тесты jforge не влияет).
