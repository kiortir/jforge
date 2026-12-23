import questionary
from pygit2 import GitError

from jforge.dto.config.repository import TokenAuthRef, TokenCredentials

from ._abc import AcquiredAuth, AuthContext, AuthStrategy


def _ask_text(message: str) -> str:
    result = questionary.text(message).ask()
    if result is None:
        raise KeyboardInterrupt
    return result


def _ask_password(message: str) -> str:
    result = questionary.password(message).ask()
    if result is None:
        raise KeyboardInterrupt
    return result


def _confirm(message: str, default: bool = True) -> bool:
    result = questionary.confirm(message, default=default).ask()
    if result is None:
        raise KeyboardInterrupt
    return result


class TokenPromptStrategy(AuthStrategy):
    """Asks for an access token; stores it in the keyring on success."""

    def try_acquire(self, ctx: AuthContext) -> AcquiredAuth | None:
        questionary.print("Требуется access token (HTTPS)", style="bold")
        while True:
            username = _ask_text("Имя пользователя")
            token = _ask_password("Токен доступа")
            creds = TokenCredentials(username=username, token=token)
            try:
                ctx.git_client.get_branches(ctx.url, creds)
            except GitError:
                questionary.print("Токен отклонён", style="bold red")
                if not _confirm("Повторить ввод токена?", default=True):
                    return None
                continue
            credential_id = ctx.keyring.store(creds)
            return AcquiredAuth(
                credentials=creds,
                ref=TokenAuthRef(credential_id=credential_id),
            )
