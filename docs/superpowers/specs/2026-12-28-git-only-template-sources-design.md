# Design: git-only template sources

**Дата:** 2026-12-28
**Статус:** согласовано с владельцем проекта в беседе (approaches выбраны 2026-12-28).

## Intent and why

Схлопнуть подсистему подключения шаблонов jforge до одной формы: **git-URL на входе,
ничего не запоминаем, аутентификацию ведает системный git**.

Мотивация владельца: радикально упростить инструмент — меньше собственного кода,
меньше зависимостей, меньше состояния. Сегодняшняя подсистема (регистрация
репозиториев, keyring-пул кредов, auth-промпты, local-провайдер) существует в
основном как обход ограничений pygit2/libgit2, который не использует credential
helpers, ssh-agent и `.ssh/config`. Делегирование транспорта системному git
устраняет саму причину существования этой машинерии.

## Goals

- Один способ задать шаблон: `jforge create --template=<url[#branch]>`.
- Транспорт — `git` CLI (subprocess); auth целиком на системном git.
- Кэш клонов сохраняется (детерминированный id по URL/ветке), добавляется
  CLI-ветка `jforge cache` для просмотра и очистки.
- Полное удаление: local-провайдер, регистрация репозиториев, keyring,
  auth-промпты, зависимость pygit2.

## Non-goals

- Никакой миграции старых данных: зарегистрированные репозитории из config.json
  и старые кэш-записи с UUIDv7-id не переносятся (одноразовый `jforge cache clean`
  выметает недостижимые записи).
- Синтаксис `url#branch` не расширяется на ref-ы, не являющиеся ветками
  (теги/коммиты не поддерживаются; поле `commit` удаляется как неиспользуемое).
- Trust-система (доверие к исполняемому коду шаблонов) не меняется.

## Anti-goals (что сделало бы изменение провальным)

- Потеря устойчивости к недоступному remote: сохранённый кэш обязан продолжать
  работать офлайн (сегодняшний fallback сохраняется).
- Утечка служебных файлов git/кэша в сгенерированный проект (`.git` по-прежнему
  исключается из выдаваемой копии шаблона).

## Constraints

- Слоёная архитектура и конвенции репозитория (docs/architecture/) сохраняются:
  exceptions domain-grouped, DTO pure, тесты зеркалируют src/, архитектурные
  контракты import-linter зелёные.
- Identity-строка меты (`git|url|branch`) **не меняется** — она ключует записи
  TrustStore; смена формата инвалидировала бы существующие доверенности.
- Пользовательские строки — русский.

## Approaches considered

1. **Транспорт:** (а) системный `git` CLI через subprocess — выбран; (б) оставить
   pygit2 и вручную эмулировать credential helpers — отклонено: это и есть
   машинерия, которую убираем, и libgit2 всё равно не умеет ssh-agent/`.ssh/config`.
2. **Ветка:** (а) опция `--branch` — отклонена владельцем; (б) суффикс
   `url#branch` в значении `--template` — выбран владельцем (совпадает с
   существующей identity-строкой прямых источников).
3. **Абстракция репозитория:** (а) оставить ABC `TemplateRepository` + фабрику
   `open_repository` при одном провайдере — выбрано (дешёвый шов расширения,
   принцип "repository is an abstraction" не ломается); (б) влить провайдер в
   GenerationService — отклонено: ломает архитектурный принцип доков.
4. **Кэш:** (а) сохранить детерминированный UUIDv5-кэш — выбрано (повторные
   create не перекачивают репозиторий); (б) clone во временную папку каждый раз —
   отклонено владельцем («про кэш сам хотел сказать»: кэш остаётся).

## Decided how

### CLI

```
jforge create --template=<url[#branch]> <dest> [--set K=V]... [--trust/--no-trust]
jforge cache list
jforge cache clean
jforge cache clean <key>
```

- `--template` — обязательная опция (typer required), позиционного аргумента
  `template` больше нет. Отсутствие значения — штатная ошибка typer.
- Парсинг `url#branch`: сплит по последнему `#`; пустая ветка после `#` —
  ошибка `InvalidTemplateSourceException`; слэши в имени ветки допустимы.
  Локация парсинга — `GenerationService.resolve_template_meta`.
- Определение источника: только git-URL (существующие эвристики schemes +
  scp-like). Проверка «существует как локальная директория» удаляется; не
  похоже на git-URL → `InvalidTemplateSourceException`.
- `jforge cache list` — по строке: id, `url[#branch]` (если есть маркер, см.
  ниже), размер на диске.
- `jforge cache clean` — снести весь `<data_dir>/git/`. Без подтверждения
  (call владельца не требовал; моё решение: кэш полностью воссоздаваем из
  remotes, подтверждение — лишнее трение).
- `jforge cache clean <key>` — key = UUID записи | URL | `url#branch`:
  - UUID — удалить ровно эту запись;
  - `url#branch` — ровно эту запись (uuid5-резолв);
  - голый URL — безветочную запись (uuid5(url)) **плюс все веточные записи
    этого URL** (точное совпадение `url` в маркерах; решение владельца:
    «почистил репо = почистил всё по нему»);
  - не найдено ничего → сообщение и exit 1.

### Транспорт (GitClient, subprocess)

- `clone(url, path, branch=None)` → `git clone [--branch <b>] <url> <path>`;
  stderr захватывается и попадает в `RepositoryCloneException`; git не найден —
  отдельная понятная ошибка. Ветка из `url#branch` не существует на доступном
  remote → жёсткая ошибка (решение владельца от 2026-12-28; прежнее поведение
  «warn и дефолтная ветка» удаляется вместе с checkout-логикой). Уже
  существующая кэш-запись при недоступном remote по-прежнему отдаёт
  сохранённый кэш — офлайн-устойчивость не страдает. Терминальные промпты
  git'а — штатное поведение git (tty спросит, не-tty упадёт быстро);
  `GIT_TERMINAL_PROMPT` не трогаем.
- Refresh-on-use: кэш принадлежит инструменту → синхронизация принудительно
  к состоянию remote (`git fetch origin` + `git reset --hard` к upstream
  текущей ветки); никаких merge/rebase. Точная plumbing-команда — на
  усмотрение исполнителя, intent зафиксирован.
- `get_branches` удаляется (нужен был только промпту регистрации).
- Параметры credentials удаляются из всей цепочки.

### Кэш и identity

- Путь кэша прежний: `<data_dir>/git/<id>`.
- id прямого источника: `uuid5(NAMESPACE_URL, "url")` или
  `uuid5(NAMESPACE_URL, "url#branch")` — как сегодня. Один хелпер
  `git_cache_id(url, branch)` — единственный источник истины, используется
  и в `resolve_template_meta`, и в командах `cache`.
- Разные ветки → разные кэш-записи; checkout внутри кэша не нужен,
  `_checkout_branch` (pygit2) удаляется.
- Маркер записи: `<cache>/.git/jforge/meta.json` c `{url, branch}` — пишется
  после clone и дообновляется при успешном refresh записи без маркера
  (решение от 2026-12-28: старые записи перестают показываться голым id в
  `list` и становятся доступными `clean` по URL). Живёт внутри `.git`,
  поэтому не протекает во временную копию шаблона.
- Ветки, заданные через `url#branch`, при недоступном remote используют свой
  сохранённый кэш — прежний fallback.

### Удаляемое (список файлов/сущностей)

- `cli/commands/repo.py`; ветка `repo` в `main.py`.
- `cli/prompts/repository/**` целиком (entrypoint, local/git prompts,
  auth/_abc, auth/token, auth/ssh_scan, auth/no_auth, auth/pool,
  auth/collector).
- `service/repository_manager.py`; `RepositoryManager` из dependencies.
- `repository/template/impl/local.py`; `LocalTemplateRepository`.
- `git/keyring.py`, `git/resolve.py`; экспорты из `git/__init__.py`.
- DTO: `LocalRepositoryMeta`, `SshCredentials`, `TokenCredentials`,
  `TokenAuthRef`, `GitAuthRef`, `GitCredentials`, `GitCredentialsAdapter`,
  union `RepositoryMeta` (остаётся единственный `GitRepositoryMeta`),
  поле `commit`, поле `auth`. Значение `LOCAL` в `RepositoryTypeEnum`
  удаляется, сам enum остаётся (префикс `git` в identity).
- `LocalConfig` + поле `repositories` + запись/чтение config.json.
  `LocalConfigManager` сохраняется как провайдер `data_dir` (platformdirs);
  оставшийся от прошлых версий config.json игнорируется (уборка файла —
  на усмотрение исполнителя).
- `GenerationService.ensure_dest_not_in_source` и
  `TemplateSourceNotFoundException` (защита была локальная).
- Осиротевшие исключения: `RepositoryBranchCheckoutException`,
  `RepositoryNotFoundException`, `RepositoryAlreadyExistsException`.
- `GenerationService` теряет зависимость `RepositoryManager` (конструктор и
  `dependencies.py` упрощаются).
- Зависимости pyproject: `pygit2`, `keyring`.
- `create.py`: `_resolve_meta`/`select_registered_repository`/
  `_NO_REGISTERED_MESSAGE` — мета берётся из обязательного `--template`.

### Добавляемое

- `cli/commands/cache.py` (ветка `cache` в `main.py`) + сервис
  `service/cache.py` (`CacheManager(data_dir)`): list_entries / clean_all /
  clean_one(key) — резолв ключа и размеры здесь, fs-операции без бизнес-логики
  в CLI.
- `GitClient` переписан на subprocess (модуль `git/client.py` остаётся точкой
  входа).

### Docs

- `docs/architecture/repositories.md` — переписать: git-only, новый lifecycle,
  CLI `cache`, схема identity.
- Прочесать overview.md / conventions.md / cli.md / templates.md / README.md
  и прочие упоминания local-провайдера, repo add, keyring.

### Tests

- Удалить тесты удаляемых модулей (зеркально src/).
- Добавить: парсинг `url#branch` (включая негативные), GitClient на
  monkeypatch subprocess (clone/refresh/ошибки/exit-codes), CacheManager
  (list/маркер/clean_all/clean_one/резолв ключа), CLI cache (typer
  runner). Архитектурные контракты — зелёные; basedpyright: 0 ошибок и 0
  предупреждений в тронутых файлах.

## What's left to the builder

- Точные git-команды refresh (fetch+reset против pull --ff-only) — intent:
  принудительная синхронизация кэша с remote без merge.
- Формат сообщений об ошибках subprocess (русский, stderr включить).
- Утилизация устаревшего config.json на диске.
- Мелочи структуры тестов под существующие фикстуры.
