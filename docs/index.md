---
icon: lucide/shield-check
---

# gestate

Set a minimum release age on local package managers so installs ignore versions younger than `N` days. Most malicious packages are caught and yanked within days of publishing; refusing fresh versions blocks the bulk of supply-chain attacks.

## Run

```sh
uvx gestate                  # interactive
uvx gestate set 3            # 3-day minimum, installed tools only
uvx gestate set 3 --all      # also pre-configure file-based tools (bun, deno, uv)
uvx gestate revert           # remove gestate's settings
uvx gestate explain bun      # show how one tool's setting is stored
uvx gestate trust my-pkg     # exempt a package from the age delay
uvx gestate trust --rm my-pkg  # remove an exemption
uvx gestate trust            # list trusted packages
```

Interactive mode always shows a plan and asks for confirmation before touching anything. The subcommands skip the confirm — meant for scripts, not your daily shell.

## What it configures

| Tool | Where | Key (unit) |
|---|---|---|
| npm  | `~/.npmrc`               | `min-release-age` (days) |
| pnpm | global pnpm config       | `minimumReleaseAge` (minutes) |
| yarn | `~/.yarnrc.yml` (4.10+)  | `npmMinimalAgeGate` (minutes) |
| bun  | `~/.bunfig.toml`         | `[install] minimumReleaseAge` (seconds) |
| deno | shell profile            | `alias deno='command deno --minimum-dependency-age=P<N>D'` |
| pip  | user pip config          | `global.uploaded-prior-to` (`P<N>D`) |
| uv   | `~/.config/uv/uv.toml`   | `exclude-newer` (`"N days"`) |

## More

- [Allowlists](allowlists.md) — exempt your own packages from the delay
- [Complementary controls](complementary.md) — pair gestate with PR-creation guards and other defense layers
- [Source on GitHub](https://github.com/lincolnloop/gestate)
- [Package on PyPI](https://pypi.org/project/gestate/)
