"""Загрузка/сохранение конфига (токен, uid) в JSON.

Путь по умолчанию: ~/.config/yambuddy/config.json (Linux/macOS),
%APPDATA%/YAMBuddy/config.json (Windows).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

APP_NAME = "yambuddy"


@dataclass
class Config:
    token: str = ""
    uid: str = ""
    stats_default: str = ""  # compact | extended | large (пусто = по умолчанию)
    show_extra: bool = True  # помечать доп. треки (бейдж «доп.» и снятая галочка)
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
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    cfg = Config.from_dict(data)
    cfg.path = str(p)
    return cfg


def save_config(cfg: Config, path: Path | None = None) -> Path:
    p = Path(path) if path else (Path(cfg.path) if cfg.path else default_config_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    cfg.path = str(p)
    return p
