"""Общая обвязка тестов: изоляция от реальных данных пользователя.

Middleware профилей (api.py) при каждом запросе ищет/создаёт профиль в
~/.config/yambuddy. Чтобы тесты никогда не трогали реальный конфиг, подменяем
XDG_CONFIG_HOME на временную папку и сбрасываем закешированные пути.
"""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolated_config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    yield
