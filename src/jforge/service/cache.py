"""Cache-namespace helpers shared by template resolution and cache management."""

from uuid import NAMESPACE_URL, UUID, uuid5


def split_url_branch(arg: str) -> tuple[str, str | None]:
    """Split a git URL with an optional ``#branch`` suffix.

    Splits on the last ``#``; a URL without ``#`` yields no branch.
    """
    parts = arg.rsplit("#", 1)
    if len(parts) == 1:
        return arg, None
    url, branch = parts
    if not branch:
        msg = f"Empty branch name after '#': {arg!r}"
        raise ValueError(msg)
    return url, branch


def git_cache_id(url: str, branch: str | None = None) -> UUID:
    """Return a deterministic cache id for a git URL and optional branch."""
    identity = f"{url}#{branch}" if branch is not None else url
    return uuid5(NAMESPACE_URL, identity)
