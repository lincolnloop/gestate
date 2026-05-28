"""Project-local config: write each tool's native per-repo age gate.

Unlike the global path (which configures a user's whole machine), these helpers
write committed-to-the-repo files that the tools honor natively — so the policy
travels with the project and applies even to collaborators who never ran gestate.

All functions are pure over a *base* directory (the project root). pip is absent
on purpose: it has no per-project config and no dependency-age gate.
"""

import json
import re
from pathlib import Path

from .config import _load, set_bunfig_min_age, unset_bunfig_min_age

# tool -> the file (relative to the project root) the tool reads
PROJECT_FILES = {
    "npm": ".npmrc",
    "pnpm": "pnpm-workspace.yaml",
    "yarn": ".yarnrc.yml",
    "bun": "bunfig.toml",
    "uv": "uv.toml",
    "deno": "deno.json",
}

# how each tool names the gate key
_NPM_KEY = "min-release-age"
_PNPM_KEY = "minimumReleaseAge"
_YARN_KEY = "npmMinimalAgeGate"
_DENO_KEY = "minimumDependencyAge"
_UV_KEY = "exclude-newer"

WriteResult = str  # "created" | "updated" | "unchanged" | "manual" | "absent" | "removed"


def detect_project_tools(base: Path | None = None) -> set[str]:
    """Return the tools a project gives evidence of (lockfile / manifest / config)."""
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

    # an existing tool config file always counts as that tool being in use
    if has(".npmrc"):
        tools.add("npm")
    if has(".yarnrc.yml"):
        tools.add("yarn")
    if has("bunfig.toml"):
        tools.add("bun")

    # bare package.json with no node lockfile -> assume npm (the default)
    if has("package.json") and not any(node_lock.values()):
        tools.add("npm")

    if has("uv.lock", "pyproject.toml", "uv.toml"):
        tools.add("uv")
    if has("deno.json", "deno.jsonc", "deno.lock"):
        tools.add("deno")

    return tools


# --- INI (.npmrc) -----------------------------------------------------------


def _ini_line(key: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*{re.escape(key)}\s*=", re.IGNORECASE)


def _ini_set(path: Path, key: str, value: str) -> WriteResult:
    line = f"{key}={value}"
    if not path.exists():
        path.write_text(line + "\n")
        return "created"
    lines = path.read_text().splitlines()
    matcher = _ini_line(key)
    for i, existing in enumerate(lines):
        if matcher.match(existing):
            if existing.strip() == line:
                return "unchanged"
            lines[i] = line
            path.write_text("\n".join(lines) + "\n")
            return "updated"
    lines.append(line)
    path.write_text("\n".join(lines) + "\n")
    return "updated"


def _ini_get(path: Path, key: str) -> str | None:
    if not path.exists():
        return None
    matcher = _ini_line(key)
    for existing in path.read_text().splitlines():
        if matcher.match(existing):
            return existing.split("=", 1)[1].strip()
    return None


def _ini_unset(path: Path, key: str) -> WriteResult:
    if not path.exists():
        return "absent"
    matcher = _ini_line(key)
    lines = path.read_text().splitlines()
    kept = [line for line in lines if not matcher.match(line)]
    if len(kept) == len(lines):
        return "absent"
    if any(line.strip() for line in kept):
        path.write_text("\n".join(kept) + "\n")
    else:
        path.unlink()
    return "removed"


# --- YAML (pnpm-workspace.yaml, .yarnrc.yml) --------------------------------
# Single top-level scalar key only; line-based to preserve comments/layout.


def _yaml_line(key: str) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(key)}\s*:", re.IGNORECASE)


def _yaml_set(path: Path, key: str, value: str) -> WriteResult:
    line = f"{key}: {value}"
    if not path.exists():
        path.write_text(line + "\n")
        return "created"
    lines = path.read_text().splitlines()
    matcher = _yaml_line(key)
    for i, existing in enumerate(lines):
        if matcher.match(existing):
            if existing.strip() == line:
                return "unchanged"
            lines[i] = line
            path.write_text("\n".join(lines) + "\n")
            return "updated"
    lines.append(line)
    path.write_text("\n".join(lines) + "\n")
    return "updated"


def _yaml_get(path: Path, key: str) -> str | None:
    if not path.exists():
        return None
    matcher = _yaml_line(key)
    for existing in path.read_text().splitlines():
        if matcher.match(existing):
            return existing.split(":", 1)[1].strip()
    return None


def _yaml_unset(path: Path, key: str) -> WriteResult:
    if not path.exists():
        return "absent"
    matcher = _yaml_line(key)
    lines = path.read_text().splitlines()
    kept = [line for line in lines if not matcher.match(line)]
    if len(kept) == len(lines):
        return "absent"
    if any(line.strip() for line in kept):
        path.write_text("\n".join(kept) + "\n")
    else:
        path.unlink()
    return "removed"


# --- JSON (deno.json) -------------------------------------------------------


def _json_load_or_none(path: Path) -> dict | None:
    """Parse JSON; {} if absent, None if not plain JSON (e.g. JSONC comments)."""
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (ValueError, OSError):
        return None


def _json_set(path: Path, key: str, value: str) -> WriteResult:
    existed = path.exists()
    data = _json_load_or_none(path)
    if data is None:
        return "manual"
    if data.get(key) == value:
        return "unchanged"
    data[key] = value
    path.write_text(json.dumps(data, indent=2) + "\n")
    return "updated" if existed else "created"


def _json_get(path: Path, key: str) -> str | None:
    data = _json_load_or_none(path)
    if not data:
        return None
    val = data.get(key)
    return None if val is None else str(val)


def _json_unset(path: Path, key: str) -> WriteResult:
    data = _json_load_or_none(path)
    if data is None:
        return "manual"
    if key not in data:
        return "absent"
    del data[key]
    if data:
        path.write_text(json.dumps(data, indent=2) + "\n")
    else:
        path.unlink()
    return "removed"


# --- TOML (uv.toml) ---------------------------------------------------------


def _uv_set(path: Path, value: str) -> WriteResult:
    import tomli_w

    existed = path.exists()
    data = _load(path)
    if data.get(_UV_KEY) == value:
        return "unchanged"
    data[_UV_KEY] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        tomli_w.dump(data, f)
    return "updated" if existed else "created"


def _uv_get(path: Path) -> str | None:
    data = _load(path)
    val = data.get(_UV_KEY)
    return None if val is None else str(val)


def _uv_unset(path: Path) -> WriteResult:
    import tomli_w

    if not path.exists():
        return "absent"
    data = _load(path)
    if _UV_KEY not in data:
        return "absent"
    del data[_UV_KEY]
    if data:
        with path.open("wb") as f:
            tomli_w.dump(data, f)
    else:
        path.unlink()
    return "removed"


# --- public dispatch --------------------------------------------------------


def write_project_config(tool: str, base: Path, days: int) -> WriteResult:
    """Write *tool*'s native project config under *base*. Returns what happened."""
    path = Path(base) / PROJECT_FILES[tool]
    if tool == "npm":
        return _ini_set(path, _NPM_KEY, str(days))
    if tool == "pnpm":
        return _yaml_set(path, _PNPM_KEY, str(days * 1440))
    if tool == "yarn":
        return _yaml_set(path, _YARN_KEY, str(days * 1440))
    if tool == "bun":
        existed = path.exists()
        changed = set_bunfig_min_age(path, days * 86400)
        return ("updated" if existed else "created") if changed else "unchanged"
    if tool == "uv":
        return _uv_set(path, f"{days} days")
    if tool == "deno":
        return _json_set(path, _DENO_KEY, f"P{days}D")
    raise ValueError(f"no project config for {tool!r}")


def read_project_config(tool: str, base: Path) -> str | None:
    """Return *tool*'s stored project value under *base*, or None."""
    path = Path(base) / PROJECT_FILES[tool]
    if tool == "npm":
        return _ini_get(path, _NPM_KEY)
    if tool == "pnpm":
        return _yaml_get(path, _PNPM_KEY)
    if tool == "yarn":
        return _yaml_get(path, _YARN_KEY)
    if tool == "bun":
        data = _load(path)
        val = data.get("install", {}).get("minimumReleaseAge")
        return None if val is None else str(val)
    if tool == "uv":
        return _uv_get(path)
    if tool == "deno":
        return _json_get(path, _DENO_KEY)
    raise ValueError(f"no project config for {tool!r}")


def remove_project_config(tool: str, base: Path) -> WriteResult:
    """Remove *tool*'s project gate under *base*. Returns what happened."""
    path = Path(base) / PROJECT_FILES[tool]
    if tool == "npm":
        return _ini_unset(path, _NPM_KEY)
    if tool == "pnpm":
        return _yaml_unset(path, _PNPM_KEY)
    if tool == "yarn":
        return _yaml_unset(path, _YARN_KEY)
    if tool == "bun":
        return "removed" if unset_bunfig_min_age(path) else "absent"
    if tool == "uv":
        return _uv_unset(path)
    if tool == "deno":
        return _json_unset(path, _DENO_KEY)
    raise ValueError(f"no project config for {tool!r}")
