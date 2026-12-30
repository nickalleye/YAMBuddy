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


@dataclass
class Config:
    token: str = ""
    uid: str = ""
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
            stats_default=str(data.get("stats_default") or ""),
            show_extra=bool(data.get("show_extra", True)),
            theme=str(data.get("theme") or ""),
        )


def default_config_path() -> Path:
    if os.name == "nt":  # Windows
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / "YAMBuddy" / "config.json"
        return Path.home() / "AppData" / "Roaming" / "YAMBuddy" / "config.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / APP_NAME / "config.json"
    return Path.home() / ".config" / APP_NAME / "config.json"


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
