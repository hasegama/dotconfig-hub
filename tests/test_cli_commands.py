"""init / add / list / projects / sync / compare を CLI から実行したときの動作。

実際の Hub とプロジェクトを一時ディレクトリに作り、コマンドの出力と、
実行後のファイルの状態を確かめる。
"""

from pathlib import Path
from typing import Callable, List

import pytest
import yaml
from click.testing import CliRunner, Result

from dotconfig_hub.cli import main
from dotconfig_hub.project_config import ProjectConfig

HUB_CONFIG = {
    "environment_sets": {
        "full": {
            "description": "Full set",
            "tools": {
                "docs": {
                    "project_dir": "full",
                    "files": [
                        "README.md",
                        "docs/*.md",
                        {"source": "CLAUDE.md", "init_only": True},
                    ],
                },
                "editor": {
                    "project_dir": "full",
                    "files": [".vscode/settings.json"],
                },
            },
        },
        "mini": {
            "description": "Mini set",
            "tools": {
                "docs": {"project_dir": "mini", "files": ["README.md", "docs/*.md"]},
            },
        },
    }
}

HUB_FILES = {
    "full/README.md": "# Full\n",
    "full/docs/a.md": "doc a\n",
    "full/CLAUDE.md": "hub instructions\n",
    "full/.vscode/settings.json": '{"a": 1}\n',
    "mini/README.md": "# Mini\n",
    "mini/docs/a.md": "doc a\n",
    "mini/docs/only_mini.md": "only mini\n",
}

Run = Callable[..., Result]


@pytest.fixture
def hub(tmp_path: Path) -> Path:
    """2 つの環境セットを定義した Hub。"""
    hub_dir = tmp_path / "hub"
    hub_dir.mkdir()
    (hub_dir / "config.yaml").write_text(yaml.safe_dump(HUB_CONFIG, sort_keys=False))
    for relative, content in HUB_FILES.items():
        path = hub_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return hub_dir


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """カレントディレクトリにした空のプロジェクト。グローバル設定は無い。"""
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    monkeypatch.chdir(project_dir)
    monkeypatch.setattr(
        ProjectConfig, "GLOBAL_CONFIG_PATH", tmp_path / "home" / "dotconfig-hub.yaml"
    )
    return project_dir


@pytest.fixture
def run() -> Run:
    """CLI を引数と標準入力つきで実行する。"""

    def invoke(*args: str, input: str = "") -> Result:
        return CliRunner().invoke(main, list(args), input=input)

    return invoke


@pytest.fixture
def configured(hub: Path, project: Path, run: Run) -> Path:
    """Hub を setup 済みのプロジェクト。"""
    result = run("setup", "--templates-dir", str(hub))
    assert result.exit_code == 0
    return project


def active_sets(project: Path) -> List[str]:
    """dotconfig-hub.yaml に保存された有効な環境セット。"""
    data = yaml.safe_load((project / "dotconfig-hub.yaml").read_text())
    return data["active_environment_sets"]


def tracked_projects(hub: Path) -> dict:
    """Hub の project_mapping.yaml に登録されたプロジェクト。"""
    return yaml.safe_load((hub / "project_mapping.yaml").read_text())["projects"]


def backups_of(path: Path) -> List[Path]:
    """``path`` のタイムスタンプ付きバックアップ。"""
    return sorted(path.parent.glob(f"{path.name}.bak.*"))


class TestInit:
    """init は有効な環境セットを 1 つに置き換える。"""

    def test_requires_setup(self, hub: Path, project: Path, run: Run) -> None:
        """セットアップ前は案内を出し、設定ファイルを作らない。"""
        result = run("init", "--env-set", "full")

        assert "Run 'dotconfig-hub setup' first" in result.output
        assert not (project / "dotconfig-hub.yaml").exists()

    def test_activates_set_and_tracks_project(
        self, hub: Path, configured: Path, run: Run
    ) -> None:
        """選んだセットを有効にし、Hub にプロジェクトを登録する。"""
        result = run("init", "--env-set", "full")

        assert "Environment set 'full' activated" in result.output
        assert active_sets(configured) == ["full"]
        (entry,) = tracked_projects(hub).values()
        assert entry["environment_sets"] == ["full"]

    def test_replaces_previous_set(self, configured: Path, run: Run) -> None:
        """別のセットで init すると、前のセットは外れる。"""
        run("init", "--env-set", "full")

        result = run("init", "--env-set", "mini")

        assert "Replacing active environment set(s): full" in result.output
        assert active_sets(configured) == ["mini"]

    def test_already_active_needs_force(self, configured: Path, run: Run) -> None:
        """有効なセットの再設定は --force を付けたときだけ行う。"""
        run("init", "--env-set", "full")

        refused = run("init", "--env-set", "full")
        forced = run("init", "--env-set", "full", "--force")

        assert "already active" in refused.output
        assert "Environment set 'full' activated" in forced.output

    def test_unknown_set_changes_nothing(self, configured: Path, run: Run) -> None:
        """Hub に無いセット名は拒否する。"""
        result = run("init", "--env-set", "nope")

        assert "Unknown environment set: nope" in result.output
        assert active_sets(configured) == []

    @pytest.mark.parametrize("answer", ["2", "mini"])
    def test_prompts_for_set(self, configured: Path, run: Run, answer: str) -> None:
        """--env-set が無ければ、番号か名前で選ぶ。"""
        run("init", input=f"{answer}\n")

        assert active_sets(configured) == ["mini"]


class TestAdd:
    """add は有効な環境セットを末尾に足す。"""

    def test_appends_in_order(self, hub: Path, configured: Path, run: Run) -> None:
        """追加した順に並び、Hub の登録も更新する。"""
        run("add", "--env-set", "mini")

        result = run("add", "--env-set", "full")

        assert "Active sets (sync order): mini, full" in result.output
        assert active_sets(configured) == ["mini", "full"]
        (entry,) = tracked_projects(hub).values()
        assert entry["environment_sets"] == ["mini", "full"]

    def test_duplicate_is_refused(self, configured: Path, run: Run) -> None:
        """既に有効なセットは足さない。"""
        run("add", "--env-set", "mini")

        result = run("add", "--env-set", "mini")

        assert "already active" in result.output
        assert active_sets(configured) == ["mini"]

    def test_unknown_set_changes_nothing(self, configured: Path, run: Run) -> None:
        """Hub に無いセット名は拒否する。"""
        result = run("add", "--env-set", "nope")

        assert "Unknown environment set: nope" in result.output
        assert active_sets(configured) == []


class TestList:
    """list は環境セットと有効なものを表示する。"""

    def test_unconfigured_project(self, project: Path, run: Run) -> None:
        """セットアップ前は案内だけを出す。"""
        result = run("list")

        assert "Project not configured" in result.output

    def test_marks_active_sets_and_their_tools(
        self, hub: Path, configured: Path, run: Run
    ) -> None:
        """有効なセットに印を付け、そのツール名を並べる。"""
        run("init", "--env-set", "full")

        result = run("list")

        lines = [line.strip() for line in result.output.splitlines()]
        assert "● full: Full set" in lines
        assert "Tools: docs, editor" in lines
        assert "○ mini: Mini set" in lines


class TestProjects:
    """projects は Hub を使うプロジェクトを一覧する。"""

    def test_no_tracked_projects(self, configured: Path, run: Run) -> None:
        """登録が無ければその旨を出す。"""
        result = run("projects")

        assert "No tracked projects found" in result.output

    def test_lists_project_with_its_sets(self, configured: Path, run: Run) -> None:
        """登録済みのプロジェクトと、セットごとの利用数を出す。"""
        run("init", "--env-set", "full")

        result = run("projects")

        assert configured.name in result.output
        assert "full: 1 project" in result.output

    def test_filters_by_environment_set(self, configured: Path, run: Run) -> None:
        """--env-set で、そのセットを使うプロジェクトに絞る。"""
        run("init", "--env-set", "full")

        used = run("projects", "--env-set", "full")
        unused = run("projects", "--env-set", "mini")

        assert "Projects using 'full'" in used.output
        assert "No projects found using environment set 'mini'" in unused.output

    def test_cleanup_drops_missing_projects(
        self, hub: Path, configured: Path, run: Run
    ) -> None:
        """--cleanup は、ディレクトリが無くなったプロジェクトを登録から外す。"""
        run("init", "--env-set", "full")
        mapping_path = hub / "project_mapping.yaml"
        mapping = yaml.safe_load(mapping_path.read_text())
        mapping["projects"]["/no/such/project"] = {"environment_sets": ["full"]}
        mapping_path.write_text(yaml.safe_dump(mapping))

        result = run("projects", "--cleanup")

        assert "Removed 1 missing projects" in result.output
        assert "/no/such/project" not in tracked_projects(hub)
        assert len(tracked_projects(hub)) == 1


class TestSync:
    """sync は Hub とプロジェクトの差分を、選んだ向きに反映する。"""

    @pytest.fixture
    def initialized(self, configured: Path, run: Run) -> Path:
        """セット full を有効にしたプロジェクト。"""
        run("init", "--env-set", "full")
        return configured

    def test_requires_active_set(self, configured: Path, run: Run) -> None:
        """有効なセットが無ければ init を促す。"""
        result = run("sync")

        assert "No active environment sets" in result.output

    def test_auto_local_delivers_hub_files(
        self, hub: Path, initialized: Path, run: Run
    ) -> None:
        """--auto-sync local は Hub のファイルをプロジェクトへ届ける。"""
        result = run("sync", "--auto-sync", "local")

        assert result.exit_code == 0
        for relative in (
            "README.md",
            "docs/a.md",
            "CLAUDE.md",
            ".vscode/settings.json",
        ):
            delivered = (initialized / relative).read_text()
            assert delivered == HUB_FILES[f"full/{relative}"]
        (entry,) = tracked_projects(hub).values()
        assert entry["last_synced"]

    def test_dry_run_writes_nothing(self, initialized: Path, run: Run) -> None:
        """--dry-run は同期する件数を出すだけで、ファイルを作らない。"""
        result = run("sync", "--dry-run", "--auto-sync", "local")

        assert "This was a dry run" in result.output
        assert not (initialized / "README.md").exists()
        assert not (initialized / "docs").exists()

    def test_second_run_is_in_sync(self, initialized: Path, run: Run) -> None:
        """同期済みなら、差分なしと報告する。"""
        run("sync", "--auto-sync", "local")

        result = run("sync", "--auto-sync", "local")

        assert "All files for docs are in sync" in result.output
        assert "All files for editor are in sync" in result.output

    def test_auto_remote_updates_hub_and_keeps_backup(
        self, hub: Path, initialized: Path, run: Run
    ) -> None:
        """--auto-sync remote は Hub を上書きし、元の内容をバックアップに残す。"""
        run("sync", "--auto-sync", "local")
        (initialized / "README.md").write_text("# Edited in project\n")

        run("sync", "--auto-sync", "remote")

        hub_readme = hub / "full" / "README.md"
        assert hub_readme.read_text() == "# Edited in project\n"
        (backup,) = backups_of(hub_readme)
        assert backup.read_text() == "# Full\n"

    def test_one_run_shares_one_backup_version(
        self, hub: Path, initialized: Path, run: Run
    ) -> None:
        """1 回の sync で作るバックアップは、同じバージョンになる。"""
        run("sync", "--auto-sync", "local")
        (hub / "full" / "README.md").write_text("# Full v2\n")
        (hub / "full" / "docs" / "a.md").write_text("doc a v2\n")

        run("sync", "--auto-sync", "local")

        (readme_backup,) = backups_of(initialized / "README.md")
        (doc_backup,) = backups_of(initialized / "docs" / "a.md")
        assert readme_backup.suffix == doc_backup.suffix

    @pytest.mark.parametrize(
        ("key", "hub_content", "project_content"),
        [
            ("p", "hub version\n", "hub version\n"),
            ("h", "project version\n", "project version\n"),
            ("s", "hub version\n", "project version\n"),
            ("", "hub version\n", "project version\n"),
        ],
    )
    def test_prompt_chooses_direction(
        self,
        hub: Path,
        initialized: Path,
        run: Run,
        key: str,
        hub_content: str,
        project_content: str,
    ) -> None:
        """対話では p が Hub から、h がプロジェクトから反映し、既定はスキップ。"""
        run("sync", "--auto-sync", "local")
        (hub / "full" / "README.md").write_text("hub version\n")
        (initialized / "README.md").write_text("project version\n")

        run("sync", "--tool", "docs", input=f"{key}\n")

        assert (hub / "full" / "README.md").read_text() == hub_content
        assert (initialized / "README.md").read_text() == project_content

    def test_init_only_file_is_not_overwritten(
        self, hub: Path, initialized: Path, run: Run
    ) -> None:
        """init_only のファイルは、プロジェクトに既にあれば同期しない。"""
        (initialized / "CLAUDE.md").write_text("project instructions\n")

        result = run("sync", "--auto-sync", "local")

        assert "Skipping init_only file (already exists): CLAUDE.md" in result.output
        assert (initialized / "CLAUDE.md").read_text() == "project instructions\n"

    def test_all_includes_existing_init_only_files(
        self, initialized: Path, run: Run
    ) -> None:
        """--all を付けると、既にある init_only のファイルも同期する。"""
        (initialized / "CLAUDE.md").write_text("project instructions\n")

        run("sync", "--all", "--auto-sync", "local")

        assert (initialized / "CLAUDE.md").read_text() == "hub instructions\n"

    def test_tool_option_limits_sync(self, initialized: Path, run: Run) -> None:
        """--tool は指定したツールのファイルだけを同期する。"""
        run("sync", "--tool", "editor", "--auto-sync", "local")

        assert (initialized / ".vscode" / "settings.json").exists()
        assert not (initialized / "README.md").exists()

    def test_unknown_tool_is_reported(self, initialized: Path, run: Run) -> None:
        """セットに無いツール名は、使えるツール名とともに報告する。"""
        result = run("sync", "--tool", "nope", "--auto-sync", "local")

        assert "Tool 'nope' not found in environment set 'full'" in result.output
        assert "Available tools: docs, editor" in result.output

    def test_file_option_syncs_single_file(self, initialized: Path, run: Run) -> None:
        """--file は名前の一致する 1 件だけを同期する。"""
        run("sync", "--file", "settings.json", "--auto-sync", "local")

        assert (initialized / ".vscode" / "settings.json").exists()
        assert not (initialized / "README.md").exists()

    def test_file_option_refuses_ambiguous_name(
        self, initialized: Path, run: Run
    ) -> None:
        """--file が複数のファイルに一致したら、どれも同期しない。"""
        result = run("sync", "--file", "README.md", "--auto-sync", "local")

        assert "Multiple matches found for 'README.md'" in result.output
        assert not (initialized / "README.md").exists()

    def test_inactive_set_needs_confirmation(self, initialized: Path, run: Run) -> None:
        """有効でないセットは、確認に yes と答えたときだけ同期する。"""
        declined = run("sync", "--env-set", "mini", "--auto-sync", "local", input="n\n")
        assert not (initialized / "docs" / "only_mini.md").exists()

        run("sync", "--env-set", "mini", "--auto-sync", "local", input="y\n")

        assert "is not active for this project" in declined.output
        assert (initialized / "docs" / "only_mini.md").read_text() == "only mini\n"

    def test_sets_sync_in_added_order(self, initialized: Path, run: Run) -> None:
        """複数のセットは追加した順に同期し、後のセットが同じファイルを上書きする。"""
        run("add", "--env-set", "mini")

        result = run("sync", "--auto-sync", "local")

        assert result.output.index("Environment Set: full") < result.output.index(
            "Environment Set: mini"
        )
        assert (initialized / "README.md").read_text() == "# Mini\n"


class TestCompare:
    """compare は Hub の中で 2 つの環境セットを比べる。"""

    @pytest.fixture
    def in_hub(self, hub: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """Hub をカレントディレクトリにする。"""
        monkeypatch.chdir(hub)
        return hub

    def test_reports_status_per_file(self, in_hub: Path, run: Run) -> None:
        """共通ツールのファイルごとに、同一・差分あり・片側のみを出す。"""
        result = run("compare", "full", "mini")

        summary = result.output.split("Comparison: full vs mini")[1]
        rows = {
            cells[1]: cells[2]
            for cells in (
                [cell.strip() for cell in line.split("│")]
                for line in summary.splitlines()
                if line.startswith("│")
            )
        }
        assert rows == {
            "CLAUDE.md": "Only in full",
            "README.md": "Different",
            "docs/a.md": "Identical",
            "docs/only_mini.md": "Only in mini",
        }
        assert "Found 3 difference(s)" in result.output

    def test_file_pattern_filters_pairs(self, in_hub: Path, run: Run) -> None:
        """--file はパターンに一致するファイルだけを比べる。"""
        result = run("compare", "full", "mini", "--file", "docs/*")

        assert "docs/only_mini.md" in result.output
        assert "README.md" not in result.output

    def test_unknown_set_is_reported(self, in_hub: Path, run: Run) -> None:
        """Hub に無いセット名は、使えるセット名とともに報告する。"""
        result = run("compare", "full", "nope")

        assert "Environment set 'nope' not found" in result.output
        assert "Available sets: full, mini" in result.output

    def test_same_set_is_refused(self, in_hub: Path, run: Run) -> None:
        """同じセット同士は比べない。"""
        result = run("compare", "full", "full")

        assert "Cannot compare an environment set with itself" in result.output

    def test_tool_missing_from_a_set_is_an_error(self, in_hub: Path, run: Run) -> None:
        """--tool がどちらかのセットに無ければエラーにする。"""
        result = run("compare", "full", "mini", "--tool", "editor")

        assert "Error: Tool 'editor' not found in environment set 'mini'" in (
            result.output
        )

    def test_merge_copies_in_chosen_direction(self, in_hub: Path, run: Run) -> None:
        """--merge は、選んだ向きにファイルをコピーする。"""
        run("compare", "full", "mini", "--merge", "--file", "README.md", input="1\n")
        run(
            "compare",
            "full",
            "mini",
            "--merge",
            "--file",
            "docs/only_mini.md",
            input="1\n",
        )

        assert (in_hub / "mini" / "README.md").read_text() == "# Full\n"
        assert (in_hub / "full" / "docs" / "only_mini.md").read_text() == "only mini\n"

    def test_merge_skips_by_default(self, in_hub: Path, run: Run) -> None:
        """--merge の既定の選択はスキップ。"""
        result = run("compare", "full", "mini", "--merge", input="\n\n\n")

        assert "No files were merged" in result.output
        assert (in_hub / "mini" / "README.md").read_text() == "# Mini\n"

    def test_merge_dry_run_writes_nothing(self, in_hub: Path, run: Run) -> None:
        """--merge --dry-run は、コピーする内容を出すだけで書き込まない。"""
        result = run(
            "compare", "full", "mini", "--merge", "--dry-run", input="1\n1\n1\n"
        )

        assert "DRY RUN: 3 file(s) would be merged" in result.output
        assert (in_hub / "mini" / "README.md").read_text() == "# Mini\n"
        assert not (in_hub / "mini" / "CLAUDE.md").exists()

    def test_works_from_hub_subdirectory(
        self, in_hub: Path, run: Run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Hub のサブディレクトリからでも、上位の config.yaml を見つける。"""
        monkeypatch.chdir(in_hub / "full" / "docs")

        result = run("compare", "full", "mini")

        assert "Found 3 difference(s)" in result.output
