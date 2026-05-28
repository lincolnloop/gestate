import json
import tomllib
from pathlib import Path

from gestate.local import (
    PROJECT_FILES,
    detect_project_tools,
    read_project_config,
    remove_project_config,
    write_project_config,
)


class TestDetectProjectTools:
    def test_empty_dir_detects_nothing(self, tmp_path: Path) -> None:
        assert detect_project_tools(tmp_path) == set()

    def test_package_lock_detects_npm(self, tmp_path: Path) -> None:
        (tmp_path / "package-lock.json").write_text("{}")
        assert detect_project_tools(tmp_path) == {"npm"}

    def test_pnpm_lock_detects_pnpm(self, tmp_path: Path) -> None:
        (tmp_path / "pnpm-lock.yaml").write_text("")
        assert detect_project_tools(tmp_path) == {"pnpm"}

    def test_yarn_lock_detects_yarn(self, tmp_path: Path) -> None:
        (tmp_path / "yarn.lock").write_text("")
        assert detect_project_tools(tmp_path) == {"yarn"}

    def test_bun_lock_detects_bun(self, tmp_path: Path) -> None:
        (tmp_path / "bun.lock").write_text("")
        assert detect_project_tools(tmp_path) == {"bun"}

    def test_pyproject_detects_uv(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("")
        assert detect_project_tools(tmp_path) == {"uv"}

    def test_deno_json_detects_deno(self, tmp_path: Path) -> None:
        (tmp_path / "deno.json").write_text("{}")
        assert detect_project_tools(tmp_path) == {"deno"}

    def test_package_json_without_lockfile_defaults_to_npm(self, tmp_path: Path) -> None:
        (tmp_path / "package.json").write_text("{}")
        assert detect_project_tools(tmp_path) == {"npm"}

    def test_package_json_with_pnpm_lock_is_pnpm_not_npm(self, tmp_path: Path) -> None:
        (tmp_path / "package.json").write_text("{}")
        (tmp_path / "pnpm-lock.yaml").write_text("")
        assert detect_project_tools(tmp_path) == {"pnpm"}

    def test_existing_tool_config_triggers_that_tool(self, tmp_path: Path) -> None:
        (tmp_path / ".yarnrc.yml").write_text("\n")
        assert detect_project_tools(tmp_path) == {"yarn"}

    def test_polyglot_repo_detects_all(self, tmp_path: Path) -> None:
        (tmp_path / "yarn.lock").write_text("")
        (tmp_path / "pyproject.toml").write_text("")
        (tmp_path / "deno.json").write_text("{}")
        assert detect_project_tools(tmp_path) == {"yarn", "uv", "deno"}


class TestWriteAndReadNpm:
    def test_creates_npmrc(self, tmp_path: Path) -> None:
        assert write_project_config("npm", tmp_path, 7) == "created"
        assert read_project_config("npm", tmp_path) == "7"
        assert "min-release-age=7" in (tmp_path / ".npmrc").read_text()

    def test_preserves_other_lines(self, tmp_path: Path) -> None:
        npmrc = tmp_path / ".npmrc"
        npmrc.write_text("registry=https://reg.example.com\n")
        assert write_project_config("npm", tmp_path, 7) == "updated"
        text = npmrc.read_text()
        assert "registry=https://reg.example.com" in text
        assert "min-release-age=7" in text

    def test_replaces_existing_value(self, tmp_path: Path) -> None:
        npmrc = tmp_path / ".npmrc"
        npmrc.write_text("min-release-age=3\n")
        assert write_project_config("npm", tmp_path, 7) == "updated"
        assert read_project_config("npm", tmp_path) == "7"
        assert npmrc.read_text().count("min-release-age") == 1

    def test_unchanged_when_already_target(self, tmp_path: Path) -> None:
        write_project_config("npm", tmp_path, 7)
        assert write_project_config("npm", tmp_path, 7) == "unchanged"


class TestWriteAndReadYaml:
    def test_pnpm_minutes(self, tmp_path: Path) -> None:
        assert write_project_config("pnpm", tmp_path, 7) == "created"
        assert read_project_config("pnpm", tmp_path) == "10080"
        assert (
            "minimumReleaseAge: 10080"
            in (tmp_path / "pnpm-workspace.yaml").read_text()
        )

    def test_yarn_minutes(self, tmp_path: Path) -> None:
        assert write_project_config("yarn", tmp_path, 7) == "created"
        assert read_project_config("yarn", tmp_path) == "10080"
        assert "npmMinimalAgeGate: 10080" in (tmp_path / ".yarnrc.yml").read_text()

    def test_preserves_other_yaml_keys(self, tmp_path: Path) -> None:
        yml = tmp_path / "pnpm-workspace.yaml"
        yml.write_text("packages:\n  - 'pkg/*'\n")
        assert write_project_config("pnpm", tmp_path, 7) == "updated"
        text = yml.read_text()
        assert "packages:" in text
        assert "minimumReleaseAge: 10080" in text

    def test_replaces_existing_yaml_value(self, tmp_path: Path) -> None:
        yml = tmp_path / ".yarnrc.yml"
        yml.write_text("npmMinimalAgeGate: 4320\n")
        assert write_project_config("yarn", tmp_path, 7) == "updated"
        assert read_project_config("yarn", tmp_path) == "10080"
        assert yml.read_text().count("npmMinimalAgeGate") == 1


class TestWriteAndReadToml:
    def test_bun_seconds(self, tmp_path: Path) -> None:
        assert write_project_config("bun", tmp_path, 7) == "created"
        assert read_project_config("bun", tmp_path) == "604800"
        with (tmp_path / "bunfig.toml").open("rb") as f:
            data = tomllib.load(f)
        assert data["install"]["minimumReleaseAge"] == 604800

    def test_uv_relative_span(self, tmp_path: Path) -> None:
        assert write_project_config("uv", tmp_path, 7) == "created"
        assert read_project_config("uv", tmp_path) == "7 days"
        with (tmp_path / "uv.toml").open("rb") as f:
            data = tomllib.load(f)
        assert data["exclude-newer"] == "7 days"

    def test_uv_does_not_self_exempt_gestate(self, tmp_path: Path) -> None:
        write_project_config("uv", tmp_path, 7)
        with (tmp_path / "uv.toml").open("rb") as f:
            data = tomllib.load(f)
        assert "exclude-newer-package" not in data


class TestWriteAndReadDeno:
    def test_creates_deno_json(self, tmp_path: Path) -> None:
        assert write_project_config("deno", tmp_path, 7) == "created"
        assert read_project_config("deno", tmp_path) == "P7D"
        data = json.loads((tmp_path / "deno.json").read_text())
        assert data["minimumDependencyAge"] == "P7D"

    def test_preserves_other_json_keys(self, tmp_path: Path) -> None:
        deno = tmp_path / "deno.json"
        deno.write_text('{\n  "tasks": {"dev": "deno run main.ts"}\n}\n')
        assert write_project_config("deno", tmp_path, 7) == "updated"
        data = json.loads(deno.read_text())
        assert data["tasks"] == {"dev": "deno run main.ts"}
        assert data["minimumDependencyAge"] == "P7D"

    def test_jsonc_with_comments_returns_manual_and_does_not_clobber(
        self, tmp_path: Path
    ) -> None:
        deno = tmp_path / "deno.json"
        original = '{\n  // keep my comments\n  "tasks": {}\n}\n'
        deno.write_text(original)
        assert write_project_config("deno", tmp_path, 7) == "manual"
        assert deno.read_text() == original


class TestRemoveProjectConfig:
    def test_removes_npm_key_keeps_other_lines(self, tmp_path: Path) -> None:
        npmrc = tmp_path / ".npmrc"
        npmrc.write_text("registry=https://r.example.com\nmin-release-age=7\n")
        assert remove_project_config("npm", tmp_path) == "removed"
        text = npmrc.read_text()
        assert "min-release-age" not in text
        assert "registry=https://r.example.com" in text

    def test_deletes_npmrc_when_only_key(self, tmp_path: Path) -> None:
        write_project_config("npm", tmp_path, 7)
        assert remove_project_config("npm", tmp_path) == "removed"
        assert not (tmp_path / ".npmrc").exists()

    def test_removes_yaml_key(self, tmp_path: Path) -> None:
        write_project_config("yarn", tmp_path, 7)
        assert remove_project_config("yarn", tmp_path) == "removed"
        assert read_project_config("yarn", tmp_path) is None

    def test_removes_bun_key(self, tmp_path: Path) -> None:
        write_project_config("bun", tmp_path, 7)
        assert remove_project_config("bun", tmp_path) == "removed"
        assert not (tmp_path / "bunfig.toml").exists()

    def test_removes_uv_key(self, tmp_path: Path) -> None:
        write_project_config("uv", tmp_path, 7)
        assert remove_project_config("uv", tmp_path) == "removed"
        assert not (tmp_path / "uv.toml").exists()

    def test_removes_deno_key_keeps_file_with_other_keys(self, tmp_path: Path) -> None:
        deno = tmp_path / "deno.json"
        deno.write_text('{"tasks": {}}')
        write_project_config("deno", tmp_path, 7)
        assert remove_project_config("deno", tmp_path) == "removed"
        data = json.loads(deno.read_text())
        assert "minimumDependencyAge" not in data
        assert "tasks" in data

    def test_absent_when_nothing_to_remove(self, tmp_path: Path) -> None:
        assert remove_project_config("npm", tmp_path) == "absent"


class TestReadAbsent:
    def test_read_returns_none_when_file_absent(self, tmp_path: Path) -> None:
        for tool in PROJECT_FILES:
            assert read_project_config(tool, tmp_path) is None
