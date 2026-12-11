"""Hub が記録する、Hub を使うプロジェクトの一覧。

記録と保存、無くなったプロジェクトの整理は、test_cli_commands.py が
``init`` / ``add`` / ``projects`` を通して確かめる。ここでは、複数の
プロジェクトにまたがる集計と、保存するパスの表記を確かめる。
"""

from pathlib import Path

import pytest

from dotconfig_hub.project_mapping import ProjectMapping


@pytest.fixture
def mapping(hub_dir: Path) -> ProjectMapping:
    """3 つのプロジェクトを記録した一覧。"""
    mapping = ProjectMapping(hub_dir)
    mapping.add_project(Path("/project1"), ["env_a", "env_b"])
    mapping.add_project(Path("/project2"), ["env_b", "env_c"])
    mapping.add_project(Path("/project3"), ["env_a"])
    return mapping


@pytest.mark.parametrize(
    ("env_set", "paths"),
    [
        ("env_b", ["/project1", "/project2"]),
        ("env_c", ["/project2"]),
        ("env_d", []),
    ],
)
def test_projects_are_found_by_environment_set(
    mapping: ProjectMapping, env_set: str, paths: list
) -> None:
    """環境セットを使うプロジェクトだけを、そのパスとともに返す。"""
    projects = mapping.get_projects_by_environment_set(env_set)

    assert [project["path"] for project in projects] == paths


def test_usage_counts_projects_per_environment_set(mapping: ProjectMapping) -> None:
    """環境セットごとに、それを使うプロジェクトの数を数える。"""
    assert mapping.get_environment_set_usage() == {"env_a": 2, "env_b": 2, "env_c": 1}


def test_project_under_home_is_recorded_with_tilde(hub_dir: Path) -> None:
    """ホーム配下のプロジェクトは、``~`` から始まるパスで記録する。"""
    mapping = ProjectMapping(hub_dir)

    mapping.add_project(Path.home() / "test-project", ["test_env"])

    assert list(mapping.get_all_projects()) == ["~/test-project"]
