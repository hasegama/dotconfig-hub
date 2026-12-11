"""setup と global-config のコマンドと、2 つの設定の組み合わせ方。

``setup`` は、テンプレートのディレクトリをプロジェクトの dotconfig-hub.yaml に
保存する。``global-config`` は既定値をグローバル設定に保存する。既定値は
``setup`` が提案し、プロジェクトの設定に無い項目を補う。
"""

from pathlib import Path
from typing import List, Optional

import pytest
import yaml
from support import Run, write_files

from dotconfig_hub.project_config import ProjectConfig

OTHER_HUB_CONFIG = {"environment_sets": {"solo": {"tools": {}}}}


@pytest.fixture
def other_hub(tmp_path: Path) -> Path:
    """環境セット ``solo`` だけを持つ、2 つめの Hub。"""
    path = tmp_path / "other_hub"
    write_files(path, {"config.yaml": yaml.safe_dump(OTHER_HUB_CONFIG)})
    return path


def saved(config_file: Path) -> dict:
    """保存された設定の内容。テンプレートのディレクトリは Path にして返す。"""
    data = yaml.safe_load(config_file.read_text())
    data["templates_source"] = Path(data["templates_source"]).expanduser()
    return data


def write_global_config(path: Path, source: Path, env_sets: List[str]) -> None:
    """テンプレートのディレクトリと既定の環境セットを持つグローバル設定を書く。"""
    content = {"templates_source": str(source), "active_environment_sets": env_sets}
    write_files(path.parent, {path.name: yaml.safe_dump(content)})


class TestSetup:
    """``setup`` は、テンプレートのディレクトリを確かめてプロジェクトに保存する。"""

    def test_option_saves_the_templates_directory(
        self, hub: Path, project: Path, run: Run
    ) -> None:
        """``--templates-dir`` の環境セットを表示し、そのディレクトリを保存する。"""
        result = run("setup", "--templates-dir", str(hub))

        assert "Found 2 environment sets: full, mini" in result.output
        assert saved(project / "dotconfig-hub.yaml")["templates_source"] == hub

    @pytest.mark.parametrize(
        "answers",
        ["{hub}\n", '"{hub}"\n', "\n{hub}\n", "{hub}/missing\ny\n{hub}\n"],
        ids=["path", "quoted path", "empty then path", "wrong path then retry"],
    )
    def test_prompt_asks_until_a_directory_is_entered(
        self, hub: Path, project: Path, run: Run, answers: str
    ) -> None:
        """オプションが無ければパスを尋ねる。引用符で囲んだパスも受け付ける。"""
        run("setup", input=answers.format(hub=hub))

        assert saved(project / "dotconfig-hub.yaml")["templates_source"] == hub

    def test_path_under_home_is_accepted_and_saved_with_tilde(
        self, hub: Path, project: Path, run: Run, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """入力の ``~`` を展開し、保存するパスは ``~`` から始める。"""
        monkeypatch.setenv("HOME", str(hub.parent))

        run("setup", input=f"~/{hub.name}\n")

        config = yaml.safe_load((project / "dotconfig-hub.yaml").read_text())
        assert config["templates_source"] == f"~/{hub.name}"

    def test_declining_to_retry_cancels(
        self, hub: Path, project: Path, run: Run
    ) -> None:
        """誤ったパスのあと、やり直しを断ると何も保存しない。"""
        result = run("setup", input=f"{hub}/missing\nn\n")

        assert "Setup cancelled" in result.output
        assert not (project / "dotconfig-hub.yaml").exists()

    @pytest.mark.parametrize(
        ("config_yaml", "message"),
        [
            (None, "config.yaml not found"),
            ("other_key: {}\n", "Invalid config.yaml format"),
            ("environment_sets: [unclosed\n", "Error reading templates config"),
        ],
        ids=["no config.yaml", "no environment_sets", "malformed YAML"],
    )
    def test_directory_without_a_usable_config_is_not_saved(
        self,
        hub_dir: Path,
        project: Path,
        run: Run,
        config_yaml: Optional[str],
        message: str,
    ) -> None:
        """環境セットを定義した config.yaml が無いディレクトリは、保存しない。"""
        if config_yaml is not None:
            write_files(hub_dir, {"config.yaml": config_yaml})

        result = run("setup", "--templates-dir", str(hub_dir))

        assert message in result.output
        assert not (project / "dotconfig-hub.yaml").exists()

    @pytest.mark.parametrize(("answer", "kept"), [("y", "other_hub"), ("n", "hub")])
    def test_replacing_a_configured_directory_needs_confirmation(
        self,
        hub: Path,
        other_hub: Path,
        configured: Path,
        run: Run,
        answer: str,
        kept: str,
    ) -> None:
        """保存済みと違うディレクトリは、確認に応じたときだけ置き換える。"""
        run("setup", "--templates-dir", str(other_hub), input=f"{answer}\n")

        expected = {"hub": hub, "other_hub": other_hub}[kept]
        assert saved(configured / "dotconfig-hub.yaml")["templates_source"] == expected


class TestSetupWithGlobalDefaults:
    """``setup`` は、グローバル設定のテンプレートのディレクトリを提案する。"""

    def test_accepted_defaults_are_saved_for_the_project(
        self, hub: Path, project: Path, run: Run, global_config_path: Path
    ) -> None:
        """提案を受け入れると、そのディレクトリと既定の環境セットを保存する。"""
        write_global_config(global_config_path, hub, ["mini"])

        result = run("setup", input="y\n")

        assert "Default environment sets: mini" in result.output
        config = saved(project / "dotconfig-hub.yaml")
        assert config["templates_source"] == hub
        assert config["active_environment_sets"] == ["mini"]

    def test_declined_defaults_fall_back_to_the_prompt(
        self,
        hub: Path,
        other_hub: Path,
        project: Path,
        run: Run,
        global_config_path: Path,
    ) -> None:
        """提案を断るとパスを尋ね、入力されたパスを保存する。"""
        write_global_config(global_config_path, hub, [])

        run("setup", input=f"n\n{other_hub}\n")

        assert saved(project / "dotconfig-hub.yaml")["templates_source"] == other_hub

    def test_option_takes_precedence_without_asking(
        self,
        hub: Path,
        other_hub: Path,
        project: Path,
        run: Run,
        global_config_path: Path,
    ) -> None:
        """``--templates-dir`` があれば、提案せずにそのディレクトリを使う。"""
        write_global_config(global_config_path, hub, [])

        result = run("setup", "--templates-dir", str(other_hub))

        assert "Use these defaults?" not in result.output
        assert saved(project / "dotconfig-hub.yaml")["templates_source"] == other_hub


class TestGlobalConfig:
    """``global-config`` は、``setup`` が提案する既定値を保存する。"""

    def test_options_are_saved(
        self, hub: Path, project: Path, run: Run, global_config_path: Path
    ) -> None:
        """ディレクトリと、カンマ区切りの環境セットをグローバル設定に保存する。"""
        run("global-config", "--templates-dir", str(hub), "--env-sets", "full, mini")

        config = saved(global_config_path)
        assert config["templates_source"] == hub
        assert config["active_environment_sets"] == ["full", "mini"]

    def test_values_are_prompted_for_without_options(
        self, hub: Path, project: Path, run: Run, global_config_path: Path
    ) -> None:
        """オプションが無ければ、ディレクトリも環境セットも尋ねる。"""
        run("global-config", input=f"{hub}\nmini\n")

        config = saved(global_config_path)
        assert config["templates_source"] == hub
        assert config["active_environment_sets"] == ["mini"]

    @pytest.mark.parametrize(
        ("answers", "expected_sets"),
        [("\n\n", ["mini"]), ("\ny\nfull\n", ["full"])],
        ids=["keep both", "change the sets"],
    )
    def test_existing_values_are_kept_unless_changed(
        self,
        hub: Path,
        project: Path,
        run: Run,
        global_config_path: Path,
        answers: str,
        expected_sets: List[str],
    ) -> None:
        """既にある値を 1 つずつ示す。既定の答えは、その値を残す。"""
        write_global_config(global_config_path, hub, ["mini"])

        result = run("global-config", input=answers)

        assert result.exit_code == 0
        config = saved(global_config_path)
        assert config["templates_source"] == hub
        assert config["active_environment_sets"] == expected_sets

    def test_declining_to_retry_a_wrong_path_cancels(
        self, hub: Path, project: Path, run: Run, global_config_path: Path
    ) -> None:
        """存在しないパスを入れ、やり直しを断ると、何も保存せずに終わる。"""
        result = run("global-config", input=f"{hub}/missing\nn\n")

        assert result.exception is None
        assert "Global config cancelled" in result.output
        assert not global_config_path.exists()

    def test_directory_without_config_yaml_is_refused(
        self, hub_dir: Path, project: Path, run: Run, global_config_path: Path
    ) -> None:
        """config.yaml の無いディレクトリは、そう示して何も保存しない。"""
        result = run("global-config", "--templates-dir", str(hub_dir))

        assert result.exception is None
        assert "config.yaml not found" in result.output
        assert not global_config_path.exists()

    def test_unknown_environment_set_is_refused(
        self, hub: Path, project: Path, run: Run, global_config_path: Path
    ) -> None:
        """Hub に無い環境セットは、その名前を示して何も保存しない。"""
        result = run(
            "global-config", "--templates-dir", str(hub), "--env-sets", "full,nope"
        )

        assert "Invalid environment sets: nope" in result.output
        assert "Available sets: full, mini" in result.output
        assert not global_config_path.exists()


class TestConfigPrecedence:
    """プロジェクトの設定とグローバル設定の組み合わせ方。"""

    def test_project_config_wins_and_global_config_fills_the_rest(
        self, hub: Path, project_dir: Path, global_config_path: Path
    ) -> None:
        """プロジェクトの設定にある項目はそれを使い、無い項目はグローバル設定で補う。"""
        write_global_config(global_config_path, hub, ["mini"])
        project_config = {"active_environment_sets": ["full"]}
        write_files(project_dir, {"dotconfig-hub.yaml": yaml.safe_dump(project_config)})

        config = ProjectConfig(project_dir)

        assert config.get_templates_source() == hub
        assert config.get_active_environment_sets() == ["full"]

    def test_global_directory_that_no_longer_exists_is_not_offered(
        self, hub: Path, project_dir: Path, global_config_path: Path
    ) -> None:
        """グローバル設定のディレクトリが無くなっていれば、未設定として扱う。"""
        write_global_config(global_config_path, hub / "missing", [])

        assert ProjectConfig(project_dir).get_global_templates_source() is None

    def test_unreadable_global_config_is_ignored_with_a_warning(
        self, project_dir: Path, global_config_path: Path
    ) -> None:
        """YAML として読めないグローバル設定は、失敗させずに警告して無視する。"""
        write_files(
            global_config_path.parent, {global_config_path.name: "key: [unclosed\n"}
        )

        with pytest.warns(UserWarning, match="Error loading global config"):
            config = ProjectConfig(project_dir)

        assert config.get_global_templates_source() is None
