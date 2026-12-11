"""同期が作るバックアップの名前と、clean / rollback の動作。

バックアップは ``<名前>.bak.<YYYYMMDD_HHMMSS>``。同じ時刻のバックアップが
1 つのバージョンになる。
"""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from support import Run, tree, write_files

from dotconfig_hub.backup import BackupManager, make_backup_path

OLD = "20260601_120000"
NEW = "20260602_120000"


@pytest.mark.parametrize(
    ("name", "backup_name"),
    [
        ("ci.yml", "ci.yml.bak.20260612_153000"),
        (".gitignore", ".gitignore.bak.20260612_153000"),
    ],
)
def test_backup_name_appends_suffix_to_whole_name(name: str, backup_name: str) -> None:
    """バックアップの接尾辞は、ドットファイルでも名前の後ろに付く。"""
    backup = make_backup_path(Path("/x") / name, "20260612_153000")

    assert backup == Path("/x") / backup_name


class TestFindBackups:
    """BackupManager.find_backups() が見つけるバックアップ。"""

    def test_groups_backups_by_version_across_directories(self, tmp_path: Path) -> None:
        """同じ時刻のバックアップを、サブディレクトリのものも含めて 1 つにまとめる。"""
        write_files(
            tmp_path,
            {
                f"a.txt.bak.{OLD}": "",
                f".github/workflows/ci.yml.bak.{OLD}": "",
                f"a.txt.bak.{NEW}": "",
            },
        )

        assert BackupManager(tmp_path).find_backups() == {
            OLD: [
                tmp_path / f".github/workflows/ci.yml.bak.{OLD}",
                tmp_path / f"a.txt.bak.{OLD}",
            ],
            NEW: [tmp_path / f"a.txt.bak.{NEW}"],
        }

    def test_skips_ignored_directories(self, tmp_path: Path) -> None:
        """``.git`` のような、調べないディレクトリの中は探さない。"""
        write_files(
            tmp_path,
            {f".git/x.txt.bak.{OLD}": "", f"node_modules/pkg/y.txt.bak.{OLD}": ""},
        )

        assert BackupManager(tmp_path).find_backups() == {}


def test_clean_removes_timestamped_backups_only(tmp_path: Path) -> None:
    """Clean はタイムスタンプ付きのバックアップだけを消す。

    元のファイルと、利用者が手で作ったかもしれない ``.bak`` は残る。
    """
    write_files(
        tmp_path,
        {
            "a.txt": "current",
            f"a.txt.bak.{OLD}": "old",
            f"a.txt.bak.{NEW}": "newer",
            "manual.txt.bak": "manual",
        },
    )

    removed = BackupManager(tmp_path).clean()

    assert sorted(removed) == [
        tmp_path / f"a.txt.bak.{OLD}",
        tmp_path / f"a.txt.bak.{NEW}",
    ]
    assert tree(tmp_path) == {"a.txt": "current", "manual.txt.bak": "manual"}


class TestRollback:
    """BackupManager.rollback() は、選んだバージョンのファイルを元の場所に戻す。"""

    def test_restores_every_file_of_the_version_and_keeps_the_backups(
        self, tmp_path: Path
    ) -> None:
        """同じバージョンのファイルをまとめて戻す。バックアップは残り、また選べる。"""
        write_files(
            tmp_path,
            {
                "a.txt": "a-current",
                "b.txt": "b-current",
                f"a.txt.bak.{OLD}": "a-old",
                f"b.txt.bak.{OLD}": "b-old",
            },
        )

        restored = BackupManager(tmp_path).rollback(OLD)

        assert restored == [
            (tmp_path / f"a.txt.bak.{OLD}", tmp_path / "a.txt"),
            (tmp_path / f"b.txt.bak.{OLD}", tmp_path / "b.txt"),
        ]
        assert (tmp_path / "a.txt").read_text() == "a-old"
        assert (tmp_path / "b.txt").read_text() == "b-old"
        assert (tmp_path / f"a.txt.bak.{OLD}").read_text() == "a-old"
        assert (tmp_path / f"b.txt.bak.{OLD}").read_text() == "b-old"

    def test_displaced_file_becomes_a_new_version(self, tmp_path: Path) -> None:
        """戻す前の内容は、rollback の時刻のバックアップとして残る。"""
        write_files(tmp_path, {"a.txt": "current", f"a.txt.bak.{OLD}": "old"})

        with patch("dotconfig_hub.backup.datetime") as clock:
            clock.now.return_value = datetime(2026, 6, 12, 9, 0, 0)
            BackupManager(tmp_path).rollback(OLD)

        assert tree(tmp_path) == {
            "a.txt": "old",
            f"a.txt.bak.{OLD}": "old",
            "a.txt.bak.20260612_090000": "current",
        }

    def test_revives_a_deleted_file(self, tmp_path: Path) -> None:
        """同期で削除したファイルは、バックアップから元の名前で戻る。"""
        write_files(tmp_path, {f"a.txt.bak.{OLD}": "deleted content"})

        BackupManager(tmp_path).rollback(OLD)

        assert tree(tmp_path) == {
            "a.txt": "deleted content",
            f"a.txt.bak.{OLD}": "deleted content",
        }


class TestCleanCommand:
    """``clean`` コマンド。"""

    def test_project_target_cleans_the_current_directory(
        self, project: Path, run: Run
    ) -> None:
        """``clean project --yes`` は、カレントディレクトリのバックアップを消す。"""
        write_files(project, {"a.txt": "current", f"a.txt.bak.{OLD}": "old"})

        result = run("clean", "project", "--yes")

        assert "Deleted 1 backup file(s)" in result.output
        assert tree(project) == {"a.txt": "current"}

    @pytest.mark.parametrize(
        ("args", "answer"),
        [(["--dry-run", "--yes"], ""), ([], "\n"), ([], "n\n")],
    )
    def test_nothing_is_deleted_without_consent(
        self, project: Path, run: Run, args: list, answer: str
    ) -> None:
        """``--dry-run`` のときと、確認に応じなかったときは、何も消さない。

        ``--dry-run`` は ``--yes`` があっても消さない。確認の既定の答えは no。
        """
        write_files(project, {f"a.txt.bak.{OLD}": "old"})

        run("clean", "project", *args, input=answer)

        assert tree(project) == {f"a.txt.bak.{OLD}": "old"}

    def test_hub_target_cleans_the_templates_directory(
        self, hub: Path, configured: Path, run: Run
    ) -> None:
        """``clean hub`` は Hub のバックアップを消し、プロジェクトのものは残す。"""
        write_files(hub, {f"full/README.md.bak.{OLD}": "old"})
        write_files(configured, {f"README.md.bak.{OLD}": "old"})

        run("clean", "hub", "--yes")

        assert not (hub / f"full/README.md.bak.{OLD}").exists()
        assert (configured / f"README.md.bak.{OLD}").exists()

    def test_hub_target_needs_setup(self, project: Path, run: Run) -> None:
        """Setup 前の ``clean hub`` は、setup を促して終わる。"""
        result = run("clean", "hub", "--yes")

        assert result.exit_code == 0
        assert "Templates source is not configured" in result.output


class TestRollbackCommand:
    """``rollback`` コマンド。"""

    @pytest.fixture
    def versions(self, project: Path) -> Path:
        """2 つのバージョンのバックアップを持つ、カレントディレクトリのプロジェクト。"""
        write_files(
            project,
            {"a.txt": "current", f"a.txt.bak.{OLD}": "old", f"a.txt.bak.{NEW}": "new"},
        )
        return project

    def test_version_option_restores_that_version(
        self, versions: Path, run: Run
    ) -> None:
        """``--version`` で指定したバージョンに戻す。"""
        run("rollback", "project", "--version", OLD, "--yes")

        assert (versions / "a.txt").read_text() == "old"

    @pytest.mark.parametrize(("answer", "content"), [(OLD, "old"), ("", "new")])
    def test_version_is_prompted_for_without_the_option(
        self, versions: Path, run: Run, answer: str, content: str
    ) -> None:
        """``--version`` が無ければバージョンを尋ねる。既定は最も新しいバージョン。"""
        run("rollback", "project", "--yes", input=f"{answer}\n")

        assert (versions / "a.txt").read_text() == content

    def test_unknown_version_lists_the_available_ones(
        self, versions: Path, run: Run
    ) -> None:
        """無いバージョンを指定すると、あるバージョンを示して何も戻さない。"""
        result = run("rollback", "project", "--version", "19990101_000000", "--yes")

        assert f"Available: {NEW}, {OLD}" in result.output
        assert (versions / "a.txt").read_text() == "current"
