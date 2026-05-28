from gestate.cli import TOOL_ORDER, build_revert_rows, build_rows, targets_for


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
