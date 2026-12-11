"""2 つのファイルを比べ、差分を表示する。"""

import difflib
from pathlib import Path
from typing import List

from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax

_LEXERS = {"yml": "yaml", "yaml": "yaml", "md": "markdown", "py": "python"}


class DiffViewer:
    """Hub 側とプロジェクト側のファイルを比べて表示する。

    どのメソッドも、``source_path`` が Hub 側、``target_path`` がプロジェクト側。
    """

    def __init__(self) -> None:
        """出力先のコンソールを用意する。"""
        self.console = Console()

    def compare_files(self, source_path: Path, target_path: Path) -> bool:
        """2 つのファイルに差があれば True を返す。

        片側にしか無いときは差がある。どちらかがディレクトリなら差が無いとして扱う。
        """
        if source_path.is_dir() or target_path.is_dir():
            return False
        if not target_path.exists() or not source_path.exists():
            return True
        return _read_text(source_path) != _read_text(target_path)

    def get_diff_lines(self, source_path: Path, target_path: Path) -> List[str]:
        """プロジェクト側から Hub 側への unified diff の行を返す。"""
        if source_path.is_dir() or target_path.is_dir():
            return []
        return _unified_diff(
            source_path,
            target_path,
            fromfile=f"Project: {target_path}",
            tofile=f"Hub: {source_path}",
        )

    def display_diff(
        self,
        source_path: Path,
        target_path: Path,
        show_full: bool = False,
        show_context: bool = False,
    ) -> None:
        """2 つのファイルの差分を表示する。

        Args:
            source_path: Hub 側のファイル
            target_path: プロジェクト側のファイル
            show_full: True なら、両方のファイルの全文を左右に並べる
            show_context: True なら、変更の前後 1 行だけを付けた差分にする

        """
        self.console.print("\n[bold blue]Comparing files:[/bold blue]")
        self.console.print(f"Hub: [green]{source_path}[/green]")
        self.console.print(f"Project: [yellow]{target_path}[/yellow]")

        if not target_path.exists():
            self.console.print("\n[red]Target file does not exist[/red]")
            if source_path.exists() and show_full:
                self.console.print(
                    _file_panel(
                        source_path,
                        "Source (will be created)",
                        "blue",
                        _lexer(source_path),
                    )
                )
            return

        if not source_path.exists():
            self.console.print("\n[red]Source file does not exist[/red]")
            return

        if show_full:
            # 色分けは両側とも Hub 側の拡張子で決める
            lexer = _lexer(source_path)
            self.console.print("\n[bold]Side-by-side comparison:[/bold]")
            self.console.print(
                Columns(
                    [
                        _file_panel(source_path, "Hub", "green", lexer),
                        _file_panel(target_path, "Project", "yellow", lexer),
                    ],
                    equal=True,
                    expand=True,
                )
            )
        elif show_context:
            self._display_diff_panel(
                _unified_diff(
                    source_path,
                    target_path,
                    fromfile=f"Project: {target_path.name}",
                    tofile=f"Hub: {source_path.name}",
                    context_lines=1,
                ),
                heading="Changes only (with minimal context):",
                title="Context Diff",
                border_style="yellow",
            )
        else:
            self._display_diff_panel(
                self.get_diff_lines(source_path, target_path),
                heading="Differences:",
                title="Unified Diff",
                border_style="blue",
            )

    def _display_diff_panel(
        self, diff_lines: List[str], heading: str, title: str, border_style: str
    ) -> None:
        """差分の行を枠に入れて表示する。差分が無ければその旨を表示する。"""
        if not diff_lines:
            self.console.print("\n[green]Files are identical[/green]")
            return
        self.console.print(f"\n[bold]{heading}[/bold]")
        self.console.print(
            Panel(diff_syntax(diff_lines), title=title, border_style=border_style)
        )

    def display_summary(self, project_paths: List[Path]) -> None:
        """差分のあるファイルの一覧を表示する。

        Args:
            project_paths: 差分のあるファイルの、プロジェクト側のパス

        """
        self.console.print(
            f"\n[bold]Found {len(project_paths)} file(s) with differences:[/bold]"
        )
        for path in project_paths:
            status = (
                "[red]Different[/red]" if path.exists() else "[yellow]Missing[/yellow]"
            )
            self.console.print(f"  • {path.name}: {status}")


def diff_syntax(diff_lines: List[str]) -> Syntax:
    """差分の行を色付きで表示するオブジェクトにする。

    行番号は付けない。付けると差分のテキストの中での行番号になり、ファイルの
    行番号と食い違う。ファイルの中の位置は ``@@ -X,Y +A,B @@`` の行が示す。
    """
    return Syntax("\n".join(diff_lines), "diff", theme="monokai", line_numbers=False)


def _unified_diff(
    source_path: Path,
    target_path: Path,
    fromfile: str,
    tofile: str,
    context_lines: int = 3,
) -> List[str]:
    """``target_path`` から ``source_path`` への unified diff の行を返す。"""
    return list(
        difflib.unified_diff(
            _read_lines(target_path),
            _read_lines(source_path),
            fromfile=fromfile,
            tofile=tofile,
            n=context_lines,
            lineterm="",
        )
    )


def _lexer(path: Path) -> str:
    """拡張子から、色分けに使う Pygments の lexer 名を決める。"""
    return _LEXERS.get(path.suffix.lstrip("."), "text")


def _file_panel(path: Path, title: str, border_style: str, lexer: str) -> Panel:
    """ファイルの全文を、行番号付きで枠に入れる。"""
    syntax = Syntax(_read_text(path), lexer, theme="monokai", line_numbers=True)
    return Panel(syntax, title=title, border_style=border_style)


def _read_text(path: Path) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _read_lines(path: Path) -> List[str]:
    """ファイルの行を返す。ファイルが無ければ空。"""
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return f.readlines()
