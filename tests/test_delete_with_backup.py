"""片側にしか無いファイルを、バックアップを残して削除する動作。

片側にしか無いファイルでは、残っている側を「更新」する操作（``p`` か ``h``）が、
そのファイルの削除になる。削除は ``<名前>.bak.<タイムスタンプ>`` への改名で、
ファイルの内容は残る。
"""

from datetime import datetime
from pathlib import Path
from typing import List
from unittest.mock import MagicMock, patch

from support import ENV_SET, single_tool, write_files

from dotconfig_hub.hub_config import HubConfig, Tool
from dotconfig_hub.sync import FileSyncer

NOW = datetime(2026, 4, 7, 12, 34, 56)


def _sync_answering(
    hub: HubConfig,
    tool: Tool,
    project_dir: Path,
    key: str,
    confirm: bool = True,
    dry_run: bool = False,
) -> int:
    """操作の選択に ``key``、削除の確認に ``confirm`` と答えて同期する。"""
    with (
        patch("dotconfig_hub.sync.Prompt.ask", return_value=key),
        patch("dotconfig_hub.sync.Confirm.ask", return_value=confirm),
        patch("dotconfig_hub.sync.datetime") as fake_datetime,
    ):
        fake_datetime.now.return_value = NOW
        return FileSyncer(hub).sync_tool(tool, ENV_SET, project_dir, dry_run=dry_run)


def _files(directory: Path) -> List[str]:
    """ディレクトリ直下のファイル名。名前の順。"""
    return sorted(path.name for path in directory.iterdir())


class TestProjectOnlyFile:
    """プロジェクト側にしか無いファイル。"""

    def test_p_renames_project_file_to_backup(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``p`` で確認に応じると、プロジェクト側のファイルがバックアップ名になる。"""
        write_files(project_dir, {"ruff.toml": "line-length = 88\n"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "p")

        assert synced == 1
        assert _files(project_dir) == ["ruff.toml.bak.20260407_123456"]
        backup = project_dir / "ruff.toml.bak.20260407_123456"
        assert backup.read_text() == "line-length = 88\n"
        assert _files(hub_dir) == []

    def test_dotfile_gets_backup_suffix(self, hub_dir: Path, project_dir: Path) -> None:
        """ドットファイルも、名前の後ろにバックアップの接尾辞が付く。"""
        write_files(project_dir, {".gitignore": "*.pyc\n"})
        hub, tool = single_tool(hub_dir, [".gitignore"])

        _sync_answering(hub, tool, project_dir, "p")

        assert _files(project_dir) == [".gitignore.bak.20260407_123456"]

    def test_declined_confirmation_keeps_file(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """確認を断ると、ファイルは変わらず、同期した件数にも数えない。"""
        write_files(project_dir, {"ruff.toml": "contents"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "p", confirm=False)

        assert synced == 0
        assert _files(project_dir) == ["ruff.toml"]
        assert (project_dir / "ruff.toml").read_text() == "contents"

    def test_h_copies_file_to_hub(self, hub_dir: Path, project_dir: Path) -> None:
        """``h`` は削除ではなく、プロジェクトから Hub へのコピーのまま。"""
        write_files(project_dir, {"ruff.toml": "contents"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "h")

        assert synced == 1
        assert (hub_dir / "ruff.toml").read_text() == "contents"
        assert _files(project_dir) == ["ruff.toml"]

    def test_dry_run_keeps_file(self, hub_dir: Path, project_dir: Path) -> None:
        """Dry run では、削除を選んでもファイルは変わらない。"""
        write_files(project_dir, {"ruff.toml": "keep me"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "p", dry_run=True)

        assert synced == 1
        assert _files(project_dir) == ["ruff.toml"]
        assert (project_dir / "ruff.toml").read_text() == "keep me"

    def test_file_removed_while_prompting_is_skipped(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """選択を待つ間にファイルが消えていたら、確認を出さずにスキップする。"""
        write_files(project_dir, {"ruff.toml": "contents"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        def remove_then_choose_p(*_args: object, **_kwargs: object) -> str:
            (project_dir / "ruff.toml").unlink()
            return "p"

        confirm = MagicMock()
        with (
            patch("dotconfig_hub.sync.Prompt.ask", side_effect=remove_then_choose_p),
            patch("dotconfig_hub.sync.Confirm.ask", confirm),
        ):
            synced = FileSyncer(hub).sync_tool(tool, ENV_SET, project_dir)

        assert synced == 0
        confirm.assert_not_called()
        assert _files(project_dir) == []


class TestHubOnlyFile:
    """Hub 側にしか無いファイル。"""

    def test_h_renames_hub_file_to_backup(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``h`` で確認に応じると、Hub 側のファイルがバックアップ名になる。"""
        write_files(hub_dir, {"ruff.toml": "hub-only"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "h")

        assert synced == 1
        assert _files(hub_dir) == ["ruff.toml.bak.20260407_123456"]
        assert (hub_dir / "ruff.toml.bak.20260407_123456").read_text() == "hub-only"
        assert _files(project_dir) == []

    def test_p_copies_file_to_project(self, hub_dir: Path, project_dir: Path) -> None:
        """``p`` は削除ではなく、Hub からプロジェクトへのコピーのまま。"""
        write_files(hub_dir, {"ruff.toml": "hub-only"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "p")

        assert synced == 1
        assert (project_dir / "ruff.toml").read_text() == "hub-only"
        assert _files(hub_dir) == ["ruff.toml"]

    def test_dry_run_keeps_file(self, hub_dir: Path, project_dir: Path) -> None:
        """Dry run では、削除を選んでもファイルは変わらない。"""
        write_files(hub_dir, {"ruff.toml": "keep me"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = _sync_answering(hub, tool, project_dir, "h", dry_run=True)

        assert synced == 1
        assert _files(hub_dir) == ["ruff.toml"]
        assert (hub_dir / "ruff.toml").read_text() == "keep me"
