"""Архив истории прослушиваний (локальный кэш в JSON рядом с конфигом).

API Яндекса отдаёт историю только за последние ~8 дней, поэтому при каждом
запросе свежие дни подмешиваются в архив, а дни, которые API уже не отдаёт,
остаются в архиве. Так статистика «всё время» постепенно накапливается.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .jsonstore import data_path, load_json, save_json

_HISTORY_FILENAME = "history.json"
_BACKUP_FILENAME = "history.backup.json"


def default_history_path() -> Path:
    """Лежит рядом с config.json (~/.config/yambuddy/ или %APPDATA%/YAMBuddy/)."""
    return data_path(_HISTORY_FILENAME)


def _exe_dir() -> Path | None:
    """Каталог рядом с exe (PyInstaller) или None, если запущено из исходников."""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


def default_backup_dir() -> Path | None:
    """Куда класть резервную копию: рядом с exe (Windows), иначе None."""
    d = _exe_dir()
    return d / _BACKUP_FILENAME if d else None


def _load(path: Path) -> dict[str, dict]:
    """Архив: {date: day}, где day — элемент результата history_tracks().

    Если основной файл не читается, пробуем резервную копию рядом с exe —
    так история восстанавливается после сноса системы.
    """
    days = _load_file(path)
    if days:
        return days
    backup = default_backup_dir()
    if backup is None or backup == path:
        return {}
    return _load_file(backup)


def _load_file(path: Path) -> dict[str, dict]:
    data = load_json(path)
    if data is None:
        return {}
    days = data.get("days") if isinstance(data, dict) else data
    if not isinstance(days, list):
        return {}
    out: dict[str, dict] = {}
    for d in days:
        if isinstance(d, dict) and d.get("date"):
            out[str(d["date"])] = d
    return out


def _write_file(path: Path, days: dict[str, dict]) -> Path:
    ordered = [days[k] for k in sorted(days, reverse=True)]
    return save_json(path, {"days": ordered}, indent=None)


def _save_backup(days: dict[str, dict]) -> None:
    """Резервная копия рядом с exe — на случай сноса системы.

    Ошибка записи (папка только для чтения, нет прав) не должна ломать историю.
    """
    backup = default_backup_dir()
    if backup is None or not days:
        return
    try:
        _write_file(backup, days)
    except OSError:
        pass

def _backup_if_missing(days: dict[str, dict]) -> None:
    backup = default_backup_dir()
    if backup is not None and not backup.exists():
        _save_backup(days)


def _fingerprint(day: dict) -> list:
    """Отпечаток дня для определения изменений (дата + треки по порядку)."""
    out = []
    for it in day.get("items") or []:
        for t in it.get("tracks") or []:
            out.append(
                (
                    t.get("id"),
                    t.get("album_id"),
                    t.get("title"),
                    t.get("artists"),
                    t.get("version"),
                    t.get("extra"),
                )
            )
    return out


def load_history(path: Path | None = None) -> list[dict]:
    """Все сохранённые дни, сначала новые (как отдаёт API)."""
    p = Path(path) if path else default_history_path()
    days = _load(p)
    return [days[k] for k in sorted(days, reverse=True)]


def import_history(raw: str | bytes, path: Path | None = None) -> int:
    """Добавляет дни из экспортированного файла в архив.

    Принимает тот же формат, что отдаёт экспорт ({"days": [...]} или список
    дней). Дни сливаются с текущими: новые добавляются, существующие с той же
    датой заменяются импортированными. Возвращает число дней в итоговом архиве.
    """
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"Не JSON: {e.msg}") from e
    days = data.get("days") if isinstance(data, dict) else data
    if not isinstance(days, list):
        raise ValueError("В файле нет списка дней истории")
    fresh = [d for d in days if isinstance(d, dict) and d.get("date")]
    if not fresh:
        raise ValueError("В файле нет ни одного дня истории")
    return len(merge_history(fresh, path))


def _tracks_in(day: dict) -> int:
    return sum(len(it.get("tracks") or []) for it in day.get("items") or [])


def _day_keys(day: dict) -> set[tuple]:
    return {
        (t.get("id"), t.get("album_id"))
        for it in day.get("items") or []
        for t in it.get("tracks") or []
        if t.get("id") is not None
    }


def _merge_day(old: dict, new: dict) -> dict:
    """Свежая версия дня не должна терять уже накопленные треки.

    API Яндекса со временем урезает старые дни: тот же день может прийти
    с меньшим числом треков. Такой ответ не должен затирать архив -- берём
    старую версию, если в ней есть треки, которых в новой нет.
    Уже известные треки в оставшейся (старой) версии тем не менее обновляем
    из свежих данных, если они там есть: иначе в архиве навсегда застревают
    устаревшие поля (например `extra`).
    """
    if not (_day_keys(old) - _day_keys(new)):
        return new
    fresh_by_key = {
        (t.get("id"), t.get("album_id")): t
        for it in new.get("items") or []
        for t in it.get("tracks") or []
    }
    for it in old.get("items") or []:
        for t in it.get("tracks") or []:
            fresh = fresh_by_key.get((t.get("id"), t.get("album_id")))
            if fresh:
                for key in ("title", "artists", "version", "duration_ms", "extra", "available"):
                    if key in fresh:
                        t[key] = fresh[key]
    return old


def merge_history(fresh: list[dict], path: Path | None = None) -> list[dict]:
    """Мержит свежие дни от API в архив и возвращает объединённую историю.

    - новый день — добавляется;
    - существующий день обновляется свежей версией (новые прослушивания,
      названия треков), но только если она не теряет уже накопленные треки;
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
        if old is None:
            days[date] = d
            changed = True
        else:
            merged = _merge_day(old, d)
            if _fingerprint(merged) != _fingerprint(old):
                days[date] = merged
                changed = True
    if changed or not p.exists():
        _write_file(p, days)
        _save_backup(days)
    else:
        # архив есть, но копии рядом с exe может не быть — создаём при первом же запросе
        _backup_if_missing(days)
    return [days[k] for k in sorted(days, reverse=True)]
