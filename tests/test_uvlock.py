import subprocess
from pathlib import Path

import pytest

from gestate import uvlock

HEAD = 'version = 1\nrevision = 5\nrequires-python = ">=3.13"\n\n'
PACKAGES = '[[package]]\nname = "six"\nversion = "1.17.0"\n'
RELATIVE = (
    "[options]\n"
    'exclude-newer = "0001-01-01T00:00:00Z" # This has no effect and is included'
    " for backwards compatibility when using relative exclude-newer values.\n"
    'exclude-newer-span = "P3D"\n'
    "\n"
    "[options.exclude-newer-package]\n"
    "django-mjml-templates = false\n"
    "gestate = false\n"
    "\n"
)
GLOBAL = {
    "exclude-newer": "3 days",
    "exclude-newer-package": {"gestate": False, "django_mjml_templates": False},
}


def test_strips_everything_the_global_config_wrote() -> None:
    lock = HEAD + RELATIVE + PACKAGES
    assert uvlock.strip_global(lock, GLOBAL, {}) == HEAD + PACKAGES


def test_absolute_exclude_newer_is_stripped_too() -> None:
    lock = HEAD + '[options]\nexclude-newer = "2025-01-01T00:00:00Z"\n\n' + PACKAGES
    cfg = {"exclude-newer": "2025-01-01T00:00:00Z"}
    assert uvlock.strip_global(lock, cfg, {}) == HEAD + PACKAGES


def test_project_exclude_newer_wins_and_is_kept() -> None:
    lock = HEAD + RELATIVE + PACKAGES
    out = uvlock.strip_global(lock, GLOBAL, {"exclude-newer": "5 days"})
    assert 'exclude-newer-span = "P3D"' in out
    assert "[options.exclude-newer-package]" not in out


def test_project_package_entries_are_kept() -> None:
    lock = HEAD + RELATIVE + PACKAGES
    out = uvlock.strip_global(
        lock, GLOBAL, {"exclude-newer-package": {"gestate": False}}
    )
    assert (
        out
        == HEAD
        + "[options]\n\n[options.exclude-newer-package]\ngestate = false\n\n"
        + PACKAGES
    )


def test_other_options_survive() -> None:
    lock = (
        HEAD
        + '[options]\nresolution-mode = "lowest-direct"\n'
        + RELATIVE[10:]
        + PACKAGES
    )
    out = uvlock.strip_global(lock, GLOBAL, {})
    assert out == HEAD + '[options]\nresolution-mode = "lowest-direct"\n\n' + PACKAGES


def test_nothing_global_means_untouched() -> None:
    lock = HEAD + RELATIVE + PACKAGES
    assert uvlock.strip_global(lock, {}, {}) == lock


def test_package_tables_are_never_touched() -> None:
    lock = HEAD + RELATIVE + PACKAGES + "\n[options]\nexclude-newer = 'x'\n"
    assert uvlock.strip_global(lock, GLOBAL, {}).endswith(
        "[options]\nexclude-newer = 'x'\n"
    )


def test_project_config_prefers_uv_toml(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv]\nexclude-newer = "9 days"\n')
    assert uvlock.project_config(tmp_path) == {"exclude-newer": "9 days"}
    (tmp_path / "uv.toml").write_text('exclude-newer = "1 day"\n')
    assert uvlock.project_config(tmp_path) == {"exclude-newer": "1 day"}


def test_clean_reads_configs_from_disk(tmp_path: Path) -> None:
    global_cfg = tmp_path / "uv.toml"
    global_cfg.write_text(
        'exclude-newer = "3 days"\n[exclude-newer-package]\ngestate = false\n'
    )
    (tmp_path / "proj").mkdir()
    lock = HEAD + RELATIVE + PACKAGES
    out = uvlock.clean(lock, tmp_path / "proj" / "uv.lock", global_cfg)
    assert (
        out
        == HEAD
        + "[options]\n\n[options.exclude-newer-package]\ndjango-mjml-templates = false\n\n"
        + PACKAGES
    )


def test_clean_survives_broken_config(tmp_path: Path) -> None:
    global_cfg = tmp_path / "uv.toml"
    global_cfg.write_text("not = [toml")
    lock = HEAD + RELATIVE + PACKAGES
    assert uvlock.clean(lock, tmp_path / "uv.lock", global_cfg) == lock


@pytest.fixture
def git_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate `git config --global` and the global attributes file."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    return tmp_path


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()


def test_install_and_remove_filter(git_home: Path) -> None:
    attrs = git_home / ".config" / "git" / "attributes"
    attrs.parent.mkdir(parents=True)
    attrs.write_text("*.png binary\n")

    assert not uvlock.filter_installed()
    assert uvlock.install_filter("gestate") is True
    assert uvlock.filter_installed("gestate")
    assert (
        _git("config", "--global", "filter.gestate-uv.clean")
        == "gestate uv-lock-clean %f"
    )
    assert attrs.read_text() == "*.png binary\nuv.lock filter=gestate-uv\n"
    assert uvlock.install_filter("gestate") is False

    assert uvlock.remove_filter() is True
    assert _git("config", "--global", "filter.gestate-uv.clean") == ""
    assert attrs.read_text() == "*.png binary\n"
    assert uvlock.remove_filter() is False


def test_remove_deletes_attributes_file_it_emptied(git_home: Path) -> None:
    uvlock.install_filter("gestate")
    attrs = git_home / ".config" / "git" / "attributes"
    assert attrs.exists()
    uvlock.remove_filter()
    assert not attrs.exists()


def test_honours_core_attributes_file(git_home: Path) -> None:
    subprocess.run(
        ["git", "config", "--global", "core.attributesFile", "~/my-attrs"], check=True
    )
    uvlock.install_filter("gestate")
    assert (git_home / "my-attrs").read_text() == "uv.lock filter=gestate-uv\n"


def test_install_updates_a_stale_command(git_home: Path) -> None:
    uvlock.install_filter("uvx gestate")
    assert not uvlock.filter_installed("gestate")
    assert uvlock.install_filter("gestate") is True
    assert (
        _git("config", "--global", "filter.gestate-uv.clean")
        == "gestate uv-lock-clean %f"
    )


def test_bare_options_header_kept_when_a_sub_table_survives() -> None:
    # uv writes an empty [options] above [options.exclude-newer-package]
    lock = HEAD + RELATIVE + PACKAGES
    out = uvlock.strip_global(
        lock, GLOBAL, {"exclude-newer-package": {"gestate": False}}
    )
    assert out == (
        HEAD
        + "[options]\n\n[options.exclude-newer-package]\ngestate = false\n\n"
        + PACKAGES
    )


def test_bare_options_header_dropped_when_everything_goes() -> None:
    lock = (
        HEAD
        + "[options]\n\n[options.exclude-newer-package]\ngestate = false\n\n"
        + PACKAGES
    )
    cfg = {"exclude-newer-package": {"gestate": False}}
    assert uvlock.strip_global(lock, cfg, {}) == HEAD + PACKAGES


def test_uv_exclude_newer_env_counts_as_project_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    global_cfg = tmp_path / "uv.toml"
    global_cfg.write_text('exclude-newer = "3 days"\n')
    lock = HEAD + '[options]\nexclude-newer = "2026-10-10T00:00:00Z"\n\n' + PACKAGES
    lock_path = tmp_path / "proj" / "uv.lock"
    monkeypatch.setenv("UV_EXCLUDE_NEWER", "2026-10-10T00:00:00Z")
    assert uvlock.clean(lock, lock_path, global_cfg) == lock
    monkeypatch.delenv("UV_EXCLUDE_NEWER")
    assert uvlock.clean(lock, lock_path, global_cfg) == HEAD + PACKAGES


def test_attributes_path_follows_includes(git_home: Path) -> None:
    extra = git_home / ".gitconfig-extra"
    extra.write_text("[core]\n\tattributesFile = ~/inc-attrs\n")
    subprocess.run(
        ["git", "config", "--global", "include.path", str(extra)], check=True
    )
    assert uvlock.attributes_path() == git_home / "inc-attrs"
    uvlock.install_filter("gestate")
    repo = git_home / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "uv.lock").write_text("")
    out = subprocess.run(
        ["git", "check-attr", "filter", "uv.lock"],
        cwd=repo,
        capture_output=True,
        text=True,
    ).stdout
    assert out.strip() == "uv.lock: filter: gestate-uv"


def test_attributes_path_sees_system_config(
    git_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = git_home / "system.gitconfig"
    system.write_text(f"[core]\n\tattributesFile = {git_home}/sys-attrs\n")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(system))
    assert uvlock.attributes_path() == git_home / "sys-attrs"


def test_hand_written_attribute_counts_as_installed(git_home: Path) -> None:
    attrs = git_home / ".config" / "git" / "attributes"
    attrs.parent.mkdir(parents=True)
    attrs.write_text("**/uv.lock   filter=gestate-uv\n")
    uvlock.install_filter("gestate")
    assert attrs.read_text() == "**/uv.lock   filter=gestate-uv\n"
    assert uvlock.filter_installed("gestate")
    uvlock.remove_filter()  # the user's own line is theirs to remove
    assert attrs.read_text() == "**/uv.lock   filter=gestate-uv\n"


def test_commented_attribute_is_not_installed(git_home: Path) -> None:
    attrs = git_home / ".config" / "git" / "attributes"
    attrs.parent.mkdir(parents=True)
    attrs.write_text("# uv.lock filter=gestate-uv\n")
    uvlock.install_filter("gestate")
    assert attrs.read_text().endswith("\nuv.lock filter=gestate-uv\n")


def test_uv_config_file_replaces_global_and_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # uv reads only UV_CONFIG_FILE: the project's [tool.uv] is ignored too
    custom = tmp_path / "custom.toml"
    custom.write_text('exclude-newer = "9 days"\n')
    (tmp_path / "proj").mkdir()
    (tmp_path / "proj" / "pyproject.toml").write_text(
        '[tool.uv]\nexclude-newer = "5 days"\n'
    )
    lock = HEAD + RELATIVE.replace("P3D", "P9D") + PACKAGES
    monkeypatch.setenv("UV_CONFIG_FILE", str(custom))
    out = uvlock.clean(lock, tmp_path / "proj" / "uv.lock", custom)
    assert "exclude-newer-span" not in out


def test_uv_no_config_leaves_lock_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    global_cfg = tmp_path / "uv.toml"
    global_cfg.write_text('exclude-newer = "3 days"\n')
    lock = HEAD + RELATIVE + PACKAGES
    monkeypatch.setenv("UV_NO_CONFIG", "1")
    assert uvlock.clean(lock, tmp_path / "proj" / "uv.lock", global_cfg) == lock
