// YAMBuddy front-end (no framework)

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

// ---------------------------------------------------------------- tabs
function placeAuthWarning() {
  // На вкладке «Настройки» предупреждение показываем сверху (над заголовком),
  // на остальных — над вкладками, как раньше.
  const box = $("#auth-warning");
  const slot = $("#auth-warning-slot");
  const tabs = $(".tabs");
  if (!box || !slot) return;
  const isAuth = $("#tab-auth").classList.contains("active");
  try {
    if (isAuth) {
      if (box.parentElement !== slot) slot.appendChild(box);
    } else if (tabs && tabs.parentElement) {
      if (box.parentElement !== tabs.parentElement) {
        tabs.parentElement.insertBefore(box, tabs);
      }
    }
  } catch (_) {
    // предупреждение — не повод ронять переключение вкладок
  }
}

// вкладка, активная в этой сессии (sessionStorage). Сбрасывается при новой
// сессии (новый таб/окно), но живёт при обновлении страницы (F5)
const TAB_SESSION_KEY = "yambuddy.tab.session";

function rememberTab(name) {
  try { sessionStorage.setItem(TAB_SESSION_KEY, name); } catch (_) {}
}

function showTab(name, remember = true) {
  $$(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  // вкладке статистики даём больше ширины, чтобы колонки были шире
  const mainEl = document.querySelector("main");
  if (mainEl) mainEl.classList.toggle("wide", name === "stats");
  placeAuthWarning();
  if (remember) rememberTab(name);
  // при переходе на «Историю» и «Статистику» сразу обновляем данные
  if (name === "history") loadHistory();
  if (name === "stats") loadStats();
  if (name === "admin") loadAdmin();
}

function restoreTab(hasToken) {
  // Стартовая вкладка:
  // - обновление страницы (F5 в этой же сессии) — оставляем ту, что была активна;
  // - новая сессия без токена — всегда «Настройки»;
  // - новая сессия с токеном — первая («Добавить альбом»).
  let sessionTab = null;
  try { sessionTab = sessionStorage.getItem(TAB_SESSION_KEY); } catch (_) {}
  if (sessionTab && document.getElementById("tab-" + sessionTab)) {
    showTab(sessionTab, false);
    return;
  }
  showTab(hasToken === false ? "auth" : "add", false);
}

$$(".tabs button").forEach((btn) => {
  btn.addEventListener("click", () => showTab(btn.dataset.tab));
});

// ---------------------------------------------------------------- log
function log(msg) {
  const el = $("#log");
  const time = new Date().toLocaleTimeString();
  el.textContent += `[${time}] ${msg}\n`;
  el.scrollTop = el.scrollHeight;
}
function clearLog() { $("#log").textContent = ""; }

// ---------------------------------------------------------------- api helper
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  let data = null;
  try { data = await res.json(); } catch (_) {}
  if (!res.ok) {
    const detail = data && data.detail ? data.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return data;
}

// ---------------------------------------------------------------- config / auth
async function loadConfig() {
  const data = await api("/api/config");
  if (data.version) $("#version").textContent = "v" + data.version;
  const login = (data.config && data.config.login) || "";
  const who = login ? `${login} (uid ${data.config.uid || "?"})` : `uid ${data.config.uid || "?"}`;
  $("#saved-status").textContent = data.have_token
    ? `Вход выполнен: ${who}`
    : "Не авторизован";
  updateAuthWarning(data.have_token);
  $("#auth-badge").style.display = data.have_token ? "inline" : "none";
  if (data.have_token) {
    $("#auth-badge").textContent = `✅ Вход выполнен: ${who}`;
  }
  // иконка состояния во вкладке «Настройки»
  $("#auth-state-icon").textContent = data.have_token ? "✅" : "⚠️";
  // вид статистики по умолчанию из конфига (переживает перезапуск)
  // пометка доп. треков (по умолчанию — включена)
  showExtraMarks = !data.config || data.config.show_extra !== false;
  syncShowExtra();
  applyTheme(data.config ? data.config.theme : "");
  syncThemeSelect();
  const sd = data.config && data.config.stats_default;
  if (["compact", "extended", "large"].includes(sd)) {
    statsDefaultView = sd;
  } else {
    let legacy = null;
    try { legacy = localStorage.getItem(STATS_DEFAULT_KEY); } catch (_) {}
    if (["compact", "extended", "large"].includes(legacy)) statsDefaultView = legacy;
  }
  const prevView = statsViewValue();
  loadStatsDefault();
  syncStatsDefaultBtns();
  syncStatsView();
  // если статистика уже загружена, а вид по умолчанию отличается — перерисуем её:
  // при старте restoreTab может запросить статистику раньше, чем придет конфиг
  if (statsData && prevView !== statsViewValue()) {
    statsData = null;
    loadStats();
  }
  return data;
}

function updateAuthWarning(haveToken) {
  const box = $("#auth-warning");
  if (!box) return;
  box.style.display = haveToken ? "none" : "block";
}

let pollTimer = null;

function startPolling(interval = 5) {
  stopPolling();
  pollTimer = setInterval(checkAuth, interval * 1000);
}

function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}

async function checkAuth() {
  let st;
  try { st = await api("/api/auth/status"); } catch (_) { return; }
  if (st.status === "done") {
    stopPolling();
    $("#device-box").style.display = "none";
    $("#auth-status").textContent = `Готово, ${st.login || "uid " + st.uid}`;
    await loadConfig();
    await loadPlaylists();
    showTab("add");
  } else if (st.status === "error") {
    stopPolling();
    $("#auth-status").textContent = "Ошибка: " + (st.error || "неизвестно");
    $("#auth-state-icon").textContent = "❌";
  }
}

$("#btn-auth-start").addEventListener("click", async () => {
  $("#auth-status").textContent = "Запрашиваю код...";
  try {
    const data = await api("/api/auth/start", { method: "POST" });
    $("#device-code").textContent = data.user_code;
    const link = $("#device-url");
    link.href = data.verification_url;
    link.textContent = data.verification_url;
    $("#device-box").style.display = "block";
    $("#auth-status").textContent = "Ожидаю подтверждения...";
    $("#auth-state-icon").textContent = "⏳";
    let left = data.expires_in;
    const timer = setInterval(() => {
      left -= 1;
      $("#device-timer").textContent = `Осталось ${Math.max(0, left)} с`;
      if (left <= 0) clearInterval(timer);
    }, 1000);
    startPolling(data.interval || 5);
  } catch (e) {
    $("#auth-status").textContent = "Ошибка: " + e.message;
    $("#auth-state-icon").textContent = "❌";
  }
});

$("#btn-auth-logout").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST" });
  $("#auth-status").textContent = "Вышли";
  $("#playlist").innerHTML = "";
  $("#history-playlist").innerHTML = "";
  renderPlaylistPreview({ title: null, tracks: [] });
  $("#stats-box").innerHTML = "";
  statsData = null; // при повторном входе статистика загрузится заново
  await loadConfig();
});

// ---------------------------------------------------------------- playlists
// название выбранного в списке плейлиста (без суффикса «(N тр.)»)
function selectedPlaylistTitle(sel) {
  const opt = sel.options[sel.selectedIndex];
  if (!opt || !sel.value) return "";
  return (opt.textContent || "").replace(/\s*\(\d+\s*тр\.\)$/, "").trim();
}

// заполняет списки выбора плейлистов одинаковыми опциями;
// при keep=id сохраняет выбранный элемент (если он ещё есть)
function fillPlaylistsInto(sel, data, { keep = true } = {}) {
  const prev = keep ? sel.value : "";
  sel.innerHTML = "";
  (data.playlists || []).forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.kind;
    opt.textContent = `${p.title} (${p.track_count ?? "?"} тр.)`;
    sel.appendChild(opt);
  });
  if (!data.playlists || !data.playlists.length) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "— нет плейлистов —";
    sel.appendChild(opt);
  }
  if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
}

function playlistTitle() {
  return selectedPlaylistTitle($("#playlist"));
}

function syncAddButton() {
  const btn = $("#btn-add");
  if (!btn) return;
  const t = playlistTitle();
  btn.textContent = t ? `Добавить в «${t}»` : "Добавить в плейлист";
}

async function loadPlaylists(selectKind = null) {
  const sel = $("#playlist");
  try {
    fillPlaylistsInto(sel, await api("/api/playlists"));
    if (selectKind != null && [...sel.options].some((o) => o.value === String(selectKind))) {
      sel.value = String(selectKind);
    }
  } catch (e) {
    log("Плейлисты: " + e.message);
    if (/авториз|401|unauthorized/i.test(e.message)) updateAuthWarning(false);
  }
  syncAddButton();
}


$("#btn-playlist-refresh").addEventListener("click", () => {
  loadPlaylists();
  loadPlaylistPreview();
});

$("#btn-playlist-create").addEventListener("click", async () => {
  const title = window.prompt("Название нового плейлиста:");
  if (title === null) return;
  const name = title.trim();
  if (!name) { log("Введите название плейлиста"); return; }
  clearLog();
  try {
    const pl = await api("/api/playlists", { method: "POST", body: JSON.stringify({ title: name }) });
    log(`Плейлист «${pl.title}» создан (kind ${pl.kind})`);
    await loadPlaylists(pl.kind);
    await loadPlaylistPreview();
    await loadHistoryPlaylists();
  } catch (e) {
    log("Создание плейлиста: " + e.message);
  }
});

$("#btn-playlist-rename").addEventListener("click", async () => {
  const sel = $("#playlist");
  const kind = sel.value;
  if (!kind) { log("Выберите плейлист"); return; }
  const cur = selectedPlaylistTitle(sel);
  const title = window.prompt("Новое название плейлиста:", cur);
  if (title === null) return;
  const name = title.trim();
  if (!name) { log("Введите название плейлиста"); return; }
  if (name === cur) return;
  clearLog();
  try {
    const pl = await api("/api/playlists/rename", {
      method: "POST",
      body: JSON.stringify({ playlist_kind: kind, title: name }),
    });
    log(`Плейлист переименован: «${pl.title}»`);
    await loadPlaylists(kind);
    await loadPlaylistPreview();
    await loadHistoryPlaylists();
  } catch (e) {
    log("Переименование: " + e.message);
  }
});

$("#btn-playlist-delete").addEventListener("click", async () => {
  const sel = $("#playlist");
  const kind = sel.value;
  if (!kind) { log("Выберите плейлист"); return; }
  const title = selectedPlaylistTitle(sel) || kind;
  if (!window.confirm(`Удалить плейлист «${title}»?\nВсе его треки тоже будут удалены. Это действие нельзя отменить.`)) return;
  clearLog();
  try {
    await api("/api/playlists/delete", {
      method: "POST",
      body: JSON.stringify({ playlist_kind: kind, confirm: true }),
    });
    log(`Плейлист «${title}» удалён`);
    await loadPlaylists();
    await loadPlaylistPreview();
    await loadHistoryPlaylists();
  } catch (e) {
    log("Удаление плейлиста: " + e.message);
  }
});

// ---------------------------------------------------------------- playlist tracks preview
function fmtDur(ms) {
  const s = Math.round((ms || 0) / 1000);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

let playlistPreviewSeq = 0;

function renderPlaylistPreview(data) {
  const list = $("#pl-preview-list");
  const tracks = (data && data.tracks) || [];
  $("#pl-preview-title").textContent = data && data.title ? `Плейлист «${data.title}»` : "Треки выбранного плейлиста";
  $("#pl-preview-count").textContent = tracks.length ? `${tracks.length} тр.` : "пусто";
  list.innerHTML = "";
  if (!tracks.length) {
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "В плейлисте нет треков";
    list.appendChild(hint);
    return;
  }
  tracks.forEach((t, i) => {
    list.appendChild(trackRow(t, {
      className: "pl-track",
      index: i + 1,
      withArtists: true,
      artistsPrefix: "— ",
      withDuration: true,
      showExtra: false,
    }));
  });
}

async function loadPlaylistPreview() {
  const kind = $("#playlist").value;
  const seq = ++playlistPreviewSeq;
  if (!kind) {
    renderPlaylistPreview({ title: null, tracks: [] });
    return;
  }
  try {
    const data = await api("/api/playlist-tracks?kind=" + encodeURIComponent(kind));
    if (seq !== playlistPreviewSeq) return; // уже выбран другой плейлист
    renderPlaylistPreview(data);
  } catch (e) {
    if (seq !== playlistPreviewSeq) return;
    $("#pl-preview-count").textContent = "ошибка";
    log("Треки плейлиста: " + e.message);
  }
}


$("#playlist").addEventListener("change", () => {
  syncAddButton();
  loadPlaylistPreview();
});
$("#btn-pl-refresh").addEventListener("click", (e) => {
  e.preventDefault();
  e.stopPropagation();
  loadPlaylistPreview();
});

// ---------------------------------------------------------------- album item
// Единая отрисовка строки альбома (сохранённые / любимые / поиск).
// textContent вместо innerHTML: названия и артисты приходят из внешнего API.
function albumItem(a, extraText = "") {
  const item = document.createElement("div");
  item.className = "item";
  item.dataset.id = a.id;
  const title = document.createElement("b");
  title.textContent = a.title || "?";
  item.appendChild(title);
  const meta = document.createElement("span");
  const parts = [a.artists || "", a.year || "", a.track_count ? a.track_count + " тр." : "", "id " + a.id];
  if (extraText) parts.push(extraText);
  meta.textContent = " " + parts.filter((x) => x !== "").join(" · ");
  item.appendChild(meta);
  return item;
}

// ---------------------------------------------------------------- saved albums
let savedAlbums = [];

// фильтр по названию/артисту/id (регистронезависимо); пустой запрос — весь список
function filterAlbums(albums, query) {
  const q = (query || "").trim().toLowerCase();
  if (!q) return albums;
  return albums.filter((a) => `${a.title || ""} ${a.artists || ""} ${a.id}`.toLowerCase().includes(q));
}

// сохранённые альбомы: сворачиваемый блок, у каждой строки своя кнопка удаления
function renderSaved() {
  const box = $("#saved-list");
  const count = $("#saved-count");
  if (!box) return;
  box.innerHTML = "";
  const q = ($("#saved-filter").value || "").trim().toLowerCase();
  const albums = filterAlbums(savedAlbums, q);
  if (count) count.textContent = savedAlbums.length ? `${savedAlbums.length} шт.` : "";
  if (!albums.length) {
    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = savedAlbums.length ? "Ничего не найдено" : "Пока пусто — сохраните альбом";
    box.appendChild(hint);
    return;
  }
  albums.forEach((a) => {
    const item = document.createElement("div");
    item.className = "item saved-item";
    item.dataset.id = a.id;
    const label = document.createElement("span");
    label.className = "saved-title";
    const labelTitle = document.createElement("b");
    labelTitle.textContent = a.title || "?";
    label.appendChild(labelTitle);
    const labelMeta = document.createElement("span");
    labelMeta.textContent = ` ${a.artists || ""}${a.year ? " · " + a.year : ""} · id ${a.id}`;
    label.appendChild(labelMeta);
    label.addEventListener("click", () => {
      $("#album").value = a.id;
      loadAlbumTracks();
    });
    item.appendChild(label);
    const del = document.createElement("button");
    del.className = "secondary saved-del";
    del.type = "button";
    del.title = "Удалить из кэша";
    del.textContent = "✕";
    del.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        const data = await api("/api/saved/" + encodeURIComponent(a.id), { method: "DELETE" });
        savedAlbums = data.albums || [];
        renderSaved();
        log(`Альбом удалён из кэша: ${a.title} (${a.artists})`);
      } catch (err) {
        log("Удалить из кэша: " + err.message);
      }
    });
    item.appendChild(del);
    box.appendChild(item);
  });
}

async function loadSaved() {
  try {
    const data = await api("/api/saved");
    savedAlbums = data.albums || [];
    renderSaved();
  } catch (e) {
    log("Кэш альбомов: " + e.message);
  }
}

$("#saved-filter").addEventListener("input", () => renderSaved());

$("#btn-save-album").addEventListener("click", async () => {
  const id = parseAlbumInput();
  if (!id) { log("Сначала укажите альбом (ID или ссылку)"); return; }
  try {
    const data = await api("/api/saved", { method: "POST", body: JSON.stringify({ album: id }) });
    savedAlbums = data.albums || savedAlbums;
    $("#saved-filter").value = "";
    renderSaved();
    $("#saved-box").open = true;
    log(`Альбом сохранён в кэш: ${data.album.title} (${data.album.artists})`);
  } catch (e) {
    log("Сохранить: " + e.message);
  }
});

// ---------------------------------------------------------------- liked albums
let likedAlbums = [];
let likedLoading = false;

function markSelectedAlbum(container, id) {
  if (!container) return;
  container.querySelectorAll(".item").forEach((el) => {
    el.classList.toggle("selected", String(el.dataset.id) === String(id));
  });
}

// при выборе альбома подсвечиваем его во всех списках (лайки, поиск)
function selectAlbum(a, closeSearch) {
  $("#album").value = a.id;
  markSelectedAlbum($("#liked-results"), a.id);
  markSelectedAlbum($("#search-results"), a.id);
  if (closeSearch) $("#search-results").innerHTML = "";
  loadAlbumTracks();
}

function renderLiked() {
  const box = $("#liked-results");
  box.innerHTML = "";
  const q = ($("#liked-filter").value || "").trim().toLowerCase();
  const albums = filterAlbums(likedAlbums, q);
  albums.forEach((a) => {
    const item = albumItem(a);
    item.addEventListener("click", () => selectAlbum(a));
    box.appendChild(item);
  });
  const cur = ($("#album").value || "").trim();
  if (cur) markSelectedAlbum(box, cur);
  if (q && !albums.length) {
    box.innerHTML = '<p class="hint">Ничего не найдено</p>';
  }
  const count = $("#liked-count");
  if (count) count.textContent = likedAlbums.length ? `${likedAlbums.length} шт.` : "";
}

async function loadLiked() {
  const box = $("#liked-results");
  if (likedLoading) return;
  likedLoading = true;
  box.innerHTML = '<p class="hint">Загружаю любимые альбомы...</p>';
  try {
    const data = await api("/api/liked-albums");
    likedAlbums = data.albums || [];
    renderLiked();
    log(`Любимые альбомы: ${likedAlbums.length}`);
  } catch (e) {
    box.innerHTML = "";
    log("Любимые альбомы: " + e.message);
  } finally {
    likedLoading = false;
  }
}

$("#btn-liked-load").addEventListener("click", (e) => {
  e.preventDefault(); // не сворачивать/разворачивать details по клику на кнопке
  e.stopPropagation();
  loadLiked();
});
$("#liked-filter").addEventListener("input", () => renderLiked());
// список грузим только когда пользователь раскрыл блок вручную
$("#liked-box").addEventListener("toggle", () => {
  if ($("#liked-box").open && !likedAlbums.length) loadLiked();
});

// ---------------------------------------------------------------- search
$("#btn-search").addEventListener("click", doSearch);
$("#album").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    doSearch();
  }
});

async function doSearch() {
  const q = $("#album").value.trim();
  if (!q) return;
  const box = $("#search-results");
  box.innerHTML = "";
  try {
    const data = await api("/api/search?q=" + encodeURIComponent(q));
    (data.albums || []).forEach((a) => {
      const item = albumItem(a);
      item.addEventListener("click", () => selectAlbum(a, true));
      box.appendChild(item);
    });
    if (!data.albums || !data.albums.length) log("Ничего не найдено");
  } catch (e) {
    log("Поиск: " + e.message);
  }
}

// ---------------------------------------------------------------- tracks
let albumTracks = [];
// помечать ли доп. треки: бейдж «доп.» и снятая галочка (настройка в конфиге)
let showExtraMarks = true;

// строка трека для превью плейлиста, истории и списка треков альбома.
// opts: { withCheckbox, value, checked, onChange, index, className, showExtra, withArtists, artistsPrefix, withDuration }
function trackRow(t, opts = {}) {
  const isExtra = !!t.extra && (opts.showExtra ?? showExtraMarks);
  const row = document.createElement(opts.withCheckbox ? "label" : "div");
  row.className = (opts.className || "track") + (isExtra ? " extra" : "") + (t.available === false ? " unavailable" : "");

  if (opts.withCheckbox) {
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = opts.value ?? t.id;
    cb.checked = opts.checked ?? !isExtra;
    if (opts.onChange) cb.addEventListener("change", opts.onChange);
    row.appendChild(cb);
  }
  if (opts.index != null) {
    row.appendChild(trackSpan("num", opts.index));
  }

  row.appendChild(trackSpan("title", t.title || `#${t.id}`));
  if (t.version) row.appendChild(trackSpan("ver", ` (${t.version})`));
  if (opts.withArtists && t.artists) row.appendChild(trackSpan("artists", (opts.artistsPrefix || "") + t.artists));
  if (isExtra) row.appendChild(trackSpan("badge", "доп."));
  if (opts.withDuration) row.appendChild(trackSpan("dur", fmtDur(t.duration_ms)));
  return row;
}

function trackSpan(className, text) {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  return span;
}

function syncShowExtra() {
  const sel = $("#show-extra");
  if (sel) sel.value = showExtraMarks ? "1" : "0";
}

// цветовая схема: "" — стандартная, "yandex" — чёрно-жёлтая (хранится в конфиге)
const THEMES = ["", "yandex"];
function applyTheme(theme) {
  const t = THEMES.includes(theme) ? theme : "";
  if (t) document.body.dataset.theme = t;
  else delete document.body.dataset.theme;
}

function syncThemeSelect() {
  const sel = $("#theme");
  if (sel) sel.value = document.body.dataset.theme || "";
}

$("#theme").addEventListener("change", async (e) => {
  const v = THEMES.includes(e.target.value) ? e.target.value : "";
  applyTheme(v);
  try {
    await api("/api/settings", { method: "PUT", body: JSON.stringify({ theme: v }) });
  } catch (err) {
    log("Настройки: " + err.message);
  }
});

$("#show-extra").addEventListener("change", async (e) => {
  showExtraMarks = e.target.value === "1";
  if (albumTracks.length) renderTracks(albumTracks);
  try {
    await api("/api/settings", { method: "PUT", body: JSON.stringify({ show_extra: showExtraMarks }) });
  } catch (err) {
    log("Настройки: " + err.message);
  }
});

function parseAlbumInput() {
  const v = $("#album").value.trim();
  if (!v) return null;
  const m = v.match(/\/album\/(\d+)/);
  if (m) return m[1];
  if (/^\d+$/.test(v)) return v;
  return null;
}

function selectedTrackIds() {
  return $$("#tracks-list input[type=checkbox]")
    .filter((cb) => cb.checked)
    .map((cb) => Number(cb.value));
}

// ставит/снимает все чекбоксы в контейнере; keepExtra — не трогать строки .extra
function setAllCheckboxes(containerSelector, checked, { keepExtra = false } = {}) {
  $$(`${containerSelector} input[type=checkbox]`).forEach((cb) => {
    if (keepExtra && cb.closest(".extra")) return;
    cb.checked = checked;
  });
}

function updateTracksStatus() {
  if (!albumTracks.length) return;
  $("#tracks-status").textContent = `Выбрано ${selectedTrackIds().length} из ${albumTracks.length}`;
}

function renderTracks(tracks) {
  const box = $("#tracks-box");
  const list = $("#tracks-list");
  albumTracks = tracks || [];
  list.innerHTML = "";
  if (!albumTracks.length) {
    box.style.display = "none";
    return;
  }
  box.style.display = "block";
  albumTracks.forEach((t) => {
    list.appendChild(trackRow(t, {
      className: "track",
      withCheckbox: true,
      index: t.index,
      onChange: updateTracksStatus,
    }));
  });
  updateTracksStatus();
}

async function loadAlbumTracks() {
  const id = parseAlbumInput();
  if (!id) return;
  try {
    const data = await api("/api/album-tracks?album=" + encodeURIComponent(id));
    const extra = (data.tracks || []).filter((t) => t.extra).length;
    $("#tracks-title").textContent =
      `${data.album.title}${data.album.artists ? " — " + data.album.artists : ""} (${(data.tracks || []).length})`;
    renderTracks(data.tracks);
    if (extra && showExtraMarks) log(`Доп. версии (live/demo/интро): ${extra} — галочки сняты, можно включить`);
  } catch (e) {
    log("Треки: " + e.message);
  }
}

$("#btn-tracks-none").addEventListener("click", () => {
  // снимаем всё, кроме строк .extra (у них галочка снята по умолчанию)
  setAllCheckboxes("#tracks-list", false, { keepExtra: true });
  updateTracksStatus();
});

$("#btn-tracks-all").addEventListener("click", () => {
  setAllCheckboxes("#tracks-list", true);
  updateTracksStatus();
});

$("#btn-tracks-clear").addEventListener("click", () => {
  setAllCheckboxes("#tracks-list", false);
  updateTracksStatus();
});

$("#album").addEventListener("change", () => {
  if (parseAlbumInput()) loadAlbumTracks();
});

// ---------------------------------------------------------------- add
function payload() {
  const p = {
    album: $("#album").value.trim(),
    playlist_kind: $("#playlist").value || null,
    skip_existing: $("#skip_existing").checked,
    at_end: $("#at_end").checked,
  };
  if (albumTracks.length) p.track_ids = selectedTrackIds();
  return p;
}


$("#btn-clear").addEventListener("click", async () => {
  const sel = $("#playlist");
  const kind = sel.value;
  if (!kind) { log("Выберите плейлист"); return; }
  const title = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].textContent : kind;
  if (!window.confirm(`Удалить все треки из плейлиста «${title}»?\nЭто действие нельзя отменить.`)) return;
  clearLog();
  try {
    const data = await api("/api/clear-playlist", {
      method: "POST",
      body: JSON.stringify({ playlist_kind: kind, confirm: true }),
    });
    log(`Плейлист «${data.playlist_title}» очищен, удалено треков: ${data.removed}`);
    await loadPlaylists();
    await loadPlaylistPreview();
  } catch (e) {
    log("Очистка: " + e.message);
  }
});

$("#btn-add").addEventListener("click", async () => {
  clearLog();
  const p = payload();
  try {
    const data = await api("/api/add", { method: "POST", body: JSON.stringify(p) });
    log(`Альбом: ${data.album.title} (${data.album.artists})`);
    log(`Плейлист: ${data.playlist_title}`);
    log(`Треков в альбоме: ${data.tracks_total}`);
    log(`Добавлено: ${data.added}, пропущено: ${data.skipped}`);
    await loadPlaylistPreview();
  } catch (e) {
    log("Ошибка: " + e.message);
  }
});

// ---------------------------------------------------------------- history
let historyDays = [];

// название выбранного в истории плейлиста для кнопки «Добавить отмеченные…»
function historyPlaylistTitle() {
  return selectedPlaylistTitle($("#history-playlist"));
}

function syncHistoryAddButton() {
  const btn = $("#btn-history-add");
  if (!btn) return;
  const t = historyPlaylistTitle();
  btn.textContent = t ? `Добавить в «${t}»` : "Добавить отмеченные в плейлист";
}

async function loadHistoryPlaylists() {
  const sel = $("#history-playlist");
  try {
    fillPlaylistsInto(sel, await api("/api/playlists"));
  } catch (e) {
    log("Плейлисты для истории: " + e.message);
  }
  syncHistoryAddButton();
}

$("#history-playlist").addEventListener("change", syncHistoryAddButton);

function updateHistoryStatus() {
  const total = document.querySelectorAll("#history-box input[type=checkbox]").length;
  const sel = document.querySelectorAll("#history-box input[type=checkbox]:checked").length;
  $("#history-status").textContent = total ? `Выбрано ${sel} из ${total}` : "";
}

function fmtDate(iso) {
  // "2026-12-06" -> "06.12.2026" (порядок дней не меняем — это только отображение)
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  if (!m) return iso || "";
  return `${m[3]}.${m[2]}.${m[1]}`;
}

function renderHistory(days) {
  const box = $("#history-box");
  box.innerHTML = "";
  historyDays = days || [];
  if (!historyDays.length) {
    box.innerHTML = '<p class="hint">История пуста</p>';
    updateHistoryStatus();
    return;
  }
  historyDays.forEach((day) => {
    const dayBox = document.createElement("div");
    dayBox.className = "day";
    const header = document.createElement("div");
    header.className = "day-header";
    const count = day.items.reduce((n, it) => n + it.tracks.length, 0);
    const dateB = document.createElement("b");
    dateB.textContent = fmtDate(day.date);
    header.appendChild(dateB);
    const countSpan = document.createElement("span");
    countSpan.className = "count";
    countSpan.textContent = `${count} тр.`;
    header.appendChild(countSpan);
    dayBox.appendChild(header);
    const itemsBox = document.createElement("div");
    itemsBox.className = "day-items";
    header.addEventListener("click", () => {
      itemsBox.style.display = itemsBox.style.display === "none" ? "" : "none";
    });
    day.items.forEach((it) => {
      it.tracks.forEach((t) => {
        itemsBox.appendChild(trackRow(t, {
          className: "hist-track",
          withCheckbox: true,
          value: `${t.id}:${t.album_id}`,
          checked: false,
          onChange: updateHistoryStatus,
          withArtists: true,
          withDuration: true,
        }));
      });
    });
    dayBox.appendChild(itemsBox);
    box.appendChild(dayBox);
  });
  updateHistoryStatus();
}

async function loadHistory() {
  $("#history-box").innerHTML = '<p class="hint">Загружаю историю...</p>';
  try {
    const data = await api("/api/history");
    renderHistory(data.days || []);
    log(`История: дней ${(data.days || []).length}, треков ${data.tracks_total}`);
  } catch (e) {
    $("#history-box").innerHTML = "";
    log("История: " + e.message);
  }
}

// ---------------------------------------------------------------- history export/import
$("#btn-history-export").addEventListener("click", async () => {
  const st = $("#history-io-status");
  st.textContent = "Готовлю файл...";
  try {
    const res = await fetch("/api/history/export");
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try { detail = (await res.json()).detail || detail; } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    // имя файла из Content-Disposition, иначе дата
    const cd = res.headers.get("Content-Disposition") || "";
    const m = /filename="?([^";]+)"?/.exec(cd);
    const name = m ? m[1] : `yambuddy-history-${new Date().toISOString().slice(0, 10)}.json`;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    st.textContent = `Файл сохранён: ${name}`;
    log(`Экспорт истории: ${name}`);
  } catch (e) {
    st.textContent = "Ошибка экспорта: " + e.message;
    log("Экспорт истории: " + e.message);
  }
});

$("#history-import-file").addEventListener("change", async (e) => {
  const file = e.target.files && e.target.files[0];
  e.target.value = ""; // чтобы повторный выбор того же файла сработал
  if (!file) return;
  const st = $("#history-io-status");
  st.textContent = `Загружаю ${file.name}...`;
  try {
    const raw = await file.text();
    const data = await api("/api/history/import", { method: "POST", body: raw });
    st.textContent = `Импорт выполнен: дней в архиве — ${data.days_total}`;
    log(`Импорт истории: дней в архиве ${data.days_total}`);
    // если история открыта — перечитаем из архива
    historyDays = [];
    if ($("#tab-history").classList.contains("active")) loadHistory();
  } catch (err) {
    st.textContent = "Ошибка импорта: " + err.message;
    log("Импорт истории: " + err.message);
  }
});

$("#btn-history-load").addEventListener("click", loadHistory);

$("#btn-history-all").addEventListener("click", () => {
  setAllCheckboxes("#history-box", true);
  updateHistoryStatus();
});

$("#btn-history-none").addEventListener("click", () => {
  setAllCheckboxes("#history-box", false);
  updateHistoryStatus();
});

$("#btn-history-add").addEventListener("click", async () => {
  const kind = $("#history-playlist").value;
  if (!kind) { log("Выберите плейлист"); return; }
  const checked = Array.from(document.querySelectorAll("#history-box input[type=checkbox]:checked"));
  if (!checked.length) { log("Ничего не отмечено"); return; }
  // группируем по album_id, чтобы вставлять альбомами
  const byAlbum = new Map();
  checked.forEach((cb) => {
    const [tid, aid] = cb.value.split(":");
    if (!byAlbum.has(aid)) byAlbum.set(aid, []);
    byAlbum.get(aid).push(Number(tid));
  });
  clearLog();
  try {
    let addedTotal = 0;
    let skippedTotal = 0;
    for (const [aid, tids] of byAlbum) {
      const data = await api("/api/add", {
        method: "POST",
        body: JSON.stringify({
          album: String(aid),
          playlist_kind: kind,
          skip_existing: $("#history-skip_existing").checked,
          at_end: $("#history-at_end").checked,
          track_ids: tids,
        }),
      });
      addedTotal += data.added || 0;
      skippedTotal += data.skipped || 0;
      log(`Альбом ${data.album.title}: добавлено ${data.added}, пропущено ${data.skipped}`);
    }
    log(`Итого: добавлено ${addedTotal}, пропущено ${skippedTotal}`);
    await loadPlaylists();
    await loadHistoryPlaylists();
    await loadPlaylistPreview();
  } catch (e) {
    log("История → плейлист: " + e.message);
  }
});

// ---------------------------------------------------------------- stats
let statsPeriod = "all";
let statsMode = "extended"; // extended (по умолчанию, с обложками) | compact
let statsLarge = false; // крупные значки (только в extended)
let statsData = null;
let statsLoading = false;

// настройка по умолчанию: compact | extended | large
// хранится на сервере отдельно для каждого устройства (stats_default в /api/config),
// чтоб переживать перезапуск и не зависеть от аккаунта/другого устройства;
// старый ключ localStorage подхватываем как запасной вариант
const STATS_DEFAULT_KEY = "yambuddy.statsDefault";
let statsDefaultView = "extended";
function loadStatsDefault() {
  const v = statsDefaultView;
  if (v === "compact") { statsMode = "compact"; statsLarge = false; }
  else if (v === "large") { statsMode = "extended"; statsLarge = true; }
  else { statsMode = "extended"; statsLarge = false; }
}
function syncStatsDefaultBtns() {
  const sel = $("#stats-default-view");
  if (sel) sel.value = statsDefaultView;
}
loadStatsDefault();

function fmtTotalTime(ms) {
  const totalMin = Math.round((ms || 0) / 60000);
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  return h ? `${h} ч ${m} мин` : `${m} мин`;
}

function statsRow(pos, name, sub, cnt, opts = {}) {
  const row = document.createElement("div");
  row.className = "stats-row";
  const posEl = document.createElement("span");
  posEl.className = "pos";
  posEl.textContent = pos;
  row.appendChild(posEl);
  if (opts.thumb) {
    const img = document.createElement("img");
    img.className = "thumb" + (opts.thumbClass ? " " + opts.thumbClass : "");
    img.loading = "lazy";
    img.alt = "";
    img.src = opts.thumb;
    // если картинка не загрузилась — прячем, ряд не съедет
    img.addEventListener("error", () => { img.style.visibility = "hidden"; });
    row.appendChild(img);
  }
  const nameEl = document.createElement("span");
  nameEl.className = "name";
  nameEl.textContent = name || "?";
  row.appendChild(nameEl);
  if (sub) {
    const subEl = document.createElement("span");
    subEl.className = "sub";
    subEl.textContent = sub;
    row.appendChild(subEl);
  }
  const cntEl = document.createElement("span");
  cntEl.className = "cnt";
  cntEl.textContent = cnt;
  row.appendChild(cntEl);
  return row;
}

function statsSection(title, rows) {
  const sec = document.createElement("div");
  sec.className = "stats-section";
  const h = document.createElement("h3");
  h.textContent = title;
  sec.appendChild(h);
  const list = document.createElement("div");
  list.className =
    "stats-list" +
    (statsMode === "extended" ? " extended" : "") +
    (statsMode === "extended" && statsLarge ? " large" : "");
  if (!rows.length) {
    const empty = document.createElement("div");
    empty.className = "stats-row";
    empty.style.color = "var(--muted)";
    empty.textContent = "Нет данных";
    list.appendChild(empty);
  } else {
    rows.forEach((r) => list.appendChild(r));
  }
  sec.appendChild(list);
  return sec;
}

function renderStats(data) {
  const box = $("#stats-box");
  box.innerHTML = "";
  const cards = document.createElement("div");
  cards.className = "stats-cards";
  [
    [data.tracks_total ?? 0, "треков"],
    [fmtTotalTime(data.duration_ms), "всего времени"],
    [data.days_count ?? 0, "дней с историей"],
  ].forEach(([val, lbl]) => {
    const c = document.createElement("div");
    c.className = "stats-card";
    c.innerHTML = `<div class="val"></div><div class="lbl"></div>`;
    c.querySelector(".val").textContent = val;
    c.querySelector(".lbl").textContent = lbl;
    cards.appendChild(c);
  });
  box.appendChild(cards);

  const extended = statsMode === "extended";
  const cols = document.createElement("div");
  cols.className = "stats-cols";
  cols.appendChild(
    statsSection(
      "Топ треков",
      (data.top_tracks || []).map((t, i) =>
        statsRow(i + 1, t.title || `#${t.id}`, t.artists || "", `${t.count} раз`)
      )
    )
  );
  cols.appendChild(
    statsSection(
      "Топ исполнителей",
      (data.top_artists || []).map((a, i) =>
        statsRow(i + 1, a.name, "", `${a.count} раз`, {
          thumb: extended ? a.cover : "",
          thumbClass: "artist-thumb",
        })
      )
    )
  );
  cols.appendChild(
    statsSection(
      "Топ альбомов",
      (data.top_albums || []).map((a, i) =>
        statsRow(i + 1, a.title || `Альбом #${a.album_id}`, a.artists || "", `${a.count} раз`, {
          thumb: extended ? a.cover : "",
        })
      )
    )
  );
  box.appendChild(cols);
}

function statsViewValue() {
  return statsMode === "compact" ? "compact" : statsLarge ? "large" : "extended";
}
function syncStatsView() {
  const sel = $("#stats-view");
  if (sel) sel.value = statsViewValue();
}
let statsReloadPending = false;
async function loadStats() {
  if (statsLoading) {
    // запрос уже идёт — перезапустим его после завершения, чтобы не потерять смену вида
    statsReloadPending = true;
    return;
  }
  statsLoading = true;
  const box = $("#stats-box");
  box.innerHTML = '<p class="hint">Считаю статистику...</p>';
  $$(".stats-period").forEach((b) => b.classList.toggle("active", b.dataset.period === statsPeriod));
  syncStatsView();
  syncStatsDefaultBtns();
  try {
    const data = await api(
      "/api/history-stats?period=" +
        encodeURIComponent(statsPeriod) +
        (statsLarge && statsMode === "extended" ? "&big=1" : "")
    );
    statsData = data;
    renderStats(data);
  } catch (e) {
    box.innerHTML = "";
    log("Статистика: " + e.message);
  } finally {
    statsLoading = false;
    if (statsReloadPending) {
      statsReloadPending = false;
      statsData = null;
      loadStats();
    }
  }
}

$("#btn-stats-load").addEventListener("click", () => {
  statsData = null; // принудительная перезагрузка
  loadStats();
});
$$(".stats-period").forEach((b) => {
  b.addEventListener("click", () => {
    statsPeriod = b.dataset.period;
    loadStats();
  });
});
// Выпадающий список на вкладке «Статистика» — временное переключение;
// настройка по умолчанию в «Настройках» не меняется.
function applyStatsView(view) {
  // view: compact | extended | large
  const prevLarge = statsMode === "extended" && statsLarge;
  statsMode = view === "compact" ? "compact" : "extended";
  statsLarge = view === "large";
  syncStatsView();
  if (prevLarge !== (statsMode === "extended" && statsLarge)) {
    // обложки другого размера приходят с сервера — перезапрашиваем
    statsData = null;
    loadStats();
  } else if (statsData) {
    // компактный <-> мелкие: перерисовываем без запроса
    renderStats(statsData);
  }
}
$("#stats-view").addEventListener("change", (e) => applyStatsView(e.target.value));
$("#stats-default-view").addEventListener("change", async (e) => {
  const v = e.target.value;
  statsDefaultView = v;
  try { localStorage.setItem(STATS_DEFAULT_KEY, v); } catch (_) {}
  loadStatsDefault();
  syncStatsDefaultBtns();
  try {
    await api("/api/settings", { method: "PUT", body: JSON.stringify({ stats_default: v }) });
  } catch (err) {
    log("Настройки: " + err.message);
  }
  // если статистика уже открыта — сразу применяем новый вид по умолчанию
  if (statsData) applyStatsView(statsDefaultView);
  else syncStatsView();
});
syncStatsView();
syncStatsDefaultBtns();

// ---------------------------------------------------------------- admin (сессии)
// Список профилей/устройств, которые подключались к серверу. Пока только
// просмотр (без пароля и без действий) — управление появится позже.
const STATS_VIEW_LABELS = { compact: "компактный вид", extended: "мелкие значки", large: "крупные значки" };

/*
 * Возраст по timestamp с сервера. Сервер (Python) отдаёт Unix-время —
 * это секунды; допускаем и миллисекунды (если придёт из JS), и ISO-строку.
 */
function fmtAge(ts) {
  if (!ts) return "";
  let t;
  if (typeof ts === "number") t = ts < 1e12 ? ts * 1000 : ts;
  else t = Date.parse(ts);
  if (isNaN(t)) return "";
  const diffMin = Math.floor((Date.now() - t) / 60000);
  if (diffMin < 1) return "только что";
  if (diffMin < 60) return `${diffMin} мин назад`;
  const h = Math.floor(diffMin / 60);
  if (h < 24) return `${h} ч назад`;
  const d = Math.floor(h / 24);
  return `${d} дн назад`;
}

function fmtBytes(n) {
  if (!n) return "0 Б";
  if (n < 1024) return `${n} Б`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} КБ`;
  return `${(n / (1024 * 1024)).toFixed(1)} МБ`;
}

// Ключ группы: ya id профиля (uid), иначе — само имя профиля.
// Профили одного аккаунта (uid + старые бэкапы) собираются в одну группу.
function adminAccountKey(p) {
  return p.uid ? `uid${p.uid}` : p.id;
}

function adminDeviceLine(d) {
  const view = d.stats_default ? STATS_VIEW_LABELS[d.stats_default] || d.stats_default : "вид по умолчанию";
  const when = d.last_seen ? fmtAge(d.last_seen) : fmtAge(d.mtime);
  const ip = d.ip || "IP неизвестен";
  return { ip, view, when, dev: d };
}

// Диалог подтверждения перед удалением (без alert/confirm-блокировок не надо, но
// confirm — самое простое и надёжное для локального инструмента).
function adminConfirmDeleteProfile(p) {
  const what = p.uid ? `профиль аккаунта uid${p.uid}` : `профиль ${p.id}`;
  return window.confirm(
    `Удалить ${what} (${p.id})?\n\n` +
    `Будут безвозвратно удалены: конфиг с токеном, история (${p.history_days || 0} дн.), ` +
    `устройства (${(p.devices || []).length}), сохранённые/любимые альбомы.`
  );
}

async function adminDeleteProfile(profileId) {
  const st = $("#admin-status");
  try {
    await api("/api/admin/delete-profile", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId }),
    });
    if (st) st.textContent = `Удалён профиль ${profileId}`;
    await loadAdmin();
  } catch (e) {
    if (st) st.textContent = e.message;
  }
}

async function adminDeleteDevice(profileId, deviceId, ip) {
  const st = $("#admin-status");
  const ok = window.confirm(
    `Отвязать устройство ${deviceId}${ip && ip !== "IP неизвестен" ? ` (${ip})` : ""} ` +
    `от профиля ${profileId}?\n\n` +
    `Его настройки устройства будут забыты: вид статистики, IP. ` +
    `При следующем заходе с него устройство заведётся заново.`
  );
  if (!ok) return;
  try {
    await api("/api/admin/delete-device", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, device_id: deviceId }),
    });
    if (st) st.textContent = `Отвязано устройство ${deviceId}`;
    await loadAdmin();
  } catch (e) {
    if (st) st.textContent = e.message;
  }
}

function adminIconBtn(icon, title, onClick, extraClass) {
  const btn = document.createElement("button");
  btn.className = "secondary session-icon-btn" + (extraClass ? " " + extraClass : "");
  btn.type = "button";
  btn.title = title;
  btn.textContent = icon;
  btn.addEventListener("click", (ev) => {
    ev.stopPropagation();
    onClick();
  });
  return btn;
}

function adminDeleteBtn(title, onClick) {
  return adminIconBtn("🗑", title, onClick, "session-del");
}

async function adminRenameDevice(profileId, deviceId, currentName) {
  const st = $("#admin-status");
  const answer = window.prompt(
    `Как назвать устройство ${deviceId}?\n\n` +
      `Например: «телефон», «планшет», «рабочий ноут». ` +
      `Имя показывается рядом с IP. Пустое поле — убрать имя.`,
    currentName || ""
  );
  if (answer === null) return; // отмена
  const name = answer.trim().slice(0, 40);
  try {
    await api("/api/admin/rename-device", {
      method: "POST",
      body: JSON.stringify({ profile_id: profileId, device_id: deviceId, name }),
    });
    if (st) st.textContent = name ? `Устройство ${deviceId} — «${name}»` : `Имя устройства ${deviceId} убрано`;
    await loadAdmin();
  } catch (e) {
    if (st) st.textContent = e.message;
  }
}

function adminIpBlock(ip, entries, curProfile, curDevice) {
  // Один блок = один IP (сессия) внутри группы-аккаунта.
  // entries — [{profile, dev}] (устройство может принадлежать любому профилю группы).
  const block = document.createElement("div");
  block.className = "session-ip";

  const head = document.createElement("div");
  head.className = "session-ip-head";
  const ipEl = document.createElement("b");
  ipEl.textContent = ip;
  ipEl.classList.add("session-ip-addr");
  head.appendChild(ipEl);
  const cnt = document.createElement("span");
  cnt.className = "session-ip-count";
  cnt.textContent = entries.length === 1 ? "1 устройство" : `${entries.length} устройств`;
  head.appendChild(cnt);
  block.appendChild(head);

  entries.forEach(({ profile, dev }) => {
    const line = adminDeviceLine(dev);
    const row = document.createElement("div");
    row.className = "session-device-row";
    const devId = document.createElement("span");
    devId.className = "session-device-id";
    devId.textContent = line.dev.id;
    devId.title = "ID устройства (cookie)";
    row.appendChild(devId);
    // имя устройства — подпись рядом с IP/id, а не замена IP
    const devName = (line.dev.name || "").trim();
    if (devName) {
      const nm = document.createElement("span");
      nm.className = "session-device-name";
      nm.textContent = devName;
      nm.title = "Имя устройства";
      row.appendChild(nm);
    }
    const meta = document.createElement("span");
    meta.className = "session-device-meta";
    meta.textContent = `${line.view} · ${line.when}`;
    row.appendChild(meta);
    // кнопку удаления не показываем для текущего устройства
    const isCurrent = profile.id === curProfile && dev.id === curDevice;
    if (!isCurrent) {
      row.appendChild(adminDeleteBtn(
        "Отвязать устройство",
        () => adminDeleteDevice(profile.id, dev.id, ip),
      ));
    }
    row.appendChild(adminIconBtn(
      "✏️",
      devName ? "Переименовать устройство" : "Задать имя устройству (телефон/планшет…)",
      () => adminRenameDevice(profile.id, dev.id, devName),
      "session-rename",
    ));
    block.appendChild(row);
  });
  return block;
}

function adminGroupBlock(key, profiles, curId, curDevice) {
  // Группа = аккаунт (ya id). Внутри — блоки устройств по IP.
  const group = document.createElement("div");
  group.className = "session-group";

  const head = document.createElement("div");
  head.className = "session-group-head";
  const title = document.createElement("b");
  title.className = "session-group-title";
  const login = (profiles.find((p) => p.login) || {}).login || "";
  title.textContent = login ? `${login} (${key})` : key;
  title.title = login ? `Логин аккаунта и его id: ${login} (${key})` : `id профиля: ${key}`;
  head.appendChild(title);

  const acct = profiles.find((p) => p.has_token);
  if (acct) {
    const tag = document.createElement("span");
    tag.className = "session-tag ok";
    tag.textContent = "✅ вход выполнен";
    head.appendChild(tag);
  }
  const hist = Math.max(0, ...profiles.map((p) => p.history_days || 0));
  if (hist) {
    const h = document.createElement("span");
    h.className = "session-tag";
    h.textContent = `${hist} дн. истории`;
    head.appendChild(h);
  }
  group.appendChild(head);

  // Собираем все устройства группы по IP (записи без IP — в отдельную корзину).
  const byIp = new Map();
  profiles.forEach((p) => {
    (p.devices || []).forEach((d) => {
      const ip = d.ip || "IP неизвестен";
      if (!byIp.has(ip)) byIp.set(ip, []);
      byIp.get(ip).push({ profile: p, dev: d });
    });
  });
  // сначала устройства с известным IP, потом неизвестные
  const ips = Array.from(byIp.keys()).sort((a, b) => (a === "IP неизвестен") - (b === "IP неизвестен"));
  ips.forEach((ip) => group.appendChild(adminIpBlock(ip, byIp.get(ip), curId, curDevice)));

  // Профили группы (без устройств) — компактной строкой для контекста
  const profs = document.createElement("div");
  profs.className = "session-profiles";
  profiles.forEach((p) => {
    const line = document.createElement("div");
    line.className = "session-profile-line";
    const nm = document.createElement("span");
    nm.className = "session-profile-id";
    nm.textContent = p.id;
    line.appendChild(nm);
    const meta = document.createElement("span");
    meta.className = "session-profile-meta";
    const parts = [];
    if (p.history_days) parts.push(`${p.history_days} дн.`);
    if (p.is_account) parts.push("профиль аккаунта");
    else if (p.is_default) parts.push("старый профиль default");
    else if (p.has_token) parts.push("старый профиль с токеном");
    else parts.push("анонимный");
    parts.push(`${p.files} файл. · ${fmtBytes(p.size)}`);
    meta.textContent = parts.join(" · ");
    line.appendChild(meta);
    if (p.id === curId) {
      const curTag = document.createElement("span");
      curTag.className = "session-tag current";
      curTag.textContent = "эта сессия";
      line.appendChild(curTag);
    } else if (!p.is_default) {
      // default не удаляем: это резервная копия владельца после миграции
      line.appendChild(adminDeleteBtn(
        "Удалить профиль со всеми данными",
        () => {
          if (adminConfirmDeleteProfile(p)) adminDeleteProfile(p.id);
        },
      ));
    }
    profs.appendChild(line);
  });
  group.appendChild(profs);
  return group;
}

function renderAdmin(data) {
  const box = $("#admin-box");
  box.innerHTML = "";
  const profiles = data.profiles || [];
  const cur = data.current;
  const curDevice = data.current_device;
  if (!profiles.length) {
    box.innerHTML = '<p class="hint">Профилей пока нет</p>';
    return;
  }
  // Группируем по ya id (uid): один аккаунт = одна группа, внутри — блоки по IP.
  const groups = new Map();
  profiles.forEach((p) => {
    const key = adminAccountKey(p);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(p);
  });

  // порядок групп: сначала та, где текущая сессия, потом по свежести
  const curKey = (profiles.find((p) => p.id === cur) && adminAccountKey(profiles.find((p) => p.id === cur))) || "";
  const keys = Array.from(groups.keys()).sort((a, b) => {
    if ((a === curKey) !== (b === curKey)) return a === curKey ? -1 : 1;
    const last = (k) => Math.max(0, ...groups.get(k).map((p) => p.updated_at || 0));
    return last(b) - last(a);
  });
  keys.forEach((key) => {
    const group = adminGroupBlock(key, groups.get(key), cur, curDevice);
    if (key === curKey) group.classList.add("current");
    box.appendChild(group);
  });
}

async function loadAdmin() {
  const box = $("#admin-box");
  const st = $("#admin-status");
  if (!box) return;
  box.innerHTML = '<p class="hint">Загружаю сессии...</p>';
  if (st) st.textContent = "";
  try {
    const data = await api("/api/admin/sessions");
    renderAdmin(data);
    if (st) {
      const n = (data.profiles || []).length;
      st.textContent = n ? `Всего: ${n}` : "";
    }
  } catch (e) {
    box.innerHTML = "";
    if (st) st.textContent = e.message;
  }
}

if ($("#btn-admin-load")) $("#btn-admin-load").addEventListener("click", () => loadAdmin());

// ---------------------------------------------------------------- init
loadConfig().then((cfg) => {
  // стартовая вкладка: без токена — «Настройки», с токеном — первая
  restoreTab(cfg && cfg.have_token);
  loadPlaylists().then(() => loadPlaylistPreview());
  loadHistoryPlaylists();
});
loadSaved();
