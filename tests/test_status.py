from pathlib import Path

from gestate.status import bun_current, deno_current_alias, uv_current


def test_bun_current_returns_none_when_file_missing(tmp_path: Path) -> None:
    assert bun_current(tmp_path / ".bunfig.toml") is None


def test_bun_current_returns_none_when_install_table_absent(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text('[other]\nkey = "value"\n')
    assert bun_current(cfg) is None


def test_bun_current_returns_value_as_string(tmp_path: Path) -> None:
    cfg = tmp_path / ".bunfig.toml"
    cfg.write_text("[install]\nminimumReleaseAge = 604800\n")
    assert bun_current(cfg) == "604800"


def test_uv_current_returns_none_when_file_missing(tmp_path: Path) -> None:
    assert uv_current(tmp_path / "uv.toml") is None


def test_uv_current_returns_none_when_key_absent(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text('index-url = "https://pypi.org/simple"\n')
    assert uv_current(cfg) is None


def test_uv_current_returns_value(tmp_path: Path) -> None:
    cfg = tmp_path / "uv.toml"
    cfg.write_text('exclude-newer = "7 days"\n')
    assert uv_current(cfg) == "7 days"


def test_deno_current_alias_returns_none_when_profile_missing(tmp_path: Path) -> None:
    assert deno_current_alias(tmp_path / ".zshrc") is None


def test_deno_current_alias_returns_none_when_no_deno_alias(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text('alias ll="ls -la"\n')
    assert deno_current_alias(profile) is None


def test_deno_current_alias_returns_matching_line(tmp_path: Path) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text(
        "alias ll=\"ls -la\"\nalias deno='command deno --minimum-dependency-age=P7D'\n"
    )
    assert (
        deno_current_alias(profile)
        == "alias deno='command deno --minimum-dependency-age=P7D'"
    )


def test_deno_current_alias_returns_conflicting_line_when_present(
    tmp_path: Path,
) -> None:
    profile = tmp_path / ".zshrc"
    profile.write_text("alias deno='deno --allow-net'\n")
    assert deno_current_alias(profile) == "alias deno='deno --allow-net'"
