"""Hub とプロジェクトの間でファイルを同期する。"""

import shutil
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Confirm, Prompt

from .backup import BACKUP_TIMESTAMP_FORMAT, make_backup_path
from .diff import DiffViewer
from .file_mapping import file_mapping
from .hub_config import HubConfig, Tool


class SyncAction(Enum):
    """差分のあるファイル 1 件に対して選べる操作。

    ``TO_PROJECT`` と ``TO_HUB`` の値は ``--auto-sync`` に渡す文字列。
    """

    TO_PROJECT = "local"
    TO_HUB = "remote"
    DELETE_PROJECT = "delete_project"
    DELETE_HUB = "delete_hub"
    SKIP = "skip"


@dataclass(frozen=True)
class _Operation:
    """1 つのファイルに 1 つの操作を当てはめたもの。"""

    dry_run_message: str
    done_message: str
    apply: Callable[[], bool]


class FileSyncer:
    """Hub とプロジェクトの差分を調べ、選んだ向きに反映する。"""

    def __init__(self, hub: HubConfig, include_init_only: bool = False) -> None:
        """同期の設定を受け取る。

        Args:
            hub: Hub の設定
            include_init_only: init_only のファイルを、プロジェクトに既にあっても
                同期の対象にするか

        """
        self.hub = hub
        self.include_init_only = include_init_only
        self.console = Console()
        self.diff_viewer = DiffViewer()
        self._session_timestamp: Optional[str] = None

    def sync_environment_set(
        self,
        env_set_name: str,
        project_dir: Path,
        auto_sync: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, int]:
        """環境セットのすべてのツールを同期する。

        Returns:
            ``<環境セット>/<ツール>`` から、同期した件数への対応

        """
        env_set = self.hub.environment_sets.get(env_set_name)
        if env_set is None:
            self.console.print(
                f"[yellow]Environment set '{env_set_name}' not found[/yellow]"
            )
            return {}

        self.console.print(
            f"\n[bold magenta]Environment Set: {env_set_name}[/bold magenta]"
        )
        if env_set.description:
            self.console.print(f"[dim]{env_set.description}[/dim]")

        results = {}
        for tool in env_set.tools.values():
            self.console.print(f"\n[bold blue]Syncing {tool.name}...[/bold blue]")
            results[f"{env_set_name}/{tool.name}"] = self.sync_tool(
                tool, env_set_name, project_dir, auto_sync, dry_run
            )
        return results

    def sync_tool(
        self,
        tool: Tool,
        env_set_name: str,
        project_dir: Path,
        auto_sync: Optional[str] = None,
        dry_run: bool = False,
    ) -> int:
        """1 つのツールのファイルを同期し、同期した件数を返す。

        Args:
            tool: 同期するツール
            env_set_name: ツールが属する環境セットの名前。表示に使う
            project_dir: プロジェクトのディレクトリ
            auto_sync: ``local`` か ``remote`` を渡すと、その向きで対話なしに同期する
            dry_run: True ならファイルを書き換えない

        """
        mapping = file_mapping(self.hub, tool, project_dir)
        if not self.include_init_only:
            mapping = self._without_delivered_init_only(mapping, tool.init_only_sources)

        if not mapping:
            self.console.print(
                f"[yellow]No files configured for tool: {tool.name}[/yellow]"
            )
            self.console.print(f"[dim]Environment set: {env_set_name}[/dim]")
            return 0

        differing = self._find_differences(mapping)
        if not differing:
            self.console.print(f"[green]All files for {tool.name} are in sync[/green]")
            return 0

        self.diff_viewer.display_summary([project for _hub, project in differing])

        synced = 0
        for hub_path, project_path in differing:
            synced += self._sync_pair(hub_path, project_path, auto_sync, dry_run)
        return synced

    def sync_file(
        self,
        file_name: str,
        project_dir: Path,
        auto_sync: Optional[str] = None,
        dry_run: bool = False,
        env_set_name: Optional[str] = None,
    ) -> int:
        """名前で指定したファイル 1 件だけを同期する。

        ``env_set_name`` が None なら、Hub のすべての環境セットから探す。

        Returns:
            同期した件数。0 か 1

        """
        if env_set_name:
            tools = list(self.hub.tools(env_set_name).values())
        else:
            tools = [
                tool
                for env_set in self.hub.environment_sets.values()
                for tool in env_set.tools.values()
            ]

        mapping: Dict[Path, Path] = {}
        init_only_sources: Set[str] = set()
        for tool in tools:
            mapping.update(file_mapping(self.hub, tool, project_dir))
            init_only_sources |= tool.init_only_sources
        if not self.include_init_only:
            mapping = self._without_delivered_init_only(mapping, init_only_sources)

        matches = [
            (hub_path, project_path)
            for hub_path, project_path in mapping.items()
            if project_path.name == file_name or str(project_path).endswith(file_name)
        ]

        if not matches:
            self.console.print(
                f"[yellow]File '{file_name}' not found in any configured tools[/yellow]"
            )
            return 0

        if len(matches) > 1:
            self.console.print(
                f"[yellow]Multiple matches found for '{file_name}':[/yellow]"
            )
            for _hub_path, project_path in matches:
                self.console.print(f"  • {project_path}")
            self.console.print(
                "[yellow]Please be more specific or use --tool option[/yellow]"
            )
            return 0

        ((hub_path, project_path),) = matches
        if not self.diff_viewer.compare_files(hub_path, project_path):
            self.console.print(f"[green]File '{file_name}' is already in sync[/green]")
            return 0

        self.console.print(f"[bold]Syncing file: {file_name}[/bold]")
        return int(self._sync_pair(hub_path, project_path, auto_sync, dry_run))

    def _without_delivered_init_only(
        self, mapping: Dict[Path, Path], init_only_sources: Set[str]
    ) -> Dict[Path, Path]:
        """Init_only のファイルのうち、プロジェクトに既にあるものを対応から外す。

        Hub 側のパスが init_only の項目の ``source`` で終わるファイルを、init_only
        として扱う。
        """
        remaining: Dict[Path, Path] = {}
        for hub_path, project_path in mapping.items():
            is_init_only = any(
                str(hub_path).endswith(source) for source in init_only_sources
            )
            if is_init_only and project_path.exists():
                self.console.print(
                    f"[dim]Skipping init_only file (already exists): "
                    f"{project_path.name}[/dim]"
                )
                continue
            remaining[hub_path] = project_path
        return remaining

    def _find_differences(self, mapping: Dict[Path, Path]) -> List[Tuple[Path, Path]]:
        """内容が違うか、片側にしか無いファイルの組を返す。"""
        differing = []
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=self.console,
        ) as progress:
            task = progress.add_task("Checking files...", total=len(mapping))
            for hub_path, project_path in mapping.items():
                if self.diff_viewer.compare_files(hub_path, project_path):
                    differing.append((hub_path, project_path))
                progress.advance(task)
        return differing

    def _sync_pair(
        self,
        hub_path: Path,
        project_path: Path,
        auto_sync: Optional[str],
        dry_run: bool,
    ) -> bool:
        """1 組のファイルを同期する。スキップしたら False を返す。"""
        self.console.print(f"\n[bold]File: {project_path.name}[/bold]")
        self.diff_viewer.display_diff(hub_path, project_path)

        if auto_sync:
            action = SyncAction(auto_sync)
        else:
            action = self._prompt_action(hub_path, project_path)

        if action is SyncAction.SKIP:
            self.console.print("[yellow]Skipping file[/yellow]")
            return False

        operation = self._operation(action, hub_path, project_path)
        if dry_run:
            self.console.print(operation.dry_run_message)
            return True
        applied = operation.apply()
        if applied:
            self.console.print(operation.done_message)
        return applied

    def _operation(
        self, action: SyncAction, hub_path: Path, project_path: Path
    ) -> _Operation:
        """操作ごとの、表示する文言と実行する処理。"""
        synced = f"[green]✓ Synced {project_path.name}[/green]"
        if action is SyncAction.TO_PROJECT:
            return _Operation(
                dry_run_message="[cyan]Would sync (dry run): Hub → Project[/cyan]",
                done_message=synced,
                apply=lambda: self._copy_file(hub_path, project_path),
            )
        if action is SyncAction.TO_HUB:
            return _Operation(
                dry_run_message="[cyan]Would sync (dry run): Project → Hub[/cyan]",
                done_message=synced,
                apply=lambda: self._copy_file(project_path, hub_path),
            )
        if action is SyncAction.DELETE_PROJECT:
            return _Operation(
                dry_run_message=(
                    f"[cyan]Would delete (dry run): Project-side "
                    f"{project_path} (with backup)[/cyan]"
                ),
                done_message=(
                    f"[green]✓ Deleted Project-side {project_path.name} "
                    f"(backup retained)[/green]"
                ),
                apply=lambda: self._delete_with_backup(project_path, side="Project"),
            )
        return _Operation(
            dry_run_message=(
                f"[cyan]Would delete (dry run): Hub-side "
                f"{hub_path} (with backup)[/cyan]"
            ),
            done_message=(
                f"[green]✓ Deleted Hub-side {hub_path.name} "
                f"(backup retained)[/green]"
            ),
            apply=lambda: self._delete_with_backup(hub_path, side="Hub"),
        )

    def _prompt_action(self, hub_path: Path, project_path: Path) -> SyncAction:
        """操作を対話で選ばせる。"""
        choices = {
            "p": ("Update [P]roject (Hub → Project)", SyncAction.TO_PROJECT),
            "h": ("Update [H]ub (Project → Hub)", SyncAction.TO_HUB),
            "s": ("[S]kip this file", SyncAction.SKIP),
            "d": ("[D]isplay full diff", None),
            "c": ("[C]hanges only (context diff)", None),
        }

        # 片側にしか無いファイルでは、残っている側を「更新」する操作が、その
        # ファイルの削除になる。キーは増やさず、同じ p / h に割り当てる。
        hub_missing = not hub_path.exists()
        project_missing = not project_path.exists()
        if project_missing and not hub_missing:
            choices["h"] = (
                "Update [H]ub (Project → Hub): delete Hub-side file (with backup)",
                SyncAction.DELETE_HUB,
            )
        elif hub_missing and not project_missing:
            choices["p"] = (
                "Update [P]roject (Hub → Project): "
                "delete Project-side file (with backup)",
                SyncAction.DELETE_PROJECT,
            )

        while True:
            # 差分が長いと、差分の前に出したパスは画面の外へ流れている。選択の
            # 直前にもう一度パスを出す。片側が無いときは差分が無く、直前の
            # 「... does not exist」が両方のパスを示しているので出さない。
            if not hub_missing and not project_missing:
                self.console.print(
                    "\n[bold blue]Select sync direction for:[/bold blue]"
                )
                self.console.print(f"Hub: [green]{hub_path}[/green]")
                self.console.print(f"Project: [yellow]{project_path}[/yellow]")
            self.console.print("[bold cyan]Choose action:[/bold cyan]")
            for description, _action in choices.values():
                self.console.print(f"  {description}")

            choice = Prompt.ask(
                f"Select [{'/'.join(choices)}]",
                choices=list(choices),
                default="s",
            ).lower()

            if choice == "d":
                self.diff_viewer.display_diff(hub_path, project_path, show_full=True)
            elif choice == "c":
                self.diff_viewer.display_diff(hub_path, project_path, show_context=True)
            else:
                return choices[choice][1]

    def _backup_timestamp(self) -> str:
        """この同期で作るバックアップに付けるタイムスタンプ。

        最初のバックアップを作るときに決め、同じ同期の間は同じ値を使う。
        1 回の同期のバックアップが 1 つのバージョンになり、rollback でまとめて
        戻せる。
        """
        if self._session_timestamp is None:
            self._session_timestamp = datetime.now().strftime(BACKUP_TIMESTAMP_FORMAT)
        return self._session_timestamp

    def _delete_with_backup(self, path: Path, side: str) -> bool:
        """確認のうえ、ファイルをバックアップ名へ改名する。

        ファイルは消さずに ``<名前>.bak.<タイムスタンプ>`` として残すので、
        rollback で戻せる。

        Args:
            path: 削除するファイル
            side: 確認と表示に使う ``Hub`` か ``Project``

        Returns:
            改名したら True。ファイルが無いか、確認を断られたら False

        """
        if not path.exists():
            self.console.print(
                f"[yellow]⚠ Skipped: file does not exist: {path}[/yellow]"
            )
            return False

        if not Confirm.ask(f"Delete the {side}-side file? ({path})", default=False):
            self.console.print("[yellow]Deletion cancelled[/yellow]")
            return False

        backup_path = make_backup_path(path, self._backup_timestamp())
        path.rename(backup_path)
        self.console.print(f"[dim]Renamed {path.name} → {backup_path.name}[/dim]")
        return True

    def _copy_file(self, src: Path, dst: Path) -> bool:
        """``src`` を ``dst`` へコピーする。``dst`` があればバックアップを残す。

        Returns:
            コピーしたら True。``src`` が無ければ False

        """
        if not src.exists():
            self.console.print(
                f"[yellow]⚠ Skipped: source file does not exist: {src}[/yellow]"
            )
            return False

        if dst.exists():
            backup_path = make_backup_path(dst, self._backup_timestamp())
            shutil.copy2(dst, backup_path)
            self.console.print(f"[dim]Created backup: {backup_path}[/dim]")

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return True
