"""Hub 側とプロジェクト側で、ファイルの名前を変える項目（``target``）の動作。"""

from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner
from support import ENV_SET, single_tool, write_files

from dotconfig_hub.cli import main
from dotconfig_hub.file_mapping import file_mapping, hub_files_by_project_name
from dotconfig_hub.sync import FileSyncer

RENAME = {"source": ".gitignore.hub", "target": ".gitignore"}


class TestFileMappingWithRename:
    """file_mapping() は、Hub 側の名前とプロジェクト側の名前を対応させる。"""

    def test_hub_file_maps_to_target_name(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Hub 側のファイルは、プロジェクト側では ``target`` の名前になる。"""
        write_files(hub_dir, {".gitignore.hub": "*.pyc\n"})
        hub, tool = single_tool(hub_dir, [RENAME])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / ".gitignore.hub": project_dir / ".gitignore"
        }

    def test_project_file_maps_back_to_source_name(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """プロジェクト側にしか無いファイルは、Hub 側では ``source`` の名前になる。"""
        write_files(project_dir, {".gitignore": "*.pyc\n"})
        hub, tool = single_tool(hub_dir, [RENAME])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / ".gitignore.hub": project_dir / ".gitignore"
        }

    @pytest.mark.parametrize("glob_first", [True, False])
    def test_rename_wins_over_overlapping_glob(
        self, hub_dir: Path, project_dir: Path, glob_first: bool
    ) -> None:
        """改名したファイルを、glob が別のファイルとして拾わない。

        Hub 側の ``hub.mcp.json`` とプロジェクト側の ``.mcp.json`` は、どちらも
        ``*`` に一致する。項目の順序によらず、改名の対応だけが残る。
        """
        write_files(hub_dir, {"hub.mcp.json": "{}"})
        write_files(project_dir, {".mcp.json": "{}"})
        rename = {"source": "hub.mcp.json", "target": ".mcp.json"}
        hub, tool = single_tool(hub_dir, ["*", rename] if glob_first else [rename, "*"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "hub.mcp.json": project_dir / ".mcp.json"
        }


class TestHubFilesWithRename:
    """hub_files_by_project_name() は、プロジェクト側の名前をキーにする。"""

    def test_renamed_file_is_keyed_by_target(self, hub_dir: Path) -> None:
        """改名するファイルのキーは ``target``。値は Hub 側のパス。"""
        write_files(hub_dir, {".gitignore.hub": "*.pyc\n"})
        hub, tool = single_tool(hub_dir, [RENAME])

        assert hub_files_by_project_name(hub, tool) == {
            ".gitignore": hub_dir / ".gitignore.hub"
        }


class TestSyncWithRename:
    """改名する項目の同期。"""

    def test_copies_to_target_name(self, hub_dir: Path, project_dir: Path) -> None:
        """Hub 側のファイルを、プロジェクト側の名前で届ける。"""
        write_files(hub_dir, {".gitignore.hub": "*.pyc\n"})
        hub, tool = single_tool(hub_dir, [RENAME])

        synced = FileSyncer(hub).sync_tool(tool, ENV_SET, project_dir, "local")

        assert synced == 1
        assert (project_dir / ".gitignore").read_text() == "*.pyc\n"
        assert not (project_dir / ".gitignore.hub").exists()

    def test_init_only_rename_is_not_overwritten(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``init_only`` の改名は、プロジェクト側に既にあれば上書きしない。"""
        write_files(hub_dir, {".gitignore.hub": "hub\n"})
        write_files(project_dir, {".gitignore": "project\n"})
        hub, tool = single_tool(hub_dir, [{**RENAME, "init_only": True}])

        synced = FileSyncer(hub).sync_tool(tool, ENV_SET, project_dir, "local")

        assert synced == 0
        assert (project_dir / ".gitignore").read_text() == "project\n"


class TestCompareMergeWithRename:
    """改名する項目を持つ環境セット同士の ``compare --merge``。"""

    def test_missing_file_is_created_under_hub_side_name(
        self, hub_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """片方の環境セットにしか無いファイルは、相手側にも Hub 側の名前で作る。"""
        config = {
            "environment_sets": {
                name: {"tools": {"git": {"project_dir": name, "files": [RENAME]}}}
                for name in ("a", "b")
            }
        }
        write_files(
            hub_dir,
            {"config.yaml": yaml.safe_dump(config), "a/.gitignore.hub": "*.pyc\n"},
        )
        monkeypatch.chdir(hub_dir)

        result = CliRunner().invoke(main, ["compare", "a", "b", "--merge"], input="1\n")

        assert result.exit_code == 0
        assert (hub_dir / "b/.gitignore.hub").read_text() == "*.pyc\n"
        assert not (hub_dir / "b/.gitignore").exists()
