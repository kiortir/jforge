from collections.abc import Sequence

import questionary

# User-visible option label -> plain decision string returned to the caller.
_DECISIONS = {
    "Да (запомнить)": "remember",
    "Да (один раз)": "once",
    "Нет": "deny",
}


def ask_consent(
    template_name: str,
    identity: str,
    plugin_files: Sequence[str],
    capabilities: Sequence[str],
) -> str:
    """Ask whether to trust executable plugin code shipped with a template.

    Prompt-only helper: trust resolution (trust store lookup, --trust flag,
    non-TTY handling) lives in the plugin runner, this just collects the
    user's decision. Returns "remember" / "once" / "deny"; a cancelled
    prompt raises KeyboardInterrupt for the CLI layer to surface.
    """
    message = (
        f"Шаблон '{template_name}' из '{identity}' "
        f"содержит исполняемый код: {', '.join(plugin_files) or 'нет'}. "
        f"Возможности: {', '.join(capabilities) or 'нет'}. "
        f"Плагину передаются значения переменных (кроме password). "
        f"Доверять и выполнить?"
    )
    answer = questionary.select(message, choices=list(_DECISIONS)).ask()
    if answer is None:
        raise KeyboardInterrupt
    return _DECISIONS[answer]
