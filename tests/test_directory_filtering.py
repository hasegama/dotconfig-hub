"""ディレクトリを、同期と差分の対象から外す動作。"""

from pathlib import Path

from support import single_tool, write_files

from dotconfig_hub.diff import DiffViewer
from dotconfig_hub.file_mapping import file_mapping


class TestFileMappingDirectoryFiltering:
    """file_mapping() は、ディレクトリを対応に含めない。"""

    def test_glob_skips_directories_on_hub_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Glob が拾った Hub 側のディレクトリは対象にならない。"""
        write_files(hub_dir, {"skills/review.md": "", "skills/proxy/config.yaml": ""})
        hub, tool = single_tool(hub_dir, ["skills/*"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "skills/review.md": project_dir / "skills/review.md"
        }

    def test_glob_skips_directories_on_project_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Glob が拾ったプロジェクト側のディレクトリは対象にならない。"""
        write_files(project_dir, {"skills/deploy.md": "", "skills/proxy/x.yaml": ""})
        hub, tool = single_tool(hub_dir, ["skills/*"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "skills/deploy.md": project_dir / "skills/deploy.md"
        }

    def test_explicit_entry_for_directory_is_skipped(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """名前を直接書いた項目がディレクトリを指すなら、対象にならない。"""
        (hub_dir / "proxy").mkdir()
        (project_dir / "proxy").mkdir()
        hub, tool = single_tool(hub_dir, ["proxy"])

        assert file_mapping(hub, tool, project_dir) == {}


class TestDiffViewerDirectoryHandling:
    """Test that DiffViewer handles directory paths gracefully."""

    def test_compare_files_returns_false_for_source_directory(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """compare_files() returns False when source is a directory."""
        source_dir = hub_dir / "somedir"
        source_dir.mkdir()
        target_file = project_dir / "somefile.txt"
        target_file.write_text("content")

        viewer = DiffViewer()
        result = viewer.compare_files(source_dir, target_file)

        assert result is False

    def test_compare_files_returns_false_for_target_directory(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """compare_files() returns False when target is a directory."""
        source_file = hub_dir / "somefile.txt"
        source_file.write_text("content")
        target_dir = project_dir / "somedir"
        target_dir.mkdir()

        viewer = DiffViewer()
        result = viewer.compare_files(source_file, target_dir)

        assert result is False

    def test_get_diff_lines_returns_empty_for_directory(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """get_diff_lines() returns empty list when a path is a directory."""
        source_dir = hub_dir / "somedir"
        source_dir.mkdir()
        target_file = project_dir / "somefile.txt"
        target_file.write_text("content")

        viewer = DiffViewer()
        result = viewer.get_diff_lines(source_dir, target_file)

        assert result == []

    def test_compare_files_still_works_for_normal_files(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """compare_files() still works correctly for regular files."""
        source = hub_dir / "file.txt"
        target = project_dir / "file.txt"
        source.write_text("content A")
        target.write_text("content B")

        viewer = DiffViewer()

        # Different content → True
        assert viewer.compare_files(source, target) is True

        # Same content → False
        target.write_text("content A")
        assert viewer.compare_files(source, target) is False
