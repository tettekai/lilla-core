"""`web` 拡張のツールのテストで共通の fixture。"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from lilla_core.extensions import web

_TOOLS_DIR = Path(web.__file__).resolve().parent / "tools"


@pytest.fixture
def load_tool():
    """同梱のツールをファイルパスからロードする関数を返す（テスト後に `sys.modules` から外す）。"""
    loaded: list[str] = []

    def _load(stem: str):
        sys.modules.pop(stem, None)
        spec = importlib.util.spec_from_file_location(stem, str(_TOOLS_DIR / f"{stem}.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded.append(stem)
        return module

    yield _load
    for stem in loaded:
        sys.modules.pop(stem, None)


@pytest.fixture
def web_api(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """検索・取得 API の呼び出しをモックにして返す。"""
    from lilla_core.extensions.web import web_tools

    mock = AsyncMock()
    monkeypatch.setattr(web_tools, "call_web_api", mock)
    return mock
