"""Read current release-age config for each supported tool."""

import subprocess
import tomllib
from pathlib import Path


def _cli_get(cmd: list[str]) -> str | None:
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, check=True, timeout=10
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None
    value = result.stdout.strip()
    if not value or value in {"undefined", "null"}:
        return None
    return value


def npm_current() -> str | None:
    return _cli_get(["npm", "config", "get", "min-release-age", "--location=user"])


def pnpm_current() -> str | None:
    return _cli_get(["pnpm", "config", "get", "minimumReleaseAge", "--global"])


def yarn_current() -> str | None:
    return _cli_get(["yarn", "config", "get", "--home", "npmMinimalAgeGate"])


def pip_current() -> str | None:
    return _cli_get(["pip", "config", "get", "global.uploaded-prior-to"]) or _cli_get(
        ["pip3", "config", "get", "global.uploaded-prior-to"]
    )


def bun_current(path: Path) -> str | None:
    if not path.exists():
        return None
    with path.open("rb") as f:
        data = tomllib.load(f)
    val = data.get("install", {}).get("minimumReleaseAge")
    return None if val is None else str(val)


def uv_current(path: Path) -> str | None:
    if not path.exists():
        return None
    with path.open("rb") as f:
        data = tomllib.load(f)
    val = data.get("exclude-newer")
    return None if val is None else str(val)


def deno_current_alias(profile: Path) -> str | None:
    """Return the existing `alias deno=…` line if any, else None."""
    if not profile.exists():
        return None
    for line in profile.read_text().splitlines():
        if line.startswith("alias deno="):
            return line
    return None
