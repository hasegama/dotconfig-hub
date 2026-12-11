"""同期が作るバックアップ（``.bak``）を、同期の対象から外す動作。"""

from pathlib import Path

from support import names, single_tool, write_files

from dotconfig_hub.file_mapping import file_mapping, hub_files_by_project_name


class TestFileMappingBakExclusion:
    """file_mapping() は、既定で ``.bak`` を含む名前のファイルを外す。"""

    def test_glob_excludes_bak_on_hub_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Glob が拾った Hub 側の ``.bak`` は対象にならない。"""
        write_files(
            hub_dir, {"configs/settings.json": "{}", "configs/settings.json.bak": "{}"}
        )
        hub, tool = single_tool(hub_dir, ["configs/*"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping) == {"settings.json"}

    def test_glob_excludes_bak_on_project_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Glob が拾ったプロジェクト側の ``.bak`` は対象にならない。"""
        write_files(
            project_dir,
            {"configs/settings.json": "{}", "configs/settings.json.bak": "{}"},
        )
        hub, tool = single_tool(hub_dir, ["configs/*"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping.values()) == {"settings.json"}

    def test_glob_excludes_timestamped_bak(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """タイムスタンプ付きのバックアップも対象にならない。"""
        write_files(
            hub_dir,
            {"configs/app.toml": "", "configs/app.toml.bak.20260325_202320": ""},
        )
        hub, tool = single_tool(hub_dir, ["configs/*"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping) == {"app.toml"}

    def test_explicit_bak_entry_is_excluded(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``.bak`` のファイルは、名前を直接書いても対象にならない。"""
        write_files(hub_dir, {"settings.json.bak": "{}"})
        hub, tool = single_tool(hub_dir, ["settings.json.bak"])

        assert file_mapping(hub, tool, project_dir) == {}

    def test_include_backup_files_allows_bak(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``include_backup_files: true`` のツールは ``.bak`` も対象にする。"""
        write_files(
            hub_dir, {"configs/settings.json": "{}", "configs/settings.json.bak": "{}"}
        )
        hub, tool = single_tool(hub_dir, ["configs/*"], include_backup_files=True)

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping) == {"settings.json", "settings.json.bak"}


class TestHubFilesBakExclusion:
    """hub_files_by_project_name() は、いつも ``.bak`` を外す。"""

    def test_bak_is_excluded(self, hub_dir: Path) -> None:
        """Hub 側の ``.bak`` は一覧に出ない。"""
        write_files(hub_dir, {"configs/app.yml": "", "configs/app.yml.bak": ""})
        hub, tool = single_tool(hub_dir, ["configs/*"])

        assert set(hub_files_by_project_name(hub, tool)) == {"configs/app.yml"}

    def test_bak_is_excluded_even_with_include_backup_files(
        self, hub_dir: Path
    ) -> None:
        """``include_backup_files: true`` でも、一覧には ``.bak`` が出ない。"""
        write_files(hub_dir, {"configs/app.yml": "", "configs/app.yml.bak": ""})
        hub, tool = single_tool(hub_dir, ["configs/*"], include_backup_files=True)

        assert set(hub_files_by_project_name(hub, tool)) == {"configs/app.yml"}
