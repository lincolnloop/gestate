"""Config-file editors. Pure functions over given paths — no subprocess, no globals."""

import re
import tomllib
from pathlib import Path

import tomli_w

_DENO_OUR_LINE = re.compile(
    r"^alias deno='command deno --minimum-dependency-age=[^']+'$",
    re.MULTILINE,
)


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as f:
        return tomllib.load(f)


def _dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        tomli_w.dump(data, f)


def set_bunfig_min_age(path: Path, seconds: int) -> bool:
    data = _load(path)
    install = data.setdefault("install", {})
    if install.get("minimumReleaseAge") == seconds:
        return False
    install["minimumReleaseAge"] = seconds
    _dump(path, data)
    return True


def set_uv_exclude_newer(path: Path, value: str) -> bool:
    data = _load(path)
    changed = False
    if data.get("exclude-newer") != value:
        data["exclude-newer"] = value
        changed = True
    excludes = data.get("exclude-newer-package", {})
    if excludes.get("gestate") is not False:
        excludes["gestate"] = False
        data["exclude-newer-package"] = excludes
        changed = True
    if changed:
        _dump(path, data)
    return changed


def remove_uv_env_export(profile: Path) -> bool:
    """Strip stale UV_EXCLUDE_NEWER exports from a shell profile, saving a `.bak`."""
    if not profile.exists():
        return False
    original = profile.read_text()
    kept = [
        line
        for line in original.splitlines(keepends=True)
        if "UV_EXCLUDE_NEWER" not in line
    ]
    new = "".join(kept)
    if new == original:
        return False
    profile.with_name(profile.name + ".bak").write_text(original)
    profile.write_text(new)
    return True


def unset_bunfig_min_age(path: Path) -> bool:
    if not path.exists():
        return False
    data = _load(path)
    install = data.get("install", {})
    if "minimumReleaseAge" not in install:
        return False
    del install["minimumReleaseAge"]
    if not install:
        del data["install"]
    if not data:
        path.unlink()
    else:
        _dump(path, data)
    return True


def unset_uv_exclude_newer(path: Path) -> bool:
    if not path.exists():
        return False
    data = _load(path)
    changed = False
    if "exclude-newer" in data:
        del data["exclude-newer"]
        changed = True
    excludes = data.get("exclude-newer-package", {})
    if "gestate" in excludes:
        del excludes["gestate"]
        changed = True
        if excludes:
            data["exclude-newer-package"] = excludes
        else:
            del data["exclude-newer-package"]
    if not changed:
        return False
    if not data:
        path.unlink()
    else:
        _dump(path, data)
    return True


def remove_deno_alias(profile: Path) -> str:
    """Remove gestate's deno alias if present. Returns 'removed', 'absent', or 'foreign'."""
    if not profile.exists():
        return "absent"
    text = profile.read_text()
    line_matcher = re.compile(
        r"^alias deno='command deno --minimum-dependency-age=[^']+'$"
    )
    lines = text.splitlines(keepends=True)
    kept = [line for line in lines if not line_matcher.match(line.rstrip("\n"))]
    if len(kept) == len(lines):
        return "foreign" if any("alias deno=" in line for line in lines) else "absent"
    profile.with_name(profile.name + ".bak").write_text(text)
    profile.write_text("".join(kept))
    return "removed"


def set_deno_alias(profile: Path, age: str) -> str:
    """Ensure deno alias enforces --minimum-dependency-age=<age>.

    Returns 'added' (no prior alias), 'present' (already at target), 'updated'
    (overwrote our prior alias with a different age), or 'conflict' (refused to
    clobber a user-authored deno alias of a different shape).
    """
    line = f"alias deno='command deno --minimum-dependency-age={age}'"
    existing = profile.read_text() if profile.exists() else ""
    if line in existing:
        return "present"
    if _DENO_OUR_LINE.search(existing):
        profile.with_name(profile.name + ".bak").write_text(existing)
        profile.write_text(_DENO_OUR_LINE.sub(line, existing))
        return "updated"
    if "alias deno=" in existing:
        return "conflict"
    profile.parent.mkdir(parents=True, exist_ok=True)
    if profile.exists():
        profile.with_name(profile.name + ".bak").write_text(existing)
    sep = "" if not existing or existing.endswith("\n") else "\n"
    profile.write_text(existing + sep + line + "\n")
    return "added"
