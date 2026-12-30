"""Локальный снимок лайкнутых альбомов (рядом с конфигом).

В отличие от архива истории здесь хранится полный снимок, а не объединение:
при каждом успешном запросе к Яндексу файл перезаписывается свежим списком,
поэтому снятые лайки исчезают, а новые появляются. Если Яндекс недоступен,
отдаём последний сохранённый снимок, чтобы список не пропадал.
"""
from __future__ import annotations

from pathlib import Path

from .jsonstore import load_json, save_json

_LIKED_FILENAME = "liked_albums.json"


def default_liked_path() -> Path:
    """Лежит рядом с config.json (~/.config/yambuddy/ или %APPDATA%/YAMBuddy/)."""
    from .jsonstore import data_path

    return data_path(_LIKED_FILENAME)


def _load(path: Path) -> list[dict]:
    data = load_json(path, [])
    if isinstance(data, dict):
        data = data.get("albums") or []
    if not isinstance(data, list):
        return []
    return [x for x in data if isinstance(x, dict) and x.get("id") is not None]


def load_liked(path: Path | None = None) -> list[dict]:
    """Последний сохранённый снимок лайкнутых альбомов."""
    p = Path(path) if path else default_liked_path()
    return _load(p)


def save_liked(albums: list[dict], path: Path | None = None) -> Path:
    """Перезаписывает снимок свежим списком (снятые лайки исчезают)."""
    p = Path(path) if path else default_liked_path()
    return save_json(p, {"albums": albums})
