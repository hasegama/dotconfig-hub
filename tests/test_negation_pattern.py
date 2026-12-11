"""``!`` で始まる否定パターンで、ファイルを同期の対象から外す動作。

``files`` の項目は上から順に評価する。否定パターンは、それより前の項目が
拾ったファイルを外す。
"""

from pathlib import Path

from support import names, single_tool, write_files

from dotconfig_hub.file_mapping import file_mapping, hub_files_by_project_name

TOML_FILES = {"configs/base.toml": "", "configs/local.toml": "", "configs/dev.toml": ""}


class TestFileMappingNegation:
    """file_mapping() での否定パターン。"""

    def test_negation_removes_file_matched_by_glob(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """Glob が拾ったファイルのうち、否定パターンに一致するものを外す。"""
        write_files(hub_dir, TOML_FILES)
        write_files(project_dir, TOML_FILES)
        hub, tool = single_tool(hub_dir, ["configs/*.toml", "!configs/local.toml"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping) == {"base.toml", "dev.toml"}
        assert names(mapping.values()) == {"base.toml", "dev.toml"}

    def test_negation_removes_file_only_on_project_side(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """プロジェクト側にしか無いファイルも、否定パターンで外れる。"""
        write_files(project_dir, TOML_FILES)
        hub, tool = single_tool(hub_dir, ["configs/*.toml", "!configs/local.toml"])

        mapping = file_mapping(hub, tool, project_dir)

        assert names(mapping.values()) == {"base.toml", "dev.toml"}

    def test_negation_in_dict_format(self, hub_dir: Path, project_dir: Path) -> None:
        """辞書の ``source`` に書いた否定パターンも効く。"""
        write_files(hub_dir, TOML_FILES)
        hub, tool = single_tool(
            hub_dir, ["configs/*.toml", {"source": "!configs/local.toml"}]
        )

        assert names(file_mapping(hub, tool, project_dir)) == {"base.toml", "dev.toml"}

    def test_negation_with_wildcard(self, hub_dir: Path, project_dir: Path) -> None:
        """否定パターンにはワイルドカードを使える。"""
        write_files(hub_dir, {"configs/a.toml": "", "configs/b.txt": ""})
        hub, tool = single_tool(hub_dir, ["configs/*", "!configs/*.txt"])

        assert names(file_mapping(hub, tool, project_dir)) == {"a.toml"}

    def test_multiple_negations(self, hub_dir: Path, project_dir: Path) -> None:
        """否定パターンは、いくつ書いてもすべて効く。"""
        write_files(hub_dir, TOML_FILES)
        hub, tool = single_tool(
            hub_dir, ["configs/*.toml", "!configs/base.toml", "!configs/dev.toml"]
        )

        assert names(file_mapping(hub, tool, project_dir)) == {"local.toml"}

    def test_negation_matches_whole_relative_path(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """否定パターンは相対パスの全体に一致させる。別のディレクトリの同名は残る。"""
        write_files(hub_dir, {"configs/local.toml": "", "other/local.toml": ""})
        hub, tool = single_tool(hub_dir, ["**/*.toml", "!configs/local.toml"])

        assert set(file_mapping(hub, tool, project_dir)) == {
            hub_dir / "other/local.toml"
        }

    def test_unmatched_negation_keeps_all(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """どのファイルにも一致しない否定パターンは、何も外さない。"""
        write_files(hub_dir, TOML_FILES)
        hub, tool = single_tool(hub_dir, ["configs/*.toml", "!configs/*.txt"])

        assert len(file_mapping(hub, tool, project_dir)) == 3

    def test_negation_before_any_entry_has_no_effect(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """否定パターンは、後ろの項目が拾うファイルを外さない。"""
        write_files(hub_dir, {"file.toml": ""})
        hub, tool = single_tool(hub_dir, ["!file.toml", "file.toml"])

        assert names(file_mapping(hub, tool, project_dir)) == {"file.toml"}

    def test_later_entry_includes_negated_file_again(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """否定パターンで外したファイルも、後ろの項目に書けば対象に戻る。"""
        write_files(hub_dir, TOML_FILES)
        hub, tool = single_tool(
            hub_dir, ["configs/*.toml", "!configs/local.toml", "configs/local.toml"]
        )

        assert len(file_mapping(hub, tool, project_dir)) == 3


class TestHubFilesNegation:
    """hub_files_by_project_name() での否定パターン。"""

    def test_negation_removes_file(self, hub_dir: Path) -> None:
        """環境セットの比較に使う Hub 側の一覧からも外れる。"""
        write_files(hub_dir, TOML_FILES)
        hub, tool = single_tool(hub_dir, ["configs/*.toml", "!configs/local.toml"])

        assert set(hub_files_by_project_name(hub, tool)) == {
            "configs/base.toml",
            "configs/dev.toml",
        }

    def test_negation_only_gives_no_files(self, hub_dir: Path) -> None:
        """否定パターンだけのツールは、ファイルを持たない。"""
        write_files(hub_dir, {"file.toml": ""})
        hub, tool = single_tool(hub_dir, ["!file.toml"])

        assert hub_files_by_project_name(hub, tool) == {}
