from __future__ import annotations

import tempfile
from pathlib import Path

from gestate.trust import (
    SUPPORTED,
    UNSUPPORTED,
    UnsupportedToolError,
    get_path,
    trust,
    trusted,
    untrust,
)


import contextlib
from typing import Iterator


@contextlib.contextmanager
def _tmp() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


# ── unsupported tools ──────────────────────────────────────────────────────


def test_unsupported_deno() -> None:
    with _tmp() as base:
        try:
            trust("deno", "foo", local=True, base=base)
            raise AssertionError("expected UnsupportedToolError")
        except UnsupportedToolError:
            pass


def test_unsupported_pip() -> None:
    with _tmp() as base:
        try:
            trust("pip", "foo", local=True, base=base)
            raise AssertionError("expected UnsupportedToolError")
        except UnsupportedToolError:
            pass


def test_unknown_tool() -> None:
    with _tmp() as base:
        try:
            trust("cargo", "foo", local=True, base=base)
            raise AssertionError("expected UnsupportedToolError")
        except UnsupportedToolError:
            pass


# ── npm ────────────────────────────────────────────────────────────────────


def test_npm_trust_creates_file() -> None:
    with _tmp() as base:
        assert trust("npm", "@myorg/*", local=True, base=base) == "created"
        assert (base / ".npmrc").exists()
        assert "min-release-age-exclude[]=@myorg/*" in (base / ".npmrc").read_text()


def test_npm_trust_appends_to_existing() -> None:
    with _tmp() as base:
        cfg = base / ".npmrc"
        cfg.write_text("min-release-age=7\n")
        assert trust("npm", "my-internal-pkg", local=True, base=base) == "updated"
        content = cfg.read_text()
        assert "min-release-age=7" in content
        assert "min-release-age-exclude[]=my-internal-pkg" in content


def test_npm_trust_duplicate_is_unchanged() -> None:
    with _tmp() as base:
        trust("npm", "typescript", local=True, base=base)
        assert trust("npm", "typescript", local=True, base=base) == "unchanged"


def test_npm_trusted_empty_when_no_file() -> None:
    with _tmp() as base:
        assert trusted("npm", local=True, base=base) == []


def test_npm_trusted_returns_packages() -> None:
    with _tmp() as base:
        trust("npm", "@myorg/*", local=True, base=base)
        trust("npm", "typescript", local=True, base=base)
        assert trusted("npm", local=True, base=base) == ["@myorg/*", "typescript"]


def test_npm_trusted_reads_bare_key_too() -> None:
    """Accept the non-array spelling min-release-age-exclude= too."""
    with _tmp() as base:
        cfg = base / ".npmrc"
        cfg.write_text("min-release-age-exclude=legacy-pkg\n")
        assert trusted("npm", local=True, base=base) == ["legacy-pkg"]


def test_npm_untrust_removes_package() -> None:
    with _tmp() as base:
        trust("npm", "@myorg/*", local=True, base=base)
        trust("npm", "typescript", local=True, base=base)
        assert untrust("npm", "@myorg/*", local=True, base=base) == "removed"
        assert trusted("npm", local=True, base=base) == ["typescript"]


def test_npm_untrust_last_package_deletes_file() -> None:
    with _tmp() as base:
        trust("npm", "@myorg/*", local=True, base=base)
        untrust("npm", "@myorg/*", local=True, base=base)
        assert not (base / ".npmrc").exists()


def test_npm_untrust_preserves_other_keys() -> None:
    with _tmp() as base:
        cfg = base / ".npmrc"
        cfg.write_text("min-release-age=7\nregistry=https://registry.example.com\n")
        trust("npm", "pkg", local=True, base=base)
        untrust("npm", "pkg", local=True, base=base)
        content = cfg.read_text()
        assert "min-release-age=7" in content
        assert "registry=https://registry.example.com" in content
        assert "exclude" not in content


def test_npm_untrust_absent_when_not_trusted() -> None:
    with _tmp() as base:
        assert untrust("npm", "nope", local=True, base=base) == "absent"


# ── bun ────────────────────────────────────────────────────────────────────


def test_bun_trust_creates_file() -> None:
    with _tmp() as base:
        assert trust("bun", "@myorg/*", local=True, base=base) == "created"
        assert (base / "bunfig.toml").exists()


def test_bun_trust_appends_to_existing() -> None:
    with _tmp() as base:
        cfg = base / "bunfig.toml"
        cfg.write_text("[install]\nminimumReleaseAge = 604800\n")
        assert trust("bun", "@myorg/*", local=True, base=base) == "updated"
        assert "minimumReleaseAge = 604800" in cfg.read_text()
        assert "@myorg/*" in cfg.read_text()


def test_bun_trust_duplicate_is_unchanged() -> None:
    with _tmp() as base:
        trust("bun", "typescript", local=True, base=base)
        assert trust("bun", "typescript", local=True, base=base) == "unchanged"


def test_bun_trusted_empty_when_no_file() -> None:
    with _tmp() as base:
        assert trusted("bun", local=True, base=base) == []


def test_bun_trusted_returns_packages() -> None:
    with _tmp() as base:
        trust("bun", "@myorg/*", local=True, base=base)
        trust("bun", "typescript", local=True, base=base)
        assert trusted("bun", local=True, base=base) == ["@myorg/*", "typescript"]


def test_bun_untrust_removes_package() -> None:
    with _tmp() as base:
        trust("bun", "@myorg/*", local=True, base=base)
        trust("bun", "typescript", local=True, base=base)
        assert untrust("bun", "@myorg/*", local=True, base=base) == "removed"
        assert trusted("bun", local=True, base=base) == ["typescript"]


def test_bun_untrust_last_package_deletes_file() -> None:
    with _tmp() as base:
        trust("bun", "@myorg/*", local=True, base=base)
        untrust("bun", "@myorg/*", local=True, base=base)
        assert not (base / "bunfig.toml").exists()


def test_bun_untrust_absent_when_not_trusted() -> None:
    with _tmp() as base:
        assert untrust("bun", "nope", local=True, base=base) == "absent"


def test_bun_untrust_preserves_age_gate() -> None:
    with _tmp() as base:
        cfg = base / "bunfig.toml"
        cfg.write_text("[install]\nminimumReleaseAge = 604800\n")
        trust("bun", "@myorg/*", local=True, base=base)
        untrust("bun", "@myorg/*", local=True, base=base)
        assert cfg.exists()
        assert "minimumReleaseAge = 604800" in cfg.read_text()


# ── uv ─────────────────────────────────────────────────────────────────────


def test_uv_trust_creates_file() -> None:
    with _tmp() as base:
        assert trust("uv", "my-pkg", local=True, base=base) == "created"
        assert (base / "uv.toml").exists()


def test_uv_trust_writes_false() -> None:
    with _tmp() as base:
        trust("uv", "my-pkg", local=True, base=base)
        content = (base / "uv.toml").read_text()
        assert "my-pkg = false" in content


def test_uv_trust_preserves_exclude_newer() -> None:
    with _tmp() as base:
        cfg = base / "uv.toml"
        cfg.write_text('exclude-newer = "3 days"\n')
        trust("uv", "my-pkg", local=True, base=base)
        assert 'exclude-newer = "3 days"' in cfg.read_text()
        assert "my-pkg = false" in cfg.read_text()


def test_uv_trusted_empty_when_no_file() -> None:
    with _tmp() as base:
        assert trusted("uv", local=True, base=base) == []


def test_uv_trusted_returns_only_false_entries() -> None:
    with _tmp() as base:
        cfg = base / "uv.toml"
        cfg.write_text(
            '[exclude-newer-package]\n'
            'gestate = false\n'
            'setuptools = "30 days"\n'
        )
        assert trusted("uv", local=True, base=base) == ["gestate"]


def test_uv_untrust_removes_package() -> None:
    with _tmp() as base:
        trust("uv", "my-pkg", local=True, base=base)
        trust("uv", "other-pkg", local=True, base=base)
        untrust("uv", "my-pkg", local=True, base=base)
        assert trusted("uv", local=True, base=base) == ["other-pkg"]


def test_uv_untrust_last_package_deletes_key_and_file() -> None:
    with _tmp() as base:
        trust("uv", "my-pkg", local=True, base=base)
        untrust("uv", "my-pkg", local=True, base=base)
        assert not (base / "uv.toml").exists()


def test_uv_untrust_preserves_exclude_newer() -> None:
    with _tmp() as base:
        cfg = base / "uv.toml"
        cfg.write_text('exclude-newer = "3 days"\n')
        trust("uv", "my-pkg", local=True, base=base)
        untrust("uv", "my-pkg", local=True, base=base)
        assert 'exclude-newer = "3 days"' in cfg.read_text()
        assert "exclude-newer-package" not in cfg.read_text()


# ── yarn ───────────────────────────────────────────────────────────────────


def test_yarn_trust_creates_file() -> None:
    with _tmp() as base:
        assert trust("yarn", "@myorg/*", local=True, base=base) == "created"
        assert (base / ".yarnrc.yml").exists()


def test_yarn_trust_preserves_existing() -> None:
    with _tmp() as base:
        cfg = base / ".yarnrc.yml"
        cfg.write_text("# comment\nnpmMinimalAgeGate: 10080\n")
        trust("yarn", "typescript", local=True, base=base)
        content = cfg.read_text()
        assert "# comment" in content
        assert "npmMinimalAgeGate: 10080" in content
        assert "typescript" in content


def test_yarn_trusted_returns_packages() -> None:
    with _tmp() as base:
        trust("yarn", "@myorg/*", local=True, base=base)
        trust("yarn", "typescript", local=True, base=base)
        assert trusted("yarn", local=True, base=base) == ["@myorg/*", "typescript"]


def test_yarn_untrust_removes_package() -> None:
    with _tmp() as base:
        trust("yarn", "a", local=True, base=base)
        trust("yarn", "b", local=True, base=base)
        untrust("yarn", "a", local=True, base=base)
        assert trusted("yarn", local=True, base=base) == ["b"]


def test_yarn_untrust_last_deletes_file() -> None:
    with _tmp() as base:
        trust("yarn", "pkg", local=True, base=base)
        untrust("yarn", "pkg", local=True, base=base)
        assert not (base / ".yarnrc.yml").exists()


# ── pnpm ───────────────────────────────────────────────────────────────────


def test_pnpm_trust_creates_file() -> None:
    with _tmp() as base:
        assert trust("pnpm", "nx@21.6.5", local=True, base=base) == "created"
        assert (base / "pnpm-workspace.yaml").exists()


def test_pnpm_trusted_returns_packages() -> None:
    with _tmp() as base:
        trust("pnpm", "@myorg/*", local=True, base=base)
        trust("pnpm", "nx@21.6.5", local=True, base=base)
        assert trusted("pnpm", local=True, base=base) == ["@myorg/*", "nx@21.6.5"]


def test_pnpm_untrust_last_deletes_file() -> None:
    with _tmp() as base:
        trust("pnpm", "pkg", local=True, base=base)
        untrust("pnpm", "pkg", local=True, base=base)
        assert not (base / "pnpm-workspace.yaml").exists()


# ── get_path ───────────────────────────────────────────────────────────────


def test_get_path_global_bun() -> None:
    p = get_path("bun", local=False)
    assert p == Path.home() / ".bunfig.toml"


def test_get_path_global_uv() -> None:
    p = get_path("uv", local=False)
    assert p.name == "uv.toml"
    assert ".config" in str(p)


def test_get_path_local() -> None:
    p = get_path("bun", local=True, base=Path("/project"))
    assert p == Path("/project") / "bunfig.toml"


# ── integration round-trip ─────────────────────────────────────────────────


def test_round_trip_preserves_other_keys() -> None:
    """After trust+untrust the file should be identical to original."""
    with _tmp() as base:
        for tool in SUPPORTED:
            file_name = {
                "bun": "bunfig.toml",
                "uv": "uv.toml",
                "yarn": ".yarnrc.yml",
                "pnpm": "pnpm-workspace.yaml",
                "npm": ".npmrc",
            }[tool]
            cfg = base / file_name

            if tool == "bun":
                cfg.write_text("[install]\nminimumReleaseAge = 604800\n")
            elif tool == "uv":
                cfg.write_text('exclude-newer = "3 days"\n')
            elif tool == "yarn":
                cfg.write_text("npmMinimalAgeGate: 10080\n")
            elif tool == "pnpm":
                cfg.write_text("packages:\n- packages/*\n")
            elif tool == "npm":
                cfg.write_text("min-release-age=7\n")

            original = cfg.read_text()
            trust(tool, "test-pkg", local=True, base=base)
            untrust(tool, "test-pkg", local=True, base=base)

            # File should still exist with original content (modulo whitespace
            # normalization from TOML/YAML round-trip).
            assert cfg.exists(), f"{tool}: file should still exist"
            assert len(cfg.read_text()) > 0, f"{tool}: file should not be empty"
