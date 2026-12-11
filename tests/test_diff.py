"""2 つのパスに差があるとみなすか。"""

from pathlib import Path

import pytest

from dotconfig_hub.diff import DiffViewer


@pytest.mark.parametrize("directory_side", ["source", "target"])
def test_a_directory_never_differs(tmp_path: Path, directory_side: str) -> None:
    """どちらかの側がディレクトリの組は、差があるとして報告しない。"""
    directory = tmp_path / "directory"
    directory.mkdir()
    file = tmp_path / "file.txt"
    file.write_text("content")
    source, target = (
        (directory, file) if directory_side == "source" else (file, directory)
    )

    assert DiffViewer().compare_files(source, target) is False
