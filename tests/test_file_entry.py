"""config.yaml の ``files`` の 1 項目を解釈する動作。"""

import pytest

from dotconfig_hub.hub_config import FileEntry


class TestParse:
    """受け付ける書式。"""

    def test_string_is_path(self) -> None:
        """文字列は、両側で同じ名前のファイルになる。"""
        assert FileEntry.parse("path/to/file") == FileEntry(source="path/to/file")

    def test_source_dict(self) -> None:
        """``source`` だけの辞書は、文字列と同じ意味になる。"""
        assert FileEntry.parse({"source": "README.md"}) == FileEntry(source="README.md")

    def test_init_only(self) -> None:
        """``init_only: true`` は、最初だけ届けるファイルになる。"""
        assert FileEntry.parse({"source": "CLAUDE.md", "init_only": True}) == FileEntry(
            source="CLAUDE.md", is_init_only=True
        )

    def test_rename(self) -> None:
        """``target`` は、プロジェクト側での名前になる。"""
        entry = FileEntry.parse(
            {"source": ".gitignore.hub", "target": ".gitignore", "init_only": True}
        )
        assert entry == FileEntry(
            source=".gitignore.hub", is_init_only=True, target=".gitignore"
        )
        assert entry.project_name == ".gitignore"

    def test_project_name_without_rename(self) -> None:
        """改名しない項目の、プロジェクト側での名前は ``source``。"""
        assert FileEntry.parse("README.md").project_name == "README.md"

    def test_path_key(self) -> None:
        """``path`` をキーにした辞書も受け付ける。"""
        assert FileEntry.parse({"path": "CLAUDE.md", "init_only": True}) == FileEntry(
            source="CLAUDE.md", is_init_only=True
        )

    @pytest.mark.parametrize(
        ("source", "is_glob"),
        [("docs/*.md", True), ("file?.txt", True), ("README.md", False)],
    )
    def test_glob_detection(self, source: str, is_glob: bool) -> None:
        """``*`` か ``?`` を含む ``source`` は glob。"""
        assert FileEntry.parse(source).is_glob is is_glob


class TestParseNegation:
    """``!`` で始まる否定パターン。"""

    @pytest.mark.parametrize(
        "entry", ["!configs/local.toml", {"source": "!configs/local.toml"}]
    )
    def test_negation(self, entry: object) -> None:
        """``!`` を除いたパターンを持つ否定の項目になる。"""
        assert FileEntry.parse(entry) == FileEntry(
            source="configs/local.toml", is_negation=True
        )

    def test_negation_is_never_init_only(self) -> None:
        """否定パターンに ``init_only`` を書いても、init_only にはならない。"""
        entry = FileEntry.parse({"source": "!some_file", "init_only": True})
        assert entry == FileEntry(source="some_file", is_negation=True)

    def test_negation_may_be_glob(self) -> None:
        """否定パターンにはワイルドカードを使える。"""
        entry = FileEntry.parse("!configs/*.local.toml")
        assert entry == FileEntry(source="configs/*.local.toml", is_negation=True)
        assert entry.is_glob


class TestParseErrors:
    """受け付けない書式。"""

    def test_glob_with_rename(self) -> None:
        """Glob と改名は組み合わせられない。"""
        with pytest.raises(ValueError, match="Glob patterns cannot be combined"):
            FileEntry.parse({"source": "*.md", "target": "docs.md"})

    def test_negation_with_rename(self) -> None:
        """否定パターンと改名は組み合わせられない。"""
        with pytest.raises(ValueError, match="Negation patterns cannot be combined"):
            FileEntry.parse({"source": "!file.toml", "target": "other.toml"})

    @pytest.mark.parametrize(
        "entry", [{}, {"init_only": True}, {"target": ".git/info/exclude"}]
    )
    def test_dict_without_source_or_path(self, entry: dict) -> None:
        """``source`` も ``path`` も無い辞書は受け付けない。"""
        with pytest.raises(ValueError, match="must contain 'source' or 'path' key"):
            FileEntry.parse(entry)

    def test_unexpected_type(self) -> None:
        """文字列でも辞書でもない項目は受け付けない。"""
        with pytest.raises(TypeError, match="Unexpected file entry type"):
            FileEntry.parse(42)
