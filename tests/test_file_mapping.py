"""ツールの ``files`` の項目が、どのファイルを対象にするか。

``file_mapping()`` は、同期のために Hub 側のファイルとプロジェクト側のファイルを
組にする。``hub_files_by_project_name()`` は、環境セットを比べるために Hub 側の
ファイルを一覧にする。
"""

from pathlib import Path
from typing import Dict, Set, Type

import pytest
from support import names, single_tool, write_files

from dotconfig_hub.file_mapping import file_mapping, hub_files_by_project_name
from dotconfig_hub.hub_config import HubConfig

RENAME = {"source": ".gitignore.hub", "target": ".gitignore"}
TOML_FILES = {"configs/base.toml": "", "configs/local.toml": "", "configs/dev.toml": ""}


@pytest.fixture(params=["hub", "project"])
def either_side(
    request: pytest.FixtureRequest, hub_dir: Path, project_dir: Path
) -> Path:
    """Hub のディレクトリと、プロジェクトのディレクトリ。

    ここにファイルを置くテストは、側ごとに 1 回ずつ走る。片側にしか無い
    ファイルは、どちらの側にあっても対象になる。
    """
    return hub_dir if request.param == "hub" else project_dir


class TestEntryForms:
    """項目の書式と、両側のファイルの組み合わせ方。"""

    @pytest.mark.parametrize(
        "entry", ["README.md", {"source": "README.md"}, {"path": "README.md"}]
    )
    def test_string_source_and_path_name_the_same_file(
        self, hub_dir: Path, project_dir: Path, entry: object
    ) -> None:
        """文字列、``source`` の辞書、旧書式の ``path`` の辞書は、同じ意味になる。"""
        write_files(hub_dir, {"README.md": ""})
        hub, tool = single_tool(hub_dir, [entry])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "README.md": project_dir / "README.md"
        }

    def test_one_sided_files_are_included_and_shared_files_pair_up(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """両側にあるファイルは 1 組になり、片側にしか無いファイルも組になる。"""
        write_files(hub_dir, {"shared.txt": "hub", "hub_only.txt": ""})
        write_files(project_dir, {"shared.txt": "project", "project_only.txt": ""})
        hub, tool = single_tool(hub_dir, ["*.txt"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "shared.txt": project_dir / "shared.txt",
            hub_dir / "hub_only.txt": project_dir / "hub_only.txt",
            hub_dir / "project_only.txt": project_dir / "project_only.txt",
        }

    def test_entry_without_a_file_on_either_side_is_left_out(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """どちらの側にもファイルが無い項目は、対応に入らない。"""
        write_files(hub_dir, {"present.txt": ""})
        hub, tool = single_tool(hub_dir, ["present.txt", "absent.txt"])

        assert names(file_mapping(hub, tool, project_dir)) == {"present.txt"}

    def test_question_mark_matches_one_character(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``?`` を含む項目も、``*`` と同じく glob になる。"""
        write_files(hub_dir, {"file1.txt": "", "file2.txt": "", "file10.txt": ""})
        hub, tool = single_tool(hub_dir, ["file?.txt"])

        assert names(file_mapping(hub, tool, project_dir)) == {"file1.txt", "file2.txt"}


class TestMalformedEntries:
    """受け付けない項目。"""

    @pytest.mark.parametrize(
        ("entry", "error", "message"),
        [
            (
                {"source": "*.md", "target": "docs.md"},
                ValueError,
                "Glob patterns cannot be combined with rename",
            ),
            (
                {"source": "!file.toml", "target": "other.toml"},
                ValueError,
                "Negation patterns cannot be combined with rename",
            ),
            (
                {"target": ".git/info/exclude"},
                ValueError,
                "must contain 'source' or 'path' key",
            ),
            (42, TypeError, "Unexpected file entry type"),
        ],
    )
    def test_malformed_entry_is_rejected(
        self,
        hub_dir: Path,
        project_dir: Path,
        entry: object,
        error: Type[Exception],
        message: str,
    ) -> None:
        """誤った項目を持つツールを使うと、何が誤りかを示して失敗する。"""
        hub, tool = single_tool(hub_dir, [entry])

        with pytest.raises(error, match=message):
            file_mapping(hub, tool, project_dir)

    def test_malformed_entry_does_not_break_other_tools(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """誤った項目は、それを持つツールにだけ影響する。"""
        write_files(hub_dir, {"README.md": ""})
        hub = HubConfig.from_data(
            {
                "environment_sets": {
                    "set": {
                        "tools": {
                            "broken": {"files": [42]},
                            "docs": {"files": ["README.md"]},
                        }
                    }
                }
            },
            hub_dir,
        )

        mapping = file_mapping(hub, hub.tools("set")["docs"], project_dir)

        assert names(mapping) == {"README.md"}


class TestGlob:
    """glob の項目が拾うファイル。"""

    @pytest.mark.parametrize(
        ("pattern", "files", "expected"),
        [
            ("*", {".npmrc": "", "bun.lock": ""}, {".npmrc", "bun.lock"}),
            (
                "*.toml",
                {".cargo.toml": "", "pyproject.toml": "", "a.txt": ""},
                {".cargo.toml", "pyproject.toml"},
            ),
            (
                "subdir/*",
                {"subdir/.hidden": "", "subdir/visible.txt": ""},
                {".hidden", "visible.txt"},
            ),
        ],
    )
    def test_wildcards_match_dotfiles(
        self,
        hub_dir: Path,
        project_dir: Path,
        either_side: Path,
        pattern: str,
        files: Dict[str, str],
        expected: Set[str],
    ) -> None:
        """ワイルドカードは、名前が ``.`` で始まるファイルにも一致する。"""
        write_files(either_side, files)
        hub, tool = single_tool(hub_dir, [pattern])

        assert names(file_mapping(hub, tool, project_dir)) == expected

    def test_glob_skips_directories(
        self, hub_dir: Path, project_dir: Path, either_side: Path
    ) -> None:
        """Glob が拾ったディレクトリは、同期するファイルにならない。"""
        write_files(
            either_side, {"skills/review.md": "", "skills/proxy/config.yaml": ""}
        )
        hub, tool = single_tool(hub_dir, ["skills/*"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "skills/review.md": project_dir / "skills/review.md"
        }

    def test_entry_naming_a_directory_is_left_out(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """名前を直接書いた項目がディレクトリを指すなら、対象にならない。"""
        (hub_dir / "proxy").mkdir()
        (project_dir / "proxy").mkdir()
        hub, tool = single_tool(hub_dir, ["proxy"])

        assert file_mapping(hub, tool, project_dir) == {}


class TestBackupFiles:
    """同期が作るバックアップは、同期の対象として拾わない。"""

    BACKUPS = {
        "configs/app.toml": "",
        "configs/app.toml.bak": "",
        "configs/app.toml.bak.20260325_202320": "",
    }

    def test_glob_leaves_out_backup_files(
        self, hub_dir: Path, project_dir: Path, either_side: Path
    ) -> None:
        """``.bak`` も、タイムスタンプ付きの ``.bak`` も、どちらの側でも外れる。"""
        write_files(either_side, self.BACKUPS)
        hub, tool = single_tool(hub_dir, ["configs/*"])

        assert names(file_mapping(hub, tool, project_dir)) == {"app.toml"}

    def test_entry_naming_a_backup_file_is_left_out(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``.bak`` のファイルは、名前を直接書いても対象にならない。"""
        write_files(hub_dir, {"settings.json.bak": "{}"})
        hub, tool = single_tool(hub_dir, ["settings.json.bak"])

        assert file_mapping(hub, tool, project_dir) == {}

    def test_include_backup_files_brings_them_into_scope(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``include_backup_files: true`` のツールは ``.bak`` も対象にする。"""
        write_files(hub_dir, self.BACKUPS)
        hub, tool = single_tool(hub_dir, ["configs/*"], include_backup_files=True)

        assert names(file_mapping(hub, tool, project_dir)) == {
            "app.toml",
            "app.toml.bak",
            "app.toml.bak.20260325_202320",
        }


class TestExcludePatterns:
    """すべてのツールに効く除外パターン。

    ``.DS_Store`` は既定で除外する。config.yaml の最上位の ``exclude`` に書いた
    パターンは、既定に追加される。
    """

    def test_ds_store_is_excluded_by_default(
        self, hub_dir: Path, project_dir: Path, either_side: Path
    ) -> None:
        """``.DS_Store`` はどの階層でも外れる。ほかのドットファイルは残る。"""
        write_files(
            either_side,
            {".DS_Store": "", "sub/.DS_Store": "", ".npmrc": "", "sub/keep.txt": ""},
        )
        hub, tool = single_tool(hub_dir, ["**/*"])

        assert names(file_mapping(hub, tool, project_dir)) == {".npmrc", "keep.txt"}

    def test_entry_naming_an_excluded_file_is_left_out(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """除外されるファイルは、名前を直接書いても対象にならない。"""
        write_files(hub_dir, {".DS_Store": ""})
        hub, tool = single_tool(hub_dir, [".DS_Store"])

        assert file_mapping(hub, tool, project_dir) == {}

    def test_exclude_adds_patterns_to_the_default(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``exclude`` の名前とワイルドカードは、既定の ``.DS_Store`` に加えて効く。"""
        write_files(
            hub_dir,
            {
                "Thumbs.db": "",
                ".DS_Store": "",
                "npm-debug.log": "",
                "logs/app.log": "",
                "keep.txt": "",
            },
        )
        hub, tool = single_tool(hub_dir, ["**/*"], exclude=["Thumbs.db", "*.log"])

        assert names(file_mapping(hub, tool, project_dir)) == {"keep.txt"}

    def test_pattern_with_slash_matches_the_relative_path(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """``/`` を含むパターンは、ツールのディレクトリからの相対パスに一致させる。"""
        write_files(hub_dir, {"set/build/out.txt": "", "set/src/out.txt": ""})
        write_files(project_dir, {"build/local.txt": "", "src/local.txt": ""})
        hub, tool = single_tool(
            hub_dir, ["**/*"], project_dir="set", exclude=["build/*"]
        )

        assert set(file_mapping(hub, tool, project_dir)) == {
            hub_dir / "set/src/out.txt",
            hub_dir / "set/src/local.txt",
        }


class TestNegation:
    """``!`` で始まる否定パターンは、それより前の項目が拾ったファイルを外す。"""

    @pytest.mark.parametrize(
        "negation", ["!configs/local.toml", {"source": "!configs/local.toml"}]
    )
    def test_negation_removes_a_file_matched_by_a_glob(
        self, hub_dir: Path, project_dir: Path, either_side: Path, negation: object
    ) -> None:
        """否定したファイルは外れる。文字列で書いても、辞書で書いても同じ。"""
        write_files(either_side, TOML_FILES)
        hub, tool = single_tool(hub_dir, ["configs/*.toml", negation])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "configs/base.toml": project_dir / "configs/base.toml",
            hub_dir / "configs/dev.toml": project_dir / "configs/dev.toml",
        }

    def test_negation_may_use_wildcards(self, hub_dir: Path, project_dir: Path) -> None:
        """否定パターンにはワイルドカードを使える。"""
        write_files(hub_dir, {"configs/a.toml": "", "configs/b.txt": ""})
        hub, tool = single_tool(hub_dir, ["configs/*", "!configs/*.txt"])

        assert names(file_mapping(hub, tool, project_dir)) == {"a.toml"}

    def test_negation_matches_the_whole_relative_path(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """別のディレクトリにある同じ名前のファイルは、対象に残る。"""
        write_files(hub_dir, {"configs/local.toml": "", "other/local.toml": ""})
        hub, tool = single_tool(hub_dir, ["**/*.toml", "!configs/local.toml"])

        assert set(file_mapping(hub, tool, project_dir)) == {
            hub_dir / "other/local.toml"
        }

    def test_later_entry_brings_a_negated_file_back(
        self, hub_dir: Path, project_dir: Path
    ) -> None:
        """項目は上から順に効く。否定の後ろに書いた項目は、否定に勝つ。"""
        write_files(hub_dir, TOML_FILES)
        hub, tool = single_tool(
            hub_dir, ["configs/*.toml", "!configs/local.toml", "configs/local.toml"]
        )

        assert names(file_mapping(hub, tool, project_dir)) == {
            "base.toml",
            "dev.toml",
            "local.toml",
        }


class TestRename:
    """``target`` は、プロジェクト側でのファイルの名前を変える。"""

    def test_source_name_pairs_with_target_name(
        self, hub_dir: Path, project_dir: Path, either_side: Path
    ) -> None:
        """どちらの側にファイルがあっても、同じ組になる。"""
        name = ".gitignore.hub" if either_side == hub_dir else ".gitignore"
        write_files(either_side, {name: "*.pyc\n"})
        hub, tool = single_tool(hub_dir, [RENAME])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / ".gitignore.hub": project_dir / ".gitignore"
        }

    @pytest.mark.parametrize("glob_first", [True, False])
    def test_rename_wins_over_an_overlapping_glob(
        self, hub_dir: Path, project_dir: Path, glob_first: bool
    ) -> None:
        """改名したファイルを、glob が別のファイルとして拾わない。

        Hub 側の ``hub.mcp.json`` とプロジェクト側の ``.mcp.json`` は、どちらも
        ``*`` に一致する。項目の順序によらず、改名の組だけが残る。
        """
        write_files(hub_dir, {"hub.mcp.json": "{}"})
        write_files(project_dir, {".mcp.json": "{}"})
        rename = {"source": "hub.mcp.json", "target": ".mcp.json"}
        hub, tool = single_tool(hub_dir, ["*", rename] if glob_first else [rename, "*"])

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / "hub.mcp.json": project_dir / ".mcp.json"
        }

    @pytest.mark.parametrize("glob_first", [True, False])
    def test_hub_file_named_like_the_target_is_left_out(
        self, hub_dir: Path, project_dir: Path, glob_first: bool
    ) -> None:
        """Hub に ``target`` と同じ名前のファイルがあっても、その名前は改名の組が使う。"""
        write_files(hub_dir, {".gitignore.hub": "", ".gitignore": ""})
        hub, tool = single_tool(
            hub_dir, [".git*", RENAME] if glob_first else [RENAME, ".git*"]
        )

        assert file_mapping(hub, tool, project_dir) == {
            hub_dir / ".gitignore.hub": project_dir / ".gitignore"
        }


def test_hub_files_are_keyed_by_project_side_path(hub_dir: Path) -> None:
    """環境セットの比較に使う一覧は、同じ規則で選び、プロジェクト側のパスをキーにする。

    除外されるファイルは外れ、否定パターンが効き、改名するファイルのキーは
    ``target`` になる。バックアップは ``include_backup_files`` を付けても外れる。
    """
    write_files(
        hub_dir,
        {
            "configs/base.toml": "",
            "configs/local.toml": "",
            "configs/base.toml.bak": "",
            "configs/.DS_Store": "",
            ".gitignore.hub": "",
        },
    )
    hub, tool = single_tool(
        hub_dir,
        ["configs/*", "!configs/local.toml", RENAME],
        include_backup_files=True,
    )

    assert hub_files_by_project_name(hub, tool) == {
        "configs/base.toml": hub_dir / "configs/base.toml",
        ".gitignore": hub_dir / ".gitignore.hub",
    }
