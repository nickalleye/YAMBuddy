"""FastAPI-приложение: auth через Device Flow, поиск альбомов, добавление в плейлист.

Сервер слушает только 127.0.0.1 — локально, не наружу.
"""
from __future__ import annotations

import json
import secrets
import tempfile
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import __version__
from . import config, users
from .config import Config, load_config, save_config
from .history_cache import default_history_path, import_history, load_history, merge_history
from .liked_cache import load_liked, save_liked
from .saved import list_saved, remove_album, save_album
from .ym import (
    YMAuthError,
    YMClient,
    YMError,
    album_track_ids,
    album_tracks,
    build_insert_diff,
    cover_url,
    history_stats,
    history_tracks,
    join_artists,
    parse_album_id,
    playlist_existing_keys,
    playlist_tracks,
    track_is_extra,
)

STATIC_DIR = Path(__file__).parent / "static"
ASSETS_DIR = Path(__file__).parent.parent / "assets"

app = FastAPI(title="YAMBuddy", version=__version__)

# Профили: каждый браузер получает свой id (cookie) и свои файлы данных
# (config.json, история, сохранённые/любимые альбомы). Profile id кладётся в
# contextvar, его читают default_*_path() в config.py и соседних модулях.
users.migrate_legacy_data()
# одноразово: профили с одним uid -> общий профиль-аккаунт (uid<id>)
users.migrate_profiles_to_accounts()


def _request_ip(request: Request) -> str:
    """IP клиента для записи в журнал устройства.

    Сначала X-Forwarded-For (если есть), потом реальный адрес соединения.
    127.0.0.1 и ::1 превращаем в "локально" — на том же компе IP бесполезен.
    """
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = fwd or (request.client.host if request.client else "") or ""
    if ip in ("127.0.0.1", "::1", "localhost", "testclient"):
        return "локально"
    return ip


def _remember_device_ip(
    request: Request, user_id: str | None, device_id: str | None
) -> None:
    """Запомнить IP устройства в users/<id>/devices/<dev>.json.

    Вызывается после сброса contextvar, поэтому путь к профилю передаём явно
    (профиль = users/<user_id>). Файл устройства создаём только при реальной
    активности (не на GET /api/config и не на пустой GET /) — иначе каждый
    заходный браузер плодил бы device-файл. Если файл устройства уже есть,
    обновляем IP, но не чаще раза в час.
    """
    if not user_id or not device_id:
        return
    if not users.is_valid_user_id(user_id) or not users.is_valid_user_id(device_id):
        return
    ip = _request_ip(request)
    if not ip:
        return
    now = time.time()
    profile_dir = users.users_dir() / user_id
    dev_file = profile_dir / "devices" / f"{device_id}.json"
    path = request.url.path
    is_passive = path in ("/api/config", "/", "/favicon.ico") or path.startswith("/static")
    try:
        data = config.load_device_settings_at(profile_dir, device_id)
        prev = str(data.get("ip") or "")
        seen = float(data.get("last_seen") or 0)
        if not dev_file.exists() and is_passive:
            return  # не создаём файл устройства на пустой визит
        if prev == ip and now - seen < 3600:
            return
        data["ip"] = ip
        data["last_seen"] = now
        config.save_device_settings_at(profile_dir, device_id, data)
    except OSError:
        pass


@app.middleware("http")
async def _user_profile_middleware(request: Request, call_next):
    if request.url.path.startswith("/static") or request.url.path in ("/favicon.ico",):
        return await call_next(request)
    # Отдельное хранилище для предпросмотра (host=preview): не трогает реальные папки
    preview_dir = request.scope.get("yambuddy_preview_dir")
    account_to_set: str | None = None
    # Устройство (браузер/телефон/планшет): свой id в cookie — для настроек,
    # которые не синхронизируются между устройствами одного аккаунта.
    device_id, device_to_set = users.device_id_from_request(request.headers.get("cookie"))
    try:
        if isinstance(preview_dir, Path):
            user_id, set_cookie = users.resolve_user_in_dir(
                request.headers.get("cookie"), preview_dir
            )
        else:
            # Старый анонимный профиль с токеном/uid → переключаем на профиль-аккаунт
            # (одноразово на каждое устройство — потом у него есть cookie аккаунта)
            account_to_set = users.account_cookie_for_request(
                request.headers.get("cookie")
            )
            if account_to_set:
                user_id, set_cookie = account_to_set, False
            else:
                user_id, set_cookie = users.resolve_user_from_request(
                    request.headers.get("cookie")
                )
    except OSError:
        # не смогли прочитать/создать папку профиля — работаем с корнем
        user_id, set_cookie = None, False
    token, dir_token = users.set_current_user(
        user_id, preview_dir if isinstance(preview_dir, Path) else None
    )
    dev_token = users.set_current_device(device_id)
    try:
        response = await call_next(request)
    finally:
        users.reset_current_user(token, dir_token)
        users.reset_current_device(dev_token)
    # IP устройства пишем после ответа (не тратим время запроса) и только для
    # известного профиля: в предпросмотре и до первого входа профиля может не быть.
    try:
        _remember_device_ip(request, user_id, device_id)
    except OSError:
        pass
    if device_to_set and device_id:
        _set_cookie(response, users.DEVICE_COOKIE_NAME, device_id)
    if set_cookie and user_id:
        _set_cookie(response, users.COOKIE_NAME, user_id)
    if account_to_set:
        _set_account_cookie(response, account_to_set)
    return response


def _set_cookie(response: Response, name: str, value: str) -> None:
    """Долгоживущая cookie профиля/аккаунта/устройства (httponly, same-site lax)."""
    response.set_cookie(
        name,
        value,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=10 * 365 * 24 * 3600,
    )


def _set_account_cookie(response: Response, user_id: str) -> None:
    """Cookie профиля-аккаунта (общий на все устройства одного uid)."""
    _set_cookie(response, users.ACCOUNT_COOKIE_NAME, user_id)


@app.middleware("http")
async def _preview_host_middleware(request: Request, call_next):
    """host=preview: отдельное хранилище профилей для локального предпросмотра."""
    if (request.url.hostname or "").lower() == "preview":
        try:
            base = Path(tempfile.gettempdir()) / "yambuddy-preview"
            base.mkdir(parents=True, exist_ok=True)
            request.scope["yambuddy_preview_dir"] = base
        except OSError:
            pass
    return await call_next(request)


# ============================================================
# Модели запросов
# ============================================================
class ConfigPayload(BaseModel):
    token: str = ""
    uid: str = ""


class SettingsPayload(BaseModel):
    stats_default: str | None = None  # compact | extended | large (None = не менять)
    show_extra: bool | None = None  # помечать доп. треки (None = не менять)
    theme: str | None = None  # "" (стандартная) | "yandex" (None = не менять)


class AddPayload(BaseModel):
    album: str = ""
    album_id: int | None = None
    playlist_kind: int | str | None = None
    skip_existing: bool = True
    at_end: bool = True
    track_ids: list[int] | None = None


class CreatePlaylistPayload(BaseModel):
    title: str = ""
    visibility: str = "private"


class PlaylistPayload(BaseModel):
    playlist_kind: int | str | None = None
    title: str = ""  # для переименования
    confirm: bool = False  # для удаления


# ============================================================
# Аутентификация (Device Flow) — состояние в памяти, по профилям
# ============================================================
_auth_lock = threading.Lock()
_auth_states: dict[str, dict] = {}


def _new_auth_state() -> dict:
    return {
        "device_code": None,
        "user_code": None,
        "verification_url": None,
        "expires_at": 0.0,
        "interval": 5,
        "status": "idle",  # idle | pending | done | error
        "error": None,
        "token": None,
        "uid": None,
        "account_id": None,  # профиль-аккаунт после входа (uid123)
    }


def _auth_state_for(user_id: str | None) -> dict:
    key = user_id or ""
    with _auth_lock:
        st = _auth_states.get(key)
        if st is None:
            st = _new_auth_state()
            _auth_states[key] = st
        return st


def _client_from_config() -> YMClient:
    cfg = load_config()
    return YMClient(token=cfg.token, uid=cfg.uid)


def _require_client() -> tuple[Config, YMClient]:
    """Конфиг и клиент с токеном; без токена — 401."""
    cfg = load_config()
    if not cfg.token:
        raise HTTPException(status_code=401, detail="Нужна авторизация")
    return cfg, YMClient(token=cfg.token, uid=cfg.uid)


def _http_error(e: YMError) -> HTTPException:
    """Преобразует ошибки API Яндекса в HTTP-ответы."""
    if isinstance(e, YMAuthError):
        return HTTPException(status_code=401, detail=str(e))
    return HTTPException(status_code=502, detail=str(e))


def _fetch_album(album: str = "", album_id: int | None = None) -> dict:
    """Загружает альбом по ID или ссылке; без ID — 400, если не найден — 404."""
    aid = album_id or parse_album_id(album)
    if aid is None:
        raise HTTPException(status_code=400, detail="Укажите ID альбома или ссылку на него")
    try:
        return YMClient().album_with_tracks(aid)
    except YMError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ============================================================
# Config
# ============================================================
@app.get("/api/config")
def get_config() -> dict:
    cfg = load_config()
    return {
        "config": {
            "uid": cfg.uid,
            "login": cfg.login,
            # вид статистики по умолчанию: настройка устройства, не аккаунта
            "stats_default": config.stats_default_for_device(),
            "show_extra": cfg.show_extra,
            "theme": cfg.theme,
        },
        "have_token": bool(cfg.token),
        "path": cfg.path,
        "version": __version__,
    }


@app.put("/api/config")
def put_config(payload: ConfigPayload) -> dict:
    cfg = load_config()
    cfg.token = payload.token
    cfg.uid = payload.uid
    p = save_config(cfg)
    return {"saved": True, "path": str(p)}


@app.put("/api/settings")
def put_settings(payload: SettingsPayload) -> dict:
    cfg = load_config()
    stats_default = config.stats_default_for_device()
    if payload.stats_default is not None:
        # вид статистики запоминается только для этого устройства (не для аккаунта)
        stats_default = config.set_stats_default_for_device(payload.stats_default)
    if payload.show_extra is not None:
        cfg.show_extra = payload.show_extra
    if payload.theme is not None:
        cfg.theme = payload.theme if payload.theme in ("", "yandex") else ""
    p = save_config(cfg)
    return {
        "saved": True,
        "stats_default": stats_default,
        "show_extra": cfg.show_extra,
        "theme": cfg.theme,
        "path": str(p),
    }


# ============================================================
# Auth: Device Flow
# ============================================================
@app.post("/api/auth/start")
def auth_start(request: Request) -> dict:
    """Запросить device code и начать фоновый опрос токена."""
    user_id = users.current_user()
    state = _auth_state_for(user_id)
    # какая cookie пришла с запросом — нужна, чтобы после входа переехать в профиль-аккаунт
    cookie_header = request.headers.get("cookie")
    with _auth_lock:
        if state["status"] == "pending" and time.time() < state["expires_at"]:
            return {
                "user_code": state["user_code"],
                "verification_url": state["verification_url"],
                "expires_in": max(0, int(state["expires_at"] - time.time())),
                "interval": state["interval"],
            }

        device_id = secrets.token_hex(5)
        try:
            code = YMClient().request_device_code(device_id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"Не удалось получить код: {e}")

        state.update(
            device_code=code.get("device_code"),
            user_code=code.get("user_code"),
            verification_url=code.get("verification_url") or "https://ya.ru/device",
            expires_at=time.time() + float(code.get("expires_in") or 300),
            interval=float(code.get("interval") or 5),
            status="pending",
            error=None,
            token=None,
            uid=None,
        )
        device_code = state["device_code"]
        interval = state["interval"]
        deadline = state["expires_at"]

    def poll() -> None:
        client = YMClient()
        while time.time() < deadline:
            time.sleep(interval)
            try:
                tok = client.poll_device_token(device_code)
            except Exception as e:  # noqa: BLE001
                with _auth_lock:
                    state["status"] = "error"
                    state["error"] = str(e)
                return
            if tok:
                token = tok.get("access_token") or ""
                if not token:
                    continue
                try:
                    client.token = token
                    uid = client.fetch_uid()
                except Exception as e:  # noqa: BLE001
                    with _auth_lock:
                        state["status"] = "error"
                        state["error"] = f"Токен получен, но uid не получен: {e}"
                    return
                try:
                    login = client.fetch_login()
                except Exception as e:  # noqa: BLE001
                    # без логина вход всё равно считается успешным
                    print(f"YAMBuddy: логин не получен: {e}")
                    login = ""
                # Профиль-аккаунт: общий для всех устройств одного uid
                account_id, _ = users.bind_session_to_account(
                    cookie_header, uid
                )
                token_ctx, dir_ctx = users.set_current_user(account_id)
                try:
                    cfg = load_config()
                    cfg.token = token
                    cfg.uid = uid
                    cfg.login = login
                    save_config(cfg)
                finally:
                    users.reset_current_user(token_ctx, dir_ctx)
                with _auth_lock:
                    state["status"] = "done"
                    state["token"] = token
                    state["uid"] = uid
                    state["account_id"] = account_id
                return

        with _auth_lock:
            if state["status"] == "pending":
                state["status"] = "error"
                state["error"] = "Код истёк, попробуйте снова"

    threading.Thread(target=poll, daemon=True).start()
    return {
        "user_code": state["user_code"],
        "verification_url": state["verification_url"],
        "expires_in": int(code.get("expires_in") or 300),
        "interval": state["interval"],
    }


@app.get("/api/auth/status")
def auth_status(request: Request, response: Response) -> dict:
    user_id = users.current_user()
    state = _auth_state_for(user_id)
    with _auth_lock:
        st = dict(state)
    if st["status"] == "done":
        account_id = st.get("account_id")
        if account_id and users.account_cookie_value(request.headers.get("cookie")) != account_id:
            _set_account_cookie(response, account_id)
    cfg = load_config()
    return {
        "status": st["status"],
        "error": st["error"],
        "user_code": st["user_code"] if st["status"] == "pending" else None,
        "verification_url": st["verification_url"] if st["status"] == "pending" else None,
        "have_token": bool(cfg.token),
        "uid": cfg.uid,
        "login": cfg.login,
    }


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict:
    # токен живёт в профиле-аккаунте (общий для всех устройств)
    account_cookie = users.account_cookie_value(request.headers.get("cookie"))
    cfg_target = account_cookie or users.current_user()
    token_ctx, dir_ctx = users.set_current_user(cfg_target)
    try:
        cfg = load_config()
        cfg.token = ""
        cfg.uid = ""
        cfg.login = ""
        save_config(cfg)
    finally:
        users.reset_current_user(token_ctx, dir_ctx)
    user_id = users.current_user()
    state = _auth_state_for(user_id)
    with _auth_lock:
        state.update(status="idle", error=None, token=None, uid=None, account_id=None)
    if account_cookie:
        response.delete_cookie(users.ACCOUNT_COOKIE_NAME, path="/")
    return {"ok": True}


# ============================================================
# Поиск альбомов (без токена)
# ============================================================
@app.get("/api/search")
def search(q: str = "", limit: int = 10) -> dict:
    q = (q or "").strip()
    if not q:
        return {"albums": []}
    # Прямой URL или ID — сразу отдаём альбом
    album_id = parse_album_id(q)
    if album_id is not None:
        return {"albums": [_album_brief(_fetch_album(album_id=album_id))]}
    try:
        results = YMClient().search_albums(q)
    except YMError as e:
        raise _http_error(e)
    return {"albums": [_album_brief(a) for a in results[:limit]]}


def _album_brief(a: dict) -> dict:
    artists = join_artists(a.get("artists"))
    return {
        "id": a.get("id"),
        "title": a.get("title"),
        "artists": artists,
        "year": a.get("year"),
        "track_count": a.get("trackCount"),
    }


# ============================================================
# История прослушивания
# ============================================================
def _load_history_days(client: YMClient) -> list[dict]:
    """Свежие дни из API + названия треков + объединение с локальным архивом."""
    tabs = client.music_history(full_models_count=500)
    days = history_tracks(tabs)
    _fill_history_titles(client, days)
    try:
        return merge_history(days)
    except OSError:
        # архив недоступен для записи — просто отдаём свежие дни
        return days


@app.get("/api/history")
def history(limit_days: int = 14) -> dict:
    """История прослушивания: дни с контекстами и треками."""
    _cfg, client = _require_client()
    try:
        all_days = _load_history_days(client)
    except YMError as e:
        raise _http_error(e)
    if limit_days:
        # limit_days — сколько последних дней показать; история идёт от новых к старым
        all_days = all_days[: max(0, limit_days)]
    total = sum(len(it["tracks"]) for d in all_days for it in d["items"])
    return {"days": all_days, "tracks_total": total}


# ============================================================
# Экспорт/импорт локального архива истории
# ============================================================
@app.get("/api/history/export")
def history_export() -> Response:
    """Отдать локальный архив истории как файл (для переноса на другую машину)."""
    days = load_history()
    if not days:
        raise HTTPException(status_code=404, detail="История пуста — экспортировать нечего")
    body = json.dumps({"days": days}, ensure_ascii=False, indent=1)
    stamp = time.strftime("%Y-%m-%d")
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="yambuddy-history-{stamp}.json"'},
    )


@app.post("/api/history/import")
async def history_import(request: Request) -> dict:
    """Залить ранее экспортированный файл истории: дни сливаются с текущим архивом."""
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=400, detail="Пустой файл")
    try:
        total = import_history(raw)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Не удалось записать архив: {e}")
    return {"days_total": total, "path": str(default_history_path())}


# ============================================================
# Статистика прослушиваний
# ============================================================
@app.get("/api/history-stats")
def history_stats_endpoint(period: str = "all", big: bool = False) -> dict:
    """Топы треков/исполнителей/альбомов по истории прослушиваний."""
    big_covers = bool(big)
    _cfg, client = _require_client()
    try:
        all_days = _load_history_days(client)
    except YMError as e:
        raise _http_error(e)
    period_days = {"today": 1, "7d": 7, "all": None}.get(period or "all")
    stats = history_stats(all_days, period_days, big_covers=big_covers)
    # названия и обложки альбомов для топа (если не пришли из истории)
    for alb in stats["top_albums"]:
        try:
            full = client.album_with_tracks(alb["album_id"])
            alb["title"] = full.get("title") or alb.get("title") or ""
            alb["artists"] = join_artists(full.get("artists"))
            if not alb.get("cover"):
                alb["cover"] = cover_url(
                    full.get("coverUri") or full.get("cover"),
                    "400x400" if big_covers else "200x200",
                )
        except YMError:
            pass
    return stats


def _fill_history_titles(client: YMClient, days: list[dict]) -> None:
    """Добирает названия/артистов треков истории через /tracks/ (пачками)."""
    missing = []
    seen: set[tuple[int, int]] = set()
    for d in days:
        for it in d["items"]:
            for t in it["tracks"]:
                key = (t["id"], t["album_id"])
                if not t.get("title") and key not in seen:
                    seen.add(key)
                    missing.append(key)
    if not missing:
        return
    try:
        raw = client.tracks_by_ids(missing)
    except YMError:
        return
    by_key = {}
    for r in raw:
        tid = r.get("realId") or r.get("id")
        albums = r.get("albums") or []
        aid = r.get("album_id") or r.get("albumId") or (albums[0].get("id") if albums and isinstance(albums[0], dict) else None)
        if tid and aid:
            by_key[(int(tid), int(aid))] = r
    for d in days:
        for it in d["items"]:
            for t in it["tracks"]:
                if t.get("title"):
                    continue
                r = by_key.get((t["id"], t["album_id"]))
                if not r:
                    continue
                t["title"] = r.get("title") or ""
                t["version"] = r.get("version") or ""
                t["extra"] = track_is_extra(r)
                artists_raw = r.get("artists") or []
                t["artists"] = join_artists(artists_raw)
                t["artist_covers"] = {
                    a.get("name", ""): cover_url(a.get("cover"), "200x200")
                    for a in artists_raw
                    if a.get("name")
                }
                albums_raw = r.get("albums") or []
                if albums_raw and isinstance(albums_raw[0], dict):
                    t["album_cover"] = cover_url(
                        albums_raw[0].get("cover") or albums_raw[0].get("coverUri"), "200x200"
                    )
                t["duration_ms"] = r.get("durationMs") or 0
                t["available"] = r.get("available", True)


# ============================================================
# Сохранённые альбомы (локальный кэш)
# ============================================================
@app.get("/api/saved")
def saved_list() -> dict:
    return {"albums": list_saved()}


class SaveAlbumPayload(BaseModel):
    album: str = ""
    album_id: int | None = None


@app.post("/api/saved")
def saved_add(payload: SaveAlbumPayload) -> dict:
    aid = payload.album_id or parse_album_id(payload.album)
    if aid is None:
        raise HTTPException(status_code=400, detail="Укажите ID альбома или ссылку на него")
    alb = _fetch_album(album_id=aid)
    brief = _album_brief(alb)
    items = save_album(brief)
    return {"saved": True, "album": brief, "albums": items}


@app.delete("/api/saved/{album_id}")
def saved_delete(album_id: int) -> dict:
    return {"ok": True, "albums": remove_album(album_id)}


@app.get("/api/liked-albums")
def liked_albums() -> dict:
    """Альбомы, отмеченные лайком (сердечком) в Яндекс Музыке.

    Свежий список сохраняется как полный снимок: снятые лайки исчезают.
    Если Яндекс недоступен — отдаём последний сохранённый снимок.
    """
    _cfg, client = _require_client()
    try:
        liked = client.liked_album_ids()
        ids = [int(x["id"]) for x in liked]
        full = client.albums_by_ids(ids) if ids else []
    except YMAuthError as e:
        raise _http_error(e)
    except YMError as e:
        cached = load_liked()
        if cached:
            return {"albums": cached, "cached": True}
        raise _http_error(e)
    by_id = {a.get("id"): a for a in full}
    albums = []
    for x in liked:
        a = by_id.get(x["id"])
        if not a:
            continue
        b = _album_brief(a)
        b["liked_at"] = x.get("timestamp")
        albums.append(b)
    try:
        save_liked(albums)
    except OSError:
        pass  # снимок не сохранился — список всё равно отдаём
    return {"albums": albums, "cached": False}


# ============================================================
# Плейлисты
# ============================================================
@app.get("/api/playlists")
def playlists() -> dict:
    cfg, client = _require_client()
    try:
        items = client.list_playlists()
    except YMError as e:
        raise _http_error(e)
    return {
        "playlists": [_playlist_brief(p) for p in items],
        "uid": cfg.uid,
    }


def _playlist_brief(p: dict, title: str = "", visibility: str = "") -> dict:
    """Краткое описание плейлиста для ответа API (title/visibility — запасные)."""
    return {
        "kind": p.get("kind"),
        "title": p.get("title") or title,
        "track_count": p.get("trackCount") or 0,
        "revision": p.get("revision"),
        "visibility": p.get("visibility") or visibility,
    }


@app.post("/api/playlists")
def create_playlist(payload: CreatePlaylistPayload) -> dict:
    """Создать новый плейлист в аккаунте пользователя."""
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Введите название плейлиста")
    visibility = payload.visibility if payload.visibility in ("private", "public") else "private"
    _cfg, client = _require_client()
    try:
        pl = client.create_playlist(title, visibility)
    except YMError as e:
        raise _http_error(e)
    return _playlist_brief(pl, title=title, visibility=visibility)


@app.post("/api/playlists/rename")
def rename_playlist_endpoint(payload: PlaylistPayload) -> dict:
    """Переименовать выбранный плейлист."""
    if payload.playlist_kind in (None, ""):
        raise HTTPException(status_code=400, detail="Выберите плейлист")
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Введите название плейлиста")
    _cfg, client = _require_client()
    try:
        pl = client.rename_playlist(payload.playlist_kind, title)
    except YMError as e:
        raise _http_error(e)
    out = _playlist_brief(pl, title=title)
    out["kind"] = out["kind"] or payload.playlist_kind
    return out


@app.post("/api/playlists/delete")
def delete_playlist_endpoint(payload: PlaylistPayload) -> dict:
    """Удалить выбранный плейлист (требует confirm=true)."""
    if payload.playlist_kind in (None, ""):
        raise HTTPException(status_code=400, detail="Выберите плейлист")
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Нужно подтверждение")
    _cfg, client = _require_client()
    try:
        ok = client.delete_playlist(payload.playlist_kind)
    except YMError as e:
        raise _http_error(e)
    if not ok:
        raise HTTPException(status_code=502, detail="Яндекс не подтвердил удаление плейлиста")
    return {"deleted": True, "kind": payload.playlist_kind}


# ============================================================
# Содержимое плейлиста (для просмотра)
# ============================================================
@app.get("/api/playlist-tracks")
def playlist_tracks_endpoint(kind: int | str | None = None) -> dict:
    if kind in (None, ""):
        raise HTTPException(status_code=400, detail="Выберите плейлист")
    _cfg, client = _require_client()
    try:
        pl = client.get_playlist(kind)
    except YMError as e:
        raise _http_error(e)
    return {
        "title": pl.get("title"),
        "revision": pl.get("revision"),
        "tracks": playlist_tracks(pl),
    }


# ============================================================
# Очистка плейлиста
# ============================================================
class ClearPayload(BaseModel):
    playlist_kind: int | str | None = None
    confirm: bool = False


@app.post("/api/clear-playlist")
def clear_playlist_endpoint(payload: ClearPayload) -> dict:
    """Удалить все треки из выбранного плейлиста (требует confirm=true)."""
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="Нужно подтверждение")
    if payload.playlist_kind in (None, ""):
        raise HTTPException(status_code=400, detail="Выберите плейлист")
    _cfg, client = _require_client()
    try:
        removed, title = client.clear_playlist(payload.playlist_kind)
    except YMError as e:
        raise _http_error(e)
    return {"cleared": True, "removed": removed, "playlist_title": title}


# ============================================================
# Добавление альбома в плейлист
# ============================================================
def _resolve_playlist(payload: AddPayload, client: YMClient) -> dict:
    if payload.playlist_kind in (None, ""):
        raise HTTPException(status_code=400, detail="Выберите плейлист")
    try:
        return client.get_playlist(payload.playlist_kind)
    except YMError as e:
        raise _http_error(e)


@app.post("/api/add")
def add(payload: AddPayload) -> dict:
    _cfg, client = _require_client()
    album = _fetch_album(payload.album, payload.album_id)
    pl = _resolve_playlist(payload, client)

    existing = playlist_existing_keys(pl)
    playlist_len = len(pl.get("tracks") or [])
    at = playlist_len if payload.at_end else 0

    diff, added, skipped = build_insert_diff(
        album, existing, skip_existing=payload.skip_existing, at=at, track_ids=payload.track_ids
    )
    summary = {
        "album": _album_brief(album),
        "playlist_title": pl.get("title"),
        "tracks_total": len(album_track_ids(album)),
        "added": 0,
        "skipped": skipped,
    }
    if not diff:
        return summary

    revision = int(pl.get("revision") or 1)
    try:
        client.change_playlist(payload.playlist_kind or "", diff, revision)
    except YMError as e:
        raise _http_error(e)

    summary["added"] = added
    return summary


@app.get("/api/album-tracks")
def album_tracks_endpoint(album: str = "", album_id: int | None = None) -> dict:
    """Список треков альбома с флагом extra (live/demo/remix/интро) и признаком already."""
    alb = _fetch_album(album, album_id)
    return {"album": _album_brief(alb), "tracks": album_tracks(alb)}


# ============================================================
# Админка: список сессий (профилей и устройств) + управление
# ============================================================
@app.get("/api/admin/sessions")
def admin_sessions(include_empty: bool = False) -> dict:
    """Профили (сессии/аккаунты) с устройствами — для вкладки «Сессии».

    Пока без пароля. Токены не отдаём (только has_token).
    include_empty=true — показать и пустые профили-следы.
    """
    try:
        profiles = users.list_profile_summaries(include_empty=include_empty)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Не удалось прочитать профили: {e}")
    return {
        "profiles": profiles,
        "current": users.current_user(),
        "current_device": users.current_device(),
        "users_dir": str(users.users_dir()),
    }


class AdminDeletePayload(BaseModel):
    profile_id: str = ""
    device_id: str = ""


@app.post("/api/admin/delete-profile")
def admin_delete_profile(payload: AdminDeletePayload) -> dict:
    """Удалить профиль со всеми данными (папка целиком).

    Свою текущую сессию удалить нельзя — иначе браузер потеряет профиль и
    заведёт новый с нуля. Сначала переключись на другой аккаунт/браузер.
    """
    target = (payload.profile_id or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Не указан профиль")
    if target == users.current_user():
        raise HTTPException(status_code=400, detail="Нельзя удалить текущую сессию")
    ok, err = users.remove_user_profile(target)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "Не удалось удалить профиль")
    return {"ok": True, "deleted": target}


class AdminDeviceRenamePayload(BaseModel):
    profile_id: str = ""
    device_id: str = ""
    name: str = ""


@app.post("/api/admin/rename-device")
def admin_rename_device(payload: AdminDeviceRenamePayload) -> dict:
    """Задать (или сбросить пустым именем) подпись устройства.

    Подпись идёт в дополнение к IP, а не вместо него: IP всё равно
    показывается в списке сессий.
    """
    profile_id = (payload.profile_id or "").strip()
    device_id = (payload.device_id or "").strip()
    if not profile_id or not device_id:
        raise HTTPException(status_code=400, detail="Не указаны профиль или устройство")
    ok, err = users.rename_user_device(profile_id, device_id, payload.name)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "Не удалось сохранить имя устройства")
    return {
        "ok": True,
        "profile_id": profile_id,
        "device_id": device_id,
        "name": (payload.name or "").strip()[:40],
    }


@app.post("/api/admin/delete-device")
def admin_delete_device(payload: AdminDeletePayload) -> dict:
    """Отвязать устройство от профиля (удалить его настройки/IP).

    Текущее устройство удалить нельзя: устройство = cookie этого браузера,
    оно может продолжать писать данные (настройки вида статистики).
    """
    profile_id = (payload.profile_id or "").strip()
    device_id = (payload.device_id or "").strip()
    if not profile_id or not device_id:
        raise HTTPException(status_code=400, detail="Не указаны профиль или устройство")
    if profile_id == users.current_user() and device_id == users.current_device():
        raise HTTPException(status_code=400, detail="Нельзя удалить текущее устройство")
    ok, err = users.remove_user_device(profile_id, device_id)
    if not ok:
        raise HTTPException(status_code=400, detail=err or "Не удалось удалить устройство")
    return {"ok": True, "profile_id": profile_id, "device_id": device_id}


# ============================================================
# Статика
# ============================================================
@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico")
def favicon() -> FileResponse:
    return FileResponse(ASSETS_DIR / "YAMB.ico")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
