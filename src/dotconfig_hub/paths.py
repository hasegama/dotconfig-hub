"""パスを Hub やプロジェクトの内側に限る関数と、保存用のパス表記。"""

from pathlib import Path


class UnsafePathError(ValueError):
    """config.yaml のパスが、許されたディレクトリの外を指している。

    config.yaml は Hub のリポジトリに置かれ、他人と共有されることがある。
    Hub 側のパス（``project_dir`` と ``source``）は Hub の外を、プロジェクト側の
    パス（``target``）はプロジェクトの外を指してはならない。外を指せると、同期で
    ``~/.bashrc`` のような任意のファイルを上書きしたり、``~/.ssh/id_ed25519`` の
    ような秘密を Hub へ取り込んだりできてしまう。
    """


def is_within(path: Path, base: Path) -> bool:
    """``path`` が、解決後も ``base`` の内側にあるかを返す。

    両方を解決してから比べるので、``..`` や、ファイルや親ディレクトリの
    シンボリックリンクで外へ出るパスを検出できる。存在しないパスは、
    存在する部分までを解決する。
    """
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True


def safe_join(base: Path, relative: str, label: str) -> Path:
    """パスを ``base`` につなぐ。``base`` の外へ出るパスは拒否する。

    Args:
        base: 結果が内側に収まるべきディレクトリ
        relative: config.yaml に書かれたパス。glob の文字を含んでよい
        label: エラーメッセージに出す設定項目の名前

    Returns:
        ``base / relative``。解決はしないので、呼び出し側は書かれたままの
        パスを扱える

    Raises:
        UnsafePathError: ``relative`` が絶対パスか、``base`` の外を指すとき

    """
    rel = Path(str(relative))
    if rel.is_absolute() or rel.anchor:
        msg = f"Unsafe {label} in config.yaml (absolute path): {relative!r}"
        raise UnsafePathError(msg)
    joined = base / rel
    if not is_within(joined, base):
        msg = f"Unsafe {label} in config.yaml (points outside {base}): {relative!r}"
        raise UnsafePathError(msg)
    return joined


def to_home_relative_str(path: Path) -> str:
    """絶対パスを、ホーム配下なら ``~/`` から始まる表記にして返す。

    設定ファイルに保存するパスを、別のマシンでも通じる表記にするために使う。
    ホームの外のパスは絶対パスのまま返す。
    """
    abs_path = path.resolve()
    try:
        home = Path.home()
        if abs_path.is_relative_to(home):
            return "~/" + str(abs_path.relative_to(home))
    except (ValueError, OSError):
        pass
    return str(abs_path)
