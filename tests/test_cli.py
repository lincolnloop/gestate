from pathlib import Path

from gestate.cli import (
    LOCAL_TOOL_ORDER,
    TOOL_ORDER,
    apply_local,
    build_revert_rows,
    build_rows,
    revert_local,
    targets_for,
)


def test_targets_for_7_days() -> None:
    t = targets_for(7)
    assert t["npm"][0] == "7"
    assert t["pnpm"][0] == "10080"
    assert t["yarn"][0] == "10080"
    assert t["bun"][0] == "604800"
    assert t["deno"][0] == "P7D"
    assert t["pip"][0] == "P7D"
    assert t["uv"][0] == "7 days"


def test_targets_for_3_days() -> None:
    t = targets_for(3)
    assert t["npm"][0] == "3"
    assert t["pnpm"][0] == "4320"
    assert t["yarn"][0] == "4320"
    assert t["bun"][0] == "259200"
    assert t["deno"][0] == "P3D"
    assert t["pip"][0] == "P3D"
    assert t["uv"][0] == "3 days"


def test_targets_covers_every_tool() -> None:
    t = targets_for(1)
    assert set(t) == set(TOOL_ORDER)


def _rows_needing_apply(rows: list[tuple[str, str, str, bool]]) -> set[str]:
    return {r[0] for r in rows if r[3]}


def test_build_rows_skips_uninstalled_in_installed_scope() -> None:
    tools = {t: False for t in TOOL_ORDER}
    currents = {t: None for t in TOOL_ORDER}
    targets = targets_for(3)
    rows = build_rows(tools, currents, targets, scope="installed")
    assert _rows_needing_apply(rows) == set()


def test_build_rows_pre_configures_file_based_in_all_scope() -> None:
    tools = {t: False for t in TOOL_ORDER}
    currents = {t: None for t in TOOL_ORDER}
    targets = targets_for(3)
    rows = build_rows(tools, currents, targets, scope="all")
    assert _rows_needing_apply(rows) == {"bun", "deno", "uv"}


def test_build_rows_set_when_installed_and_unset() -> None:
    tools = {t: True for t in TOOL_ORDER}
    currents = {t: None for t in TOOL_ORDER}
    targets = targets_for(7)
    rows = build_rows(tools, currents, targets, scope="installed")
    assert _rows_needing_apply(rows) == set(TOOL_ORDER)


def test_build_rows_already_set_when_current_matches_target() -> None:
    tools = {t: True for t in TOOL_ORDER}
    targets = targets_for(7)
    currents = {
        "npm": "7",
        "pnpm": "10080",
        "yarn": "10080",
        "bun": "604800",
        "deno": "alias deno='command deno --minimum-dependency-age=P7D'",
        "pip": "P7D",
        "uv": "7 days",
    }
    rows = build_rows(tools, currents, targets, scope="installed")
    assert _rows_needing_apply(rows) == set()


def test_build_rows_replace_when_current_differs() -> None:
    tools = {t: True for t in TOOL_ORDER}
    targets = targets_for(7)
    currents = {
        "npm": "3",
        "pnpm": "4320",
        "yarn": "4320",
        "bun": "259200",
        "deno": "alias deno='command deno --minimum-dependency-age=P3D'",
        "pip": "P3D",
        "uv": "3 days",
    }
    rows = build_rows(tools, currents, targets, scope="installed")
    assert _rows_needing_apply(rows) == set(TOOL_ORDER)


def test_build_rows_yarn_unsupported_skipped() -> None:
    tools = {"yarn": True}
    currents = {"yarn": None}
    targets = targets_for(3)
    rows = build_rows(tools, currents, targets, scope="installed", yarn_supported=False)
    yarn_row = next(r for r in rows if r[0] == "yarn")
    assert yarn_row[3] is False
    assert "unsupported" in yarn_row[1]


def test_build_rows_deno_conflict_blocks_apply() -> None:
    tools = {"deno": True}
    currents = {"deno": "alias deno='deno --allow-net'"}
    targets = targets_for(3)
    rows = build_rows(tools, currents, targets, scope="installed")
    deno_row = next(r for r in rows if r[0] == "deno")
    assert deno_row[3] is False
    assert "conflict" in deno_row[2]


def test_revert_unsets_when_value_set() -> None:
    tools = {t: True for t in TOOL_ORDER}
    currents = {
        "npm": "7",
        "pnpm": "10080",
        "yarn": "10080",
        "bun": "604800",
        "deno": "alias deno='command deno --minimum-dependency-age=P7D'",
        "pip": "P7D",
        "uv": "7 days",
    }
    rows = build_revert_rows(tools, currents)
    assert {r[0] for r in rows if r[3]} == set(TOOL_ORDER)


def test_revert_skips_when_nothing_set() -> None:
    tools = {t: True for t in TOOL_ORDER}
    currents = {t: None for t in TOOL_ORDER}
    rows = build_revert_rows(tools, currents)
    assert {r[0] for r in rows if r[3]} == set()


def test_revert_skips_uninstalled_cli_tools() -> None:
    tools = {t: False for t in TOOL_ORDER}
    currents = {t: None for t in TOOL_ORDER}
    rows = build_revert_rows(tools, currents)
    assert {r[0] for r in rows if r[3]} == set()


def test_revert_reverts_file_based_even_when_binary_missing() -> None:
    tools = {t: False for t in TOOL_ORDER}
    currents = {
        "npm": None,
        "pnpm": None,
        "yarn": None,
        "pip": None,
        "bun": "604800",
        "deno": "alias deno='command deno --minimum-dependency-age=P7D'",
        "uv": "7 days",
    }
    rows = build_revert_rows(tools, currents)
    assert {r[0] for r in rows if r[3]} == {"bun", "deno", "uv"}


def test_revert_skips_foreign_deno_alias() -> None:
    tools = {"deno": True}
    currents = {"deno": "alias deno='deno --allow-net'"}
    rows = build_revert_rows(tools, currents)
    deno_row = next(r for r in rows if r[0] == "deno")
    assert deno_row[3] is False
    assert "foreign" in deno_row[2]


def test_local_tool_order_excludes_pip() -> None:
    assert "pip" not in LOCAL_TOOL_ORDER
    assert set(LOCAL_TOOL_ORDER) == set(TOOL_ORDER) - {"pip"}


class TestApplyLocal:
    def test_configures_only_detected_tools(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("")
        results = apply_local(7, tmp_path)
        assert {tool for tool, _, _ in results} == {"uv"}
        assert (tmp_path / "uv.toml").exists()

    def test_empty_repo_configures_nothing(self, tmp_path: Path) -> None:
        assert apply_local(7, tmp_path) == []

    def test_polyglot_repo_configures_each(self, tmp_path: Path) -> None:
        (tmp_path / "package-lock.json").write_text("{}")
        (tmp_path / "deno.json").write_text("{}")
        results = apply_local(7, tmp_path)
        assert {tool for tool, _, _ in results} == {"npm", "deno"}

    def test_results_sorted_by_tool_order(self, tmp_path: Path) -> None:
        (tmp_path / "deno.json").write_text("{}")
        (tmp_path / "package-lock.json").write_text("{}")
        results = apply_local(7, tmp_path)
        tools = [tool for tool, _, _ in results]
        assert tools == [t for t in LOCAL_TOOL_ORDER if t in tools]

    def test_reports_manual_for_jsonc_deno(self, tmp_path: Path) -> None:
        (tmp_path / "deno.json").write_text('{\n  // comment\n}\n')
        results = apply_local(7, tmp_path)
        deno = next(r for r in results if r[0] == "deno")
        assert deno[2] == "manual"


class TestRevertLocal:
    def test_removes_configured_tools(self, tmp_path: Path) -> None:
        (tmp_path / "pyproject.toml").write_text("")
        apply_local(7, tmp_path)
        results = revert_local(tmp_path)
        assert any(tool == "uv" and res == "removed" for tool, _, res in results)
        assert not (tmp_path / "uv.toml").exists()

    def test_empty_repo_reverts_nothing(self, tmp_path: Path) -> None:
        assert revert_local(tmp_path) == []


def test_build_rows_adds_uv_filter_when_value_already_set() -> None:
    tools = {t: t == "uv" for t in TOOL_ORDER}
    currents = {t: ("3 days" if t == "uv" else None) for t in TOOL_ORDER}
    rows = build_rows(tools, currents, targets_for(3), scope="installed", uv_filter=False)
    assert _rows_needing_apply(rows) == {"uv"}
    rows = build_rows(tools, currents, targets_for(3), scope="installed", uv_filter=True)
    assert _rows_needing_apply(rows) == set()


def test_revert_removes_uv_filter_even_when_value_unset() -> None:
    tools = {t: False for t in TOOL_ORDER}
    currents = {t: None for t in TOOL_ORDER}
    assert _rows_needing_apply(build_revert_rows(tools, currents, uv_filter=True)) == {"uv"}
    assert _rows_needing_apply(build_revert_rows(tools, currents)) == set()


def test_uv_config_path_honours_uv_config_file(monkeypatch, tmp_path) -> None:
    from gestate.detect import uv_config_path

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("UV_CONFIG_FILE", raising=False)
    assert uv_config_path() == tmp_path / "xdg" / "uv" / "uv.toml"
    monkeypatch.setenv("UV_CONFIG_FILE", str(tmp_path / "custom.toml"))
    assert uv_config_path() == tmp_path / "custom.toml"


def test_trust_uses_the_uv_config_path(monkeypatch, tmp_path) -> None:
    from gestate.trust import get_path

    monkeypatch.setenv("UV_CONFIG_FILE", str(tmp_path / "custom.toml"))
    assert get_path("uv") == tmp_path / "custom.toml"
