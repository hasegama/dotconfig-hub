"""テストで共有するフィクスチャ。"""

from pathlib import Path

import pytest


@pytest.fixture
def hub_dir(tmp_path: Path) -> Path:
    """空の Hub のディレクトリ。"""
    path = tmp_path / "hub"
    path.mkdir()
    return path


@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    """空のプロジェクトのディレクトリ。"""
    path = tmp_path / "project"
    path.mkdir()
    return path
