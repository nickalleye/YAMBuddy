"""Архив истории прослушиваний (локальный кэш в JSON рядом с конфигом).

API Яндекса отдаёт историю только за последние ~8 дней, поэтому при каждом
запросе свежие дни подмешиваются в архив, а дни, которые API уже не отдаёт,
остаются в архиве. Так статистика «всё время» постепенно накапливается.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_HISTORY_FILENAME = "history.json"


def default_history_path() -> Path:
    """Лежит рядом с config.json (~/.config/yambuddy/ или %APPDATA%/YAMBuddy/)."""
    from .config import default_config_path

    return default_config_path().parent / _HISTORY_FILENAME


def _load(path: Path) -> dict[str, dict]:
    """Архив: {date: day}, где day — элемент результата history_tracks()."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    days = data.get("days") if isinstance(data, dict) else data
    if not isinstance(days, list):
        return {}
    out: dict[str, dict] = {}
    for d in days:
        if isinstance(d, dict) and d.get("date"):
            out[str(d["date"])] = d
    return out


def _save(path: Path, days: dict[str, dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = [days[k] for k in sorted(days, reverse=True)]
    path.write_text(
        json.dumps({"days": ordered}, ensure_ascii=False), encoding="utf-8"
    )
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return path


def _fingerprint(day: dict) -> list:
    """Отпечаток дня для определения изменений (дата + треки по порядку)."""
    out = []
    for it in day.get("items") or []:
        for t in it.get("tracks") or []:
            out.append((t.get("id"), t.get("album_id"), t.get("title"), t.get("artists")))
    return out


def load_history(path: Path | None = None) -> list[dict]:
    """Все сохранённые дни, сначала новые (как отдаёт API)."""
    p = Path(path) if path else default_history_path()
    days = _load(p)
    return [days[k] for k in sorted(days, reverse=True)]


def merge_history(fresh: list[dict], path: Path | None = None) -> list[dict]:
    """Мержит свежие дни от API в архив и возвращает объединённую историю.

    - новый день — добавляется;
    - существующий день, который в API всё ещё есть, — заменяется свежей версией
      (там могли появиться новые прослушивания или добраться названия треков);
    - дни, которых в свежих данных уже нет, — остаются из архива.
    Файл переписывается, только если что-то реально изменилось.
    """
    p = Path(path) if path else default_history_path()
    days = _load(p)
    changed = False
    for d in fresh:
        date = str(d.get("date") or "")
        if not date:
            continue
        old = days.get(date)
        if old is None or _fingerprint(old) != _fingerprint(d):
            days[date] = d
            changed = True
    if changed or not p.exists():
        _save(p, days)
    return [days[k] for k in sorted(days, reverse=True)]
