# Design: Git Authentication for GitRepositoryPrompt

## Goal

Add authentication support to GitRepositoryPrompt for protected repositories. Support HTTPS (username/password or token) and SSH (key path) authentication. Store credentials in system keyring.

## Data Model

```python
# src/jforge/dto/config/repository.py

class HttpCredentials(BaseModel):
    auth_type: Literal["https"] = "https"
    username: str
    password: str  # или token

class SshCredentials(BaseModel):
    auth_type: Literal["ssh"] = "ssh"
    ssh_key_path: Path

GitCredentials = Annotated[
    Union[HttpCredentials, SshCredentials], 
    Field(discriminator="auth_type")
]

class GitRepositoryMeta(TemplateRepositoryMeta):
    type: Literal[RepositoryTypeEnum.GIT] = RepositoryTypeEnum.GIT
    url: str
    branch: str = "main"
    commit: str | None = None
    credentials: GitCredentials | None = None
```

## Keyring Service

```python
# src/jforge/git/keyring.py

class CredentialKeyring:
    def __init__(self, service_name: str = "jforge"):
        self.service_name = service_name

    def get_all_credentials(self) -> dict[str, GitCredentials]:
        """Получить все сохранённые credentials"""
        stored = keyring.get_password(self.service_name, "__all__")
        if stored:
            data = json.loads(stored)
            adapter = TypeAdapter(GitCredentials)
            return {url: adapter.validate_python(creds) for url, creds in data.items()}
        return {}

    def get_credentials(self, url: str) -> GitCredentials | None:
        """Получить credentials для URL"""
        all_creds = self.get_all_credentials()
        return all_creds.get(url)

    def save_credentials(self, url: str, credentials: GitCredentials) -> None:
        """Сохранить credentials для URL"""
        all_creds = self.get_all_credentials()
        all_creds[url] = credentials
        data = {url: creds.model_dump() for url, creds in all_creds.items()}
        keyring.set_password(self.service_name, "__all__", json.dumps(data))

    def delete_credentials(self, url: str) -> None:
        """Удалить credentials для URL"""
        all_creds = self.get_all_credentials()
        if url in all_creds:
            del all_creds[url]
            data = {url: creds.model_dump() for url, creds in all_creds.items()}
            keyring.set_password(self.service_name, "__all__", json.dumps(data))
```

## GitClient Changes

```python
# src/jforge/git/client.py

class GitClient:
    def __init__(self):
        self.keyring = CredentialKeyring()

    def get_branches(self, url: str, credentials: GitCredentials | None = None) -> list[str]:
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            repo = pygit2.init_repository(tmpdir, bare=True)
            remote = repo.remotes.create("origin", url)
            callbacks = self._get_callbacks(credentials)
            remote.fetch(callbacks=callbacks)
            branches = [
                ref.shorthand.split("/", 1)[-1]
                for ref in repo.references.iterator()
                if ref.shorthand and not ref.shorthand.startswith("HEAD")
            ]
            return branches

    def clone(self, url: str, path: Path, credentials: GitCredentials | None = None) -> None:
        callbacks = self._get_callbacks(credentials)
        pygit2.clone_repository(url, str(path), callbacks=callbacks)

    def pull(self, path: Path, credentials: GitCredentials | None = None) -> None:
        repo = pygit2.Repository(str(path))
        remote = repo.remotes["origin"]
        callbacks = self._get_callbacks(credentials)
        remote.fetch(callbacks=callbacks)
        branch = repo.head.shorthand
        remote_ref = f"refs/remotes/origin/{branch}"
        remote_commit = repo.revparse_single(remote_ref)
        repo.checkout_tree(remote_commit)
        repo.head.set_target(remote_commit.id)

    def _get_callbacks(self, credentials: GitCredentials | None) -> pygit2.callbacks.RemoteCallbacks | None:
        if credentials is None:
            return None
        if isinstance(credentials, HttpCredentials):
            return pygit2.callbacks.RemoteCallbacks(
                credentials=UserPass(credentials.username, credentials.password)
            )
        elif isinstance(credentials, SshCredentials):
            keypair = Keypair(
                username="git",
                publickey=str(credentials.ssh_key_path),
                privatekey=str(credentials.ssh_key_path),
                passphrase=None
            )
            return pygit2.callbacks.RemoteCallbacks(credentials=keypair)
        return None
```

## GitRepositoryPrompt Changes

```python
# src/jforge/cli/prompts/repository/git_repository_prompt.py

class GitRepositoryPrompt(Prompt[GitRepositoryMeta]):
    def __init__(self) -> None:
        self.git_client = GitClient()
        self.keyring = CredentialKeyring()

    def ask(self) -> GitRepositoryMeta:
        url = self.ask_input(
            questionary.text("Ссылка на репозиторий", validate=self._validate_git_url)
        )
        credentials = self._ask_credentials(url)
        branches = self._get_branches(url, credentials)
        return GitRepositoryMeta(
            url=url,
            branch=branches,
            description=questionary.text("Описание").ask() or "",
            credentials=credentials,
        )

    def _ask_credentials(self, url: str) -> GitCredentials | None:
        # Шаг 1: Попробовать без credentials
        try:
            self.git_client.get_branches(url)
            return None  # Публичный репозиторий
        except Exception:
            pass
        
        # Шаг 2: Перебрать сохранённые credentials
        all_creds = self.keyring.get_all_credentials()
        for saved_url, creds in all_creds.items():
            try:
                self.git_client.get_branches(url, creds)
                use = questionary.confirm(
                    f"Использовать credentials для {saved_url}?"
                ).ask()
                if use:
                    return creds
            except Exception:
                continue
        
        # Шаг 3: Спросить новый credentials
        auth_choice = questionary.select(
            "Тип аутентификации",
            choices=[
                questionary.Choice("HTTPS (login/password или token)", "https"),
                questionary.Choice("SSH (ключ)", "ssh"),
            ]
        ).ask()
        
        if auth_choice == "https":
            creds = self._ask_https_credentials(url)
        elif auth_choice == "ssh":
            creds = self._ask_ssh_credentials(url)
        else:
            return None
        
        if creds:
            save = questionary.confirm("Сохранить credentials?").ask()
            if save:
                self.keyring.save_credentials(url, creds)
        
        return creds
```

## File Structure

```
src/jforge/
├── dto/config/
│   └── repository.py           # HttpCredentials, SshCredentials, GitCredentials
├── git/
│   ├── __init__.py
│   ├── client.py               # GitClient (обновить)
│   └── keyring.py              # CredentialKeyring (новый)
└── cli/prompts/repository/
    └── git_repository_prompt.py # GitRepositoryPrompt (обновить)
```

## Dependencies

Add to `pyproject.toml`:
```toml
dependencies = [
    ...
    "keyring>=25.0",
]
```

## Behavior

- **Public repository:** No credentials needed, auth step skipped
- **Stored credentials:** Try each stored credential until one works
- **New credentials:** Ask type (HTTPS/SSH), collect details, optionally save
- **HTTPS:** username + password/token
- **SSH:** path to private key (default: ~/.ssh/id_rsa)

## Integration

This component extends the existing `GitRepositoryPrompt` and `GitClient` to support authenticated repositories.
