"""テストで共有する補助関数。"""

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from dotconfig_hub.hub_config import HubConfig, Tool

ENV_SET = "test_set"
TOOL = "tool"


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
