"""すべてのツールに効く除外パターン（config.yaml の最上位の ``exclude``）。

``.DS_Store`` は既定で除外する。``exclude`` に書いたパターンは、既定に追加
される。``/`` を含まないパターンはファイル名に、含むパターンはツールの
ディレクトリからの相対パスに一致させる。
"""

from pathlib import Path

from support import names, single_tool, write_files

from dotconfig_hub.file_mapping import file_mapping, hub_files_by_project_name


class TestDefaultExclude:
    """既定の除外パターン。"""

    def test_glob_excludes_ds_store_on_both_sides(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Glob は、Hub 側でもプロジェクト側でも ``.DS_Store`` を拾わない。"""
        write_files(hub_dir, {".DS_Store": "", "shared.txt": "hub"})
        write_files(project_dir, {".DS_Store": "", "local.txt": "project"})
        hub, tool = single_tool(hub_dir, ["*"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping) == {"shared.txt", "local.txt"}
        assert names(mapping.values()) == {"shared.txt", "local.txt"}

    def test_glob_excludes_ds_store_in_subdirectories(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """再帰 glob は、サブディレクトリの ``.DS_Store`` も拾わない。"""
        write_files(hub_dir, {"subdir/.DS_Store": "", "subdir/visible.txt": ""})
        hub, tool = single_tool(hub_dir, ["**/*"])

        assert names(file_mapping(hub, tool, project_dir)) == {"visible.txt"}

    def test_other_dotfiles_are_kept(self, hub_dir: Path, project_dir: Path) -> None:
        """``.npmrc`` のような、ほかのドットファイルは除外しない。"""
        write_files(hub_dir, {".DS_Store": "", ".npmrc": "", ".gitignore": ""})
        hub, tool = single_tool(hub_dir, ["*"])

        assert names(file_mapping(hub, tool, project_dir)) == {".npmrc", ".gitignore"}

    def test_explicit_entry_is_excluded(self, hub_dir: Path, project_dir: Path) -> None:
        """除外されるファイルは、名前を直接書いても対象にならない。"""
        write_files(hub_dir, {".DS_Store": ""})
        hub, tool = single_tool(hub_dir, [".DS_Store"])

        assert file_mapping(hub, tool, project_dir) == {}

    def test_hub_files_exclude_ds_store(self, hub_dir: Path) -> None:
        """環境セットの比較に使う Hub 側の一覧にも ``.DS_Store`` は出ない。"""
        write_files(hub_dir, {".DS_Store": "", "keep.txt": ""})
        hub, tool = single_tool(hub_dir, ["*"])

        assert set(hub_files_by_project_name(hub, tool)) == {"keep.txt"}


class TestUserExclude:
    """``exclude`` に書いたパターン。"""

    def test_user_pattern_is_added_to_defaults(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``exclude`` のパターンは既定を置き換えず、既定に追加される。"""
        write_files(hub_dir, {"Thumbs.db": "", ".DS_Store": "", "keep.txt": ""})
        hub, tool = single_tool(hub_dir, ["*"], exclude=["Thumbs.db"])

        assert names(file_mapping(hub, tool, project_dir)) == {"keep.txt"}

    def test_wildcard_pattern(self, hub_dir: Path, project_dir: Path) -> None:
        """パターンにはワイルドカードを使える。"""
        write_files(hub_dir, {"npm-debug.log": "", "logs/app.log": "", "keep.txt": ""})
        hub, tool = single_tool(hub_dir, ["**/*"], exclude=["*.log"])

        assert names(file_mapping(hub, tool, project_dir)) == {"keep.txt"}

    def test_pattern_with_slash_matches_relative_path(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``/`` を含むパターンは、ツールのディレクトリからの相対パスに一致させる。"""
        write_files(hub_dir, {"set/build/out.txt": "", "set/src/out.txt": ""})
        write_files(project_dir, {"build/local.txt": "", "src/local.txt": ""})
        hub, tool = single_tool(
            hub_dir, ["**/*"], project_dir="set", exclude=["build/*"]
        )

        mapping = file_mapping(hub, tool, project_dir)

        assert set(mapping) == {
            hub_dir / "set/src/out.txt",
            hub_dir / "set/src/local.txt",
        }
