"""Загрузка/сохранение конфига (токен, uid) в JSON.

Путь по умолчанию: ~/.config/yambuddy/config.json (Linux/macOS),
%APPDATA%/YAMBuddy/config.json (Windows).
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .jsonstore import load_json, save_json

APP_NAME = "yambuddy"
# Допустимые значения вида списков статистики (stats_default)
STATS_VIEWS = ("compact", "extended", "large")


def valid_stats_view(value: str | None) -> str:
    """Вернуть допустимый вид статистики или пустую строку."""
    return value if value in STATS_VIEWS else ""


@dataclass
class Config:
    token: str = ""
    uid: str = ""
    login: str = ""  # логин аккаунта (для подписи в админке/сессиях)
    stats_default: str = ""  # compact | extended | large (пусто = по умолчанию)
    show_extra: bool = True  # помечать доп. треки (бейдж «доп.» и снятая галочка)
    theme: str = ""  # цветовая схема: пусто = стандартная, yandex = чёрно-жёлтая
    path: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("path", None)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> Config:
        return cls(
            token=str(data.get("token") or ""),
            uid=str(data.get("uid") or ""),
            login=str(data.get("login") or ""),
            stats_default=str(data.get("stats_default") or ""),
            show_extra=bool(data.get("show_extra", True)),
            theme=str(data.get("theme") or ""),
        )


def default_config_root() -> Path:
    """Корневая папка данных (до профилей): ~/.config/yambuddy или %APPDATA%/YAMBuddy."""
    if os.name == "nt":  # Windows
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / "YAMBuddy"
        return Path.home() / "AppData" / "Roaming" / "YAMBuddy"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".config" / APP_NAME


# Настройки, специфичные для устройства (не общие для аккаунта):
# stats_default, вид списков статистики. Хранятся отдельным файлом в папке
# профиля: users/<id>/devices/<device_id>.json
_DEVICES_SUBDIR = "devices"


def default_device_settings_path(device_id: str | None = None) -> Path:
    """Файл настроек устройства (или корневой, если профиль/устройство не известны)."""
    from . import users

    dev = device_id or users.current_device()
    base = default_config_path().parent
    if dev and users.is_valid_user_id(dev):
        return base / _DEVICES_SUBDIR / f"{dev}.json"
    return base / "device_settings.json"


def load_device_settings(path: Path | None = None, device_id: str | None = None) -> dict:
    """Настройки устройства (плоский dict), без побочных эффектов."""
    p = Path(path) if path else default_device_settings_path(device_id)
    data = load_json(p, {})
    return data if isinstance(data, dict) else {}


def load_device_settings_at(profile_dir: Path, device_id: str) -> dict:
    """Настройки устройства в конкретной папке профиля (без contextvar)."""
    p = profile_dir / _DEVICES_SUBDIR / f"{device_id}.json"
    data = load_json(p, {})
    return data if isinstance(data, dict) else {}


def save_device_settings_at(profile_dir: Path, device_id: str, data: dict) -> Path:
    """Сохранить настройки устройства в конкретной папке профиля (без contextvar)."""
    return save_json(profile_dir / _DEVICES_SUBDIR / f"{device_id}.json", data)


def save_device_settings(data: dict, path: Path | None = None, device_id: str | None = None) -> Path:
    p = Path(path) if path else default_device_settings_path(device_id)
    return save_json(p, data)


def stats_default_for_device(device_id: str | None = None) -> str:
    """stats_default именно этого устройства.

    Своё значение есть только у устройства, где его выбрали. Пока его нет —
    берём значение из config.json профиля (старые установки до настройки по
    устройствам, чтобы не терять выбор на текущем устройстве).
    Пустая строка = «не задано».
    """
    ds = load_device_settings(device_id=device_id).get("stats_default")
    if isinstance(ds, str) and ds in STATS_VIEWS:
        return ds
    return valid_stats_view(load_config().stats_default)


def set_stats_default_for_device(value: str, device_id: str | None = None) -> str:
    """Запомнить вид статистики для устройства; возвращает сохранённое значение."""
    v = valid_stats_view(value)
    data = load_device_settings(device_id=device_id)
    data["stats_default"] = v
    save_device_settings(data, device_id=device_id)
    return v


def default_config_path() -> Path:
    """config.json текущего профиля (или корневой, если профиль не задан)."""
    from . import users

    base = users.current_user_dir()
    if base is not None:
        return base / "config.json"
    uid = users.current_user()
    if uid:
        return default_config_root() / "users" / uid / "config.json"
    return default_config_root() / "config.json"


def load_config(path: Path | None = None) -> Config:
    p = Path(path) if path else default_config_path()
    if not p.exists():
        cfg = Config()
        cfg.path = str(p)
        return cfg
    data = load_json(p, {})
    cfg = Config.from_dict(data if isinstance(data, dict) else {})
    cfg.path = str(p)
    return cfg


def save_config(cfg: Config, path: Path | None = None) -> Path:
    p = Path(path) if path else (Path(cfg.path) if cfg.path else default_config_path())
    save_json(p, cfg.to_dict())
    cfg.path = str(p)
    return p
