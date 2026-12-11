"""同期がファイルを上書きする前に残すバックアップ。"""

from datetime import datetime
from pathlib import Path
from typing import List
from unittest.mock import patch

from support import ENV_SET, single_tool, write_files

from dotconfig_hub.hub_config import HubConfig, Tool
from dotconfig_hub.sync import FileSyncer


def _sync(hub: HubConfig, tool: Tool, project_dir: Path, direction: str) -> int:
    """対話なしで 1 回同期する。"""
    return FileSyncer(hub).sync_tool(tool, ENV_SET, project_dir, direction)


def _sync_at(
    now: datetime, hub: HubConfig, tool: Tool, project_dir: Path, direction: str
) -> int:
    """現在時刻を ``now`` に固定して、対話なしで 1 回同期する。"""
    with patch("dotconfig_hub.sync.datetime") as fake_datetime:
        fake_datetime.now.return_value = now
        return _sync(hub, tool, project_dir, direction)


def _backups(directory: Path) -> List[Path]:
    """ディレクトリ直下の、名前に ``.bak`` を含むファイル。名前の順。"""
    return sorted(path for path in directory.iterdir() if ".bak" in path.name)


class TestBackupOnOverwrite:
    """上書きされるファイルは ``<名前>.bak.<タイムスタンプ>`` として残る。"""

    def test_overwritten_project_file_is_backed_up(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Hub からプロジェクトへ同期すると、プロジェクト側の元の内容が残る。"""
        write_files(hub_dir, {"a.txt": "new"})
        write_files(project_dir, {"a.txt": "old"})
        hub, tool = single_tool(hub_dir, ["a.txt"])

        synced = _sync_at(
            datetime(2026, 4, 7, 15, 30, 0), hub, tool, project_dir, "local"
        )

        assert synced == 1
        assert (project_dir / "a.txt").read_text() == "new"
        assert _backups(project_dir) == [project_dir / "a.txt.bak.20260407_153000"]
        assert (project_dir / "a.txt.bak.20260407_153000").read_text() == "old"
        assert _backups(hub_dir) == []

    def test_overwritten_hub_file_is_backed_up(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """プロジェクトから Hub へ同期すると、Hub 側の元の内容が残る。"""
        write_files(hub_dir, {"a.txt": "old"})
        write_files(project_dir, {"a.txt": "new"})
        hub, tool = single_tool(hub_dir, ["a.txt"])

        _sync_at(datetime(2026, 4, 7, 15, 30, 0), hub, tool, project_dir, "remote")

        assert (hub_dir / "a.txt").read_text() == "new"
        assert _backups(hub_dir) == [hub_dir / "a.txt.bak.20260407_153000"]
        assert (hub_dir / "a.txt.bak.20260407_153000").read_text() == "old"
        assert _backups(project_dir) == []

    def test_each_sync_run_keeps_its_own_backup(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """同期のたびに、その時刻のバックアップが増える。"""
        hub, tool = single_tool(hub_dir, ["a.txt"])
        write_files(project_dir, {"a.txt": "v1"})

        for day, content in ((1, "v2"), (2, "v3"), (3, "v4")):
            write_files(hub_dir, {"a.txt": content})
            _sync_at(datetime(2026, 3, day, 12, 0, 0), hub, tool, project_dir, "local")

        assert (project_dir / "a.txt").read_text() == "v4"
        assert [path.read_text() for path in _backups(project_dir)] == [
            "v1",
            "v2",
            "v3",
        ]

    def test_new_file_has_no_backup(self, hub_dir: Path, project_dir: Path) -> None:
        """コピー先にファイルが無ければ、バックアップは作らない。"""
        write_files(hub_dir, {"a.txt": "content"})
        hub, tool = single_tool(hub_dir, ["a.txt"])

        _sync(hub, tool, project_dir, "local")

        assert (project_dir / "a.txt").read_text() == "content"
        assert _backups(project_dir) == []


class TestMissingSource:
    """コピー元が無い向きに同期しようとしたとき。"""

    def test_destination_is_left_untouched(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """コピー元が無ければ、コピー先を変えず、同期した件数にも数えない。"""
        write_files(project_dir, {"a.txt": "original"})
        hub, tool = single_tool(hub_dir, ["a.txt"])

        synced = _sync(hub, tool, project_dir, "local")

        assert synced == 0
        assert (project_dir / "a.txt").read_text() == "original"
        assert _backups(project_dir) == []
