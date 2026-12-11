"""同期が、両側のファイルに対してすること。

``FileSyncer.sync_tool`` を、対話の答えと現在時刻を固定して実行する。
バックアップの名前まで確かめられる。
"""

from datetime import datetime
from pathlib import Path
from typing import Dict, Optional
from unittest.mock import MagicMock, patch

import pytest
from support import ENV_SET, single_tool, tree, write_files

from dotconfig_hub.hub_config import HubConfig, Tool
from dotconfig_hub.sync import FileSyncer

NOW = datetime(2026, 4, 7, 12, 34, 56)
STAMP = "20260407_123456"


def sync(
    hub: HubConfig,
    tool: Tool,
    project_dir: Path,
    direction: Optional[str] = None,
    key: str = "s",
    confirm: bool = True,
    dry_run: bool = False,
    now: datetime = NOW,
) -> int:
    """現在時刻を ``now`` として 1 回同期し、同期した件数を返す。

    Args:
        hub: Hub の設定
        tool: 同期するツール
        project_dir: プロジェクトのディレクトリ
        direction: ``local`` か ``remote`` を渡すと、対話なしで同期する。None なら
            対話で同期する
        key: 対話での操作の選択への答え
        confirm: 削除の確認への答え
        dry_run: dry run にするか
        now: 同期から見える現在時刻

    """
    with (
        patch("dotconfig_hub.sync.Prompt.ask", return_value=key),
        patch("dotconfig_hub.sync.Confirm.ask", return_value=confirm),
        patch("dotconfig_hub.sync.datetime") as clock,
    ):
        clock.now.return_value = now
        return FileSyncer(hub).sync_tool(tool, ENV_SET, project_dir, direction, dry_run)


class TestOverwrite:
    """既にあるファイルへの上書き。"""

    def test_overwritten_file_is_kept_as_a_timestamped_backup(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """上書き前の内容は、同じ場所に ``<名前>.bak.<時刻>`` として残る。"""
        write_files(hub_dir, {"a.txt": "new"})
        write_files(project_dir, {"a.txt": "old"})
        hub, tool = single_tool(hub_dir, ["a.txt"])

        synced = sync(hub, tool, project_dir, "local")

        assert synced == 1
        assert tree(project_dir) == {"a.txt": "new", f"a.txt.bak.{STAMP}": "old"}
        assert tree(hub_dir) == {"a.txt": "new"}

    def test_each_run_keeps_its_own_backup(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """後の同期はバックアップを増やし、前のバックアップを置き換えない。"""
        hub, tool = single_tool(hub_dir, ["a.txt"])
        write_files(project_dir, {"a.txt": "v1"})

        for day, content in ((1, "v2"), (2, "v3")):
            write_files(hub_dir, {"a.txt": content})
            sync(hub, tool, project_dir, "local", now=datetime(2026, 3, day, 12, 0, 0))

        assert tree(project_dir) == {
            "a.txt": "v3",
            "a.txt.bak.20260301_120000": "v1",
            "a.txt.bak.20260302_120000": "v2",
        }

    def test_missing_source_leaves_the_destination_untouched(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """ファイルが無い側から同期しても、何も変わらない。"""
        write_files(project_dir, {"a.txt": "original"})
        hub, tool = single_tool(hub_dir, ["a.txt"])

        synced = sync(hub, tool, project_dir, "local")

        assert synced == 0
        assert tree(project_dir) == {"a.txt": "original"}
        assert tree(hub_dir) == {}


class TestFileOnOneSide:
    """片側にしか無いファイルの、対話での同期。

    ファイルが残っている側を、無い側に合わせて「更新」すると、そのファイルの
    削除になる。削除はバックアップ名への改名で、内容は残る。
    """

    HOLDERS = pytest.mark.parametrize(
        ("holder", "delete_key", "copy_key"), [("project", "p", "h"), ("hub", "h", "p")]
    )

    @HOLDERS
    def test_updating_the_side_that_has_the_file_renames_it_to_a_backup(
        self,
        hub_dir: Path,
        project_dir: Path,
        holder: str,
        delete_key: str,
        copy_key: str,
    ) -> None:
        """確認に応じると、同じ側にバックアップだけが残る。"""
        sides = {"hub": hub_dir, "project": project_dir}
        write_files(sides[holder], {"ruff.toml": "content"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = sync(hub, tool, project_dir, key=delete_key)

        assert synced == 1
        expected: Dict[str, Dict[str, str]] = {"hub": {}, "project": {}}
        expected[holder] = {f"ruff.toml.bak.{STAMP}": "content"}
        assert {side: tree(path) for side, path in sides.items()} == expected

    @HOLDERS
    def test_updating_the_side_that_lacks_the_file_copies_it(
        self,
        hub_dir: Path,
        project_dir: Path,
        holder: str,
        delete_key: str,
        copy_key: str,
    ) -> None:
        """もう一方のキーは意味が変わらず、ファイルを相手側へコピーする。"""
        sides = {"hub": hub_dir, "project": project_dir}
        write_files(sides[holder], {"ruff.toml": "content"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = sync(hub, tool, project_dir, key=copy_key)

        assert synced == 1
        assert tree(hub_dir) == tree(project_dir) == {"ruff.toml": "content"}

    def test_declined_confirmation_keeps_the_file(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """確認を断ると、何も変わらない。"""
        write_files(project_dir, {"ruff.toml": "content"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = sync(hub, tool, project_dir, key="p", confirm=False)

        assert synced == 0
        assert tree(project_dir) == {"ruff.toml": "content"}

    def test_dry_run_keeps_the_file(self, hub_dir: Path, project_dir: Path) -> None:
        """Dry run は削除を件数に数えるが、ファイルを改名しない。"""
        write_files(project_dir, {"ruff.toml": "content"})
        hub, tool = single_tool(hub_dir, ["ruff.toml"])

        synced = sync(hub, tool, project_dir, key="p", dry_run=True)

        assert synced == 1
        assert tree(project_dir) == {"ruff.toml": "content"}

    def test_file_removed_during_the_prompt_is_skipped(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """選択を待つ間にファイルが消えていたら、確認を出さずにスキップする。"""
        write_files(project_dir, {"ruff.toml": "content"})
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
        assert tree(project_dir) == {}


class TestInitOnly:
    """``init_only`` のファイルは、プロジェクトに無いときだけ届ける。"""

    @pytest.mark.parametrize(
        ("hub_name", "entry"),
        [
            (".gitignore", {"source": ".gitignore", "init_only": True}),
            (".gitignore", {"path": ".gitignore", "init_only": True}),
            (
                ".gitignore.hub",
                {"source": ".gitignore.hub", "target": ".gitignore", "init_only": True},
            ),
        ],
        ids=["source", "path", "rename"],
    )
    def test_file_already_in_the_project_is_not_overwritten(
        self, hub_dir: Path, project_dir: Path, hub_name: str, entry: Dict[str, object]
    ) -> None:
        """プロジェクトに既にあれば届けない。改名する項目は ``target`` の名前で見る。"""
        write_files(hub_dir, {hub_name: "hub\n"})
        write_files(project_dir, {".gitignore": "project\n"})
        hub, tool = single_tool(hub_dir, [entry])

        synced = sync(hub, tool, project_dir, "local")

        assert synced == 0
        assert tree(project_dir) == {".gitignore": "project\n"}

    def test_init_only_on_a_negation_is_ignored(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """否定パターンに付けた ``init_only`` は、同じ名前のほかのファイルに及ばない。"""
        write_files(hub_dir, {"sub/local.toml": "hub\n"})
        write_files(project_dir, {"sub/local.toml": "project\n"})
        hub, tool = single_tool(
            hub_dir, ["**/*.toml", {"source": "!local.toml", "init_only": True}]
        )

        synced = sync(hub, tool, project_dir, "local")

        assert synced == 1
        assert (project_dir / "sub/local.toml").read_text() == "hub\n"
