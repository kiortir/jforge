from jforge.dto.config.repository import GitRepositoryMeta, TemplateRepositoryMeta


def test_git_meta_defaults() -> None:
    m = GitRepositoryMeta(url="https://x/y.git")
    assert m.branch is None and m.description == ""


def test_git_meta_identity_tuple() -> None:
    m = GitRepositoryMeta(url="https://x/y.git", branch="dev")
    assert m.identity == ("git", "https://x/y.git", "dev")


def test_identity_string_pins_trust_compatibility() -> None:
    bare = GitRepositoryMeta(url="https://x/y.git").identity_string
    branched = GitRepositoryMeta(url="https://x/y.git", branch="dev").identity_string
    assert bare == "git|https://x/y.git|None"
    assert branched == "git|https://x/y.git|dev"


def test_base_meta_has_no_git_fields() -> None:
    assert not hasattr(TemplateRepositoryMeta(), "url")
