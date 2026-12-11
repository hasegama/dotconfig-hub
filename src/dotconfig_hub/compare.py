"""Hub の中で、2 つの環境セットのファイルを比べ、選んだ向きにコピーする。

プロジェクトは関わらない。同じツールの、プロジェクト側での相対パスが同じ
ファイルを、同じファイルとして比べる。
"""

import shutil
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from .diff import DiffViewer, diff_syntax
from .file_mapping import hub_files_by_project_name, tool_hub_dir
from .hub_config import HubConfig
from .paths import safe_join

_STATUS_STYLES = {"Identical": "green", "Different": "red"}


@dataclass(frozen=True)
class FilePair:
    """2 つの環境セットで対応するファイルの組。

    Attributes:
        relative_path: 両方に共通する、プロジェクト側での相対パス
        path_a: 環境セット A のファイル。B にしか無ければ None
        path_b: 環境セット B のファイル。A にしか無ければ None

    """

    relative_path: str
    path_a: Optional[Path]
    path_b: Optional[Path]


class EnvSetComparer:
    """2 つの環境セットを比べ、対話でファイルをコピーする。"""

    def __init__(self, hub: HubConfig, console: Console) -> None:
        """比べる Hub の設定と、出力先のコンソールを受け取る。"""
        self.hub = hub
        self.console = console
        self.diff_viewer = DiffViewer()

    def find_file_pairs(
        self,
        set_a: str,
        set_b: str,
        tool: Optional[str] = None,
        file_pattern: Optional[str] = None,
    ) -> List[FilePair]:
        """2 つの環境セットに共通するツールから、ファイルの組を集める。

        片方の環境セットにしか無いファイルも含める。

        Args:
            set_a: 1 つめの環境セットの名前
            set_b: 2 つめの環境セットの名前
            tool: 指定すると、そのツールだけを比べる
            file_pattern: 指定すると、相対パスが一致するファイルだけを比べる。
                ワイルドカードを使える

        Raises:
            ValueError: ``tool`` がどちらかの環境セットに無いとき

        """
        tools_a = self.hub.tools(set_a)
        tools_b = self.hub.tools(set_b)

        if tool:
            for set_name, tools in ((set_a, tools_a), (set_b, tools_b)):
                if tool not in tools:
                    msg = f"Tool '{tool}' not found in environment set '{set_name}'"
                    raise ValueError(msg)
            common_tools = [tool]
        else:
            common_tools = sorted(set(tools_a) & set(tools_b))

        pairs: List[FilePair] = []
        for tool_name in common_tools:
            files_a = hub_files_by_project_name(self.hub, tools_a[tool_name])
            files_b = hub_files_by_project_name(self.hub, tools_b[tool_name])
            for relative_path in sorted(set(files_a) | set(files_b)):
                if file_pattern and not fnmatch(relative_path, file_pattern):
                    continue
                pairs.append(
                    FilePair(
                        relative_path=relative_path,
                        path_a=files_a.get(relative_path),
                        path_b=files_b.get(relative_path),
                    )
                )
        return pairs

    def compare(
        self,
        set_a: str,
        set_b: str,
        tool: Optional[str] = None,
        file_pattern: Optional[str] = None,
    ) -> int:
        """2 つの環境セットの差分と、ファイルごとの状態の表を表示する。

        Returns:
            差のあるファイルの数

        """
        pairs = self.find_file_pairs(set_a, set_b, tool, file_pattern)
        if not pairs:
            self.console.print("[yellow]No common files found to compare[/yellow]")
            return 0

        rows = []
        for pair in pairs:
            status = self._status(pair, set_a, set_b)
            rows.append((pair.relative_path, status))
            if status == "Different":
                self._display_pair_diff(pair, set_a, set_b)

        table = Table(title=f"\nComparison: {set_a} vs {set_b}")
        table.add_column("File", style="cyan")
        table.add_column("Status")
        for relative_path, status in rows:
            style = _STATUS_STYLES.get(status, "yellow")
            table.add_row(relative_path, f"[{style}]{status}[/{style}]")
        self.console.print(table)

        return sum(1 for _path, status in rows if status != "Identical")

    def merge(
        self,
        set_a: str,
        set_b: str,
        tool: Optional[str] = None,
        file_pattern: Optional[str] = None,
        dry_run: bool = False,
    ) -> int:
        """差のあるファイルごとに、コピーする向きを対話で選ばせる。

        Args:
            set_a: 1 つめの環境セットの名前
            set_b: 2 つめの環境セットの名前
            tool: 指定すると、そのツールだけを扱う
            file_pattern: 指定すると、相対パスが一致するファイルだけを扱う
            dry_run: True ならファイルを書き換えない

        Returns:
            コピーした、または dry_run でコピーするはずだったファイルの数

        """
        pairs = self.find_file_pairs(set_a, set_b, tool, file_pattern)
        if not pairs:
            self.console.print("[yellow]No common files found to merge[/yellow]")
            return 0

        merged_count = 0
        for pair in pairs:
            status = self._status(pair, set_a, set_b)
            if status == "Identical":
                continue
            if status == "Different":
                self._display_pair_diff(pair, set_a, set_b)
            else:
                only_set = set_a if pair.path_b is None else set_b
                self.console.print(
                    f"\n[bold]{pair.relative_path}[/bold]: "
                    f"Only in [cyan]{only_set}[/cyan]"
                )
            merged_count += self._prompt_merge(pair, set_a, set_b, dry_run)

        if dry_run and merged_count > 0:
            self.console.print(
                f"\n[yellow]DRY RUN: {merged_count} file(s) would be merged[/yellow]"
            )
        elif merged_count > 0:
            self.console.print(f"\n[green]Merged {merged_count} file(s)[/green]")
        else:
            self.console.print("\n[dim]No files were merged[/dim]")
        return merged_count

    def _status(self, pair: FilePair, set_a: str, set_b: str) -> str:
        """組の状態を、表に出す文言で返す。"""
        if pair.path_a is None:
            return f"Only in {set_b}"
        if pair.path_b is None:
            return f"Only in {set_a}"
        if self.diff_viewer.compare_files(pair.path_a, pair.path_b):
            return "Different"
        return "Identical"

    def _display_pair_diff(self, pair: FilePair, set_a: str, set_b: str) -> None:
        """両方の環境セットにあるファイルの差分を表示する。"""
        self.console.print(f"\n[bold blue]--- {pair.relative_path} ---[/bold blue]")
        self.console.print(f"  [green]{set_a}[/green]: {pair.path_a}")
        self.console.print(f"  [yellow]{set_b}[/yellow]: {pair.path_b}")

        diff_lines = self.diff_viewer.get_diff_lines(pair.path_a, pair.path_b)
        if diff_lines:
            self.console.print(
                Panel(diff_syntax(diff_lines), title="Differences", border_style="blue")
            )

    def _prompt_merge(
        self, pair: FilePair, set_a: str, set_b: str, dry_run: bool
    ) -> bool:
        """コピーする向きを選ばせて、コピーする。スキップなら False を返す。

        ファイルが無い側からコピーする選択肢は出さない。
        """
        options: List[Tuple[str, Optional[Callable[[], None]]]] = []
        if pair.path_a is not None:
            options.append(
                (
                    f"[green]{set_a}[/green] -> [yellow]{set_b}[/yellow]",
                    lambda: self._copy_file(
                        pair.path_a, pair.path_b, pair, set_a, set_b, dry_run
                    ),
                )
            )
        if pair.path_b is not None:
            options.append(
                (
                    f"[yellow]{set_b}[/yellow] -> [green]{set_a}[/green]",
                    lambda: self._copy_file(
                        pair.path_b, pair.path_a, pair, set_b, set_a, dry_run
                    ),
                )
            )
        options.append(("Skip", None))

        self.console.print("\n  Merge options:")
        for number, (label, _copy) in enumerate(options, 1):
            self.console.print(f"    {number}. {label}")

        choice = Prompt.ask(
            "  Select",
            choices=[str(number) for number in range(1, len(options) + 1)],
            default=str(len(options)),
        )
        copy = options[int(choice) - 1][1]
        if copy is None:
            return False
        copy()
        return True

    def _copy_file(
        self,
        source: Path,
        target: Optional[Path],
        pair: FilePair,
        source_set: str,
        target_set: str,
        dry_run: bool,
    ) -> None:
        """ファイルを、もう一方の環境セットへコピーする。

        ``target`` が None なら、コピー先の環境セットにそのファイルはまだ無い。
        置く場所をコピー先の環境セットの設定から決める。
        """
        if target is None:
            target = self._new_file_path(pair.relative_path, target_set)

        if dry_run:
            self.console.print(f"  [yellow]Would copy:[/yellow] {source} -> {target}")
            return

        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        self.console.print(
            f"  [green]Copied:[/green] {source.name} ({source_set} -> {target_set})"
        )

    def _new_file_path(self, relative_path: str, target_set: str) -> Path:
        """環境セットにまだ無いファイルを置く、Hub 側のパスを決める。

        環境セットの最初のツールのディレクトリに置く。そのツールに、
        ``relative_path`` を ``target`` とする改名の項目があれば、Hub 側の名前は
        その ``source`` にする。
        """
        # 組が 1 つでもあれば、どちらの環境セットにもツールが 1 つ以上ある
        tool = next(iter(self.hub.tools(target_set).values()))
        hub_name = next(
            (entry.source for entry in tool.entries if entry.target == relative_path),
            relative_path,
        )
        return safe_join(tool_hub_dir(self.hub, tool), hub_name, "source")
