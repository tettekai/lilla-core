"""拡張リポジトリ向けのテストヘルパー（pytest 非依存）。

拡張を別リポジトリで開発すると、どのリポジトリも「自分の `Extension` を
`set_extensions()` で登録し、`compose_config()` で設定を合成し、テストが終わったら
元へ戻す」という同じセットアップを書くことになる。そこだけを肩代わりするのが
このモジュールで、`lilla_core` の本番依存だけで動く（pytest には触らない）。

pytest の fixture として使いたい場合は `lilla_core.testing.pytest_plugin` を
利用側の `conftest.py` で `pytest_plugins` に並べること（自動登録はしない）。
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:  # 実行時にコアの設定モジュールを引っ張らないよう、型のみ import する
    from lilla_core.core.config import AppConfig
    from lilla_core.core.extension import Extension

__all__ = ["use_extensions", "write_extension_yaml", "write_minimal_lilla_yaml"]


@contextmanager
def use_extensions(
    *extensions: "Extension", config_root: Path | None = None
) -> "Iterator[AppConfig]":
    """拡張を登録して設定を合成し、抜けるときにプロセスの状態を元へ戻す。

    登録内容（`core/extension.py`）と設定インスタンス（`core/config.py` の
    `_config_instance`）はどちらもプロセス全体で共有されるモジュール状態のため、
    テストごとに退避・復元しないと後続のテストへ漏れる。合成が書き換える
    OS 変数名のレジストリ（`_extra_env_var_names`）と既定設定のキャッシュも
    まとめて戻す。

    `get_config()` は未設定でも既定の `AppConfig` を返してしまうので、退避は
    `get_config()` ではなくモジュール変数を直接読む。

    各拡張の設定は本番と同じく `${CONFIG_ROOT}/extensions/<拡張名>/extension.yaml` の
    `config` から読む（`write_extension_yaml()` で書ける）。`tool_sets` も同じファイルから
    読んで登録する。ディレクトリの無い拡張は既定値のまま（セットも無い）。本番と違い、ディレクトリの有無で拡張を読み込むかどうかは変えない
    （渡した拡張をそのまま登録する）。

    Args:
        extensions: ロード順に並べた `Extension` インスタンス。
        config_root: `lilla.yaml` を置いたディレクトリ。渡すと合成の間だけ
            `CONFIG_ROOT` をここへ向ける（`None` なら現在の値のまま）。拡張の
            `extension.yaml` もここの `extensions/` から読む（`None` なら環境変数
            `CONFIG_ROOT` の指す場所。それも無ければ読まない）。

    Yields:
        合成済みの `AppConfig`（`get_config()` が返すものと同一インスタンス）。

    Raises:
        ValueError: 拡張の登録が衝突検査に引っかかった場合、または `extension.yaml` の
            内容が不正な場合。
        pydantic.ValidationError: 合成後のモデルで設定の検証に失敗した場合。
    """
    # 他のテストが `sys.modules` からコアのモジュールを取り除くことがあるため、
    # import 時に束縛せず呼び出しのたびに解決する。
    from lilla_core.core import config as config_module
    from lilla_core.core import extension as extension_module

    saved_extensions = extension_module.get_extensions()
    saved_tool_sets = extension_module.get_extension_tool_sets()
    saved_config = config_module._config_instance
    saved_var_names = dict(config_module._extra_env_var_names)
    saved_config_root = os.environ.get("CONFIG_ROOT")

    try:
        if config_root is not None:
            os.environ["CONFIG_ROOT"] = str(config_root)
        extension_module.set_extensions(list(extensions))
        root = os.environ.get("CONFIG_ROOT")
        values = (
            extension_module.read_extension_config_values(Path(root), list(extensions))
            if root is not None
            else {}
        )
        composed = config_module.compose_config(
            extension_module.get_config_models(),
            extension_module.get_env_fields(),
            values,
        )
        config_module.set_config(composed)
        tool_sets = (
            extension_module.read_extension_tool_sets(Path(root), list(extensions))
            if root is not None
            else {}
        )
        extension_module.set_extension_tool_sets(tool_sets, composed.tools.sets)
        yield composed
    finally:
        if saved_extensions:
            extension_module.set_extensions(saved_extensions)
        else:
            extension_module.reset_extensions()
        extension_module._extension_tool_sets.clear()
        extension_module._extension_tool_sets.update(saved_tool_sets)
        if saved_config is None:
            config_module._config_instance = None
        else:
            config_module.set_config(saved_config)
        config_module._extra_env_var_names.clear()
        config_module._extra_env_var_names.update(saved_var_names)
        config_module._default_config.cache_clear()
        if saved_config_root is None:
            os.environ.pop("CONFIG_ROOT", None)
        else:
            os.environ["CONFIG_ROOT"] = saved_config_root


def _deep_merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """dict を再帰的にマージした新しい dict を返す（`overrides` が勝つ）。

    どちらの値も dict のキーだけ潜り、それ以外は `overrides` の値で置き換える。
    """
    merged = dict(base)
    for key, value in overrides.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def write_minimal_lilla_yaml(
    directory: Path,
    *,
    my_user_id: str = "123456789",
    llm_name: str = "dummy",
    extra: dict[str, Any] | None = None,
) -> Path:
    """テスト用の最小構成 `lilla.yaml` を書き出してそのパスを返す。

    コアが必須にしている項目（`discord.my_user_id` と、`llm.default` に対応する
    `llm.providers.<名前>`、ツール無しの `tools.sets.main: []`）だけを書く。`ui.timezone` は「人間側の今日 / いま」が
    実行環境の OS タイムゾーンに左右されないよう `Asia/Tokyo` で固定する。

    Args:
        directory: 書き出し先ディレクトリ（`CONFIG_ROOT` に指定する想定）。
        my_user_id: `discord.my_user_id` に書く値。
        llm_name: `llm.default` と `llm.providers` のキーに使う名前。
        extra: 追加で書くセクション（コア確定の節だけ）。同じネストで深いマージをする。
            拡張の設定は `lilla.yaml` には書けないので、`write_extension_yaml()` を使う。

    Returns:
        書き出した `lilla.yaml` のパス。

    Raises:
        ValueError: `extra` に廃止した `extensions` / `extension_modules` がある場合。
    """
    if extra:
        removed = [key for key in ("extensions", "extension_modules") if key in extra]
        if removed:
            raise ValueError(
                f"{', '.join(removed)} can no longer be written to lilla.yaml; "
                "use write_extension_yaml() for extension settings"
            )
    content: dict[str, Any] = {
        "discord": {"my_user_id": my_user_id},
        "llm": {
            "default": llm_name,
            "providers": {
                llm_name: {
                    "type": "ollama",
                    "url": "http://localhost:11434",
                    "model": "dummy",
                },
            },
        },
        "ui": {"timezone": "Asia/Tokyo"},
        "tools": {"sets": {"main": []}},
    }
    if extra:
        content = _deep_merge(content, extra)

    path = Path(directory) / "lilla.yaml"
    path.write_text(
        yaml.safe_dump(content, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def write_extension_yaml(
    config_root: Path,
    name: str,
    config: dict[str, Any] | None = None,
    *,
    module: str | None = None,
    enabled: bool | None = None,
    tool_sets: dict[str, list[str]] | None = None,
) -> Path:
    """テスト用の `${CONFIG_ROOT}/extensions/<name>/extension.yaml` を書き出してそのパスを返す。

    Args:
        config_root: `CONFIG_ROOT` に指定するディレクトリ。
        name: 拡張の `name`（ディレクトリ名になる）。
        config: `config` に書く値（`None` なら書かない）。
        module: `module` に書く import パス（`None` なら書かない。公式拡張は省略できる）。
        enabled: `enabled` に書く値（`None` なら書かない＝有効）。
        tool_sets: `tool_sets` に書く値（`None` なら書かない）。

    Returns:
        書き出した `extension.yaml` のパス。
    """
    content: dict[str, Any] = {}
    if module is not None:
        content["module"] = module
    if enabled is not None:
        content["enabled"] = enabled
    if config is not None:
        content["config"] = config
    if tool_sets is not None:
        content["tool_sets"] = tool_sets

    directory = Path(config_root) / "extensions" / name
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "extension.yaml"
    path.write_text(
        yaml.safe_dump(content, allow_unicode=True, sort_keys=False) if content else "",
        encoding="utf-8",
    )
    return path
