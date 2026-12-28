from uuid import NAMESPACE_URL, uuid5

import pytest

from jforge.service.cache import git_cache_id, split_url_branch


def test_split_url_without_branch() -> None:
    assert split_url_branch("https://host/repo.git") == ("https://host/repo.git", None)


def test_split_url_with_branch() -> None:
    assert split_url_branch("https://host/repo.git#dev") == ("https://host/repo.git", "dev")


def test_split_scp_like_with_branch() -> None:
    assert split_url_branch("git@host:user/repo.git#feature/x") == (
        "git@host:user/repo.git",
        "feature/x",
    )


def test_split_branch_with_slash() -> None:
    assert split_url_branch("https://host/repo.git#feature/x") == (
        "https://host/repo.git",
        "feature/x",
    )


def test_split_empty_branch_raises() -> None:
    with pytest.raises(ValueError):
        _ = split_url_branch("https://host/repo.git#")


def test_git_cache_id_is_uuid5_of_identity() -> None:
    url = "https://host/repo.git"
    assert git_cache_id(url) == uuid5(NAMESPACE_URL, url)
    assert git_cache_id(url, "dev") == uuid5(NAMESPACE_URL, f"{url}#dev")


def test_git_cache_id_branch_varies() -> None:
    assert git_cache_id("https://host/r.git") != git_cache_id("https://host/r.git", "dev")
