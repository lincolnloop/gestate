"""Keep the global uv `exclude-newer` setting out of committed uv.lock files.

uv records whatever exclude-newer settings were in effect under the lock's `[options]`,
including ones from the user's global uv.toml. Collaborators without that config strip
them again, so the lock flip-flops (astral-sh/uv#18775). A global git clean filter fixes
it: git sees each uv.lock without the entries that came only from the global config,
while uv keeps them in the working copy and stays happy.

Only the entries the global config put there are removed. Anything the project sets
itself (`uv.toml` or `[tool.uv]` next to the lock) stays, as does every other option.
"""

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

FILTER = "gestate-uv"
ATTR_LINE = f"uv.lock filter={FILTER}"
_KEY = re.compile(r'^\s*(["\']?)([^"\'=\s]+)\1\s*=')
# lines under [options] that a project-level exclude-newer would also produce
_NEWER_KEYS = {"exclude-newer", "exclude-newer-span"}


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _load(path: Path) -> dict:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def project_config(lock_dir: Path) -> dict:
    """The uv settings a project sets: `uv.toml` wins over `[tool.uv]`, as in uv."""
    uv_toml = lock_dir / "uv.toml"
    if uv_toml.exists():
        return _load(uv_toml)
    return _load(lock_dir / "pyproject.toml").get("tool", {}).get("uv", {})


def strip_global(lock: str, global_cfg: dict, project_cfg: dict) -> str:
    """Remove the lock's exclude-newer entries that only the global config explains."""
    strip_newer = "exclude-newer" in global_cfg and "exclude-newer" not in project_cfg
    project_pkgs = {_norm(k) for k in project_cfg.get("exclude-newer-package", {})}
    strip_pkgs = {
        _norm(k) for k in global_cfg.get("exclude-newer-package", {})
    } - project_pkgs
    if not strip_newer and not strip_pkgs:
        return lock

    def drop(table: str, line: str) -> bool:
        m = _KEY.match(line)
        if not m:
            return False
        if table == "[options]":
            return strip_newer and m.group(2) in _NEWER_KEYS
        if table == "[options.exclude-newer-package]":
            return _norm(m.group(2)) in strip_pkgs
        return False

    # (table header, lines) for everything before the package list
    blocks: list[tuple[str, list[str]]] = [("", [])]
    lines = lock.splitlines(keepends=True)
    rest: list[str] = []
    for i, line in enumerate(lines):
        if line.startswith("[["):  # the package list: never touched
            rest = lines[i:]
            break
        if line.startswith("["):
            blocks.append((line.strip(), [line]))
        elif not drop(blocks[-1][0], line):
            blocks[-1][1].append(line)

    def emptied(block: list[str]) -> bool:
        return not any(line.strip() for line in block[1:])

    # uv writes a bare [options] above any [options.*] table, so it goes only with them
    subtables = any(t.startswith("[options.") and not emptied(b) for t, b in blocks)
    out: list[str] = []
    for table, block in blocks:
        if table.startswith("[options.") and emptied(block):
            continue
        if table == "[options]" and emptied(block) and not subtables:
            continue
        out += block
    return "".join(out + rest)


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() not in ("", "0", "false", "no", "off")


def clean(lock: str, lock_path: Path, global_path: Path) -> str:
    """*global_path* is the user config uv reads (UV_CONFIG_FILE when that's set)."""
    if _env_flag("UV_NO_CONFIG"):  # uv read no config files, so none of this is theirs
        return lock
    try:
        # with UV_CONFIG_FILE, uv reads only that file and ignores the project's config
        if os.environ.get("UV_CONFIG_FILE"):
            project = {}
        else:
            project = project_config(lock_path.parent)
        # set per project (direnv, CI), so the lock's exclude-newer is the project's
        if os.environ.get("UV_EXCLUDE_NEWER"):
            project = {**project, "exclude-newer": os.environ["UV_EXCLUDE_NEWER"]}
        return strip_global(lock, _load(global_path), project)
    except Exception:  # a filter must never lose the file
        return lock


# --- the global git filter -------------------------------------------------------


def _git_config(*args: str) -> str | None:
    """Write to (or read only) the global config file itself."""
    result = subprocess.run(
        ["git", "config", "--global", *args], capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _git_get(key: str) -> str | None:
    """A setting's effective value outside any repo: system + global, with includes."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    result = subprocess.run(
        ["git", "config", "--includes", "--get", key],
        capture_output=True,
        text=True,
        cwd=Path.home().anchor or "/",
        env=env,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def attributes_path() -> Path:
    """The attributes file git actually reads: core.attributesFile, else XDG's."""
    configured = _git_get("core.attributesFile")
    if configured:
        return Path(configured).expanduser()
    base = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return base / "git" / "attributes"


def default_runner() -> str:
    """How git should start gestate: the installed command, else through uvx."""
    return "gestate" if shutil.which("gestate") else "uvx gestate"


def _command(runner: str) -> str:
    return f"{runner} uv-lock-clean %f"


def _has_attr(path: Path) -> bool:
    """Any uncommented line using our filter, including one written by hand."""
    if not path.exists():
        return False
    return any(
        f"filter={FILTER}" in line.split() and not line.lstrip().startswith("#")
        for line in path.read_text().splitlines()
    )


def filter_installed(runner: str | None = None) -> bool:
    """Whether the filter is set up (with exactly *runner*'s command, when given)."""
    current = _git_get(f"filter.{FILTER}.clean")
    if current is None or (runner is not None and current != _command(runner)):
        return False
    return _has_attr(attributes_path())


def install_filter(runner: str | None = None) -> bool:
    """Add the filter to the global git config. Returns whether anything changed."""
    runner = runner or default_runner()
    if filter_installed(runner):
        return False
    subprocess.run(
        ["git", "config", "--global", f"filter.{FILTER}.clean", _command(runner)],
        check=True,
    )
    attrs = attributes_path()
    if not _has_attr(attrs):
        attrs.parent.mkdir(parents=True, exist_ok=True)
        existing = attrs.read_text() if attrs.exists() else ""
        sep = "" if not existing or existing.endswith("\n") else "\n"
        attrs.write_text(existing + sep + ATTR_LINE + "\n")
    return True


def remove_filter() -> bool:
    """Remove the filter from the global git config. Returns whether anything changed."""
    changed = _git_config("--remove-section", f"filter.{FILTER}") is not None
    attrs = attributes_path()
    lines = attrs.read_text().splitlines() if attrs.exists() else []
    if ATTR_LINE in lines:  # only our own line: one written by hand is the user's
        kept = [line for line in lines if line != ATTR_LINE]
        if any(line.strip() for line in kept):
            attrs.write_text("\n".join(kept) + "\n")
        else:
            attrs.unlink()
        changed = True
    return changed
