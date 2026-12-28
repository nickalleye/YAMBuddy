"""Сохранённые альбомы (локальный кэш в JSON рядом с конфигом).

Дешевле и проще, чем БД: один JSON-файл со списком записей. Создаётся при
первом сохранении.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

_SAVED_FILENAME = "saved_albums.json"


def default_saved_path() -> Path:
    """Лежит рядом с config.json (~/.config/yambuddy/ или %APPDATA%/YAMBuddy/)."""
    from .config import default_config_path

    return default_config_path().parent / _SAVED_FILENAME


def _load_raw(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(data, dict):
        data = data.get("albums") or []
    if not isinstance(data, list):
        return []
    return [x for x in data if isinstance(x, dict) and x.get("id") is not None]


def _save_raw(path: Path, items: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"albums": items}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path


def _sorted(items: list[dict]) -> list[dict]:
    # новые сверху; при одинаковом времени — позже добавленные выше
    indexed = list(enumerate(items))
    indexed.sort(key=lambda pair: (pair[1].get("saved_at") or 0, pair[0]), reverse=True)
    return [x for _, x in indexed]


def list_saved(path: Path | None = None) -> list[dict]:
    p = Path(path) if path else default_saved_path()
    return _sorted(_load_raw(p))


def _album_id(item: dict) -> int:
    raw = item.get("id")
    try:
        return int(raw) if isinstance(raw, (int, str)) else 0
    except ValueError:
        return 0


def save_album(album: dict, path: Path | None = None) -> list[dict]:
    """Добавляет или обновляет альбом в кэше. Возвращает новый список."""
    p = Path(path) if path else default_saved_path()
    items = _load_raw(p)
    raw_id = album.get("id")
    if not isinstance(raw_id, (int, str)):
        raise TypeError("У альбома нет id")
    aid = int(raw_id)
    existing = next((x for x in items if _album_id(x) == aid), None)
    record = {
        "id": aid,
        "title": album.get("title") or "",
        "artists": album.get("artists") or "",
        "year": album.get("year"),
        "track_count": album.get("track_count") or album.get("trackCount"),
        "saved_at": int(time.time()),
    }
    if existing is not None:
        existing.update(record)
    else:
        items.append(record)
    _save_raw(p, items)
    return _sorted(items)


def remove_album(album_id: int, path: Path | None = None) -> list[dict]:
    p = Path(path) if path else default_saved_path()
    items = [x for x in _load_raw(p) if _album_id(x) != int(album_id)]
    _save_raw(p, items)
    return _sorted(items)
