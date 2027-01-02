"""Быстрые проверки без обращения к сети: разбор ID, сборка diff."""
from __future__ import annotations

from yambuddy.ym import (
    album_track_ids,
    album_tracks,
    build_insert_diff,
    parse_album_id,
    playlist_existing_keys,
    track_is_extra,
)


def test_parse_album_id():
    assert parse_album_id("32274221") == 32274221
    assert parse_album_id("https://music.yandex.ru/album/32274221") == 32274221
    assert parse_album_id("https://music.yandex.ru/album/43723917/track/155229443") == 43723917
    assert parse_album_id("  ") is None
    assert parse_album_id("not an album") is None


def _album(tracks_per_volume: list[list[int]]) -> dict:
    return {
        "id": 100,
        "volumes": [
            [{"id": tid, "realId": tid} for tid in vol] for vol in tracks_per_volume
        ],
    }


def test_album_track_ids_order():
    album = _album([[1, 2], [3]])
    assert album_track_ids(album) == [(1, 100), (2, 100), (3, 100)]


def test_build_diff_insert_all():
    album = _album([[1, 2, 3]])
    diff, added, skipped = build_insert_diff(album, existing_keys=set(), at=5)
    assert added == 3 and skipped == 0
    assert diff == [
        {
            "op": "insert",
            "at": 5,
            "tracks": [
                {"id": 1, "albumId": 100},
                {"id": 2, "albumId": 100},
                {"id": 3, "albumId": 100},
            ],
        }
    ]


def test_build_diff_skips_existing():
    album = _album([[1, 2, 3]])
    diff, added, skipped = build_insert_diff(album, existing_keys={(2, 100)})
    assert added == 2 and skipped == 1
    tracks = diff[0]["tracks"]
    assert [t["id"] for t in tracks] == [1, 3]


def test_build_diff_all_existing():
    album = _album([[1, 2]])
    diff, added, skipped = build_insert_diff(album, existing_keys={(1, 100), (2, 100)})
    assert diff == [] and added == 0 and skipped == 2


def test_build_diff_track_ids_subset():
    album = _album([[1, 2, 3, 4]])
    diff, added, skipped = build_insert_diff(album, existing_keys=set(), track_ids=[4, 2])
    assert added == 2 and skipped == 0
    # порядок альбома сохраняется, даже если ids пришли в другом порядке
    assert [t["id"] for t in diff[0]["tracks"]] == [2, 4]


def test_track_is_extra():
    assert track_is_extra({"type": "comment", "title": "интро"})
    assert track_is_extra({"type": "music", "title": "Song", "version": "Live"})
    assert track_is_extra({"type": "music", "title": "Song", "version": "Dubman Remix"})
    assert track_is_extra({"type": "music", "title": "Song", "version": "Bonus Track"})
    assert not track_is_extra({"type": "music", "title": "Song"})
    assert not track_is_extra({"type": "music", "title": "Song", "version": "Album Version"})
    assert not track_is_extra({"type": "music", "title": "Song", "version": "Original Version"})
    assert not track_is_extra({"type": "music", "title": "Song", "version": "Radio Edit"})
    # любая непустая пометка version — доп. версия
    assert track_is_extra({"title": "Train Kept a Rollin'", "version": "Album OutTake"})
    assert track_is_extra({"title": "Magic Me", "version": "Pre-LP Audition Tape"})
    assert track_is_extra({"title": "Hello It's Me", "version": "Mono Single Mix"})
    assert track_is_extra({"title": "Why Is It Me", "version": 'Early Version of "Lemming Song"'})
    # название не разбираем: ни скобки, ни слова в нём не влияют
    assert not track_is_extra({"title": "Fuzzorgasm (Keep On Screaming)"})
    assert not track_is_extra({"title": "At Times We Live Alone"})
    assert not track_is_extra({"title": "Song (Live)"})
    assert not track_is_extra({"title": "Song (Abbey Road Version)"})
    assert not track_is_extra({"title": "Tolly Cobbold Bonus Track"})


def test_album_tracks_flags_extra():
    album = {
        "id": 100,
        "artists": [{"name": "Artist"}],
        "volumes": [
            [
                {"id": 1, "title": "Song", "type": "music"},
                {"id": 2, "title": "Song (Live)", "type": "music", "version": "Live"},
                {"id": 3, "title": "Интро", "type": "comment"},
            ]
        ],
    }
    tracks = album_tracks(album)
    assert [t["index"] for t in tracks] == [1, 2, 3]
    assert [t["extra"] for t in tracks] == [False, True, True]
    assert tracks[0]["artists"] == "Artist"


def test_playlist_existing_keys():
    pl = {"tracks": [{"id": 1, "album_id": 100}, {"id": 2, "albumId": 100}]}
    assert playlist_existing_keys(pl) == {(1, 100), (2, 100)}


def test_saved_albums_roundtrip(tmp_path):
    from yambuddy.saved import list_saved, remove_album, save_album

    p = tmp_path / "saved.json"
    assert list_saved(p) == []
    items = save_album({"id": 1, "title": "A", "artists": "X"}, p)
    items = save_album({"id": 2, "title": "B", "artists": "Y"}, p)
    assert [x["id"] for x in items] == [2, 1]
    # повторное сохранение id=1 обновляет запись без дублей
    # повторное сохранение не дублирует
    items = save_album({"id": 1, "title": "A2", "artists": "X"}, p)
    assert len(items) == 2 and next(x for x in items if x["id"] == 1)["title"] == "A2"
    items = remove_album(2, p)
    assert [x["id"] for x in items] == [1]
    assert list_saved(p)[0]["title"] == "A2"


def test_history_tracks_parses_days():
    from yambuddy.ym import history_tracks

    tabs = [
        {
            "date": "2026-12-06",
            "items": [
                {
                    "context": {
                        "type": "album",
                        "data": {"fullModel": {"album": {"title": "Alb"}}},
                    },
                    "tracks": [
                        {
                            "type": "track",
                            "data": {
                                "itemId": {"trackId": "10", "albumId": "20"},
                                "fullModel": {
                                    "id": "10",
                                    "realId": "10",
                                    "title": "Song",
                                    "durationMs": 60000,
                                    "artists": [{"name": "A"}],
                                },
                            },
                        }
                    ],
                },
                {"context": {"type": "other"}, "tracks": []},
            ],
        }
    ]
    days = history_tracks(tabs)
    assert len(days) == 1 and days[0]["date"] == "2026-12-06"
    it = days[0]["items"][0]
    assert it["context_type"] == "album" and it["context_title"] == "Alb"
    t = it["tracks"][0]
    assert (t["id"], t["album_id"], t["title"], t["artists"]) == (10, 20, "Song", "A")


def test_history_stats_tops():
    import datetime as dt

    from yambuddy.ym import history_stats

    today = dt.date.today()
    yesterday = today - dt.timedelta(days=1)
    days = [
        {
            "date": today.isoformat(),
            "items": [
                {
                    "tracks": [
                        {"id": 1, "album_id": 10, "title": "A", "artists": "X, Y", "duration_ms": 1000},
                        {"id": 2, "album_id": 10, "title": "B", "artists": "X", "duration_ms": 2000},
                    ]
                }
            ],
        },
        {
            "date": yesterday.isoformat(),
            "items": [
                {"tracks": [{"id": 1, "album_id": 10, "title": "A", "artists": "X, Y", "duration_ms": 1000}]},
                {"tracks": [{"id": 3, "album_id": 20, "title": "C", "artists": "Y", "duration_ms": 3000}]},
            ],
        },
    ]
    st = history_stats(days)
    assert st["tracks_total"] == 4 and st["duration_ms"] == 7000 and st["days_count"] == 2
    assert st["top_tracks"][0]["id"] == 1 and st["top_tracks"][0]["count"] == 2
    assert st["top_artists"][0] == {"name": "X", "count": 3, "cover": ""}
    assert st["top_albums"][0]["album_id"] == 10 and st["top_albums"][0]["count"] == 3
    # «Сегодня» — только календарный сегодняшний день
    st1 = history_stats(days, period_days=1)
    assert st1["tracks_total"] == 2 and st1["days_count"] == 1
    # «7 дней» захватывает оба дня
    st7 = history_stats(days, period_days=7)
    assert st7["tracks_total"] == 4 and st7["days_count"] == 2
    # если в последний день истории прослушиваний не было — пусто
    old = [{"date": (today - dt.timedelta(days=30)).isoformat(), "items": days[1]["items"]}]
    st0 = history_stats(old, period_days=1)
    assert st0["tracks_total"] == 0 and st0["top_tracks"] == []


def test_history_cache_merges_days(tmp_path):
    from yambuddy.history_cache import load_history, merge_history

    p = tmp_path / "history.json"

    def day(date, tid):
        return {
            "date": date,
            "items": [{"tracks": [{"id": tid, "album_id": 1, "title": f"T{tid}", "artists": "X"}]}],
        }

    # первый запрос: два дня
    out = merge_history([day("2026-12-20", 1), day("2026-12-26", 2)], p)
    assert [d["date"] for d in out] == ["2026-12-26", "2026-12-20"]
    # следующий день: API отдаёт только 26 и 27 — день 20 остаётся в архиве
    out = merge_history([day("2026-12-26", 2), day("2026-12-27", 3)], p)
    assert [d["date"] for d in out] == ["2026-12-27", "2026-12-26", "2026-12-20"]
    # старый ответ не удаляет более новый день
    out = merge_history([day("2026-12-20", 1), day("2026-12-26", 2)], p)
    assert [d["date"] for d in out] == ["2026-12-27", "2026-12-26", "2026-12-20"]
    # день с новыми прослушиваниями обновляется
    out = merge_history(
        [{"date": "2026-12-27", "items": [{"tracks": [
            {"id": 3, "album_id": 1, "title": "T3", "artists": "X"},
            {"id": 4, "album_id": 1, "title": "T4", "artists": "X"},
        ]}]}],
        p,
    )
    assert len(out[0]["items"][0]["tracks"]) == 2
    assert [d["date"] for d in load_history(p)] == ["2026-12-27", "2026-12-26", "2026-12-20"]


def test_clear_playlist_diff_shape():
    # diff на очистку: delete по индексам [from, to)
    from yambuddy.ym import YMClient

    calls = []

    class Fake(YMClient):
        def get_playlist(self, kind):
            return {"title": "T", "revision": 7, "tracks": [{"id": 1}, {"id": 2}, {"id": 3}]}

        def change_playlist(self, kind, diff, revision):  # type: ignore[override]
            calls.append((kind, diff, revision))
            return {}

    n, title = Fake(token="x", uid="1").clear_playlist("5")
    assert n == 3 and title == "T"
    assert calls == [("5", [{"op": "delete", "from": 0, "to": 3}], 7)]


def test_clear_playlist_empty():
    from yambuddy.ym import YMClient

    class Fake(YMClient):
        def get_playlist(self, kind):
            return {"title": "T", "revision": 1, "tracks": []}

        def change_playlist(self, *a, **kw):  # type: ignore[override]
            raise AssertionError("не должен вызываться")

    assert Fake(token="x", uid="1").clear_playlist("5") == (0, "T")


def test_playlist_existing_keys_nested():
    # Формат полного плейлиста: треки вложены в item["track"] с albums[].id
    pl = {
        "tracks": [
            {"id": 157796096, "track": {"id": "157796096", "realId": "157796096", "albums": [{"id": 44758773}]}},
            {"id": 155225617, "track": {"id": "155225617", "albums": [{"id": 43722223}]}},
        ]
    }
    assert playlist_existing_keys(pl) == {(157796096, 44758773), (155225617, 43722223)}


def test_config_stats_default_roundtrip(tmp_path):
    from yambuddy.config import Config, load_config, save_config

    p = tmp_path / "config.json"
    cfg = load_config(p)
    assert cfg.stats_default == ""
    assert cfg.show_extra is True  # по умолчанию доп. треки помечаются
    cfg.token = "tok"
    cfg.stats_default = "large"
    cfg.show_extra = False
    save_config(cfg, p)
    again = load_config(p)
    assert again.token == "tok" and again.stats_default == "large"
    assert again.show_extra is False
    # старый конфиг без поля — не падает, пометка включена
    p.write_text('{"token": "t"}', encoding="utf-8")
    assert load_config(p).stats_default == ""
    assert load_config(p).show_extra is True
    assert Config.from_dict({}).stats_default == ""
    assert Config.from_dict({}).show_extra is True


def test_history_backup_restores_when_main_file_lost(tmp_path, monkeypatch):
    from yambuddy import history_cache

    main_file = tmp_path / "cfg" / "history.json"
    backup_file = tmp_path / "exe" / "history.backup.json"
    monkeypatch.setattr(history_cache, "default_backup_dir", lambda: backup_file)

    def day(date, tid):
        return {"date": date, "items": [{"tracks": [{"id": tid, "album_id": 1, "title": f"T{tid}", "artists": "X"}]}]}

    out = history_cache.merge_history([day("2026-12-20", 1)], main_file)
    assert [d["date"] for d in out] == ["2026-12-20"]
    assert backup_file.exists()

    # основной файл снесён (переустановка/снос системы) — читается бэкап
    main_file.unlink()
    restored = history_cache.load_history(main_file)
    assert [d["date"] for d in restored] == ["2026-12-20"]

    # новый день дописывается к восстановленной истории и снова бэкапится
    out = history_cache.merge_history([day("2026-12-21", 2)], main_file)
    assert [d["date"] for d in out] == ["2026-12-21", "2026-12-20"]
    assert "2026-12-21" in backup_file.read_text(encoding="utf-8")

    # при запуске из исходников бэкап не создаётся
    monkeypatch.setattr(history_cache, "default_backup_dir", lambda: None)
    other = tmp_path / "src" / "history.json"
    history_cache.merge_history([day("2026-12-22", 3)], other)
    assert not (tmp_path / "src" / "history.backup.json").exists()


def test_merge_history_does_not_shrink_existing_day(tmp_path):
    from yambuddy.history_cache import merge_history

    p = tmp_path / "history.json"

    def day(date, ids):
        return {
            "date": date,
            "items": [{"tracks": [{"id": i, "album_id": 1, "title": f"T{i}"} for i in ids]}],
        }

    # день с 3 треками
    merge_history([day("2026-11-30", [1, 2, 3])], p)

    # API вернул тот же день, но только с 2 треками — архив не должен усохнуть
    out = merge_history([day("2026-11-30", [1, 2])], p)
    assert [t["id"] for it in out[0]["items"] for t in it["tracks"]] == [1, 2, 3]

    # свежая версия с новым треком — обновляется
    out = merge_history([day("2026-11-30", [1, 2, 3, 4])], p)
    assert len(out[0]["items"][0]["tracks"]) == 4

    # потеря старого трека при росте числа — тоже не заменяем
    out = merge_history([day("2026-11-30", [3, 4, 5])], p)
    assert [t["id"] for it in out[0]["items"] for t in it["tracks"]] == [1, 2, 3, 4]

    # новый день добавляется
    out = merge_history([day("2026-12-01", [9])], p)
    assert [d["date"] for d in out] == ["2026-12-01", "2026-11-30"]


def test_import_history_merges_and_validates(tmp_path):
    import json

    from yambuddy.history_cache import import_history, load_history

    p = tmp_path / "history.json"
    def day(d):
        return {"date": d, "items": [{"tracks": [{"id": 1, "album_id": 1}]}]}

    # формат экспорта {"days": [...]} — новые дни добавляются
    total = import_history(json.dumps({"days": [day("2026-12-20")]}), p)
    assert total == 1
    # тот же день перезаписывается, другой добавляется
    total = import_history(json.dumps([day("2026-12-20"), day("2026-12-21")]), p)
    assert total == 2
    assert [d["date"] for d in load_history(p)] == ["2026-12-21", "2026-12-20"]

    # мусор — понятная ошибка, архив не теряется
    for bad in (b"not json", b'{"days": 5}', b'{"days": []}'):
        try:
            import_history(bad, p)
        except ValueError:
            pass
        else:
            raise AssertionError(f"должно быть ValueError для {bad!r}")
    assert len(load_history(p)) == 2


def test_liked_cache_overwrites_snapshot(tmp_path):
    from yambuddy.liked_cache import load_liked, save_liked

    p = tmp_path / "liked_albums.json"
    assert load_liked(p) == []

    save_liked([{"id": 1, "title": "A"}, {"id": 2, "title": "B"}], p)
    assert [a["id"] for a in load_liked(p)] == [1, 2]

    # лайк снят — альбома 2 больше нет (перезапись, а не мерж)
    save_liked([{"id": 1, "title": "A"}, {"id": 3, "title": "C"}], p)
    assert [a["id"] for a in load_liked(p)] == [1, 3]

    # пустой снимок тоже перезаписывает
    save_liked([], p)
    assert load_liked(p) == []


def test_api_config_exposes_version_not_token(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "default_config_path", lambda: cfg_file)

    cfg = config.load_config()
    cfg.token = "SECRET"
    cfg.uid = "42"
    config.save_config(cfg)

    resp = TestClient(api.app).get("/api/config")
    assert resp.status_code == 200
    body = resp.json()
    # версия доступна интерфейсу (не хардкодится в app.js)
    from yambuddy import __version__

    assert body["version"] == __version__
    assert body["have_token"] is True
    assert body["config"]["uid"] == "42"
    # сам токен в ответ не попадает
    assert "SECRET" not in resp.text


def test_api_create_playlist(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "default_config_path", lambda: cfg_file)
    cfg = config.load_config()
    cfg.token = "T"
    cfg.uid = "42"
    config.save_config(cfg)

    calls = []

    def fake_create(self, title, visibility="private"):
        calls.append((title, visibility))
        return {"kind": 777, "title": title, "trackCount": 0, "revision": 1, "visibility": visibility}

    monkeypatch.setattr(api.YMClient, "create_playlist", fake_create)
    client = TestClient(api.app)

    # пустое название — 400, без обращения к API
    assert client.post("/api/playlists", json={"title": "   "}).status_code == 400
    assert calls == []

    resp = client.post("/api/playlists", json={"title": "  Новый  "})
    assert resp.status_code == 200
    assert resp.json() == {
        "kind": 777,
        "title": "Новый",
        "track_count": 0,
        "revision": 1,
        "visibility": "private",
    }
    assert calls == [("Новый", "private")]

    # неизвестная видимость не прокидывается как есть
    resp = client.post("/api/playlists", json={"title": "X", "visibility": "hack"})
    assert resp.status_code == 200 and calls[-1] == ("X", "private")


def test_api_create_playlist_requires_token(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_path", lambda: tmp_path / "config.json")
    resp = TestClient(api.app).post("/api/playlists", json={"title": "X"})
    assert resp.status_code == 401


def test_api_settings_theme(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "default_config_path", lambda: cfg_file)
    client = TestClient(api.app)

    # по умолчанию — стандартная схема
    assert client.get("/api/config").json()["config"]["theme"] == ""

    resp = client.put("/api/settings", json={"theme": "yandex"})
    assert resp.status_code == 200 and resp.json()["theme"] == "yandex"
    assert client.get("/api/config").json()["config"]["theme"] == "yandex"
    assert config.load_config().theme == "yandex"

    # неизвестная тема сбрасывается на стандартную; None — не меняет
    assert client.put("/api/settings", json={"theme": "hack"}).json()["theme"] == ""
    client.put("/api/settings", json={"theme": "yandex"})
    assert client.put("/api/settings", json={}).json()["theme"] == "yandex"


def test_api_settings_partial_update_keeps_stats_default(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "default_config_path", lambda: cfg_file)
    client = TestClient(api.app)

    client.put("/api/settings", json={"stats_default": "large"})
    assert client.get("/api/config").json()["config"]["stats_default"] == "large"

    # смена темы или пометки доп. треков не должна сбрасывать stats_default
    client.put("/api/settings", json={"theme": "yandex"})
    assert client.get("/api/config").json()["config"]["stats_default"] == "large"
    client.put("/api/settings", json={"show_extra": False})
    assert client.get("/api/config").json()["config"]["stats_default"] == "large"

    # явный сброс настройки через пустую строку всё ещё работает
    client.put("/api/settings", json={"stats_default": ""})
    assert client.get("/api/config").json()["config"]["stats_default"] == ""


def test_stats_default_is_per_device(tmp_path, monkeypatch):
    """Вид статистики — настройка устройства: у разных устройств одного аккаунта разный."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    # одно устройство = один браузер (свой cookie устройства), но общий аккаунт
    def device_client():
        c = TestClient(api.app)
        c.cookies.set("yambuddy_account", "uid19740468")
        c.get("/api/config")  # получает свой cookie устройства
        assert c.cookies.get("yambuddy_device")
        return c

    desk = device_client()
    phone = device_client()

    desk.put("/api/settings", json={"stats_default": "compact"})
    phone.put("/api/settings", json={"stats_default": "large"})

    def view(c):
        return c.get("/api/config").json()["config"]["stats_default"]

    assert view(desk) == "compact"
    assert view(phone) == "large"

    # устройство, где ещё не выбирали, — значение по умолчанию (не чужое)
    tablet = device_client()
    assert view(tablet) == ""

    # и файл настройки лежит по устройству, а не в общем config профиля
    files = list((tmp_path / "users" / "uid19740468" / "devices").glob("*.json"))
    assert len(files) == 2
    assert config.load_config(tmp_path / "users" / "uid19740468" / "config.json").stats_default == ""


def test_history_cache_refreshes_track_flags_on_merge(tmp_path):
    from yambuddy.history_cache import merge_history

    p = tmp_path / "history.json"

    def day(date, tracks):
        return {"date": date, "items": [{"tracks": tracks}]}

    # в архиве старый день: у Intro ошибочно extra=true, и есть трек T9, которого API уже не отдаёт
    old = day("2026-12-29", [
        {"id": 1, "album_id": 10, "title": "Intro", "version": "", "extra": True},
        {"id": 9, "album_id": 10, "title": "T9", "version": "Live", "extra": True},
    ])
    merge_history([old], p)

    # свежий ответ: Intro теперь обычный трек; T9 отсутствует (день урезан API)
    fresh = day("2026-12-29", [
        {"id": 1, "album_id": 10, "title": "Intro", "version": "", "extra": False},
    ])
    out = merge_history([fresh], p)
    tracks = out[0]["items"][0]["tracks"]
    # старый трек не потерян, но известные свежие флаги подтянулись
    assert [t["id"] for t in tracks] == [1, 9]
    assert tracks[0]["extra"] is False
    # у трека, которого нет в свежем ответе, флаги не трогаем
    assert tracks[1]["extra"] is True and tracks[1]["version"] == "Live"


def test_api_rename_and_delete_playlist(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "default_config_path", lambda: cfg_file)
    cfg = config.load_config()
    cfg.token = "T"
    cfg.uid = "42"
    config.save_config(cfg)

    calls = []

    def fake_rename(self, kind, name):
        calls.append(("rename", kind, name))
        return {"kind": kind, "title": name, "trackCount": 0, "revision": 1}

    def fake_delete(self, kind):
        calls.append(("delete", kind))
        return True

    monkeypatch.setattr(api.YMClient, "rename_playlist", fake_rename)
    monkeypatch.setattr(api.YMClient, "delete_playlist", fake_delete)
    client = TestClient(api.app)

    # переименование: пустое название / без плейлиста — 400
    assert client.post("/api/playlists/rename", json={"playlist_kind": 5, "title": "  "}).status_code == 400
    assert client.post("/api/playlists/rename", json={"title": "X"}).status_code == 400
    resp = client.post("/api/playlists/rename", json={"playlist_kind": 5, "title": "  Новое  "})
    assert resp.status_code == 200 and resp.json()["title"] == "Новое"
    assert calls[-1] == ("rename", 5, "Новое")

    # удаление требует confirm
    assert client.post("/api/playlists/delete", json={"playlist_kind": 5}).status_code == 400
    assert client.post("/api/playlists/delete", json={"confirm": True}).status_code == 400
    resp = client.post("/api/playlists/delete", json={"playlist_kind": 5, "confirm": True})
    assert resp.status_code == 200 and resp.json() == {"deleted": True, "kind": 5}
    assert calls[-1] == ("delete", 5)


def test_delete_playlist_response_shape():
    from yambuddy.ym import YMClient

    class Fake(YMClient):
        def _request(self, method, url, auth=True, **kwargs):  # type: ignore[override]
            return {"result": "ok"}

    assert Fake(token="x", uid="1").delete_playlist(5) is True

    class FakeBad(YMClient):
        def _request(self, method, url, auth=True, **kwargs):  # type: ignore[override]
            return {"result": "error"}

    assert FakeBad(token="x", uid="1").delete_playlist(5) is False


# ---------------------------------------------------------------- профили


def test_two_browsers_get_separate_profiles(tmp_path, monkeypatch):
    """Два браузера (без cookie / с разными cookie) — два отдельных профиля."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    # без старого корневого config.json миграции нет: первый браузер получает новый профиль
    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    client = TestClient(api.app)
    r1 = client.get("/api/config")
    assert r1.status_code == 200
    cookie1 = r1.cookies.get("yambuddy_user")
    assert cookie1, "первый браузер должен получить cookie профиля"

    # второй «браузер» — отдельный TestClient с чистым cookie-jar
    other = TestClient(api.app)
    r2 = other.get("/api/config")
    cookie2 = r2.cookies.get("yambuddy_user")
    assert cookie2
    assert cookie2 != cookie1, "разные браузеры — разные профили"

    # у первого токена нет — ставим ему и проверяем, что второй это не видит
    cfg_file = tmp_path / "users" / cookie1 / "config.json"
    cfg = config.Config(token="T1", uid="111")
    config.save_config(cfg, cfg_file)
    assert client.get("/api/config").json()["have_token"] is True
    assert other.get("/api/config").json()["have_token"] is False


def test_legacy_config_migrates_to_default_profile(tmp_path, monkeypatch):
    """Старый корневой config.json переносится в профиль default; первый браузер привязывается к нему."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    root_cfg = tmp_path / "config.json"
    root_cfg.write_text('{"token": "OLD", "uid": "42"}', encoding="utf-8")
    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    # эмулируем «первый запуск после обновления»: профилей ещё нет
    from yambuddy import users

    users.migrate_legacy_data()
    assert (tmp_path / "users" / "default" / "config.json").exists()

    client = TestClient(api.app)
    r = client.get("/api/config")
    cookie = r.cookies.get("yambuddy_user")
    assert cookie == "default", "первый браузер наследует данные владельца"
    assert r.json()["have_token"] is True
    assert r.json()["config"]["uid"] == "42"


def test_cookie_keeps_profile_across_requests(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    client = TestClient(api.app)
    first = client.get("/api/config")
    cookie = first.cookies.get("yambuddy_user")
    # TestClient хранит cookie — следующие запросы попадают в тот же профиль
    assert client.get("/api/config").cookies.get("yambuddy_user") is None
    # Пустые папки-следы не плодятся: папка профиля появляется только при записи
    # данных, а визиты без cookie остаются лёгкими идентификаторами в cookie.
    assert client.get("/api/config").cookies.get("yambuddy_user") is None
    assert not (tmp_path / "users" / cookie).exists()
    assert list((tmp_path / "users").glob("*")) == []

    # а если в профиль реально записали настройки — папка появляется
    assert client.put("/api/settings", json={"theme": "yandex"}).status_code == 200
    assert (tmp_path / "users" / cookie / "config.json").exists()


def test_second_browser_after_binding_gets_fresh_profile(tmp_path, monkeypatch):
    """После привязки первого браузера к default второй без cookie — новый профиль."""
    from yambuddy import config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    (tmp_path / "config.json").write_text('{"token": "OLD"}', encoding="utf-8")

    users.migrate_legacy_data()
    first, _ = users.resolve_user_from_request(None)
    second, _ = users.resolve_user_from_request(None)
    assert first == "default"
    assert second != "default"
    # у второго профиля нет токена — «новый пользователь»
    assert config.load_config(tmp_path / "users" / second / "config.json").token == ""


def test_account_profile_is_shared_between_devices(tmp_path, monkeypatch):
    """После входа профиль привязан к uid: все устройства видят одну историю/токен."""
    from yambuddy import config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    # два разных браузера (разные cookie анонимных профилей)
    first, _ = users.resolve_user_from_request(None)
    second, _ = users.resolve_user_from_request(None)
    assert first != second

    # оба входят в один и тот же аккаунт Яндекса
    acct1, recookie1 = users.bind_session_to_account(f"yambuddy_user={first}", "19740468")
    acct2, recookie2 = users.bind_session_to_account(f"yambuddy_user={second}", "19740468")
    assert acct1 == acct2 == "uid19740468"
    assert recookie1 and recookie2

    # с cookie аккаунта оба браузера попадают в один профиль
    u3, set_cookie = users.resolve_user_from_request("yambuddy_account=uid19740468")
    assert u3 == "uid19740468" and set_cookie is False

    # второй аккаунт (жена) - свой профиль
    acct_wife, _ = users.bind_session_to_account(None, "55555555")
    assert acct_wife == "uid55555555"
    assert acct_wife != acct1


def test_anonymous_profile_data_migrates_into_account(tmp_path, monkeypatch):
    """История из анонимного профиля переезжает в профиль-аккаунт при первом входе."""
    from yambuddy import config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    anon, _ = users.resolve_user_from_request(None)
    anon_dir = tmp_path / "users" / anon
    anon_dir.mkdir(parents=True, exist_ok=True)
    (anon_dir / "history.json").write_text('{"days": []}', encoding="utf-8")

    acct, _ = users.bind_session_to_account(f"yambuddy_user={anon}", "19740468")
    assert (tmp_path / "users" / acct / "history.json").exists()
    # повторный вызов ничего не ломает
    acct2, _ = users.bind_session_to_account(f"yambuddy_user={anon}", "19740468")
    assert acct2 == acct


def test_auth_status_sets_account_cookie_after_login(tmp_path, monkeypatch):
    """После входа /api/auth/status выдаёт cookie аккаунта — все устройства один профиль."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    # два разных браузера (два анонимных профиля)
    a = TestClient(api.app)
    ra = a.get("/api/config")
    anon_a = ra.cookies.get("yambuddy_user")
    b = TestClient(api.app)
    rb = b.get("/api/config")
    anon_b = rb.cookies.get("yambuddy_user")
    assert anon_a != anon_b

    # в браузере A завершился вход в аккаунт uid=19740468
    acct, _ = users.bind_session_to_account(f"yambuddy_user={anon_a}", "19740468")
    assert acct == "uid19740468"
    state = api._auth_states.get(anon_a)
    if state is None:
        state = api._auth_state_for(anon_a)
    state.update(status="done", account_id=acct, uid="19740468", token="T", error=None)

    # A получает cookie аккаунта
    st = a.get("/api/auth/status")
    assert st.status_code == 200
    assert st.json()["status"] == "done"
    assert st.cookies.get("yambuddy_account") == "uid19740468"

    # теперь A (с cookie аккаунта) видит общий профиль, а B — свой анонимный
    cfg_a = a.get("/api/config").json()
    assert cfg_a["path"].endswith("users/uid19740468/config.json")
    cfg_b = b.get("/api/config").json()
    assert anon_b in cfg_b["path"]


def test_old_anonymous_profile_with_token_switches_to_account(tmp_path, monkeypatch):
    """Браузер со старой cookie анонимного профиля с токеном → переезжает в uid-профиль."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    # старый мир: профиль default с токеном и uid
    d = tmp_path / "users" / "default"
    d.mkdir(parents=True)
    (d / "config.json").write_text(
        '{"token": "T", "uid": "19740468"}', encoding="utf-8"
    )

    # браузер пришёл со старой cookie = default
    c = TestClient(api.app)
    r = c.get("/api/config", headers={"cookie": "yambuddy_user=default"})
    assert r.status_code == 200
    # профиль-аккаунт создан, данные перенесены
    assert (tmp_path / "users" / "uid19740468").exists()
    assert users.account_id_for_profile("default") == "uid19740468"
    # ставится cookie аккаунта (один раз на устройство)
    assert r.cookies.get("yambuddy_account") == "uid19740468"

    # повторный запрос уже не перевыставляет cookie
    r2 = c.get("/api/config", headers={"cookie": "yambuddy_account=uid19740468"})
    assert r2.cookies.get("yambuddy_account") is None
    assert r2.json()["path"].endswith("users/uid19740468/config.json")


def test_preview_host_uses_separate_store(tmp_path, monkeypatch):
    """host=preview пишет в /tmp/yambuddy-preview и не трогает реальные профили."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    monkeypatch.setattr(api.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "users" / "default").mkdir(parents=True, exist_ok=True)
    (tmp_path / "users" / "default" / "config.json").write_text(
        '{"token": "REAL"}', encoding="utf-8"
    )

    # предпросмотр — с заголовком Host: preview
    preview = TestClient(api.app)
    r = preview.get("/api/config", headers={"host": "preview"})
    assert r.status_code == 200
    assert r.json()["have_token"] is False, "в предпросмотре токена быть не должно"
    assert str(r.json()["path"]).startswith(str(tmp_path / "tmp" / "yambuddy-preview"))

    # предпросмотр не создал профилей в реальном хранилище
    assert [p.name for p in (tmp_path / "users").iterdir()] == ["default"]

    # обычный хост по-прежнему видит реальный токен и свой профиль
    real = TestClient(api.app)
    rr = real.get("/api/config")
    assert rr.json()["have_token"] is True
    assert str(rr.json()["path"]).startswith(str(tmp_path / "users"))


def test_admin_sessions_lists_profiles_and_devices(tmp_path, monkeypatch):
    """Админка: список сессий с токеном/историей/устройствами, без самого токена."""
    import json

    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)

    root = tmp_path / "users"
    acct = root / "uid19740468"
    (acct / "devices").mkdir(parents=True)
    (acct / "config.json").write_text(
        json.dumps({"token": "SECRET", "uid": "19740468", "theme": "yandex"}),
        encoding="utf-8",
    )
    (acct / "history.json").write_text(
        json.dumps({"days": [{"date": "2026-01-01"}, {"date": "2025-12-31"}]}),
        encoding="utf-8",
    )
    (acct / "devices" / "devabc.json").write_text(
        json.dumps({"stats_default": "large"}), encoding="utf-8"
    )
    # анонимный профиль без токена, но с историей
    (root / "abcdef1234567890").mkdir(parents=True)
    (root / "abcdef1234567890" / "history.json").write_text(
        json.dumps({"days": [{"date": "2026-01-01"}]}),
        encoding="utf-8",
    )

    client = TestClient(api.app)
    client.cookies.set("yambuddy_account", "uid19740468")
    r = client.get("/api/admin/sessions")
    assert r.status_code == 200
    data = r.json()

    ids = [p["id"] for p in data["profiles"]]
    assert "uid19740468" in ids and "abcdef1234567890" in ids
    # профиль с токеном показывается первым
    assert ids[0] == "uid19740468"

    acct_p = next(p for p in data["profiles"] if p["id"] == "uid19740468")
    assert acct_p["has_token"] is True
    assert acct_p["uid"] == "19740468"
    assert acct_p["is_account"] is True
    assert acct_p["history_days"] == 2
    assert [d["id"] for d in acct_p["devices"]] == ["devabc"]
    assert acct_p["devices"][0]["stats_default"] == "large"
    assert acct_p["updated_at"] > 0

    anon_p = next(p for p in data["profiles"] if p["id"] == "abcdef1234567890")
    assert anon_p["has_token"] is False
    assert anon_p["history_days"] == 1
    assert anon_p["devices"] == []

    # токен наружу не отдаём
    assert "SECRET" not in r.text
    assert data["current"] == "uid19740468"


def test_admin_sessions_hides_empty_profiles(tmp_path, monkeypatch):
    """Пустые папки-следы не показываются, но видны при include_empty=true."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users"

    # настоящий профиль
    (root / "uid19740468").mkdir(parents=True)
    (root / "uid19740468" / "config.json").write_text(
        '{"token": "T", "uid": "19740468"}', encoding="utf-8"
    )
    # пустые папки-следы
    (root / "aaaaaaaaaaaaaaaa").mkdir(parents=True)
    (root / "bbbbbbbbbbbbbbbb").mkdir(parents=True)

    client = TestClient(api.app)
    ids = [p["id"] for p in client.get("/api/admin/sessions").json()["profiles"]]
    assert ids == ["uid19740468"]

    all_ids = [
        p["id"]
        for p in client.get("/api/admin/sessions?include_empty=true").json()["profiles"]
    ]
    assert "aaaaaaaaaaaaaaaa" in all_ids and "bbbbbbbbbbbbbbbb" in all_ids

    # профиль с токеном не считается пустым; default защищён от чистки
    assert client.get("/api/admin/sessions?include_empty=true").json()["profiles"]
    # include_empty — только чтение: сама папка не удаляется
    assert (root / "aaaaaaaaaaaaaaaa").exists()
    assert (root / "bbbbbbbbbbbbbbbb").exists()


def test_remove_empty_profiles(tmp_path, monkeypatch):
    """Чистка удаляет только пустые профили-следы и не трогает default."""
    from yambuddy import config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users"

    # default — пустой, но его не удаляем (резервная копия владельца)
    (root / "default").mkdir(parents=True)
    # пустая папка-след
    (root / "aaaaaaaaaaaaaaaa").mkdir(parents=True)
    # пустая папка, но с пустым файлом конфига внутри — тоже след
    (root / "bbbbbbbbbbbbbbbb" / "devices").mkdir(parents=True)
    (root / "bbbbbbbbbbbbbbbb" / "config.json").write_text(
        '{"token": "", "uid": ""}', encoding="utf-8"
    )
    # профиль с устройством — не пустой
    (root / "cccccccccccccccc" / "devices").mkdir(parents=True)
    (root / "cccccccccccccccc" / "devices" / "devabc.json").write_text(
        '{"stats_default": "large"}', encoding="utf-8"
    )
    # профиль с токеном
    (root / "uid19740468").mkdir(parents=True)
    (root / "uid19740468" / "config.json").write_text(
        '{"token": "T", "uid": "19740468"}', encoding="utf-8"
    )

    removed = users.remove_empty_profiles()
    assert set(removed) == {"aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"}
    left = {p.name for p in root.iterdir() if p.is_dir()}
    assert left == {"default", "cccccccccccccccc", "uid19740468"}


def test_device_ip_is_remembered(tmp_path, monkeypatch):
    """IP устройства запоминается в devices/<dev>.json и отдаётся в /api/admin/sessions."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users" / "uid19740468"
    root.mkdir(parents=True)
    (root / "config.json").write_text(
        '{"token": "T", "uid": "19740468"}', encoding="utf-8"
    )

    client = TestClient(api.app)
    client.cookies.set("yambuddy_account", "uid19740468")
    # первый запрос — GetDevice cookie (пассивный: файл устройства ещё не создаётся)
    r = client.get("/api/config")
    device = r.cookies.get("yambuddy_device")
    assert device
    assert not (root / "devices" / f"{device}.json").exists()

    # реальная активность — сохраняем настройки устройства
    client.put("/api/settings", json={"stats_default": "large"})
    dev_file = root / "devices" / f"{device}.json"
    assert dev_file.exists()

    data = client.get("/api/admin/sessions").json()
    prof = next(p for p in data["profiles"] if p["id"] == "uid19740468")
    dev = prof["devices"][0]
    assert dev["id"] == device
    assert dev["stats_default"] == "large"
    # TestClient ходит с 127.0.0.1 → в отчёте «локально»
    assert dev["ip"] == "локально"
    assert dev["last_seen"] > 0


def test_remove_user_profile_and_device(tmp_path, monkeypatch):
    """Удаление профиля (папка целиком) и отвязка устройства."""
    from yambuddy import config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users"

    # default защищён
    (root / "default").mkdir(parents=True)
    (root / "default" / "config.json").write_text('{"token": "OLD"}', encoding="utf-8")
    ok, err = users.remove_user_profile("default")
    assert not ok and "default" in err
    assert (root / "default").is_dir()

    # некорректный id
    assert users.remove_user_profile("../etc")[0] is False
    assert users.remove_user_profile("")[0] is False
    # несуществующий
    assert users.remove_user_profile("deadbeefdeadbeef")[0] is False

    # обычный профиль удаляется целиком
    prof = root / "aaaaaaaaaaaaaaaa"
    (prof / "devices").mkdir(parents=True)
    (prof / "config.json").write_text('{"token": "T"}', encoding="utf-8")
    (prof / "devices" / "devX.json").write_text('{"stats_default": "large"}', encoding="utf-8")
    ok, err = users.remove_user_profile("aaaaaaaaaaaaaaaa")
    assert ok, err
    assert not prof.exists()

    # отвязка устройства: удаляется только его файл
    prof2 = root / "bbbbbbbbbbbbbbbb"
    (prof2 / "devices").mkdir(parents=True)
    (prof2 / "devices" / "deva.json").write_text("{}", encoding="utf-8")
    (prof2 / "devices" / "devb.json").write_text("{}", encoding="utf-8")
    ok, err = users.remove_user_device("bbbbbbbbbbbbbbbb", "deva")
    assert ok, err
    assert not (prof2 / "devices" / "deva.json").exists()
    assert (prof2 / "devices" / "devb.json").exists()
    # повторно — устройства уже нет
    assert users.remove_user_device("bbbbbbbbbbbbbbbb", "deva")[0] is False
    assert users.remove_user_device("../x", "deva")[0] is False


def test_admin_delete_endpoints(tmp_path, monkeypatch):
    """API: нельзя удалить текущую сессию/устройство, чужие — можно."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users"

    # чужой профиль
    other = root / "cccccccccccccccc"
    (other / "devices").mkdir(parents=True)
    (other / "config.json").write_text('{"token": "T"}', encoding="utf-8")
    (other / "devices" / "devx.json").write_text("{}", encoding="utf-8")
    # текущий профиль
    cur = root / "uid11111111"
    (cur / "devices").mkdir(parents=True)
    (cur / "config.json").write_text('{"token": "T", "uid": "11111111"}', encoding="utf-8")

    client = TestClient(api.app)
    client.cookies.set("yambuddy_account", "uid11111111")
    device = client.get("/api/config").cookies.get("yambuddy_device")
    assert device
    client.put("/api/settings", json={"stats_default": "large"})

    # утверждаемся, что админка видит текущую сессию и устройство
    sessions = client.get("/api/admin/sessions").json()
    assert sessions["current"] == "uid11111111"
    assert sessions["current_device"] == device

    # текущую сессию удалить нельзя
    r = client.post("/api/admin/delete-profile", json={"profile_id": "uid11111111"})
    assert r.status_code == 400
    assert (cur / "config.json").exists()

    # текущее устройство удалить нельзя
    r = client.post(
        "/api/admin/delete-device",
        json={"profile_id": "uid11111111", "device_id": device},
    )
    assert r.status_code == 400
    assert (cur / "devices" / f"{device}.json").exists()

    # чужое устройство — можно
    r = client.post(
        "/api/admin/delete-device",
        json={"profile_id": "cccccccccccccccc", "device_id": "devx"},
    )
    assert r.status_code == 200 and r.json()["ok"] is True
    assert not (other / "devices" / "devx.json").exists()

    # чужой профиль — можно
    r = client.post("/api/admin/delete-profile", json={"profile_id": "cccccccccccccccc"})
    assert r.status_code == 200
    assert not other.exists()

    # пустой запрос — 400
    assert client.post("/api/admin/delete-profile", json={}).status_code == 400
    assert client.post("/api/admin/delete-device", json={"profile_id": "x"}).status_code == 400
    # default через API не удаляется
    (root / "default").mkdir(parents=True)
    r = client.post("/api/admin/delete-profile", json={"profile_id": "default"})
    assert r.status_code == 400
    assert (root / "default").is_dir()
    # sanity: functions used directly
    assert users.remove_user_profile("default")[0] is False


def test_config_login_roundtrip(tmp_path):
    """Логин аккаунта сохраняется в config.json и читается обратно."""
    from yambuddy.config import Config, load_config, save_config

    p = tmp_path / "config.json"
    cfg = load_config(p)
    assert cfg.login == ""  # у старых конфигов поля нет
    cfg.token = "tok"
    cfg.uid = "19740468"
    cfg.login = "the-kln"
    save_config(cfg, p)

    back = load_config(p)
    assert back.login == "the-kln"
    assert back.uid == "19740468"
    assert back.token == "tok"
    assert Config.from_dict({"uid": "1"}).login == ""


def test_admin_sessions_shows_login(tmp_path, monkeypatch):
    """В админке профиль аккаунта отдаётся вместе с логином (для подписи «login (uid)»)."""
    from fastapi.testclient import TestClient

    from yambuddy import api, config

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users"
    prof = root / "uid19740468"
    prof.mkdir(parents=True)
    (prof / "config.json").write_text(
        '{"token": "T", "uid": "19740468", "login": "the-kln"}', encoding="utf-8"
    )

    client = TestClient(api.app)
    data = client.get("/api/admin/sessions").json()
    entry = next(p for p in data["profiles"] if p["id"] == "uid19740468")
    assert entry["login"] == "the-kln"
    assert entry["uid"] == "19740468"


def test_fetch_login_reads_account_login():
    """fetch_login берёт account.login из /account/status."""
    from yambuddy.ym import YMClient

    class Fake(YMClient):
        def account_status(self):
            return {"account": {"uid": 1, "login": "the-kln"}}

    assert Fake(token="x").fetch_login() == "the-kln"

    class NoLogin(YMClient):
        def account_status(self):
            return {"account": {"uid": 1}}

    assert NoLogin(token="x").fetch_login() == ""


def test_rename_device_name(tmp_path, monkeypatch):
    """Имя устройства хранится в devices/<dev>.json и идёт в дополнение к IP."""
    import json

    from fastapi.testclient import TestClient

    from yambuddy import api, config, users

    monkeypatch.setattr(config, "default_config_root", lambda: tmp_path)
    root = tmp_path / "users"

    prof = root / "uid11111111"
    (prof / "devices").mkdir(parents=True)
    (prof / "config.json").write_text('{"token": "T", "uid": "11111111"}', encoding="utf-8")
    (prof / "devices" / "devphone.json").write_text(
        '{"stats_default": "large", "ip": "192.168.1.5"}', encoding="utf-8"
    )

    client = TestClient(api.app)
    client.cookies.set("yambuddy_account", "uid11111111")
    device = client.get("/api/config").cookies.get("yambuddy_device")

    # задаём имя — остальные настройки устройства сохраняются
    r = client.post(
        "/api/admin/rename-device",
        json={"profile_id": "uid11111111", "device_id": "devphone", "name": "  телефон  "},
    )
    assert r.status_code == 200 and r.json()["name"] == "телефон"
    data = json.loads((prof / "devices" / "devphone.json").read_text(encoding="utf-8"))
    assert data["name"] == "телефон"
    assert data["stats_default"] == "large"  # вид статистики не тронут
    assert data["ip"] == "192.168.1.5"  # IP не тронут

    # админка отдаёт имя вместе с IP
    sessions = client.get("/api/admin/sessions").json()
    prof_entry = next(p for p in sessions["profiles"] if p["id"] == "uid11111111")
    dev = next(d for d in prof_entry["devices"] if d["id"] == "devphone")
    assert dev["name"] == "телефон"
    assert dev["ip"] == "192.168.1.5"

    # пустое имя сбрасывает подпись
    ok, err = users.rename_user_device("uid11111111", "devphone", "   ")
    assert ok, err
    data = json.loads((prof / "devices" / "devphone.json").read_text(encoding="utf-8"))
    assert "name" not in data
    assert data["ip"] == "192.168.1.5"

    # длинное имя обрезается
    ok, _ = users.rename_user_device("uid11111111", "devphone", "x" * 100)
    assert ok
    data = json.loads((prof / "devices" / "devphone.json").read_text(encoding="utf-8"))
    assert len(data["name"]) == 40

    # чужое/несуществующее устройство
    assert users.rename_user_device("uid11111111", "nodev", "x")[0] is False
    assert users.rename_user_device("../x", "devphone", "x")[0] is False
    r = client.post(
        "/api/admin/rename-device",
        json={"profile_id": "uid11111111", "device_id": "devphone", "name": "планшет"},
    )
    assert r.status_code == 200
    r = client.post("/api/admin/rename-device", json={"profile_id": "", "device_id": ""})
    assert r.status_code == 400
    # имя можно задать и текущему устройству: это подпись, а не удаление
    r = client.post(
        "/api/admin/rename-device",
        json={"profile_id": "uid11111111", "device_id": device, "name": "ноут"},
    )
    assert r.status_code == 200
    assert json.loads(
        (prof / "devices" / f"{device}.json").read_text(encoding="utf-8")
    )["name"] == "ноут"
