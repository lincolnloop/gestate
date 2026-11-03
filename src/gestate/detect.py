"""Locate installed package managers and their config destinations."""

import os
import shutil
import subprocess
from pathlib import Path


def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def yarn_major() -> int | None:
    if not have("yarn"):
        return None
    try:
        result = subprocess.run(
            ["yarn", "--version"], capture_output=True, text=True, check=True, timeout=5
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None
    try:
        return int(result.stdout.strip().split(".")[0])
    except (ValueError, IndexError):
        return None


def npm_version() -> tuple[int, int] | None:
    """Return npm's (major, minor), or None if npm is missing or unparseable."""
    if not have("npm"):
        return None
    try:
        result = subprocess.run(
            ["npm", "--version"], capture_output=True, text=True, check=True, timeout=5
        )
    except (
        subprocess.CalledProcessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None
    try:
        major, minor, *_ = result.stdout.strip().split(".")
        return int(major), int(minor)
    except (ValueError, IndexError):
        return None


def detect_tools() -> dict[str, bool]:
    return {
        "npm": have("npm"),
        "pnpm": have("pnpm"),
        "yarn": have("yarn"),
        "bun": have("bun") or (Path.home() / ".bun" / "bin" / "bun").exists(),
        "deno": have("deno"),
        "pip": have("pip") or have("pip3"),
        "uv": have("uv"),
    }


def detect_profile() -> Path:
    shell = os.environ.get("SHELL", "")
    home = Path.home()
    if "zsh" in shell:
        return home / ".zshrc"
    if "bash" in shell:
        return home / ".bashrc"
    return home / ".profile"


def uv_config_path() -> Path:
    """The user uv.toml uv reads: UV_CONFIG_FILE when set (uv then reads only that)."""
    if os.environ.get("UV_CONFIG_FILE"):
        return Path(os.environ["UV_CONFIG_FILE"]).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / "uv" / "uv.toml"


def bunfig_path() -> Path:
    return Path.home() / ".bunfig.toml"


def detect_project_tools(base: Path | None = None) -> set[str]:
    """Return tools a project gives evidence of (lockfile / manifest / config)."""
    base = Path(base or Path.cwd())

    def has(*names: str) -> bool:
        return any((base / name).exists() for name in names)

    tools: set[str] = set()

    node_lock = {
        "npm": has("package-lock.json"),
        "pnpm": has("pnpm-lock.yaml", "pnpm-workspace.yaml"),
        "yarn": has("yarn.lock"),
        "bun": has("bun.lock", "bun.lockb"),
    }
    tools.update(tool for tool, present in node_lock.items() if present)

    if has(".npmrc"):
        tools.add("npm")
    if has(".yarnrc.yml"):
        tools.add("yarn")
    if has("bunfig.toml"):
        tools.add("bun")

    # bare package.json with no node lockfile -> assume npm
    if has("package.json") and not any(node_lock.values()):
        tools.add("npm")

    if has("uv.lock", "pyproject.toml", "uv.toml"):
        tools.add("uv")
    if has("deno.json", "deno.jsonc", "deno.lock"):
        tools.add("deno")

    return tools
