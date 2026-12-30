"""Общие помощники для локальных JSON-файлов рядом с конфигом."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def data_path(filename: str) -> Path:
    """Файл в той же папке, где лежит config.json."""
    from .config import default_config_path

    return default_config_path().parent / filename


def load_json(path: Path, default: Any = None) -> Any:
    """Читает JSON из файла; при отсутствии/ошибке возвращает default."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: Path, data: Any, *, indent: int | None = 2) -> Path:
    """Пишет JSON, создавая parent-папку; на не-Windows ограничивает права."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=indent)
    path.write_text(text, encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path
