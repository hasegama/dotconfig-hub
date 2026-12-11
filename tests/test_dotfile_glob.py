"""Glob が、名前が ``.`` で始まるファイルにも一致する動作。"""

from pathlib import Path

from support import names, single_tool, write_files

from dotconfig_hub.file_mapping import file_mapping


class TestDotfileGlob:
    """config.yaml の glob は、ドットファイルを拾う。"""

    def test_star_matches_dotfiles_on_hub_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``*`` は、Hub 側のドットファイルに一致する。"""
        expected = {".npmrc", ".eslintrc", ".gitignore", ".env", "bun.lock"}
        write_files(hub_dir, dict.fromkeys(expected, "x"))
        hub, tool = single_tool(hub_dir, ["*"])

        assert names(file_mapping(hub, tool, project_dir)) == expected

    def test_star_matches_dotfiles_on_project_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``*`` は、プロジェクト側のドットファイルに一致する。"""
        write_files(project_dir, {".npmrc": "registry", "regular.txt": "plain"})
        hub, tool = single_tool(hub_dir, ["*"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping.values()) == {".npmrc", "regular.txt"}

    def test_suffix_glob_matches_dot_prefixed_names(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``*.toml`` は ``.cargo.toml`` に一致する。"""
        write_files(hub_dir, {".cargo.toml": "", "pyproject.toml": "", "a.txt": ""})
        hub, tool = single_tool(hub_dir, ["*.toml"])

        assert names(file_mapping(hub, tool, project_dir)) == {
            ".cargo.toml",
            "pyproject.toml",
        }

    def test_glob_in_subdirectory_matches_dotfiles(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """サブディレクトリの glob も、その中のドットファイルに一致する。"""
        write_files(hub_dir, {"subdir/.hidden": "", "subdir/visible.txt": ""})
        hub, tool = single_tool(hub_dir, ["subdir/*"])

        assert names(file_mapping(hub, tool, project_dir)) == {
            ".hidden",
            "visible.txt",
        }

    def test_dotfile_on_both_sides_is_one_pair(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """両側にあるドットファイルは、1 つの組になる。"""
        write_files(hub_dir, {".npmrc": "hub"})
        write_files(project_dir, {".npmrc": "project"})
        hub, tool = single_tool(hub_dir, ["*"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / ".npmrc": project_dir / ".npmrc"
        }

    def test_explicit_dotfile_entry(self, hub_dir: Path, project_dir: Path) -> None:
        """ドットファイルは、名前を直接書いても対象になる。"""
        write_files(hub_dir, {".npmrc": "registry"})
        hub, tool = single_tool(hub_dir, [".npmrc"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / ".npmrc": project_dir / ".npmrc"
        }
