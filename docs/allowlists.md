# Allowlists

Each manager (where supported) lets you exempt specific packages from the release-age delay. Useful for your own org's packages and trusted hotfixes.

## Trusting a package doesn't trust its dependencies

Exemptions match package names only. Tools released from a monorepo often pin their own sibling packages at exactly the same fresh version, so exempting only the tool still fails. `wrangler`, for example, pins a same-day `miniflare` and `@cloudflare/workers-utils`, and `workerd` with its `@cloudflare/workerd-*` platform binaries:

```
npm error notarget No matching version found for miniflare@5.20261129.0-beta with a date before …
```

Exempt the publisher's scope as well, plus any of its packages outside the scope:

```sh
gestate trust wrangler --node
gestate trust '@cloudflare/*'
gestate trust miniflare --node
gestate trust workerd --node
```

If the install still fails, the error names the next blocked package: check it comes from the same publisher, exempt it, and retry. Third-party dependencies are rarely the problem, since they're usually older than the delay. Each exemption covers every future version of that package, so keep the list to publishers you'd trust with a same-day release.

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

## npm — `min-release-age-exclude`

`~/.npmrc` (or project `.npmrc`):

```ini
min-release-age = 7
min-release-age-exclude[]=@myorg/*
min-release-age-exclude[]=my-internal-pkg
```

Exact names or `minimatch` globs; also exempts matching packages from the `before` cutoff. Requires npm ≥ 11.17.0.

## pip — no equivalent

`global.uploaded-prior-to` is global. Pinning a specific newer version in `requirements.txt` is the workaround.

## deno — no equivalent

`--minimum-dependency-age` is global per invocation.
