"""Профили пользователей: у каждого браузера свои настройки, токен и история.

Профиль определяется cookie ``yambuddy_user`` (id профиля). Данные профиля
лежат в отдельной папке::

    ~/.config/yambuddy/users/<id>/config.json
    ~/.config/yambuddy/users/<id>/history.json
    ...

Текущий профиль запроса хранится в contextvar (его ставит middleware в api.py),
поэтому все ``default_*_path()`` в config.py / history_cache.py / liked_cache.py /
saved.py автоматически смотрят в папку текущего профиля.

Первый запуск (миграция): если в корне уже есть старый config.json (до профилей),
он переносится в профиль ``default``, а первый браузер без cookie привязывается к
нему — так токен и история владельца не теряются. Все следующие браузеры
получают новые пустые профили.
"""
from __future__ import annotations

import contextvars
import json
import re
import secrets
from pathlib import Path

from . import config as _config_mod
from .jsonstore import save_json

# id профиля, соответствующий данным «до профилей» (корневой config.json)
DEFAULT_USER_ID = "default"
COOKIE_NAME = "yambuddy_user"
# Cookie профиля-аккаунта (общий для всех устройств одного uid Яндекса).
# Хранится отдельно от COOKIE_NAME: имя cookie имеет отдельный срок жизни,
# поэтому оба могут сосуществовать в одном браузере.
ACCOUNT_COOKIE_NAME = "yambuddy_account"
# Cookie устройства (браузер/телефон/планшет). У устройства свой id — для
# настроек, которые не должны синхронизироваться между устройствами даже
# внутри одного аккаунта (например, вид списков статистики).
DEVICE_COOKIE_NAME = "yambuddy_device"

# Валидный id: буквы/цифры/дефис/подчёркивание — чтобы не выйти из папки users/
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Текущий профиль запроса (ставится middleware, читается default_*_path)
_current_user: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "yambuddy_current_user", default=None
)
# Текущее устройство запроса (cookie "yambuddy_device"). Нужно для настроек,
# специфичных для устройства, а не для аккаунта.
_current_device: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "yambuddy_current_device", default=None
)
# Папка профилей для текущего запроса (None = обычная users_dir();
# задаётся только для предпросмотра с host=preview)
_current_user_dir: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "yambuddy_current_user_dir", default=None
)


def users_dir() -> Path:
    """Папка всех профилей: <корень>.config/yambuddy/users/."""
    return _config_mod.default_config_root() / "users"


def current_device() -> str | None:
    """id устройства текущего запроса (cookie yambuddy_device), или None."""
    return _current_device.get()


def set_current_device(device_id: str | None) -> contextvars.Token[str | None]:
    return _current_device.set(device_id)


def reset_current_device(token: contextvars.Token[str | None]) -> None:
    _current_device.reset(token)


def device_cookie_value(header: str | None) -> str | None:
    """id устройства из cookie (или None)."""
    raw = _cookie_value(header, DEVICE_COOKIE_NAME)
    if raw and is_valid_user_id(raw):
        return raw
    return None


def device_id_from_request(cookie_header: str | None) -> tuple[str, bool]:
    """Возвращает (id устройства, нужно_ли_ставить cookie).

    У каждого устройства (браузера) свой id — он не привязан к аккаунту
    Яндекса, поэтому даже у разных устройств одного аккаунта настройки
    могут отличаться.
    """
    raw = device_cookie_value(cookie_header)
    if raw:
        return raw, False
    return new_device_id(), True


def new_device_id() -> str:
    return "dev" + secrets.token_hex(8)


def account_user_id(uid: str) -> str:
    """id профиля-аккаунта: один на все устройства одного uid Яндекса."""
    digits = re.sub(r"\D", "", uid or "")
    return f"uid{digits}" if digits else ""


def is_account_user_id(user_id: str) -> bool:
    """Это профиль-аккаунт (uid123), а не одноразовый анонимный профиль?"""
    return bool(user_id) and user_id.startswith("uid") and user_id[3:].isdigit()


def wallet_marker(user_id: str) -> str:
    """Файл-маркер переноса данных из анонимного профиля в профиль-аккаунт."""
    return f".migrated_from_{user_id}"


def _write_marker(path: Path) -> None:
    """Записать файл-маркер переноса (ошибка записи не должна ломать перенос)."""
    try:
        path.write_text("1", encoding="utf-8")
    except OSError:
        pass


def _copy_missing_files(src_dir: Path, dst_dir: Path) -> bool:
    """Скопировать в dst_dir все файлы из src_dir, не перезаписывая существующие.

    Возвращает True, если что-то реально скопировано.
    """
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied = False
    for src in src_dir.iterdir():
        if not src.is_file():
            continue
        dst = dst_dir / src.name
        if dst.exists():
            continue
        try:
            dst.write_bytes(src.read_bytes())
            copied = True
        except OSError:
            continue
    return copied


def migrate_profile_data(source_id: str, target_id: str) -> bool:
    """Одноразово переносит файлы профиля source_id в target_id.

    Нужно при входе в аккаунт: то, что успели накопить в анонимном профиле
    (история, настройки), переезжает в общий профиль-аккаунт. Уже
    существующие в target файлы не перезаписываются. Повторный вызов
    ничего не делает (маркер).
    """
    if not source_id or not target_id or source_id == target_id:
        return False
    if not is_valid_user_id(source_id) or not is_valid_user_id(target_id):
        return False
    src_dir = users_dir() / source_id
    dst_dir = users_dir() / target_id
    if not src_dir.is_dir():
        return False
    marker = dst_dir / wallet_marker(source_id)
    if marker.exists():
        return False
    moved = _copy_missing_files(src_dir, dst_dir)
    _write_marker(marker)
    return moved


def user_dir(user_id: str | None = None) -> Path:
    """Папка профиля (или текущего, если id не передан)."""
    uid = user_id or current_user() or DEFAULT_USER_ID
    if not _ID_RE.match(uid):
        uid = DEFAULT_USER_ID
    base = current_user_dir()
    if base is None:
        base = users_dir()
    return base / uid


def current_user() -> str | None:
    return _current_user.get()


def current_user_dir() -> Path | None:
    """Папка профилей для текущего запроса (None = обычная users_dir())."""
    return _current_user_dir.get()


def set_current_user(
    user_id: str | None, base_dir: Path | None = None
) -> tuple[contextvars.Token[str | None], contextvars.Token[Path | None]]:
    dir_token = _current_user_dir.set(base_dir)
    user_token = _current_user.set(user_id)
    return user_token, dir_token


def reset_current_user(
    token: contextvars.Token[str | None], dir_token: contextvars.Token[Path | None] | None = None
) -> None:
    _current_user.reset(token)
    if dir_token is not None:
        _current_user_dir.reset(dir_token)


def is_valid_user_id(user_id: str) -> bool:
    return bool(_ID_RE.match(user_id or ""))


def new_user_id() -> str:
    return secrets.token_hex(8)


def ensure_user(user_id: str) -> str:
    """Создаёт папку профиля при необходимости и возвращает id."""
    uid = user_id if is_valid_user_id(user_id) else DEFAULT_USER_ID
    (users_dir() / uid).mkdir(parents=True, exist_ok=True)
    return uid


def touch_user(user_id: str) -> str:
    """Как ensure_user, но папка профиля не создаётся.

    Профиль — это виртуальная сущность: папка появляется только тогда,
    когда в неё реально что-то записали (config/history/…). Иначе любой
    заход с браузера без cookie плодит пустые папки: они не различимы
    между собой и только засоряют список сессий.
    """
    return user_id if is_valid_user_id(user_id) else DEFAULT_USER_ID


def ensure_user_in_dir(user_id: str, directory: Path) -> str:
    """Создаёт папку профиля в указанном каталоге (для резолва cookie)."""
    uid = user_id if is_valid_user_id(user_id) else DEFAULT_USER_ID
    (directory / uid).mkdir(parents=True, exist_ok=True)
    return uid


def profile_dir_for(user_id: str, directory: Path) -> Path:
    """Папка профиля внутри указанного каталога (без создания)."""
    uid = user_id if is_valid_user_id(user_id) else DEFAULT_USER_ID
    return directory / uid


def migrate_profiles_to_accounts() -> list[str]:
    """Одноразово сводит уже существующие профили с одним uid в профиль-аккаунт.

    До появления профилей-аккаунтов каждый браузер получал свой профиль. Если в
    нескольких профилях записан один и тот же uid Яндекса — их данные (история,
    настройки, токен) сваливаются в общий профиль ``uid<id>``.
    Повторно не выполняется (общий маркер: файл ``.accounts_migrated``).
    Возвращает id созданных/использованных профилей-аккаунтов.
    """
    root = users_dir()
    if not root.is_dir():
        return []
    marker = root / ".accounts_migrated"
    accounts: dict[str, list[str]] = {}
    for d in root.iterdir():
        if not d.is_dir() or not is_valid_user_id(d.name):
            continue
        cfg_path = d / "config.json"
        if not cfg_path.exists():
            continue
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        uid = str(data.get("uid") or "")
        account_id = account_user_id(uid)
        if account_id and data.get("token"):
            accounts.setdefault(account_id, []).append(d.name)
    result: list[str] = []
    for account_id, names in accounts.items():
        target = root / account_id
        target.mkdir(parents=True, exist_ok=True)
        # сначала самый полный профиль: тот, где больше файлов
        names.sort(key=lambda n: len(list((root / n).iterdir())), reverse=True)
        for name in names:
            if name == account_id:
                continue
            plugin_marker = target / wallet_marker(name)
            if plugin_marker.exists():
                continue
            _copy_missing_files(root / name, target)
            _write_marker(plugin_marker)
        result.append(account_id)
    _write_marker(marker)
    return result


def migrate_legacy_data() -> None:
    """Переносит корневые файлы (до профилей) в профиль default.

    Вызывается один раз при старте. Если ``users/`` ещё нет и в корне есть
    старые файлы — копируем их в ``users/default/``. Оригиналы не удаляем
    (остаются резервной копией). Повторные вызовы безопасны.
    """
    root = _config_mod.default_config_root()
    users_root = users_dir()
    if users_root.exists():
        return  # профили уже заведены — ничего не делаем
    legacy = [
        "config.json",
        "history.json",
        "history.backup.json",
        "liked_albums.json",
        "saved_albums.json",
    ]
    found = [name for name in legacy if (root / name).exists()]
    if not found:
        return
    target = users_root / DEFAULT_USER_ID
    target.mkdir(parents=True, exist_ok=True)
    for name in found:
        src = root / name
        dst = target / name
        if dst.exists():
            continue
        try:
            dst.write_bytes(src.read_bytes())
        except OSError:
            continue


def _binding_marker() -> Path:
    """Файл-маркер: первый браузер уже привязан к профилю default."""
    return users_dir() / ".default_bound"


def needs_first_user_binding() -> bool:
    """Нужно ли привязать этот (безымянный) браузер к профилю default.

    Только один раз: после миграции старых файлов первый браузер без cookie
    наследует данные владельца (default). Дальше — новые чистые профили.
    """
    if _binding_marker().exists():
        return False
    if (users_dir() / DEFAULT_USER_ID / "config.json").exists():
        return True
    root = _config_mod.default_config_root()
    return (root / "config.json").exists() and not users_dir().exists()


def _mark_default_bound_in(directory: Path) -> None:
    _write_marker(directory / ".default_bound")


def _cookie_value(header: str | None, name: str = COOKIE_NAME) -> str | None:
    """Достаёт cookie с указанным именем из заголовка Cookie."""
    if not header:
        return None
    for part in header.split(";"):
        key, _, value = part.strip().partition("=")
        if key == name and value:
            return value.strip().strip('"')
    return None


def account_cookie_value(header: str | None) -> str | None:
    """id профиля-аккаунта из cookie (или None)."""
    raw = _cookie_value(header, ACCOUNT_COOKIE_NAME)
    if raw and is_valid_user_id(raw) and is_account_user_id(raw):
        return raw
    return None


def resolve_user_in_dir(cookie_header: str | None, directory: Path) -> tuple[str, bool]:
    """Как resolve_user_from_request, но только в указанном каталоге профилей.

    Нужно для отдельного хранилища «предпросмотра» (не трогает реальные папки).
    """
    acct = account_cookie_value(cookie_header)
    if acct:
        return ensure_user_in_dir(acct, directory), False
    raw = _cookie_value(cookie_header)
    if raw and is_valid_user_id(raw):
        return ensure_user_in_dir(raw, directory), False
    if not (directory / ".default_bound").exists():
        _mark_default_bound_in(directory)
        return ensure_user_in_dir(DEFAULT_USER_ID, directory), True
    return ensure_user_in_dir(new_user_id(), directory), True


def account_id_for_profile(user_id: str) -> str:
    """Если в профиле есть uid Яндекса (с токеном) — его id профиля-аккаунта."""
    cfg = read_user_config(user_id)
    uid = str(cfg.get("uid") or "")
    if uid and cfg.get("token"):
        return account_user_id(uid)
    return ""


def account_cookie_for_request(cookie_header: str | None) -> str:
    """Какой профиль-аккаунт должна получить эта сессия (если она ещё не в нём)."""
    if account_cookie_value(cookie_header):
        return ""
    raw = _cookie_value(cookie_header)
    if not raw or not is_valid_user_id(raw) or is_account_user_id(raw):
        return ""
    acct = account_id_for_profile(raw)
    if not acct:
        return ""
    migrate_profile_data(raw, acct)
    return ensure_user(acct)


def resolve_user_from_request(cookie_header: str | None) -> tuple[str, bool]:
    """Возвращает (id профиля, нужно_ли_ставить_cookie) по заголовку Cookie.

    Порядок выбора:
    - cookie профиля-аккаунта (yambuddy_account) — общий профиль всех устройств
      одного аккаунта Яндекса;
    - cookie анонимного профиля (yambuddy_user) — свой у каждого устройства;
    - cookie нет (или оно невалидное):
        * если есть «потерянный» профиль default (миграция со старого конфига) —
          привязываем к нему (первый браузер сохраняет данные владельца);
        * иначе выдаём новый id и просим выставить cookie.

    Папка профиля здесь НЕ создаётся (см. touch_user): её создаст первая
    запись данных. Иначе пустые папки-призраки копятся от каждого визита.
    """
    acct = account_cookie_value(cookie_header)
    if acct:
        return touch_user(acct), False
    raw = _cookie_value(cookie_header)
    if raw and is_valid_user_id(raw):
        return touch_user(raw), False
    if needs_first_user_binding():
        _mark_default_bound_in(users_dir())
        return touch_user(DEFAULT_USER_ID), True
    return touch_user(new_user_id()), True


def bind_session_to_account(
    cookie_header: str | None, uid: str
) -> tuple[str, bool]:
    """Привязать текущую сессию к профилю-аккаунту после входа.

    Возвращает (id_профиля_аккаунта, нужно_ли_перевыставить_cookie аккаунта).
    - переносит данные из анонимного профиля сессии в профиль-аккаунт;
    - создаёт профиль-аккаунт, если его ещё нет.
    """
    account_id = account_user_id(uid)
    if not account_id:
        return DEFAULT_USER_ID, False
    current = _cookie_value(cookie_header)
    current_id = current if (current and is_valid_user_id(current)) else ""
    if current_id and current_id != account_id:
        # данные из анонимного профиля переезжают в аккаунт
        migrate_profile_data(current_id, account_id)
    target = ensure_user(account_id)
    return target, account_cookie_value(cookie_header) != account_id


def list_user_ids() -> list[str]:
    """Список существующих профилей (по папкам)."""
    d = users_dir()
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir() if p.is_dir() and is_valid_user_id(p.name))


def read_user_config(user_id: str) -> dict:
    """Читает config.json профиля (или {}), без побочных эффектов."""
    p = users_dir() / user_id / "config.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


# ============================================================
# Сводка по профилям (для админки: список сессий/устройств)
# ============================================================
def _file_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _count_history_days(path: Path) -> int:
    """Сколько дней прослушиваний лежит в history.json (0, если файла нет)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    days = data.get("days") if isinstance(data, dict) else None
    return len(days) if isinstance(days, list) else 0


def _device_entries(profile: Path) -> list[dict]:
    """Файлы настроек устройств профиля: users/<id>/devices/<dev>.json."""
    d = profile / "devices"
    out: list[dict] = []
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.json")):
        data = read_device_settings_file(f)
        out.append({
            "id": f.stem,
            "mtime": _file_mtime(f),
            "stats_default": str(data.get("stats_default") or ""),
            "ip": str(data.get("ip") or ""),
            "name": str(data.get("name") or ""),
            "last_seen": float(data.get("last_seen") or 0),
        })
    out.sort(key=lambda x: (-x["mtime"], x["id"]))
    return out


def read_device_settings_file(path: Path) -> dict:
    """Настройки одного устройства из devices/<id>.json (пустой dict при ошибке)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def remove_user_profile(user_id: str) -> tuple[bool, str]:
    """Удалить профиль со всеми данными (папка целиком).

    Возвращает (удалось, сообщение_об_ошибке). Защищено от удаления
    default (резервная копия владельца после миграции) и некорректных id.
    """
    if not is_valid_user_id(user_id):
        return False, "Некорректный id профиля"
    if user_id == DEFAULT_USER_ID:
        return False, "Профиль default защищён и не может быть удалён"
    root = users_dir() / user_id
    if not root.is_dir():
        return False, "Профиль не найден"
    if not _remove_profile_dir(root):
        return False, "Не удалось удалить папку профиля"
    return True, ""


def device_display_name(device: dict) -> str:
    """Человекочитаемое имя устройства: заданное имя или пустая строка.

    Это только подпись рядом с IP, а не замена IP — IP всегда показывается.
    """
    return str(device.get("name") or "").strip()


def rename_user_device(user_id: str, device_id: str, name: str) -> tuple[bool, str]:
    """Задать/сбросить подпись устройства (телефон, планшет…).

    Пустое имя сбрасывает подпись. Остальные настройки устройства
    (stats_default, ip, last_seen) не меняются.
    """
    if not is_valid_user_id(user_id) or not is_valid_user_id(device_id):
        return False, "Некорректный id профиля или устройства"
    path = users_dir() / user_id / "devices" / f"{device_id}.json"
    if not path.is_file():
        return False, "Устройство не найдено"
    clean = (name or "").strip()
    if len(clean) > 40:
        clean = clean[:40].rstrip()
    data = read_device_settings_file(path)
    if clean:
        data["name"] = clean
    else:
        data.pop("name", None)
    try:
        save_json(path, data)
    except OSError as e:
        return False, f"Не удалось сохранить имя устройства: {e}"
    return True, ""


def remove_user_device(user_id: str, device_id: str) -> tuple[bool, str]:
    """Отвязать устройство от профиля: удалить users/<id>/devices/<dev>.json.

    Возвращает (удалось, сообщение_об_ошибке)."""
    if not is_valid_user_id(user_id) or not is_valid_user_id(device_id):
        return False, "Некорректный id профиля или устройства"
    path = users_dir() / user_id / "devices" / f"{device_id}.json"
    if not path.is_file():
        return False, "Устройство не найдено"
    try:
        path.unlink()
    except OSError as e:
        return False, f"Не удалось удалить файл устройства: {e}"
    return True, ""


def _profile_summary(user_id: str) -> dict:
    """Сводка по одному профилю: токен, история, устройства, размер на диске."""
    root = users_dir() / user_id
    cfg = read_user_config(user_id)
    try:
        files = [p for p in root.rglob("*") if p.is_file()]
    except OSError:
        files = []
    sizes = 0
    newest = 0.0
    for p in files:
        try:
            sizes += p.stat().st_size
        except OSError:
            pass
        newest = max(newest, _file_mtime(p))
    devices = _device_entries(root)
    has_token = bool(cfg.get("token"))
    history_days = _count_history_days(root / "history.json")
    # Профиль считается непустым, если в нём есть данные: токен, история,
    # устройства, любимые/сохранённые альбомы или хоть какой-то другой файл.
    # config.json с одними значениями по умолчанию (пустой token/uid) — это
    # тоже след визита, а не сессия.
    data_files = ("liked_albums.json", "saved_albums.json", "history.backup.json")
    has_data = has_token or history_days or devices or any(
        (root / name).exists() for name in data_files
    )
    other_files = [p for p in files if p.name != "config.json"]
    empty = not (has_data or other_files)
    return {
        "id": user_id,
        "is_account": is_account_user_id(user_id),
        "is_default": user_id == DEFAULT_USER_ID,
        "uid": str(cfg.get("uid") or ""),
        "login": str(cfg.get("login") or ""),
        "has_token": has_token,
        "theme": str(cfg.get("theme") or ""),
        "show_extra": bool(cfg.get("show_extra", True)),
        "history_days": history_days,
        "has_history": (root / "history.json").exists(),
        "devices": devices,
        "files": len(files),
        "size": sizes,
        "empty": empty,
        "updated_at": newest,
    }


def list_profile_summaries(include_empty: bool = False) -> list[dict]:
    """Все профили с краткой сводкой (для админки).

    Сортировка: сначала профили с токеном (аккаунты), внутри — по свежести.
    Список читается с диска, не создаёт папок и не меняет данные.
    Пустые профили-следы по умолчанию не показываем.
    """
    items = [_profile_summary(uid) for uid in list_user_ids()]
    if not include_empty:
        items = [p for p in items if not p["empty"]]
    items.sort(key=lambda x: (not x["has_token"], -x["updated_at"], x["id"]))
    return items


def _remove_profile_dir(root: Path) -> bool:
    """Удалить папку профиля со всем содержимым (только файлы/папки)."""
    try:
        if root.is_dir():
            for p in sorted(root.rglob("*"), key=lambda x: len(x.parts), reverse=True):
                if p.is_file() or p.is_symlink():
                    p.unlink()
                elif p.is_dir():
                    p.rmdir()
            root.rmdir()
        return True
    except OSError:
        return False


def remove_empty_profiles() -> list[str]:
    """Удаляет профили-следы (без токена, истории и устройств).

    Возвращает id удалённых. Не трогает профиль default: он может быть
    резервной копией владельца после миграции.
    """
    removed: list[str] = []
    for uid in list_user_ids():
        if uid == DEFAULT_USER_ID:
            continue
        if not _profile_summary(uid)["empty"]:
            continue
        if _remove_profile_dir(users_dir() / uid):
            removed.append(uid)
    return removed
