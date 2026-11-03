"""Rich-formatted CLI orchestrator."""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table
from rich.text import Text

from .config import (
    remove_deno_alias,
    remove_uv_env_export,
    set_bunfig_min_age,
    set_deno_alias,
    set_uv_exclude_newer,
    unset_bunfig_min_age,
    unset_uv_exclude_newer,
)
from .detect import (
    bunfig_path,
    detect_profile,
    detect_project_tools,
    detect_tools,
    npm_version,
    uv_config_path,
    yarn_major,
)
from .local import (
    PROJECT_FILES,
    detect_project_tools,
    read_project_config,
    remove_project_config,
    write_project_config,
)
from . import uvlock
from .trust import (
    SUPPORTED,
    UNSUPPORTED,
    UnsupportedToolError,
    trusted as trust_list,
    trust as trust_add,
    untrust as trust_remove,
)
from .status import (
    bun_current,
    deno_current_alias,
    npm_current,
    pip_current,
    pnpm_current,
    uv_current,
    yarn_current,
)

console = Console()

WHY_INTRO = (
    "Malicious package versions are usually caught and yanked within days. "
    "Refusing fresh versions blocks most supply-chain attacks.\n\n"
    "[bold]gestate[/] sets a minimum release age across your installed "
    "package managers."
)

TOOL_ORDER = ["npm", "pnpm", "yarn", "bun", "deno", "pip", "uv"]
# pip has no per-project config and no dependency-age gate, excluded from local ops
LOCAL_TOOL_ORDER = [t for t in TOOL_ORDER if t != "pip"]
FILE_BASED = {"bun", "deno", "uv"}
DENO_OUR_PREFIX = "alias deno='command deno --minimum-dependency-age="

# Ecosystem groups for auto-detecting which tools to apply trust/untrust to.
NODE_TOOLS = {"npm", "pnpm", "yarn", "bun"}
PYTHON_TOOLS = {"uv"}


TOOL_META = {
    "npm": {
        "kind": "CLI config",
        "config": "~/.npmrc (user)",
        "key": "min-release-age",
        "unit": "days",
        "set": "npm config set min-release-age=<N> --location=user",
        "revert": "npm config delete min-release-age --location=user",
    },
    "pnpm": {
        "kind": "CLI config",
        "config": "global pnpm config",
        "key": "minimumReleaseAge",
        "unit": "minutes (= days × 1440)",
        "set": "pnpm config set minimumReleaseAge <N×1440> --global",
        "revert": "pnpm config delete minimumReleaseAge --global",
    },
    "yarn": {
        "kind": "CLI config (yarn 4.10+)",
        "config": "~/.yarnrc.yml",
        "key": "npmMinimalAgeGate",
        "unit": "minutes (= days × 1440)",
        "set": "yarn config set --home npmMinimalAgeGate <N×1440>",
        "revert": "yarn config unset --home npmMinimalAgeGate",
    },
    "bun": {
        "kind": "TOML file",
        "config": "~/.bunfig.toml",
        "key": "[install] minimumReleaseAge",
        "unit": "seconds (= days × 86400)",
        "set": "parse TOML, set install.minimumReleaseAge = <N×86400>, re-emit",
        "revert": "remove key (and [install] table if empty); delete file if empty",
    },
    "deno": {
        "kind": "shell-profile alias",
        "config": "~/.zshrc, ~/.bashrc, or ~/.profile",
        "key": "alias deno=…",
        "unit": "ISO 8601 duration (P<N>D)",
        "set": "alias deno='command deno --minimum-dependency-age=P<N>D'",
        "revert": "remove our alias line (leaves foreign aliases alone)",
    },
    "pip": {
        "kind": "CLI config",
        "config": "user pip config",
        "key": "global.uploaded-prior-to",
        "unit": "ISO 8601 duration (P<N>D)",
        "set": "pip config set global.uploaded-prior-to P<N>D",
        "revert": "pip config unset global.uploaded-prior-to",
    },
    "uv": {
        "kind": "TOML file",
        "config": "~/.config/uv/uv.toml",
        "key": "exclude-newer",
        "unit": "relative duration string ('N days')",
        "set": 'set exclude-newer = "<N> days" and exclude-newer-package.gestate = false (self-exempt for updates); '
        "add a global git filter (filter.gestate-uv) that keeps these out of committed uv.lock files",
        "revert": "remove both keys (delete file if empty) and the git filter",
    },
}


def _plain() -> bool:
    return not console.is_terminal


def _strip_markup(value: str) -> str:
    return Text.from_markup(value).plain


def targets_for(days: int) -> dict[str, tuple[str, str]]:
    """Map tool → (target_value, target_display) for the given delay in days."""
    mins = days * 1440
    secs = days * 86400
    return {
        "npm": (str(days), f"min-release-age={days}"),
        "pnpm": (str(mins), f"minimumReleaseAge={mins}"),
        "yarn": (str(mins), f"npmMinimalAgeGate={mins}"),
        "bun": (str(secs), f"minimumReleaseAge={secs}"),
        "deno": (f"P{days}D", f"--minimum-dependency-age=P{days}D"),
        "pip": (f"P{days}D", f"global.uploaded-prior-to=P{days}D"),
        "uv": (f"{days} days", f'exclude-newer = "{days} days"'),
    }


def _read_current(tool: str) -> str | None:
    if tool == "npm":
        return npm_current()
    if tool == "pnpm":
        return pnpm_current()
    if tool == "yarn":
        return yarn_current()
    if tool == "bun":
        return bun_current(bunfig_path())
    if tool == "deno":
        return deno_current_alias(detect_profile())
    if tool == "pip":
        return pip_current()
    if tool == "uv":
        return uv_current(uv_config_path())
    return None


def _current_label(
    tool: str,
    tools: dict[str, bool],
    currents: dict[str, str | None],
    yarn_supported: bool,
) -> str:
    if not tools.get(tool):
        return "[dim]not installed[/]"
    if tool == "yarn" and not yarn_supported:
        return "[yellow]yarn <4.10 (unsupported)[/]"
    if currents[tool] is None:
        return "[dim]unset[/]"
    return currents[tool]


def _print_current(
    tools: dict[str, bool],
    currents: dict[str, str | None],
    yarn_supported: bool = True,
) -> None:
    if _plain():
        print("Current:")
        for tool in TOOL_ORDER:
            label = _strip_markup(_current_label(tool, tools, currents, yarn_supported))
            print(f"  {tool:<6} {label}")
        return
    table = Table(title="Current release-age settings", header_style="bold yellow")
    table.add_column("Tool", style="cyan")
    table.add_column("Current")
    for tool in TOOL_ORDER:
        table.add_row(tool, _current_label(tool, tools, currents, yarn_supported))
    console.print(table)


def _print_local_status(base: Path) -> dict[str, str]:
    """Show project-local gates set in *base*. Returns {tool: value} for those set."""
    found = {
        tool: val
        for tool in LOCAL_TOOL_ORDER
        if (val := read_project_config(tool, base)) is not None
    }
    if not found:
        return found
    console.print()
    if _plain():
        print(f"Project settings ({base}):")
        for tool, val in found.items():
            print(f"  {tool:<6} {PROJECT_FILES[tool]} → {val}")
        return found
    table = Table(
        title=f"Project settings ([dim]{base}[/])", header_style="bold cyan"
    )
    table.add_column("Tool", style="cyan")
    table.add_column("File")
    table.add_column("Value")
    for tool, val in found.items():
        table.add_row(tool, PROJECT_FILES[tool], val)
    console.print(table)
    return found


def build_rows(
    tools: dict[str, bool],
    currents: dict[str, str | None],
    targets: dict[str, tuple[str, str]],
    scope: str,
    yarn_supported: bool = True,
    uv_filter: bool = True,
) -> list[tuple[str, str, str, bool]]:
    """Build (tool, current_display, action_display, needs_apply) rows.

    *uv_filter* is whether the uv.lock git filter is in place; uv needs applying
    without it, even when its value is already set.
    """
    rows = []
    for tool in TOOL_ORDER:
        target_val, target_disp = targets[tool]
        installed = tools.get(tool, False)
        current = currents.get(tool)

        if not installed:
            if scope == "all" and tool in FILE_BASED:
                rows.append(
                    (
                        tool,
                        "[dim]not installed[/]",
                        f"[cyan]pre-configure[/] {target_disp}",
                        True,
                    )
                )
            else:
                rows.append((tool, "[dim]not installed[/]", "[dim]skip[/]", False))
            continue

        if tool == "yarn" and not yarn_supported:
            rows.append(
                (tool, "[yellow]yarn <4.10 (unsupported)[/]", "[dim]skip[/]", False)
            )
            continue

        if tool == "deno":
            if current is None:
                rows.append(
                    (tool, "[dim]unset[/]", f"[green]set[/] {target_disp}", True)
                )
            elif not current.startswith(DENO_OUR_PREFIX):
                rows.append((tool, current, "[red]conflict[/] — merge manually", False))
            elif f"minimum-dependency-age={target_val}'" in current:
                rows.append((tool, current, "[dim]already set[/]", False))
            else:
                rows.append((tool, current, f"[yellow]replace[/] → {target_val}", True))
            continue

        if current is None:
            rows.append((tool, "[dim]unset[/]", f"[green]set[/] {target_disp}", True))
        elif current == target_val and tool == "uv" and not uv_filter:
            rows.append((tool, current, "[green]add[/] uv.lock git filter", True))
        elif current == target_val:
            rows.append((tool, current, "[dim]already set[/]", False))
        else:
            rows.append((tool, current, f"[yellow]replace[/] → {target_val}", True))
    return rows


def _print_plan(
    rows: list[tuple[str, str, str, bool]], *, title: str = "Proposed changes"
) -> None:
    if _plain():
        print(f"{title}:")
        for tool, current, action, _ in rows:
            print(f"  {tool:<6} {_strip_markup(current):<28} {_strip_markup(action)}")
        return
    table = Table(title=title, header_style="bold yellow")
    table.add_column("Tool", style="cyan")
    table.add_column("Current")
    table.add_column("Action")
    for tool, current, action, _ in rows:
        table.add_row(tool, current, action)
    console.print(table)


def _apply_npm(days: int) -> None:
    subprocess.run(
        ["npm", "config", "set", f"min-release-age={days}", "--location=user"],
        check=True,
    )


def _apply_pnpm(days: int) -> None:
    subprocess.run(
        ["pnpm", "config", "set", "minimumReleaseAge", str(days * 1440), "--global"],
        check=True,
    )


def _apply_yarn(days: int) -> None:
    subprocess.run(
        ["yarn", "config", "set", "--home", "npmMinimalAgeGate", str(days * 1440)],
        check=True,
    )


def _apply_pip(days: int) -> None:
    pip = "pip" if shutil.which("pip") else "pip3"
    subprocess.run(
        [pip, "config", "set", "global.uploaded-prior-to", f"P{days}D"],
        check=True,
        capture_output=True,
    )


def _run(failures: list[str], tool: str, action) -> None:
    try:
        action()
    except subprocess.CalledProcessError as exc:
        failures.append(tool)
        stderr = (
            (exc.stderr or b"").decode(errors="replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        tail = (
            stderr.strip().splitlines()[-1]
            if stderr.strip()
            else f"exit {exc.returncode}"
        )
        console.print(f"[red]{tool}[/] failed: {tail}")
    except OSError as exc:
        failures.append(tool)
        console.print(f"[red]{tool}[/] failed: {exc}")


def _revert_npm() -> None:
    subprocess.run(
        ["npm", "config", "delete", "min-release-age", "--location=user"], check=True
    )


def _revert_pnpm() -> None:
    subprocess.run(
        ["pnpm", "config", "delete", "minimumReleaseAge", "--global"], check=True
    )


def _revert_yarn() -> None:
    subprocess.run(
        ["yarn", "config", "unset", "--home", "npmMinimalAgeGate"], check=True
    )


def _revert_pip() -> None:
    pip = "pip" if shutil.which("pip") else "pip3"
    subprocess.run(
        [pip, "config", "unset", "global.uploaded-prior-to"],
        check=True,
        capture_output=True,
    )


def build_revert_rows(
    tools: dict[str, bool],
    currents: dict[str, str | None],
    yarn_supported: bool = True,
    uv_filter: bool = False,
) -> list[tuple[str, str, str, bool]]:
    """Build (tool, current_display, action_display, needs_apply) rows for revert."""
    cli_tools = {"npm", "pnpm", "yarn", "pip"}
    rows = []
    for tool in TOOL_ORDER:
        current = currents.get(tool)
        installed = tools.get(tool, False)

        if tool == "yarn" and installed and not yarn_supported:
            rows.append(
                (tool, "[yellow]yarn <4.10 (unsupported)[/]", "[dim]skip[/]", False)
            )
            continue

        if tool in cli_tools:
            if not installed:
                rows.append((tool, "[dim]not installed[/]", "[dim]skip[/]", False))
            elif current is None:
                rows.append((tool, "[dim]unset[/]", "[dim]skip[/]", False))
            else:
                rows.append((tool, current, f"[yellow]unset[/] (was {current})", True))
            continue

        if tool == "deno":
            if current is None:
                rows.append((tool, "[dim]no alias[/]", "[dim]skip[/]", False))
            elif current.startswith(DENO_OUR_PREFIX):
                rows.append((tool, current, "[yellow]remove alias[/]", True))
            else:
                rows.append(
                    (tool, current, "[red]foreign alias[/] — leave alone", False)
                )
            continue

        # bun, uv — file-based, act regardless of binary presence
        if current is None and tool == "uv" and uv_filter:
            rows.append((tool, "[dim]unset[/]", "[yellow]remove[/] uv.lock git filter", True))
        elif current is None:
            rows.append((tool, "[dim]unset[/]", "[dim]skip[/]", False))
        else:
            rows.append((tool, current, f"[yellow]remove[/] (was {current})", True))
    return rows


def _uv_filter_state() -> bool:
    return bool(shutil.which("git")) and uvlock.filter_installed()


def _do_uv_lock_clean(path: str) -> int:
    """git's clean filter for uv.lock: stdin → stdout, never fails."""
    data = sys.stdin.buffer.read()
    try:
        text = data.decode()
    except UnicodeDecodeError:
        sys.stdout.buffer.write(data)
        return 0
    out = uvlock.clean(text, Path(path), uv_config_path())
    sys.stdout.buffer.write(out.encode())
    return 0


def _read_currents(tools: dict[str, bool]) -> dict[str, str | None]:
    """Read each tool's current value. File-based tools read regardless of binary presence."""
    out: dict[str, str | None] = {}
    for tool in TOOL_ORDER:
        if tool in FILE_BASED or tools.get(tool):
            out[tool] = _read_current(tool)
        else:
            out[tool] = None
    return out


def _do_revert(
    tools: dict[str, bool],
    yarn_ok: bool,
    currents: dict[str, str | None],
    *,
    confirm: bool = True,
) -> int:
    rows = build_revert_rows(
        tools, currents, yarn_supported=yarn_ok, uv_filter=_uv_filter_state()
    )
    _print_plan(rows, title="Revert plan")

    pending = {r[0] for r in rows if r[3]}
    if not pending:
        console.print("\n[bold green]Nothing to revert.[/]")
        return 0

    if confirm and not Confirm.ask(f"\nRevert {len(pending)} setting(s)?"):
        console.print("[red]Aborted.[/]")
        return 1

    console.print()
    failures: list[str] = []

    if "npm" in pending:
        _run(
            failures,
            "npm",
            lambda: (_revert_npm(), console.print("[green]npm[/] unset")),
        )
    if "pnpm" in pending:
        _run(
            failures,
            "pnpm",
            lambda: (_revert_pnpm(), console.print("[green]pnpm[/] unset")),
        )
    if "yarn" in pending:
        _run(
            failures,
            "yarn",
            lambda: (_revert_yarn(), console.print("[green]yarn[/] unset")),
        )
    if "bun" in pending:
        bunfig = bunfig_path()

        def _bun() -> None:
            unset_bunfig_min_age(bunfig)
            msg = "removed" if not bunfig.exists() else "key removed"
            console.print(f"[green]bun[/] {msg} ({bunfig})")

        _run(failures, "bun", _bun)
    if "deno" in pending:
        profile = detect_profile()

        def _deno() -> None:
            state = remove_deno_alias(profile)
            if state == "removed":
                console.print(
                    f"[green]deno[/] alias removed from {profile} (backup at {profile}.bak)"
                )
            else:
                console.print(f"[yellow]deno[/] {state}")

        _run(failures, "deno", _deno)
    if "pip" in pending:
        _run(
            failures,
            "pip",
            lambda: (_revert_pip(), console.print("[green]pip[/] unset")),
        )
    if "uv" in pending:
        uv_cfg = uv_config_path()

        def _uv() -> None:
            if unset_uv_exclude_newer(uv_cfg):
                msg = "removed" if not uv_cfg.exists() else "key removed"
                console.print(f"[green]uv[/] {msg} ({uv_cfg})")
            if shutil.which("git") and uvlock.remove_filter():
                console.print("[green]uv[/] uv.lock git filter removed")

        _run(failures, "uv", _uv)

    if failures:
        console.print(f"\n[bold red]Finished with errors:[/] {', '.join(failures)}")
        return 1
    console.print("\n[bold green]Reverted.[/]")
    return 0


def _do_set(
    tools: dict[str, bool],
    yarn_ok: bool,
    currents: dict[str, str | None],
    *,
    days: int | None = None,
    scope: str | None = None,
    confirm: bool = True,
) -> int:
    if days is None:
        days = IntPrompt.ask("Minimum release age (days)", default=3)
    if days < 1:
        console.print("[red]Days must be ≥ 1.[/]")
        return 1

    if scope is None:
        scope = Prompt.ask(
            "Apply to", choices=["installed", "all"], default="installed"
        )

    targets = targets_for(days)
    rows = build_rows(
        tools,
        currents,
        targets,
        scope,
        yarn_supported=yarn_ok,
        uv_filter=not shutil.which("git")
        or uvlock.filter_installed(uvlock.default_runner()),
    )

    console.print()
    _print_plan(rows)

    pending = {r[0] for r in rows if r[3]}
    if not pending:
        console.print("\n[bold green]Nothing to change.[/]")
        return 0

    pending_in_order = [r[0] for r in rows if r[3]]
    console.print(
        f"\n[dim italic]Will apply a {days}-day minimum release age to: "
        + ", ".join(pending_in_order)
        + "[/]"
    )
    if confirm and not Confirm.ask(f"Apply {len(pending)} change(s)?"):
        console.print("[red]Aborted. No changes made.[/]")
        return 1

    console.print()
    failures: list[str] = []

    if "npm" in pending:
        _run(
            failures,
            "npm",
            lambda: (_apply_npm(days), console.print("[green]npm[/] configured")),
        )
    if "pnpm" in pending:
        _run(
            failures,
            "pnpm",
            lambda: (_apply_pnpm(days), console.print("[green]pnpm[/] configured")),
        )
    if "yarn" in pending:
        _run(
            failures,
            "yarn",
            lambda: (_apply_yarn(days), console.print("[green]yarn[/] configured")),
        )
    if "bun" in pending:
        bunfig = bunfig_path()
        _run(
            failures,
            "bun",
            lambda: (
                set_bunfig_min_age(bunfig, days * 86400),
                console.print(f"[green]bun[/] configured ({bunfig})"),
            ),
        )
    if "deno" in pending:
        profile = detect_profile()

        def _deno() -> None:
            state = set_deno_alias(profile, f"P{days}D")
            if state == "added":
                console.print(
                    f"[green]deno[/] alias added to {profile} — reload shell to activate"
                )
            elif state == "updated":
                console.print(
                    f"[green]deno[/] alias updated in {profile} (backup at {profile}.bak) — reload shell"
                )
            else:
                console.print(f"[yellow]deno[/] {state}")

        _run(failures, "deno", _deno)
    if "pip" in pending:
        _run(
            failures,
            "pip",
            lambda: (_apply_pip(days), console.print("[green]pip[/] configured")),
        )
    if "uv" in pending:
        uv_cfg = uv_config_path()

        def _uv() -> None:
            if set_uv_exclude_newer(uv_cfg, f"{days} days"):
                via = " from UV_CONFIG_FILE" if os.environ.get("UV_CONFIG_FILE") else ""
                console.print(f"[green]uv[/] configured ({uv_cfg}{via})")
            if uvlock._env_flag("UV_NO_CONFIG"):
                console.print(
                    "[yellow]uv[/] UV_NO_CONFIG is set, so uv ignores config files "
                    "and this setting has no effect until it's unset"
                )
            if shutil.which("git") and uvlock.install_filter():
                console.print(
                    f"[green]uv[/] git filter keeps it out of committed uv.lock files "
                    f"({uvlock.attributes_path()}). A repo whose committed uv.lock "
                    "already has it shows the lock modified until you commit it without. "
                    "After a pull, `git status` may list uv.lock with an empty diff; "
                    "`git add uv.lock` clears it"
                )
            profile = detect_profile()
            if remove_uv_env_export(profile):
                console.print(
                    f"[green]uv[/] removed stale UV_EXCLUDE_NEWER from {profile} (backup at {profile}.bak)"
                )

        _run(failures, "uv", _uv)

    if failures:
        console.print(f"\n[bold red]Finished with errors:[/] {', '.join(failures)}")
        return 1
    console.print("\n[bold green]Done.[/] Protected against fresh package versions.")
    return 0


def _eco(args) -> str | None:
    """Convert --python / --node flags to an ecosystem string."""
    if getattr(args, "python", False):
        return "python"
    if getattr(args, "node", False):
        return "node"
    return None


def _npm_trust_ok(local: bool) -> bool:
    """npm's min-release-age-exclude needs >= 11.17.0.

    Only enforced for global config — a project .npmrc is honored by whoever
    installs with a recent npm, so writing it locally is safe regardless.
    """
    if local:
        return True
    return (npm_version() or (0, 0)) >= (11, 17)


def _resolve_ecosystem(
    eco: str | None, local: bool, package: str | None
) -> list[str]:
    """Return which tools to operate on, in display order.

    Ecosystem resolution order:
    1. Explicit --python / --node → use that ecosystem's tools
    2. Package starts with @ → Node (scoped packages don't exist in Python)
    3. cwd has package.json → Node
    4. cwd has pyproject.toml → Python
    5. No hints, no flag, package given → empty (caller prompts)
    6. No hints, no flag, no package (trusted) → show all
    """
    if eco == "python":
        ecosystem = PYTHON_TOOLS
    elif eco == "node":
        ecosystem = NODE_TOOLS
    elif package and package.startswith("@"):
        ecosystem = NODE_TOOLS
    elif package:
        # Try cwd heuristics.
        cwd = Path.cwd()
        if (cwd / "package.json").exists():
            ecosystem = NODE_TOOLS
        elif (cwd / "pyproject.toml").exists():
            ecosystem = PYTHON_TOOLS
        else:
            return []  # ambiguous — caller prompts for --ecosystem
    else:
        ecosystem = None  # trusted without --ecosystem: show all

    if local:
        detected = detect_project_tools()
    else:
        detected = {t for t, installed in detect_tools().items() if installed}

    candidates = [t for t in LOCAL_TOOL_ORDER if t in detected and t in SUPPORTED]

    if ecosystem is None:
        return candidates
    return [t for t in candidates if t in ecosystem]


def _do_trust(package: str, ecosystem: str | None, local: bool) -> int:
    """Add *package* to the allowlist of one or more tools."""
    targets = _resolve_ecosystem(ecosystem, local, package)
    if not targets:
        console.print(
            "[yellow]Couldn't determine which ecosystem this package belongs to.[/]\n"
            "Use [bold]--python[/] or [bold]--node[/]."
        )
        return 1

    scope = "project" if local else "global"
    console.print(
        f"Trusting [bold]{package}[/] in {scope} config "
        f"({', '.join(targets)}):"
    )

    ok = True
    for t in targets:
        if t == "npm" and not _npm_trust_ok(local):
            console.print(
                f"  [yellow]{t}[/] — skipped (min-release-age-exclude needs npm ≥ 11.17.0)"
            )
            continue
        try:
            result = trust_add(t, package, local=local)
        except UnsupportedToolError as exc:
            console.print(f"  [yellow]{t}[/]: {exc}")
            ok = False
            continue
        if result == "unchanged":
            console.print(f"  [dim]{t} — already trusted[/]")
        else:
            verb = "created" if result == "created" else "updated"
            console.print(f"  [green]{t}[/] {verb}")

    # Warn about detected but unsupported tools in the same ecosystem.
    if not ecosystem:
        detected = detect_project_tools() if local else {
            t for t, i in detect_tools().items() if i
        }
        for t in sorted(detected):
            if t in UNSUPPORTED:
                console.print(f"  [yellow]{t}[/]: {UNSUPPORTED[t]}")

    return 0 if ok else 1


def _do_untrust(package: str, ecosystem: str | None, local: bool) -> int:
    """Remove *package* from the allowlist of one or more tools."""
    targets = _resolve_ecosystem(ecosystem, local, package)
    if not targets:
        console.print(
            "[yellow]Couldn't determine which ecosystem this package belongs to.[/]\n"
            "Use [bold]--python[/] or [bold]--node[/]."
        )
        return 1

    removed: list[str] = []
    for t in targets:
        if t == "npm" and not _npm_trust_ok(local):
            console.print(
                f"  [yellow]{t}[/] — skipped (min-release-age-exclude needs npm ≥ 11.17.0)"
            )
            continue
        try:
            result = trust_remove(t, package, local=local)
        except UnsupportedToolError:
            continue
        if result != "absent":
            removed.append(t)

    if not removed:
        console.print(
            f"[yellow]{package}[/] was not trusted in any tool."
        )
        return 1

    scope = "project" if local else "global"
    console.print(
        f"Untrusted [bold]{package}[/] from {scope} config "
        f"({', '.join(removed)})."
    )
    return 0


def _do_trusted(ecosystem: str | None, local: bool) -> int:
    """List trusted packages for one or more tools."""
    targets = _resolve_ecosystem(ecosystem, local, None)
    scope_label = str(Path.cwd()) if local else "global"

    if not targets:
        console.print(
            f"[yellow]No supported package managers with {'project' if local else 'global'} config detected.[/]"
        )
        return 0

    rows: list[tuple[str, str]] = []
    for t in targets:
        if t == "npm" and not _npm_trust_ok(local):
            console.print(
                f"  [yellow]{t}[/] — skipped (min-release-age-exclude needs npm ≥ 11.17.0)"
            )
            continue
        try:
            pkgs = trust_list(t, local=local)
        except UnsupportedToolError:
            continue
        rows.append((t, ", ".join(pkgs) if pkgs else "[dim](none)[/]"))

    if _plain():
        print(f"Trusted packages ({scope_label}):")
        for tool_name, pkgs in rows:
            print(f"  {tool_name:<6} {_strip_markup(pkgs)}")
        return 0

    table = Table(
        title=f"Trusted packages ([dim]{scope_label}[/])",
        header_style="bold cyan",
    )
    table.add_column("Tool", style="cyan")
    table.add_column("Packages")
    for tool_name, pkgs in rows:
        table.add_row(tool_name, pkgs)
    console.print(table)

    # Show unsupported but detected tools.
    if not ecosystem:
        detected = detect_project_tools() if local else {
            t for t, i in detect_tools().items() if i
        }
        unsup = [t for t in sorted(detected) if t in UNSUPPORTED]
        if unsup:
            console.print()
            for t in unsup:
                console.print(f"[yellow]{t}[/]: {UNSUPPORTED[t]}")


# --- local-flag functions ---
def apply_local(days: int, base: Path) -> list[tuple[str, str, str]]:
    """Write project config for every detected tool. Returns (tool, file, result)."""
    detected = detect_project_tools(base)
    results = []
    for tool in LOCAL_TOOL_ORDER:
        if tool in detected:
            result = write_project_config(tool, base, days)
            results.append((tool, PROJECT_FILES[tool], result))
    return results


def revert_local(base: Path) -> list[tuple[str, str, str]]:
    """Remove project gate from every detected tool. Returns (tool, file, result)."""
    detected = detect_project_tools(base)
    results = []
    for tool in LOCAL_TOOL_ORDER:
        if tool in detected:
            result = remove_project_config(tool, base)
            results.append((tool, PROJECT_FILES[tool], result))
    return results


def _do_set_local(days: int) -> int:
    """Write each detected tool's native project config in cwd (non-interactive)."""
    base = Path.cwd()
    results = apply_local(days, base)
    if not results:
        console.print(
            "[yellow]No package manager detected in this directory.[/] "
            "Looked for lockfiles / manifests (package.json, pyproject.toml, deno.json, …)."
        )
        return 0
    console.print(f"Project policy ([bold]{days}-day[/] minimum release age):")
    failed = False
    for tool, fname, result in results:
        if result == "manual":
            failed = True
            console.print(
                f"  [yellow]{tool}[/] {fname} — has comments; add "
                f'[bold]"minimumDependencyAge": "P{days}D"[/] yourself'
            )
        elif result == "unchanged":
            console.print(f"  [dim]{tool} {fname} — already set[/]")
        else:
            verb = "created" if result == "created" else "updated"
            console.print(f"  [green]{tool}[/] {fname} {verb}")
    console.print(
        "[dim italic]Committed project files — tools honor these natively, "
        "even for collaborators who never ran gestate.[/]"
    )
    return 1 if failed else 0


def _do_revert_local() -> int:
    """Remove gestate's project gate from each detected tool's config in cwd."""
    base = Path.cwd()
    results = revert_local(base)
    removed = [(t, f) for t, f, r in results if r == "removed"]
    if not removed:
        console.print("[yellow]No project age gate found in this directory.[/]")
        return 0
    for tool, fname in removed:
        console.print(f"  [green]{tool}[/] {fname} — gate removed")
    return 0


def _do_explain(tool: str) -> int:
    meta = TOOL_META[tool]
    current = _read_current(tool)
    current_text = current if current is not None else "(unset)"

    if _plain():
        print(f"{tool} ({meta['kind']})")
        print(f"  config:  {meta['config']}")
        print(f"  key:     {meta['key']}")
        print(f"  unit:    {meta['unit']}")
        print(f"  current: {current_text}")
        print(f"  set:     {meta['set']}")
        print(f"  revert:  {meta['revert']}")
        return 0

    console.print(f"\n[bold cyan]{tool}[/]  [dim]({meta['kind']})[/]")
    console.print(f"  [bold]config[/]:  {meta['config']}")
    console.print(f"  [bold]key[/]:     {meta['key']}  [dim]({meta['unit']})[/]")
    console.print(
        "  [bold]current[/]: "
        + (current_text if current is not None else "[dim](unset)[/]")
    )
    console.print(f"  [bold]set[/]:     [dim]{meta['set']}[/]")
    console.print(f"  [bold]revert[/]:  [dim]{meta['revert']}[/]")
    return 0


def _main() -> int:
    parser = argparse.ArgumentParser(
        prog="gestate",
        description="Configure package managers with a minimum release age.",
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    set_p = sub.add_parser(
        "set", help="Set a minimum release age and apply (non-interactive)."
    )
    set_p.add_argument("days", type=int, help="Minimum release age in days.")
    set_p.add_argument(
        "--all",
        action="store_true",
        help="Also pre-configure file-based tools (bun, deno, uv) when their binary is missing.",
    )
    set_p.add_argument(
        "--local",
        action="store_true",
        help="Write per-project config files (in the current directory) that the "
        "detected tools honor natively, instead of configuring tools globally.",
    )

    revert_p = sub.add_parser("revert", help="Remove gestate's settings (non-interactive).")
    revert_p.add_argument(
        "--local",
        action="store_true",
        help="Remove the per-project age gate from config files in the current directory.",
    )

    explain_p = sub.add_parser(
        "explain",
        help="Show how a tool's setting is configured and what gestate does to it.",
    )
    explain_p.add_argument("tool", choices=TOOL_ORDER)

    trust_p = sub.add_parser(
        "trust", help="Manage per-package release-age exemptions."
    )
    trust_p.add_argument(
        "package", nargs="?",
        help="Package name or glob pattern to trust (omit to list).",
    )
    eco = trust_p.add_mutually_exclusive_group()
    eco.add_argument("--python", action="store_true", help="Package is in the Python ecosystem.")
    eco.add_argument("--node", action="store_true", help="Package is in the Node ecosystem.")
    trust_p.add_argument("--local", action="store_true", help="Edit per-project config instead of global.")
    trust_p.add_argument("--rm", metavar="PACKAGE", help="Remove a package from the allowlist.")

    # git's clean filter for uv.lock (installed by `set`), not for people
    clean_p = sub.add_parser("uv-lock-clean")
    clean_p.add_argument("path")

    args = parser.parse_args()

    if args.command == "uv-lock-clean":
        return _do_uv_lock_clean(args.path)

    if args.command == "explain":
        return _do_explain(args.tool)

    if args.command == "trust":
        if args.rm:
            return _do_untrust(args.rm, _eco(args), args.local)
        if args.package:
            return _do_trust(args.package, _eco(args), args.local)
        return _do_trusted(_eco(args), args.local)

    if args.command is None and not sys.stdin.isatty():
        console.print(
            "[red]No TTY detected.[/] Run [bold]gestate set <days>[/] or "
            "[bold]gestate revert[/] for non-interactive use."
        )
        return 2

    with console.status("[bold blue]Scanning package managers..."):
        tools = detect_tools()
        yarn_ok = (yarn_major() or 0) >= 4
        currents = _read_currents(tools)

    if args.command == "set":
        if args.days < 1:
            console.print("[red]days must be ≥ 1[/]")
            return 1
        if args.local:
            if args.all:
                console.print("[red]--all has no effect with --local.[/]")
                return 2
            return _do_set_local(args.days)
        scope = "all" if args.all else "installed"
        return _do_set(
            tools,
            yarn_ok,
            currents,
            days=args.days,
            scope=scope,
            confirm=False,
        )

    if args.command == "revert":
        if args.local:
            return _do_revert_local()
        return _do_revert(tools, yarn_ok, currents, confirm=False)

    _print_current(tools, currents, yarn_supported=yarn_ok)

    local = _print_local_status(Path.cwd())

    if all(currents[t] is None for t in TOOL_ORDER) and not local:
        console.print()
        console.print(
            Panel(WHY_INTRO, title="Why minimum release age?", border_style="cyan")
        )

    console.print(
        "\n[dim italic]Nothing has changed yet — you'll see a full plan and be asked "
        "to confirm before anything is applied.[/]"
    )

    action = Prompt.ask("Action", choices=["set", "revert", "quit"], default="set")
    if action == "quit":
        return 0
    if action == "revert":
        return _do_revert(tools, yarn_ok, currents)
    return _do_set(tools, yarn_ok, currents)


def main() -> int:
    try:
        return _main()
    except (KeyboardInterrupt, EOFError):
        console.print("\n[red]Aborted.[/]")
        return 130


if __name__ == "__main__":
    sys.exit(main())
