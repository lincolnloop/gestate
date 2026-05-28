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

Project-level (`pyproject.toml`):

```toml
[tool.uv]
exclude-newer-package = { requests = "ALLOW_ANY", setuptools = "30 days" }
```

Global (`~/.config/uv/uv.toml`) — only accepts dates/durations, not `ALLOW_ANY`. Use `"0 days"` to mean "no delay for this package":

```toml
exclude-newer = "3 days"
exclude-newer-package = { gestate = "0 days" }
```

## npm — not shipped

Tracked in [npm/cli#8994](https://github.com/npm/cli/issues/8994). Until then, `min-release-age` is global only.

## pip — no equivalent

`global.uploaded-prior-to` is global. Pinning a specific newer version in `requirements.txt` is the workaround.

## deno — no equivalent

`--minimum-dependency-age` is global per invocation.
