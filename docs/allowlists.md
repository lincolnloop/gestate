# Allowlists

Each manager (where supported) lets you exempt specific packages from the release-age delay. Useful for your own org's packages and trusted hotfixes.

## bun — `minimumReleaseAgeExcludes`

`~/.bunfig.toml`:

```toml
[install]
minimumReleaseAge = 604800
minimumReleaseAgeExcludes = ["@myorg/*", "typescript"]
```

Globs allowed. Matches every version of the package.

## yarn — `npmPreapprovedPackages`

`~/.yarnrc.yml`:

```yaml
npmMinimalAgeGate: 10080
npmPreapprovedPackages:
  - "@myorg/*"
  - "@aws-sdk/types@3.877.0"
```

Globs or exact `name@version` locators.

## pnpm — `minimumReleaseAgeExclude`

`pnpm-workspace.yaml` (or `.npmrc` with kebab-case keys):

```yaml
minimumReleaseAge: 10080
minimumReleaseAgeExclude:
  - '@myorg/*'
  - nx@21.6.5
  - 'webpack@4.47.0 || 5.102.1'
```

Package name, glob, or `name@version-range`.

## uv — `exclude-newer-package`

In `pyproject.toml` or `~/.config/uv/uv.toml`:

```toml
exclude-newer = "3 days"
exclude-newer-package = { gestate = false, setuptools = "30 days" }
```

`= false` opts the package out entirely; a duration string applies a different window. Same syntax on the CLI: `--exclude-newer-package gestate=false`.

## npm — not shipped

Tracked in [npm/cli#8994](https://github.com/npm/cli/issues/8994). Until then, `min-release-age` is global only.

## pip — no equivalent

`global.uploaded-prior-to` is global. Pinning a specific newer version in `requirements.txt` is the workaround.

## deno — no equivalent

`--minimum-dependency-age` is global per invocation.
