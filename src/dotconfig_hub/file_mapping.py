"""ツールの定義から、ディスク上で対象になるファイルを求める。

Hub 側のパスはツールの Hub ディレクトリの内側に、プロジェクト側のパスは
プロジェクトの内側に限る。``..``、絶対パス、シンボリックリンクで外へ出る
パスは、config.yaml に直接書かれていれば UnsafePathError にし、glob が
拾ったものであれば対象から外す。
"""

import glob
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Tuple

from .hub_config import HubConfig, Tool
from .paths import is_within, safe_join

# 名前にこの接尾辞を含むファイルは対象から外す。同期が作るバックアップ
# （``ci.yml.bak.20260325_202320`` など）を、同期の対象として拾わないため。
DEFAULT_EXCLUDE_SUFFIXES: Tuple[str, ...] = (".bak",)

# 対象から外すファイルかを、パスと、相対パスの基準ディレクトリから判定する関数
_Excluded = Callable[[Path, Path], bool]


def tool_hub_dir(hub: HubConfig, tool: Tool) -> Path:
    """ツールのファイルを置く Hub 側のディレクトリ。

    Raises:
        UnsafePathError: ``project_dir`` が Hub の外を指すとき

    """
    return safe_join(hub.base_dir, tool.project_dir, "project_dir")


def hub_files_by_project_name(hub: HubConfig, tool: Tool) -> Dict[str, Path]:
    """ツールの Hub 側のファイルを、プロジェクト側での相対パスをキーにして返す。

    環境セットが違っても、同じキーのファイルは同じファイルとして比べられる。
    ``.bak`` を含む名前のファイルは、``include_backup_files`` に関係なく外す。
    """
    hub_dir = tool_hub_dir(hub, tool)
    excluded = _exclusion(hub, DEFAULT_EXCLUDE_SUFFIXES)
    renames = {entry.source: entry.target for entry in tool.entries if entry.target}

    hub_paths: List[Path] = []
    for entry in tool.entries:
        if entry.is_negation:
            hub_paths = [
                path for path in hub_paths if not _matches(path, entry.source, hub_dir)
            ]
        elif entry.is_glob:
            hub_paths.extend(
                path
                for path in _glob_within(hub_dir, entry.source, "source")
                if not excluded(path, hub_dir)
            )
        else:
            path = safe_join(hub_dir, entry.source, "source")
            if path.exists() and not excluded(path, hub_dir):
                hub_paths.append(path)

    by_name: Dict[str, Path] = {}
    for path in hub_paths:
        relative = str(path.relative_to(hub_dir))
        by_name[renames.get(relative, relative)] = path
    return by_name


def file_mapping(hub: HubConfig, tool: Tool, project_dir: Path) -> Dict[Path, Path]:
    """ツールが同期するファイルの、Hub 側のパスからプロジェクト側のパスへの対応。

    ``files`` の項目を上から順に評価する。片側にしか無いファイルも含める。

    Raises:
        UnsafePathError: config.yaml のパスが Hub やプロジェクトの外を指すとき

    """
    hub_dir = tool_hub_dir(hub, tool)
    excluded = _exclusion(
        hub, () if tool.include_backup_files else DEFAULT_EXCLUDE_SUFFIXES
    )

    mapping: Dict[Path, Path] = {}
    for entry in tool.entries:
        if entry.is_negation:
            for hub_path in [
                hub_path
                for hub_path, project_path in mapping.items()
                if _matches(hub_path, entry.source, hub_dir)
                or _matches(project_path, entry.source, project_dir)
            ]:
                del mapping[hub_path]
        elif entry.is_glob:
            _map_glob(mapping, entry.source, hub_dir, project_dir, excluded)
        else:
            hub_path = safe_join(hub_dir, entry.source, "source")
            project_path = safe_join(project_dir, entry.project_name, "target")
            if excluded(hub_path, hub_dir):
                continue
            # どちらの側にもファイルが無い項目と、ディレクトリを指す項目は対象外
            if hub_path.is_file() or project_path.is_file():
                # 改名の項目は、glob が先に拾った同じプロジェクト側のファイルより
                # 優先する。項目の順序によらず、改名の対応だけを残す
                for stale in [
                    other
                    for other, mapped in mapping.items()
                    if mapped == project_path and other != hub_path
                ]:
                    del mapping[stale]
                mapping[hub_path] = project_path
    return mapping


def _map_glob(
    mapping: Dict[Path, Path],
    pattern: str,
    hub_dir: Path,
    project_dir: Path,
    excluded: _Excluded,
) -> None:
    """Glob に一致するファイルを、両側から ``mapping`` に加える。

    プロジェクト側のパスが既に対応に入っているファイルは加えない。改名の項目が
    作ったプロジェクト側のファイルを、glob が別のファイルとして拾わないため。
    """
    hub_matches = list(_glob_within(hub_dir, pattern, "source"))
    project_matches = list(_glob_within(project_dir, pattern, "target"))
    claimed = set(mapping.values())

    for hub_path in hub_matches:
        if not hub_path.is_file() or excluded(hub_path, hub_dir):
            continue
        project_path = project_dir / hub_path.relative_to(hub_dir)
        if hub_path in mapping or project_path in claimed:
            continue
        if not is_within(project_path, project_dir):
            continue
        mapping[hub_path] = project_path
        claimed.add(project_path)

    for project_path in project_matches:
        if not project_path.is_file() or excluded(project_path, project_dir):
            continue
        hub_path = hub_dir / project_path.relative_to(project_dir)
        if project_path in claimed or hub_path in mapping:
            continue
        if not is_within(hub_path, hub_dir):
            continue
        mapping[hub_path] = project_path
        claimed.add(project_path)


def _glob_within(base: Path, pattern: str, label: str) -> Iterator[Path]:
    """パターンに一致し、解決後も ``base`` の内側にあるパスを、``base`` の下から探す。

    Raises:
        UnsafePathError: パターンそのものが ``base`` の外を指すとき

    """
    for match in _glob(str(safe_join(base, pattern, label))):
        path = Path(match)
        # 一致したパスが、シンボリックリンクを通って外へ出ていることがある
        if is_within(path, base):
            yield path


def _glob(pattern: str) -> List[str]:
    """ドットファイルにも一致する再帰 glob。

    標準の ``glob.glob()`` は ``.`` で始まる名前を既定で飛ばす。Python 3.11 以降は
    ``include_hidden=True`` を渡す。それより前では、パターンの末尾がワイルド
    カードで始まるときに ``.`` を前置したパターンでもう一度探す。
    """
    if sys.version_info >= (3, 11):
        return glob.glob(pattern, recursive=True, include_hidden=True)

    results = set(glob.glob(pattern, recursive=True))
    leaf = Path(pattern).name
    if leaf.startswith(("*", "?")):
        dot_pattern = str(Path(pattern).parent / ("." + leaf))
        results.update(glob.glob(dot_pattern, recursive=True))
    return list(results)


def _exclusion(hub: HubConfig, suffixes: Tuple[str, ...]) -> _Excluded:
    """対象から外すファイルかを判定する関数を作る。

    判定は 2 つ。名前の接尾辞のどれかが ``suffixes`` にあれば外す
    （``ci.yml.bak.20260325_202320`` の接尾辞は ``.yml``、``.bak``、
    ``.20260325_202320``）。除外パターンに一致すれば外す。``/`` を含まない
    パターンはファイル名に、含むパターンは基準ディレクトリからの相対パスに
    一致させる。
    """

    def excluded(path: Path, base: Path) -> bool:
        if any(suffix in suffixes for suffix in path.suffixes):
            return True
        return any(
            (
                _matches(path, pattern, base)
                if "/" in pattern
                else fnmatch(path.name, pattern)
            )
            for pattern in hub.exclude_patterns
        )

    return excluded


def _matches(path: Path, pattern: str, base: Path) -> bool:
    """パスの ``base`` からの相対パスが、パターンに一致するか。``base`` の外なら False。"""
    try:
        relative = str(path.relative_to(base))
    except ValueError:
        return False
    return fnmatch(relative, pattern)
