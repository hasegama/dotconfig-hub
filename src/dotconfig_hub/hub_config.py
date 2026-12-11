"""Hub の config.yaml を、型付きのモデルとして読み込む。

config.yaml の内容はここで一度だけ解釈する。ほかのモジュールは YAML の辞書では
なく、このモジュールの型を受け取る。ディスク上のどのファイルが対象になるかは
file_mapping.py が求める。
"""

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Set, Tuple, Union

import yaml

CONFIG_FILENAME = "config.yaml"

# どの Hub でも同期の対象から外すパターン。config.yaml の最上位の ``exclude``
# に書かれたパターンは、これに追加される。
DEFAULT_EXCLUDE_PATTERNS: Tuple[str, ...] = (".DS_Store",)

# config.yaml を探すとき、カレントディレクトリから数えて調べる階層の数
_DISCOVERY_DEPTH = 5


@dataclass(frozen=True)
class FileEntry:
    """ツールの ``files`` に書かれた 1 項目。

    Attributes:
        source: Hub 側のパスか glob。否定パターンでは ``!`` を除いたパターン
        is_init_only: プロジェクトに無いときだけ届けるファイルか
        target: プロジェクト側で名前を変えるときのパス。変えなければ None
        is_negation: それより前の項目が拾ったファイルを外すパターンか

    """

    source: str
    is_init_only: bool = False
    target: Optional[str] = None
    is_negation: bool = False

    @property
    def is_glob(self) -> bool:
        """``source`` がワイルドカードを含むか。"""
        return "*" in self.source or "?" in self.source

    @property
    def project_name(self) -> str:
        """プロジェクト側でのパス。"""
        return self.target or self.source

    @classmethod
    def parse(cls, entry: Union[str, Mapping[str, Any]]) -> "FileEntry":
        """YAML の 1 項目を解釈する。

        受け付ける書式:
          - ``"path/to/file"`` や ``"dir/*.md"``
          - ``"!pattern"``（否定パターン）
          - ``{source: "file", init_only: true}``
          - ``{source: ".gitignore.hub", target: ".gitignore"}``（改名）
          - ``{source: "!pattern"}``
          - ``{path: "file", init_only: true}``（旧書式）

        Raises:
            ValueError: 改名を glob や否定パターンと組み合わせたとき、または
                辞書に ``source`` も ``path`` も無いとき
            TypeError: 文字列でも辞書でもないとき

        """
        if isinstance(entry, str):
            if entry.startswith("!"):
                return cls(source=entry[1:], is_negation=True)
            return cls(source=entry)
        if not isinstance(entry, dict):
            msg = f"Unexpected file entry type: {type(entry)}"
            raise TypeError(msg)
        if "source" in entry:
            source = entry["source"]
            target = entry.get("target")
            if source.startswith("!"):
                if target:
                    msg = (
                        f"Negation patterns cannot be combined with rename: "
                        f"source='{source}', target='{target}'"
                    )
                    raise ValueError(msg)
                return cls(source=source[1:], is_negation=True)
            parsed = cls(
                source=source,
                is_init_only=entry.get("init_only", False),
                target=target,
            )
            if target and parsed.is_glob:
                msg = (
                    f"Glob patterns cannot be combined with rename: "
                    f"source='{source}', target='{target}'"
                )
                raise ValueError(msg)
            return parsed
        if "path" in entry:
            return cls(source=entry["path"], is_init_only=entry.get("init_only", False))
        msg = f"Dict file entry must contain 'source' or 'path' key, got: {entry!r}"
        raise ValueError(msg)


@dataclass(frozen=True)
class Tool:
    """環境セットの中の 1 ツール。同期するファイルのまとまり。

    Attributes:
        name: ツール名
        project_dir: Hub のルートから見た、このツールのファイルを置くディレクトリ。
            名前は config.yaml のキーに合わせている
        files: config.yaml に書かれたままの ``files`` の項目
        include_backup_files: ``.bak`` を含む名前のファイルも対象にするか

    """

    name: str
    project_dir: str = ""
    files: Tuple[Any, ...] = ()
    include_backup_files: bool = False

    @cached_property
    def entries(self) -> Tuple[FileEntry, ...]:
        """``files`` を解釈した項目。

        書式の誤りは、そのツールを実際に使うときに初めてエラーになる。
        ほかのツールや ``list`` は、誤った項目があっても動く。
        """
        return tuple(FileEntry.parse(entry) for entry in self.files)

    @property
    def init_only_sources(self) -> Set[str]:
        """``init_only`` の項目の ``source``。"""
        return {entry.source for entry in self.entries if entry.is_init_only}

    @classmethod
    def from_data(cls, name: str, data: Optional[Mapping[str, Any]]) -> "Tool":
        """YAML のツール定義から作る。"""
        data = data or {}
        return cls(
            name=name,
            project_dir=data.get("project_dir", ""),
            files=tuple(data.get("files") or ()),
            include_backup_files=bool(data.get("include_backup_files", False)),
        )


@dataclass(frozen=True)
class EnvironmentSet:
    """プロジェクトが有効にする単位。ツールの集まり。"""

    name: str
    description: Optional[str]
    tools: Dict[str, Tool]

    @classmethod
    def from_data(
        cls, name: str, data: Optional[Mapping[str, Any]]
    ) -> "EnvironmentSet":
        """YAML の環境セット定義から作る。"""
        data = data or {}
        return cls(
            name=name,
            description=data.get("description"),
            tools={
                tool_name: Tool.from_data(tool_name, tool_data)
                for tool_name, tool_data in (data.get("tools") or {}).items()
            },
        )


@dataclass(frozen=True)
class HubConfig:
    """Hub の config.yaml の内容。

    Attributes:
        base_dir: Hub のルート。config.yaml を置いたディレクトリ
        environment_sets: 環境セット。config.yaml に書かれた順
        exclude_patterns: すべてのツールに効く除外パターン

    """

    base_dir: Path
    environment_sets: Dict[str, EnvironmentSet]
    exclude_patterns: Tuple[str, ...] = DEFAULT_EXCLUDE_PATTERNS

    def tools(self, env_set: str) -> Dict[str, Tool]:
        """環境セットのツール。その名前のセットが無ければ空。"""
        found = self.environment_sets.get(env_set)
        return found.tools if found else {}

    @classmethod
    def from_data(
        cls, data: Optional[Mapping[str, Any]], base_dir: Path
    ) -> "HubConfig":
        """読み込み済みの YAML から作る。"""
        data = data or {}
        if "tools" in data and "environment_sets" not in data:
            # 環境セットが無かった頃の書式。最上位の tools を 1 つのセットとして読む
            sets = {
                "default": {
                    "description": "Default environment set (migrated)",
                    "tools": data["tools"],
                }
            }
        else:
            sets = data.get("environment_sets")
        return cls(
            base_dir=base_dir,
            environment_sets={
                name: EnvironmentSet.from_data(name, set_data)
                for name, set_data in (sets or {}).items()
            },
            exclude_patterns=DEFAULT_EXCLUDE_PATTERNS
            + tuple(data.get("exclude") or ()),
        )

    @classmethod
    def load(cls, config_path: Path) -> "HubConfig":
        """config.yaml を読み込む。"""
        with open(config_path, "r", encoding="utf-8") as f:
            return cls.from_data(yaml.safe_load(f), config_path.parent)

    @classmethod
    def discover(cls, start: Path) -> "HubConfig":
        """``start`` から上へ config.yaml を探して読み込む。

        見つからなければ、環境セットを持たない設定を返す。
        """
        current = start
        for _ in range(_DISCOVERY_DEPTH):
            config_path = current / CONFIG_FILENAME
            if config_path.exists():
                return cls.load(config_path)
            if current.parent == current:
                break
            current = current.parent
        return cls(base_dir=start, environment_sets={})
