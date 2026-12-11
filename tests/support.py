"""テストで共有する補助関数とサンプルデータ。"""

from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from click.testing import Result

from dotconfig_hub.hub_config import HubConfig, Tool

ENV_SET = "test_set"
TOOL = "tool"

# フィクスチャ ``hub`` が作る Hub の config.yaml。2 つの環境セットが、ツール
# ``docs`` を共通に持つ。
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

# その Hub のファイル。キーは Hub のルートからの相対パス。
HUB_FILES = {
    "full/README.md": "# Full\n",
    "full/docs/a.md": "doc a\n",
    "full/CLAUDE.md": "hub instructions\n",
    "full/.vscode/settings.json": '{"a": 1}\n',
    "mini/README.md": "# Mini\n",
    "mini/docs/a.md": "doc a\n",
    "mini/docs/only_mini.md": "only mini\n",
}

# フィクスチャ ``run`` の型。``run("sync", "--dry-run", input="y\n")`` のように呼ぶ。
Run = Callable[..., Result]


def single_tool(
    hub_dir: Path,
    files: List[Any],
    project_dir: str = "",
    exclude: Optional[List[str]] = None,
    include_backup_files: bool = False,
) -> Tuple[HubConfig, Tool]:
    """ツールを 1 つだけ持つ Hub の設定と、そのツールを返す。

    Args:
        hub_dir: Hub のルート
        files: ツールの ``files``
        project_dir: ツールの ``project_dir``
        exclude: 最上位の ``exclude``。None なら書かない
        include_backup_files: ツールの ``include_backup_files``

    """
    data: Dict[str, Any] = {
        "environment_sets": {
            ENV_SET: {
                "tools": {
                    TOOL: {
                        "project_dir": project_dir,
                        "files": files,
                        "include_backup_files": include_backup_files,
                    }
                }
            }
        }
    }
    if exclude is not None:
        data["exclude"] = exclude
    hub = HubConfig.from_data(data, hub_dir)
    return hub, hub.tools(ENV_SET)[TOOL]


def write_files(base: Path, files: Dict[str, str]) -> None:
    """相対パスと内容の対応から、``base`` の下にファイルを作る。"""
    for relative, content in files.items():
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def names(paths: Iterable[Path]) -> Set[str]:
    """パスのファイル名の集合。"""
    return {path.name for path in paths}


def tree(base: Path) -> Dict[str, str]:
    """ディレクトリの下にあるすべてのファイルを、相対パスから内容への対応で返す。"""
    return {
        str(path.relative_to(base)): path.read_text()
        for path in sorted(base.rglob("*"))
        if path.is_file()
    }
