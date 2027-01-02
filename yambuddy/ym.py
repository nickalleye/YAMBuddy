"""HTTP-клиент к api.music.yandex.net + OAuth Device Flow.

Чтение (поиск, альбомы) доступно без токена, все мутации плейлистов требуют
OAuth-токен (`Authorization: OAuth <token>`).
"""
from __future__ import annotations

import datetime
import json
import re
from collections.abc import Iterable
from typing import Any

import requests

from . import __version__

API_BASE = "https://api.music.yandex.net"
OAUTH_BASE = "https://oauth.yandex.ru"

# Публичные креды официального Android-приложения Яндекс.Музыки
# (совпадают с теми, что встроены в yandex-music-api).
CLIENT_ID = "23cabbbdc6cd418abb4b39c32c41195d"
CLIENT_SECRET = "53bc75238f0c4d08a118e51fe9203300"

HEADERS = {
    "X-Yandex-Music-Client": "YandexMusicAndroid/24023621",
    "User-Agent": f"YAMBuddy/{__version__}",
}


class YMError(RuntimeError):
    """Ошибка API Яндекс.Музыки."""


class YMAuthError(YMError):
    """Ошибка авторизации (401 / ownerOtherwiseUserBindingError)."""


class YMClient:
    def __init__(self, token: str = "", uid: str = "", timeout: float = 15.0) -> None:
        self.token = token
        self.uid = uid
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    # ------------------------------------------------------------ базовая обёртка
    def _headers(self, auth: bool = True) -> dict[str, str]:
        h = {k: v for k, v in self.session.headers.items()}
        if auth and self.token:
            h["Authorization"] = f"OAuth {self.token}"
        return h

    def _request(self, method: str, url: str, auth: bool = True, **kwargs: Any) -> Any:
        resp = self.session.request(
            method, url, headers=self._headers(auth), timeout=self.timeout, **kwargs
        )
        try:
            data = resp.json()
        except ValueError:
            data = None

        if resp.status_code >= 400:
            err = (data or {}).get("error") if isinstance(data, dict) else None
            name = err.get("name") if isinstance(err, dict) else None
            message = err.get("message") if isinstance(err, dict) else None
            msg = f"HTTP {resp.status_code}"
            if name:
                msg += f" {name}"
            if message:
                msg += f": {message}"
            if resp.status_code == 401 or name in {"ownerOtherwiseUserBindingError", "unauthorized"}:
                raise YMAuthError(msg)
            raise YMError(msg)

        return data

    # ------------------------------------------------------------ OAuth Device Flow
    def request_device_code(self, device_id: str, device_name: str = "YAMBuddy") -> dict:
        resp = requests.post(
            f"{OAUTH_BASE}/device/code",
            data={
                "client_id": CLIENT_ID,
                "device_id": device_id,
                "device_name": device_name,
            },
            timeout=self.timeout,
        )
        data = resp.json()
        if resp.status_code >= 400:
            raise YMError(f"device/code: {data}")
        return data

    def poll_device_token(self, device_code: str) -> dict | None:
        """Один опрос /token. Возвращает None, пока пользователь не подтвердил код."""
        resp = requests.post(
            f"{OAUTH_BASE}/token",
            data={
                "grant_type": "device_code",
                "code": device_code,
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
            timeout=self.timeout,
        )
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400:
            if "authorization_pending" in str(data):
                return None
            raise YMError(f"token: {data.get('error', resp.status_code)} {data.get('error_description', '')}")
        return data

    # ------------------------------------------------------------ Account
    def account_status(self) -> dict:
        data = self._request("GET", f"{API_BASE}/account/status")
        return (data or {}).get("result", {})

    def fetch_uid(self) -> str:
        status = self.account_status()
        uid = (status.get("account") or {}).get("uid")
        if not uid:
            raise YMError("Не удалось получить uid аккаунта из /account/status")
        self.uid = str(uid)
        return self.uid

    def fetch_login(self) -> str:
        """Логин аккаунта (без пароля/почты) из /account/status.

        Возвращает пустую строку, если API логин не отдал.
        """
        status = self.account_status()
        account = status.get("account") or {}
        return str(account.get("login") or "")

    # ------------------------------------------------------------ Поиск / альбомы
    def search_albums(self, text: str, page: int = 0) -> list[dict]:
        data = self._request(
            "GET",
            f"{API_BASE}/search",
            auth=False,
            params={"text": text, "type": "album", "page": page, "nocorrect": "false"},
        )
        result = (data or {}).get("result", {})
        albums = ((result.get("albums") or {}).get("results")) or []
        return albums

    def album_with_tracks(self, album_id: int | str) -> dict:
        data = self._request("GET", f"{API_BASE}/albums/{album_id}/with-tracks", auth=False)
        result = (data or {}).get("result")
        if not result or result.get("error") or "title" not in result:
            raise YMError(f"Альбом {album_id} не найден")
        return result

    def liked_album_ids(self) -> list[dict]:
        """Альбомы, отмеченные лайком: [{id, timestamp}, ...] (сначала новые)."""
        if not self.uid:
            self.fetch_uid()
        data = self._request("GET", f"{API_BASE}/users/{self.uid}/likes/albums")
        result = (data or {}).get("result") or []
        if not isinstance(result, list):
            return []
        out = []
        for x in result:
            if isinstance(x, dict) and x.get("id") is not None:
                out.append(x)
        out.sort(key=lambda x: str(x.get("timestamp") or ""), reverse=True)
        return out

    def albums_by_ids(self, album_ids: list[int]) -> list[dict]:
        """Пакетный запрос альбомов по ID (пачками по 50)."""
        out: list[dict] = []
        for i in range(0, len(album_ids), 50):
            chunk = album_ids[i : i + 50]
            data = self._request(
                "GET",
                f"{API_BASE}/albums",
                auth=False,
                params={"album-ids": ",".join(str(a) for a in chunk)},
            )
            res = (data or {}).get("result") or []
            if isinstance(res, list):
                out.extend(x for x in res if isinstance(x, dict))
        return out

    # ------------------------------------------------------------ История
    def music_history(self, full_models_count: int = 0) -> list[dict]:
        """История прослушивания: список дней ('historyTabs')."""
        data = self._request(
            "GET",
            f"{API_BASE}/music-history",
            params={"fullModelsCount": full_models_count},
        )
        result = (data or {}).get("result") or {}
        tabs = result.get("historyTabs") or []
        return tabs if isinstance(tabs, list) else []

    def tracks_by_ids(self, pairs: list[tuple[int, int]]) -> list[dict]:
        """Запрос треков по списку (track_id, album_id). Возвращает сырые модели."""
        if not pairs:
            return []
        out: list[dict] = []
        # API принимает track-ids=id:album через запятую; пачками по 50
        for i in range(0, len(pairs), 50):
            chunk = pairs[i : i + 50]
            ids = ",".join(f"{tid}:{aid}" for tid, aid in chunk)
            data = self._request("GET", f"{API_BASE}/tracks/", params={"track-ids": ids})
            res = (data or {}).get("result") or []
            if isinstance(res, list):
                out.extend(x for x in res if isinstance(x, dict))
        return out

    # ------------------------------------------------------------ Плейлисты
    def list_playlists(self) -> list[dict]:
        if not self.uid:
            self.fetch_uid()
        data = self._request("GET", f"{API_BASE}/users/{self.uid}/playlists/list")
        result = (data or {}).get("result") or []
        return result if isinstance(result, list) else []

    def get_playlist(self, kind: int | str) -> dict:
        data = self._request("GET", f"{API_BASE}/users/{self.uid}/playlists/{kind}")
        return (data or {}).get("result") or {}

    def create_playlist(self, title: str, visibility: str = "private") -> dict:
        if not self.uid:
            self.fetch_uid()
        data = self._request(
            "POST",
            f"{API_BASE}/users/{self.uid}/playlists/create",
            data={"title": title, "visibility": visibility},
        )
        return (data or {}).get("result") or {}

    def rename_playlist(self, kind: int | str, name: str) -> dict:
        if not self.uid:
            self.fetch_uid()
        data = self._request(
            "POST",
            f"{API_BASE}/users/{self.uid}/playlists/{kind}/name",
            data={"value": name},
        )
        return (data or {}).get("result") or {}

    def delete_playlist(self, kind: int | str) -> bool:
        if not self.uid:
            self.fetch_uid()
        data = self._request(
            "POST",
            f"{API_BASE}/users/{self.uid}/playlists/{kind}/delete",
        )
        if isinstance(data, dict):
            return data.get("result") == "ok"
        return data == "ok"

    def clear_playlist(self, kind: int | str) -> tuple[int, str]:
        """Удаляет все треки плейлиста. Возвращает (сколько удалено, название)."""
        if not self.uid:
            self.fetch_uid()
        pl = self.get_playlist(kind)
        title = pl.get("title") or ""
        n = len(pl.get("tracks") or [])
        if n:
            diff = [{"op": "delete", "from": 0, "to": n}]
            self.change_playlist(kind, diff, int(pl.get("revision") or 1))
        return n, title

    def change_playlist(self, kind: int | str, diff: list[dict], revision: int) -> dict:
        if not self.uid:
            self.fetch_uid()
        data = self._request(
            "POST",
            f"{API_BASE}/users/{self.uid}/playlists/{kind}/change",
            data={"kind": str(kind), "revision": str(revision), "diff": _json(diff)},
        )
        return (data or {}).get("result") or {}


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def join_artists(artists: Iterable[dict] | None) -> str:
    """Имена исполнителей через запятую."""
    return ", ".join(
        a.get("name", "") for a in (artists or []) if isinstance(a, dict) and a.get("name")
    )


def _playlist_item_track(item: dict) -> tuple[int | None, int | None, dict]:
    """Разбирает элемент трека плейлиста (вложенный или плоский формат).

    Возвращает (track_id, album_id, объект с полями трека); id могут
    быть None, если в элементе их нет.
    """
    nested = item.get("track")
    inner: dict[str, Any] = nested if isinstance(nested, dict) else item
    tid = inner.get("realId") or inner.get("id") or item.get("id")
    aid = (
        inner.get("album_id")
        or inner.get("albumId")
        or item.get("album_id")
        or item.get("albumId")
    )
    if not aid:
        albums = inner.get("albums") or []
        if albums and isinstance(albums[0], dict):
            aid = albums[0].get("id")
    return (int(tid) if tid else None, int(aid) if aid else None, inner)


# ------------------------------------------------------------ разбор URL/ID
_ALBUM_URL_RE = re.compile(r"/album/(\d+)")


def parse_album_id(value: str) -> int | None:
    """Принимает '32274221' или 'https://music.yandex.ru/album/32274221'."""
    value = (value or "").strip()
    if not value:
        return None
    m = _ALBUM_URL_RE.search(value)
    if m:
        return int(m.group(1))
    if value.isdigit():
        return int(value)
    return None


def album_track_ids(album: dict) -> list[tuple[int, int]]:
    """Возвращает [(track_id, album_id), ...] в порядке томов/треков."""
    album_id = int(album["id"])
    out: list[tuple[int, int]] = []
    for volume in album.get("volumes") or []:
        for track in volume or []:
            tid = track.get("realId") or track.get("id")
            if tid:
                out.append((int(tid), album_id))
    return out


# Нейтральные обозначения версии: это не доп. версия, а обычный трек.
_VERSION_NEUTRAL_RE = re.compile(
    r"(album\s+version|original\s+version|original|single\s+version|single|"
    r"radio\s+edit|radio\s+version|альбом(ная)?\s+версия|оригинал(ьная)?\s+версия|сингл)",
    re.IGNORECASE,
)

def track_is_extra(track: dict) -> bool:
    """Доп. трек по разметке Яндекса: только служебные поля, без разбора названия.

    Признаки: `type != "music"` (интро/комментарий), заполненное поле `version`
    (кроме нейтральных «Album Version», «Original», «Single»). Текст в скобках
    в названии ("Fuzzorgasm (Keep On Screaming)") и слова вроде "live" в самом
    названии игнорируются — это авторские названия.
    """
    if (track.get("type") or "") == "comment":
        return True
    version = track.get("version")
    if isinstance(version, str) and version.strip() and not _VERSION_NEUTRAL_RE.fullmatch(version.strip()):
        return True
    return False


def album_tracks(album: dict) -> list[dict]:
    """Плоский список треков альбома для UI (порядок сохраняется)."""
    album_id = int(album["id"])
    artists_fallback = join_artists(album.get("artists"))
    out: list[dict] = []
    idx = 0
    for volume in album.get("volumes") or []:
        for track in volume or []:
            tid = track.get("realId") or track.get("id")
            if not tid:
                continue
            idx += 1
            artists = join_artists(track.get("artists")) or artists_fallback
            out.append(
                {
                    "index": idx,
                    "id": int(tid),
                    "album_id": album_id,
                    "title": track.get("title") or "",
                    "version": track.get("version") or "",
                    "artists": artists,
                    "duration_ms": track.get("durationMs") or 0,
                    "extra": track_is_extra(track),
                    "available": track.get("available", True),
                }
            )
    return out


def _playlist_track_keys(playlist: dict) -> set[tuple[int, int]]:
    keys: set[tuple[int, int]] = set()
    for item in playlist.get("tracks") or []:
        if not isinstance(item, dict):
            continue
        tid, aid, _ = _playlist_item_track(item)
        if tid and aid:
            keys.add((tid, aid))
    return keys


def build_insert_diff(
    album: dict,
    existing_keys: Iterable[tuple[int, int]] | None = None,
    skip_existing: bool = True,
    at: int = 0,
    track_ids: Iterable[int] | None = None,
) -> tuple[list[dict], int, int]:
    """Строит diff для вставки альбома в плейлист.

    Возвращает (diff, added_count, skipped_count). Порядок треков альбома
    сохраняется; `at` — индекс, куда вставить первый трек (0 = начало,
    len(плейлиста) = в конец). `track_ids` — если задано, добавлять только
    эти треки (в порядке альбома).
    """
    existing = set(existing_keys or [])
    selected = {int(t) for t in track_ids} if track_ids is not None else None
    tracks = album_track_ids(album)
    to_add: list[dict] = []
    skipped = 0
    for tid, aid in tracks:
        if selected is not None and tid not in selected:
            continue
        if skip_existing and (tid, aid) in existing:
            skipped += 1
            continue
        to_add.append({"id": tid, "albumId": aid})
    diff: list[dict] = []
    if to_add:
        diff.append({"op": "insert", "at": at, "tracks": to_add})
    return diff, len(to_add), skipped


def playlist_existing_keys(playlist: dict) -> set[tuple[int, int]]:
    return _playlist_track_keys(playlist)


def cover_url(cover: dict | None, size: str = "200x200") -> str:
    """Строит URL картинки из объекта cover ({uri: .../%%}) или строки coverUri."""
    if not cover:
        return ""
    uri = cover.get("uri") if isinstance(cover, dict) else str(cover)
    if not uri:
        return ""
    if not uri.startswith("http"):
        uri = "https://" + uri
    if "%%" in uri:
        uri = uri.replace("%%", size)
    return uri


def _cover_400(url: str) -> str:
    """Вариант уже построенного URL обложки в 400x400 (для крупных значков)."""
    if not url:
        return ""
    # в URL может встречаться "200x200"; разворачиваем только последнее вхождение
    idx = url.rfind("200x200")
    if idx < 0:
        return url
    return url[:idx] + "400x400" + url[idx + len("200x200") :]


def history_stats(
    days: list[dict], period_days: int | None = None, big_covers: bool = False
) -> dict:
    """Статистика прослушиваний по дням истории (топ треков/исполнителей/альбомов).

    `days` — результат `history_tracks()`. `period_days` — ограничить календарными
    последними N днями (None — все, что есть). Дни истории — календарные даты
    "YYYY-MM-DD", и API отдаёт их с пропусками (дней без прослушиваний там просто
    нет), поэтому «сегодня = первый день истории» неверно: берём только дни,
    которые попадают в [today - (N-1), today] по реальной дате.
    """
    days = list(days or [])
    if period_days:
        today = datetime.date.today()
        since = today - datetime.timedelta(days=period_days - 1)

        def in_period(d: dict) -> bool:
            day = _parse_day(d.get("date"))
            return day is not None and since <= day <= today

        days = [d for d in days if in_period(d)]
    total = 0
    total_ms = 0
    track_counts: dict[tuple[int, int], dict] = {}
    artist_counts: dict[str, int] = {}
    artist_covers: dict[str, str] = {}
    album_counts: dict[int, dict] = {}
    album_covers: dict[int, str] = {}
    for d in days:
        for it in d.get("items") or []:
            for t in it.get("tracks") or []:
                total += 1
                total_ms += t.get("duration_ms") or 0
                key = (t["id"], t["album_id"])
                rec = track_counts.setdefault(
                    key,
                    {
                        "id": t["id"],
                        "album_id": t["album_id"],
                        "title": t.get("title") or "",
                        "version": t.get("version") or "",
                        "artists": t.get("artists") or "",
                        "count": 0,
                        "duration_ms": t.get("duration_ms") or 0,
                    },
                )
                rec["count"] += 1
                artists = t.get("artists") or ""
                for a in [x.strip() for x in artists.split(",") if x.strip()]:
                    artist_counts[a] = artist_counts.get(a, 0) + 1
                for name, url in (t.get("artist_covers") or {}).items():
                    if url and not artist_covers.get(name):
                        artist_covers[name] = url
                if t.get("album_cover") and not album_covers.get(t["album_id"]):
                    album_covers[t["album_id"]] = t["album_cover"]
                alb = album_counts.setdefault(
                    t["album_id"],
                    {"album_id": t["album_id"], "title": "", "artists": "", "count": 0},
                )
                alb["count"] += 1
    top_tracks = sorted(track_counts.values(), key=lambda r: (-r["count"], r["title"]))[:20]
    top_artists = sorted(
        (
            {"name": n, "count": c, "cover": artist_covers.get(n, "")}
            for n, c in artist_counts.items()
        ),
        key=lambda r: (-r["count"], r["name"]),
    )[:20]
    for alb in album_counts.values():
        cover = album_covers.get(alb["album_id"], "")
        alb["cover"] = _cover_400(cover) if big_covers else cover
    top_albums = sorted(album_counts.values(), key=lambda r: (-r["count"], r["album_id"]))[:20]
    if big_covers:
        top_artists = [{**a, "cover": _cover_400(a.get("cover", ""))} for a in top_artists]
    return {
        "tracks_total": total,
        "duration_ms": total_ms,
        "days_count": len(days),
        "top_tracks": top_tracks,
        "top_artists": top_artists,
        "top_albums": top_albums,
    }


def playlist_tracks(playlist: dict) -> list[dict]:
    """Список треков плейлиста для UI: id, album_id, title, version, artists, duration_ms."""
    out: list[dict] = []
    for item in playlist.get("tracks") or []:
        if not isinstance(item, dict):
            continue
        tid, aid, inner = _playlist_item_track(item)
        if not tid:
            continue
        out.append(
            {
                "id": tid,
                "album_id": aid,
                "title": inner.get("title") or "",
                "version": inner.get("version") or "",
                "artists": join_artists(inner.get("artists")),
                "duration_ms": inner.get("durationMs") or 0,
            }
        )
    return out


def _parse_day(value: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def history_tracks(history_tabs: list[dict]) -> list[dict]:
    """Плоский список треков из истории прослушивания для UI.

    Возвращает дни: [{"date": "2026-12-06", "items": [{"context_type": ...,
    "context_title": ..., "tracks": [track, ...]}]}], где track — как в album_tracks:
    id, album_id, title, artists, duration_ms, extra, available.
    """
    out: list[dict] = []
    for tab in history_tabs or []:
        date = tab.get("date") or ""
        items_out: list[dict] = []
        for item in tab.get("items") or []:
            ctx = item.get("context") or {}
            ctype = ctx.get("type") or "other"
            cdata = (ctx.get("data") or {})
            ctitle = _history_context_title(ctype, cdata)
            tracks_out: list[dict] = []
            for tr in item.get("tracks") or []:
                data = tr.get("data") or {}
                iid = data.get("itemId") or {}
                tid = iid.get("trackId")
                aid = iid.get("albumId")
                if not tid or not aid:
                    continue
                fm = data.get("fullModel") or {}
                artists = join_artists(fm.get("artists"))
                artist_covers = {
                    a.get("name", ""): cover_url(a.get("cover"), "200x200")
                    for a in (fm.get("artists") or [])
                    if a.get("name")
                }
                albums = fm.get("albums") or []
                album_cover = ""
                if albums and isinstance(albums[0], dict):
                    album_cover = cover_url(albums[0].get("cover") or albums[0].get("coverUri"), "200x200")
                tracks_out.append(
                    {
                        "id": int(tid),
                        "album_id": int(aid),
                        "title": fm.get("title") or "",
                        "version": fm.get("version") or "",
                        "artists": artists,
                        "duration_ms": fm.get("durationMs") or 0,
                        "extra": track_is_extra(fm),
                        "available": fm.get("available", True),
                        "artist_covers": artist_covers,
                        "album_cover": album_cover,
                    }
                )
            if tracks_out:
                items_out.append(
                    {
                        "context_type": ctype,
                        "context_title": ctitle,
                        "tracks": tracks_out,
                    }
                )
        if items_out:
            out.append({"date": date, "items": items_out})
    return out


def _history_context_title(ctype: str, cdata: dict) -> str:
    """Человекочитаемое название контекста (альбом / артист / плейлист)."""
    fm = cdata.get("fullModel") or {}
    if ctype == "album":
        alb = fm.get("album") or {}
        return alb.get("title") or ""
    if ctype == "artist":
        art = fm.get("artist") or {}
        return art.get("name") or ""
    if ctype == "playlist":
        pl = fm.get("playlist") or {}
        return pl.get("title") or ""
    if ctype == "track":
        cur = fm.get("track") or {}
        return cur.get("title") or ""
    return ""
