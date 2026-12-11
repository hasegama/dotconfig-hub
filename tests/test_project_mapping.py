"""Tests for project mapping functionality."""

import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest

from dotconfig_hub.project_mapping import ProjectMapping


@pytest.fixture
def temp_templates_dir() -> Generator[Path]:
    """Create a temporary templates directory."""
    with tempfile.TemporaryDirectory() as temp_dir:
        yield Path(temp_dir)


def test_new_mapping_has_no_projects(temp_templates_dir: Path) -> None:
    """A hub without project_mapping.yaml tracks no projects."""
    mapping = ProjectMapping(temp_templates_dir)

    assert mapping.get_all_projects() == {}


def test_add_project_records_sets_and_sync_time(temp_templates_dir: Path) -> None:
    """A tracked project keeps its environment sets and a sync timestamp."""
    mapping = ProjectMapping(temp_templates_dir)
    env_sets = ["my_project_init_template", "python_dev"]

    mapping.add_project(Path("/srv/my-project"), env_sets)

    info = mapping.get_all_projects()["/srv/my-project"]
    assert info["environment_sets"] == env_sets
    assert "last_synced" in info


def test_adding_same_project_again_replaces_its_entry(
    temp_templates_dir: Path,
) -> None:
    """Re-adding a project updates its sets instead of duplicating it."""
    mapping = ProjectMapping(temp_templates_dir)
    mapping.add_project(Path("/srv/my-project"), ["env_a"])

    mapping.add_project(Path("/srv/my-project"), ["env_b"])

    assert list(mapping.get_all_projects()) == ["/srv/my-project"]
    assert mapping.get_all_projects()["/srv/my-project"]["environment_sets"] == [
        "env_b"
    ]


def test_get_projects_by_environment_set(temp_templates_dir: Path) -> None:
    """Test getting projects by environment set."""
    mapping = ProjectMapping(temp_templates_dir)

    # Add multiple projects
    mapping.add_project(Path("/project1"), ["env_a", "env_b"])
    mapping.add_project(Path("/project2"), ["env_b", "env_c"])
    mapping.add_project(Path("/project3"), ["env_a"])

    # Get projects using env_b
    projects = mapping.get_projects_by_environment_set("env_b")
    assert len(projects) == 2

    paths = [p["path"] for p in projects]
    assert "/project1" in paths
    assert "/project2" in paths

    # Get projects using env_c
    projects = mapping.get_projects_by_environment_set("env_c")
    assert len(projects) == 1
    assert projects[0]["path"] == "/project2"

    # Get projects using non-existent env
    projects = mapping.get_projects_by_environment_set("env_d")
    assert len(projects) == 0


def test_get_environment_set_usage(temp_templates_dir: Path) -> None:
    """Test getting environment set usage statistics."""
    mapping = ProjectMapping(temp_templates_dir)

    # Add projects
    mapping.add_project(Path("/project1"), ["env_a", "env_b"])
    mapping.add_project(Path("/project2"), ["env_b", "env_c"])
    mapping.add_project(Path("/project3"), ["env_a"])

    usage = mapping.get_environment_set_usage()

    assert usage["env_a"] == 2
    assert usage["env_b"] == 2
    assert usage["env_c"] == 1


def test_save_and_load_mapping(temp_templates_dir: Path) -> None:
    """Test saving and loading project mapping."""
    mapping1 = ProjectMapping(temp_templates_dir)

    # Add some projects
    mapping1.add_project(Path("/project1"), ["env_a"])
    mapping1.add_project(Path("/project2"), ["env_b", "env_c"])

    # Save mapping
    mapping1.save_mapping()

    # Load in new instance
    mapping2 = ProjectMapping(temp_templates_dir)

    # Verify data is loaded correctly
    assert set(mapping2.get_all_projects()) == {"/project1", "/project2"}
    assert mapping2.get_all_projects()["/project2"]["environment_sets"] == [
        "env_b",
        "env_c",
    ]


def test_cleanup_missing_projects(temp_templates_dir: Path) -> None:
    """Test cleaning up projects that no longer exist."""
    mapping = ProjectMapping(temp_templates_dir)

    # Add mix of existing and non-existing projects
    with tempfile.TemporaryDirectory() as existing_dir:
        existing_path = Path(existing_dir)
        mapping.add_project(existing_path, ["env_a"])
        mapping.add_project(Path("/non/existing/path1"), ["env_b"])
        mapping.add_project(Path("/non/existing/path2"), ["env_c"])

    # Cleanup
    removed = mapping.cleanup_missing_projects()

    # Should remove non-existing paths
    assert len(removed) >= 2  # At least the two non-existing paths
    assert "/non/existing/path1" in str(removed)
    assert "/non/existing/path2" in str(removed)


def test_path_normalization_with_home_directory(temp_templates_dir: Path) -> None:
    """Test that paths are normalized correctly with home directory."""
    mapping = ProjectMapping(temp_templates_dir)

    # Add project with absolute path in home directory
    home = Path.home()
    project_path = home / "test-project"
    mapping.add_project(project_path, ["test_env"])

    # Check that path is stored with ~ notation
    all_projects = mapping.get_all_projects()
    stored_paths = list(all_projects.keys())

    assert len(stored_paths) == 1
    assert stored_paths[0].startswith("~/")
