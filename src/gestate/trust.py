"""Manage per-package allowlist exemptions from the release-age gate.

Each supported tool stores its allowlist natively — gestate edits those files
directly, preserving existing formatting via TOML and YAML round-trip libraries.

Unsupported tools (npm, deno, pip) raise UnsupportedToolError with a message
explaining why.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import tomli_w
from ruamel.yaml import YAML

_yaml = YAML()
_yaml.preserve_quotes = True

WriteResult = str  # "created" | "updated" | "unchanged" | "absent" | "removed"

# Tools whose native mechanisms don't include per-package allowlists.
UNSUPPORTED: dict[str, str] = {
    "npm": "npm doesn't support per-package allowlists (tracked at npm/cli#8994).",
    "deno": "deno doesn't support per-package allowlists (--minimum-dependency-age is global).",
    "pip": "pip doesn't support per-package allowlists (uploaded-prior-to is global).",
}


class UnsupportedToolError(ValueError):
    """Tool has no allowlist mechanism."""


# ── TOML helpers (bun, uv) ─────────────────────────────────────────────────


def _toml_load(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as f:
        return tomllib.load(f)


def _toml_dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        tomli_w.dump(data, f)


# ── YAML helpers (yarn, pnpm) ──────────────────────────────────────────────


def _yaml_load(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open() as f:
        data = _yaml.load(f)
    return data if data is not None else {}


def _yaml_dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        _yaml.dump(data, f)


# ── bun ────────────────────────────────────────────────────────────────────


def _bun_trusted(path: Path) -> list[str]:
    data = _toml_load(path)
    return list(data.get("install", {}).get("minimumReleaseAgeExcludes", []))


def _bun_trust(path: Path, package: str) -> WriteResult:
    data = _toml_load(path)
    existed = bool(data)
    install = data.setdefault("install", {})
    excludes: list = install.setdefault("minimumReleaseAgeExcludes", [])
    if package in excludes:
        return "unchanged"
    excludes.append(package)
    _toml_dump(path, data)
    return "updated" if existed else "created"


def _bun_untrust(path: Path, package: str) -> WriteResult:
    if not path.exists():
        return "absent"
    data = _toml_load(path)
    excludes: list = data.get("install", {}).get("minimumReleaseAgeExcludes", [])
    if package not in excludes:
        return "absent"
    excludes.remove(package)
    # Clean up empty containers.
    if not excludes:
        del data["install"]["minimumReleaseAgeExcludes"]
        if not data["install"]:
            del data["install"]
    if not data:
        path.unlink()
    else:
        _toml_dump(path, data)
    return "removed"


# ── uv ─────────────────────────────────────────────────────────────────────


def _uv_trusted(path: Path) -> list[str]:
    data = _toml_load(path)
    pkgs: dict = data.get("exclude-newer-package", {})
    return [k for k, v in pkgs.items() if v is False]


def _uv_trust(path: Path, package: str) -> WriteResult:
    data = _toml_load(path)
    existed = bool(data)
    excludes: dict = data.setdefault("exclude-newer-package", {})
    if excludes.get(package) is False:
        return "unchanged"
    excludes[package] = False
    _toml_dump(path, data)
    return "updated" if existed else "created"


def _uv_untrust(path: Path, package: str) -> WriteResult:
    if not path.exists():
        return "absent"
    data = _toml_load(path)
    excludes: dict = data.get("exclude-newer-package", {})
    if package not in excludes:
        return "absent"
    del excludes[package]
    if not excludes:
        del data["exclude-newer-package"]
    if not data:
        path.unlink()
    else:
        _toml_dump(path, data)
    return "removed"


# ── yarn ───────────────────────────────────────────────────────────────────


def _yarn_trusted(path: Path) -> list[str]:
    data = _yaml_load(path)
    return list(data.get("npmPreapprovedPackages", []))


def _yarn_trust(path: Path, package: str) -> WriteResult:
    data = _yaml_load(path)
    existed = bool(data)
    approved: list = data.setdefault("npmPreapprovedPackages", [])
    if package in approved:
        return "unchanged"
    approved.append(package)
    _yaml_dump(path, data)
    return "updated" if existed else "created"


def _yarn_untrust(path: Path, package: str) -> WriteResult:
    if not path.exists():
        return "absent"
    data = _yaml_load(path)
    approved: list = data.get("npmPreapprovedPackages", [])
    if package not in approved:
        return "absent"
    approved.remove(package)
    if not approved:
        del data["npmPreapprovedPackages"]
    if not data:
        path.unlink()
    else:
        _yaml_dump(path, data)
    return "removed"


# ── pnpm ───────────────────────────────────────────────────────────────────
# Only project-local (pnpm-workspace.yaml). Global pnpm trust lives in
# ~/.npmrc as kebab-case INI — a different format not yet implemented here.


def _pnpm_trusted(path: Path) -> list[str]:
    data = _yaml_load(path)
    return list(data.get("minimumReleaseAgeExclude", []))


def _pnpm_trust(path: Path, package: str) -> WriteResult:
    data = _yaml_load(path)
    existed = bool(data)
    excludes: list = data.setdefault("minimumReleaseAgeExclude", [])
    if package in excludes:
        return "unchanged"
    excludes.append(package)
    _yaml_dump(path, data)
    return "updated" if existed else "created"


def _pnpm_untrust(path: Path, package: str) -> WriteResult:
    if not path.exists():
        return "absent"
    data = _yaml_load(path)
    excludes: list = data.get("minimumReleaseAgeExclude", [])
    if package not in excludes:
        return "absent"
    excludes.remove(package)
    if not excludes:
        del data["minimumReleaseAgeExclude"]
    if not data:
        path.unlink()
    else:
        _yaml_dump(path, data)
    return "removed"


# ── Dispatch ───────────────────────────────────────────────────────────────

# Per-tool implementation triples: (trusted_fn, trust_fn, untrust_fn)
_TOOLS: dict[str, tuple] = {
    "bun": (_bun_trusted, _bun_trust, _bun_untrust),
    "uv": (_uv_trusted, _uv_trust, _uv_untrust),
    "yarn": (_yarn_trusted, _yarn_trust, _yarn_untrust),
    "pnpm": (_pnpm_trusted, _pnpm_trust, _pnpm_untrust),
}

# Project-level file names (relative to project root).
PROJECT_FILES: dict[str, str] = {
    "bun": "bunfig.toml",
    "uv": "uv.toml",
    "yarn": ".yarnrc.yml",
    "pnpm": "pnpm-workspace.yaml",
}

SUPPORTED = frozenset(_TOOLS)


def _check_tool(tool: str) -> None:
    if tool in UNSUPPORTED:
        raise UnsupportedToolError(UNSUPPORTED[tool])
    if tool not in _TOOLS:
        raise UnsupportedToolError(f"unknown tool {tool!r}")


def get_path(tool: str, *, local: bool = False, base: Path | None = None) -> Path:
    """Return the config file path for *tool* at the given scope."""
    _check_tool(tool)
    if local:
        root = Path(base or Path.cwd())
        return root / PROJECT_FILES[tool]
    # Global paths
    home = Path.home()
    paths = {
        "bun": home / ".bunfig.toml",
        "uv": home / ".config" / "uv" / "uv.toml",
        "yarn": home / ".yarnrc.yml",
        "pnpm": home / "pnpm-workspace.yaml",
    }
    return paths[tool]


def trust(tool: str, package: str, *, local: bool = False, base: Path | None = None) -> WriteResult:
    """Add *package* to *tool*'s allowlist. Returns what happened."""
    _check_tool(tool)
    path = get_path(tool, local=local, base=base)
    _, trust_fn, _ = _TOOLS[tool]
    return trust_fn(path, package)


def untrust(tool: str, package: str, *, local: bool = False, base: Path | None = None) -> WriteResult:
    """Remove *package* from *tool*'s allowlist. Returns what happened."""
    _check_tool(tool)
    path = get_path(tool, local=local, base=base)
    _, _, untrust_fn = _TOOLS[tool]
    return untrust_fn(path, package)


def trusted(tool: str, *, local: bool = False, base: Path | None = None) -> list[str]:
    """Return the list of trusted packages for *tool*."""
    _check_tool(tool)
    path = get_path(tool, local=local, base=base)
    trusted_fn, _, _ = _TOOLS[tool]
    return trusted_fn(path)
