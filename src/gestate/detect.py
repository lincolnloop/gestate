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
    base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / "uv" / "uv.toml"


def bunfig_path() -> Path:
    return Path.home() / ".bunfig.toml"
