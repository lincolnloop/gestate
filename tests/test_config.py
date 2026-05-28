import tomllib
from pathlib import Path

from gestate.config import (
    remove_deno_alias,
    remove_uv_env_export,
    set_bunfig_min_age,
    set_deno_alias,
    set_uv_exclude_newer,
    unset_bunfig_min_age,
    unset_uv_exclude_newer,
)


def _read(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def test_bunfig_creates_file(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    assert set_bunfig_min_age(cfg, 604800) is True
    assert _read(cfg) == {"install": {"minimumReleaseAge": 604800}}


def test_bunfig_preserves_existing_install_keys(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text('[install]\nregistry = "https://reg.example.com"\n')
    assert set_bunfig_min_age(cfg, 604800) is True
    data = _read(cfg)
    assert data["install"]["registry"] == "https://reg.example.com"
    assert data["install"]["minimumReleaseAge"] == 604800


def test_bunfig_does_not_duplicate_install_table(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text('[install]\nregistry = "https://reg.example.com"\n')
    set_bunfig_min_age(cfg, 604800)
    assert cfg.read_text().count("[install]") == 1


def test_bunfig_noop_when_already_correct(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text("[install]\nminimumReleaseAge = 604800\n")
    assert set_bunfig_min_age(cfg, 604800) is False


def test_uv_creates_file_with_parents(tmp_path: Path) -> None:
    cfg = tmp_path / "config" / "uv" / "uv.toml"
    assert set_uv_exclude_newer(cfg, "7 days") is True
    assert _read(cfg) == {
        "exclude-newer": "7 days",
        "exclude-newer-package": {"gestate": False},
    }


def test_uv_preserves_existing_keys(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text('index-url = "https://pypi.org/simple"\n')
    assert set_uv_exclude_newer(cfg, "7 days") is True
    data = _read(cfg)
    assert data["index-url"] == "https://pypi.org/simple"
    assert data["exclude-newer"] == "7 days"
    assert data["exclude-newer-package"] == {"gestate": False}


def test_uv_preserves_existing_exclude_newer_package_entries(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text(
        'exclude-newer-package = { setuptools = "30 days", torch = false }\n'
    )
    assert set_uv_exclude_newer(cfg, "7 days") is True
    data = _read(cfg)
    assert data["exclude-newer-package"] == {
        "setuptools": "30 days",
        "torch": False,
        "gestate": False,
    }


def test_uv_noop_when_already_correct(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text(
        'exclude-newer = "7 days"\nexclude-newer-package = { gestate = false }\n'
    )
    assert set_uv_exclude_newer(cfg, "7 days") is False


def test_uv_adds_self_exempt_when_only_exclude_newer_present(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text('exclude-newer = "7 days"\n')
    assert set_uv_exclude_newer(cfg, "7 days") is True
    data = _read(cfg)
    assert data["exclude-newer-package"] == {"gestate": False}


def test_remove_uv_env_strips_line_and_backs_up(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    original = (
        'alias ll="ls -la"\n'
        'export UV_EXCLUDE_NEWER=$(date -u -d "7 days ago" +%Y-%m-%dT%H:%M:%SZ)\n'
        'export PATH="$HOME/bin:$PATH"\n'
    )
    profile.write_text(original)
    assert remove_uv_env_export(profile) is True
    new = profile.read_text()
    assert "UV_EXCLUDE_NEWER" not in new
    assert 'alias ll="ls -la"' in new
    assert 'export PATH="$HOME/bin:$PATH"' in new
    assert (tmp_path / ".zshrc.bak").read_text() == original


def test_remove_uv_env_noop_when_absent(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text('alias ll="ls -la"\n')
    assert remove_uv_env_export(profile) is False
    assert not (tmp_path / ".zshrc.bak").exists()


def test_remove_uv_env_noop_when_profile_missing(tmp_path: Path) -> None:
    assert remove_uv_env_export(tmp_path / "no-such-profile") is False


def test_deno_alias_added_to_existing_profile(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text('alias ll="ls -la"\n')
    assert set_deno_alias(profile, "P7D") == "added"
    content = profile.read_text()
    assert 'alias ll="ls -la"' in content
    assert "alias deno='command deno --minimum-dependency-age=P7D'" in content
    assert (tmp_path / ".zshrc.bak").read_text() == 'alias ll="ls -la"\n'


def test_deno_alias_created_when_profile_missing(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    assert set_deno_alias(profile, "P7D") == "added"
    assert (
        profile.read_text()
        == "alias deno='command deno --minimum-dependency-age=P7D'\n"
    )
    assert not (tmp_path / ".zshrc.bak").exists()


def test_deno_alias_noop_when_already_present(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text("alias deno='command deno --minimum-dependency-age=P7D'\n")
    assert set_deno_alias(profile, "P7D") == "present"


def test_deno_alias_refuses_to_clobber_conflicting_alias(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text("alias deno='deno --allow-net'\n")
    assert set_deno_alias(profile, "P7D") == "conflict"
    assert profile.read_text() == "alias deno='deno --allow-net'\n"


def test_unset_bunfig_removes_key_and_deletes_file_when_empty(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text("[install]\nminimumReleaseAge = 604800\n")
    assert unset_bunfig_min_age(cfg) is True
    assert not cfg.exists()


def test_unset_bunfig_preserves_other_install_keys(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text(
        '[install]\nregistry = "https://reg.example.com"\nminimumReleaseAge = 604800\n'
    )
    assert unset_bunfig_min_age(cfg) is True
    assert cfg.exists()
    text = cfg.read_text()
    assert "minimumReleaseAge" not in text
    assert "registry" in text


def test_unset_bunfig_noop_when_key_absent(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text('[install]\nregistry = "https://reg.example.com"\n')
    assert unset_bunfig_min_age(cfg) is False


def test_unset_bunfig_noop_when_file_missing(tmp_path: Path) -> None:
    assert unset_bunfig_min_age(tmp_path / ".bunfig.toml") is False


def test_unset_uv_removes_keys_and_deletes_file_when_empty(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text(
        'exclude-newer = "7 days"\nexclude-newer-package = { gestate = false }\n'
    )
    assert unset_uv_exclude_newer(cfg) is True
    assert not cfg.exists()


def test_unset_uv_preserves_other_keys(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text('index-url = "https://pypi.org/simple"\nexclude-newer = "7 days"\n')
    assert unset_uv_exclude_newer(cfg) is True
    assert cfg.exists()
    text = cfg.read_text()
    assert "exclude-newer" not in text
    assert "index-url" in text


def test_unset_uv_preserves_other_exclude_newer_package_entries(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text(
        'exclude-newer = "7 days"\n'
        'exclude-newer-package = { gestate = false, setuptools = "30 days" }\n'
    )
    assert unset_uv_exclude_newer(cfg) is True
    data = _read(cfg)
    assert "exclude-newer" not in data
    assert data["exclude-newer-package"] == {"setuptools": "30 days"}


def test_remove_deno_alias_strips_our_line_and_keeps_rest(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    original = (
        'alias ll="ls -la"\n'
        "alias deno='command deno --minimum-dependency-age=P7D'\n"
        'export PATH="$HOME/bin:$PATH"\n'
    )
    profile.write_text(original)
    assert remove_deno_alias(profile) == "removed"
    new = profile.read_text()
    assert "alias deno=" not in new
    assert 'alias ll="ls -la"' in new
    assert 'export PATH="$HOME/bin:$PATH"' in new
    assert (tmp_path / ".zshrc.bak").read_text() == original


def test_remove_deno_alias_absent_when_no_deno_line(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text('alias ll="ls -la"\n')
    assert remove_deno_alias(profile) == "absent"


def test_remove_deno_alias_refuses_foreign_alias(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text("alias deno='deno --allow-net'\n")
    assert remove_deno_alias(profile) == "foreign"
    assert profile.read_text() == "alias deno='deno --allow-net'\n"


def test_remove_deno_alias_absent_when_profile_missing(tmp_path: Path) -> None:
    assert remove_deno_alias(tmp_path / "no-such-profile") == "absent"


def test_deno_alias_updates_when_our_prior_alias_has_different_age(
    tmp_path: Path,
) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text(
        'alias ll="ls -la"\n'
        "alias deno='command deno --minimum-dependency-age=P3D'\n"
        'export PATH="$HOME/bin:$PATH"\n'
    )
    assert set_deno_alias(profile, "P7D") == "updated"
    content = profile.read_text()
    assert "minimum-dependency-age=P7D" in content
    assert "minimum-dependency-age=P3D" not in content
    assert 'alias ll="ls -la"' in content
    assert 'export PATH="$HOME/bin:$PATH"' in content
    assert "P3D" in (tmp_path / ".zshrc.bak").read_text()


def test_deno_alias_appends_newline_if_profile_lacks_trailing_newline(
    tmp_path: Path,
) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text('export PATH="$HOME/bin:$PATH"')
    assert set_deno_alias(profile, "P7D") == "added"
    assert profile.read_text() == (
        'export PATH="$HOME/bin:$PATH"\n'
        "alias deno='command deno --minimum-dependency-age=P7D'\n"
    )
