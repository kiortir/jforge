from pathlib import Path

from jforge.dto.config.repository import (
    GitCredentialsAdapter,
    GitRepositoryMeta,
    LocalRepositoryMeta,
    SshCredentials,
    TokenAuthRef,
    TokenCredentials,
)


class TestRuntimeCredentials:
    def test_ssh_credentials_discriminator(self) -> None:
        c = SshCredentials(ssh_key_path=Path("/home/u/.ssh/id_rsa"))
        assert c.auth_type == "ssh"

    def test_token_credentials_discriminator(self) -> None:
        c = TokenCredentials(username="u", token="tok")
        assert c.auth_type == "token"

    def test_git_credentials_adapter_parses_token(self) -> None:
        c = GitCredentialsAdapter.validate_python(
            {"auth_type": "token", "username": "u", "token": "tok"}
        )
        assert isinstance(c, TokenCredentials)

    def test_git_credentials_adapter_parses_ssh(self) -> None:
        c = GitCredentialsAdapter.validate_python(
            {"auth_type": "ssh", "ssh_key_path": "/home/u/.ssh/id_rsa"}
        )
        assert isinstance(c, SshCredentials)


class TestAuthRef:
    def test_token_auth_ref(self) -> None:
        r = TokenAuthRef(credential_id="abc")
        assert r.auth_type == "token"
        assert r.credential_id == "abc"

    def test_ssh_ref_is_ssh_credentials(self) -> None:
        r = SshCredentials(ssh_key_path=Path("/k"))
        assert isinstance(r, SshCredentials)


class TestGitRepositoryMeta:
    def test_auth_defaults_none_public(self) -> None:
        m = GitRepositoryMeta(url="https://x/y.git", branch="main")
        assert m.auth is None

    def test_meta_holds_ssh_ref_without_secret(self) -> None:
        m = GitRepositoryMeta(
            url="git@x:y.git",
            branch="main",
            auth=SshCredentials(ssh_key_path=Path("/k")),
        )
        dumped = m.model_dump(mode="json")
        assert dumped["auth"]["auth_type"] == "ssh"
        assert Path(dumped["auth"]["ssh_key_path"]) == Path("/k")
        assert "token" not in str(dumped)
        assert "password" not in str(dumped)

    def test_meta_holds_token_ref_only(self) -> None:
        m = GitRepositoryMeta(
            url="https://x/y.git",
            branch="main",
            auth=TokenAuthRef(credential_id="cid"),
        )
        dumped = m.model_dump(mode="json")
        assert dumped["auth"] == {"auth_type": "token", "credential_id": "cid"}

    def test_roundtrip_repository_meta_discriminated(self) -> None:
        m = GitRepositoryMeta(url="https://x/y.git", auth=TokenAuthRef(credential_id="cid"))
        again = type(m).model_validate(m.model_dump(mode="json"))
        assert isinstance(again.auth, TokenAuthRef)
        assert again.auth.credential_id == "cid"


def test_git_branch_defaults_to_none() -> None:
    meta = GitRepositoryMeta(url="https://example.com/repo.git")
    assert meta.branch is None


class TestIdentityString:
    def test_identity_string_local(self) -> None:
        meta = LocalRepositoryMeta(path=Path("/tpl"))
        assert meta.identity_string == f"local|{Path('/tpl').resolve()}"

    def test_identity_string_git(self) -> None:
        meta = GitRepositoryMeta(url="https://example.com/repo.git", branch="main")
        assert meta.identity_string == "git|https://example.com/repo.git|main"
