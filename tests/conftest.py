"""テストで共有するフィクスチャ。"""

from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner, Result
from support import HUB_CONFIG, HUB_FILES, Run, write_files

from dotconfig_hub.cli import main
from dotconfig_hub.project_config import ProjectConfig


@pytest.fixture(autouse=True)
def global_config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """グローバル設定として使うパス。ファイルはまだ無い。

    すべてのテストに適用する。どのテストも、実際の ``~/dotconfig-hub.yaml`` を
    読み書きしない。
    """
    path = tmp_path / "home" / "dotconfig-hub.yaml"
    monkeypatch.setattr(ProjectConfig, "GLOBAL_CONFIG_PATH", path)
    return path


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


@pytest.fixture
def hub(hub_dir: Path) -> Path:
    """``support`` の設定とファイルを持つ Hub。"""
    write_files(hub_dir, {"config.yaml": yaml.safe_dump(HUB_CONFIG, sort_keys=False)})
    write_files(hub_dir, HUB_FILES)
    return hub_dir


@pytest.fixture
def project(project_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """カレントディレクトリにした空のプロジェクト。"""
    monkeypatch.chdir(project_dir)
    return project_dir


@pytest.fixture
def run() -> Run:
    """CLI を引数と標準入力つきで実行する関数。"""

    def invoke(*args: str, input: str = "") -> Result:
        return CliRunner().invoke(main, list(args), input=input)

    return invoke


@pytest.fixture
def configured(hub: Path, project: Path, run: Run) -> Path:
    """Hub を setup 済みの、カレントディレクトリのプロジェクト。"""
    result = run("setup", "--templates-dir", str(hub))
    assert result.exit_code == 0
    return project
