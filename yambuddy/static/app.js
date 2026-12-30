// YAMBuddy front-end (no framework)

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

// ---------------------------------------------------------------- tabs
function showTab(name, remember = true) {
  $$(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  // вкладке статистики даём больше ширины, чтобы колонки были шире
  const mainEl = document.querySelector("main");
  if (mainEl) mainEl.classList.toggle("wide", name === "stats");
  if (remember) {
    try { localStorage.setItem("yambuddy.tab", name); } catch (_) {}
  }
  // авто-загрузка данных при переходе на вкладку
  if (name === "history" && !historyDays.length) loadHistory();
  if (name === "stats" && !statsData) loadStats();
}

function restoreTab() {
  let saved = null;
  try { saved = localStorage.getItem("yambuddy.tab"); } catch (_) {}
  if (saved && document.getElementById("tab-" + saved)) showTab(saved, false);
}

$$(".tabs button").forEach((btn) => {
  btn.addEventListener("click", () => showTab(btn.dataset.tab));
});

$("#btn-goto-auth").addEventListener("click", () => showTab("auth"));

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
  $("#saved-status").textContent = data.have_token
    ? `Авторизован (uid ${data.config.uid || "?"})`
    : "Не авторизован";
  updateAuthWarning(data.have_token);
  $("#auth-badge").style.display = data.have_token ? "inline" : "none";
  // иконка состояния во вкладке «Настройки»
  $("#auth-state-icon").textContent = data.have_token ? "✅" : "⚠️";
  // вид статистики по умолчанию из конфига (переживает перезапуск)
  // пометка доп. треков (по умолчанию — включена)
  showExtraMarks = !data.config || data.config.show_extra !== false;
  syncShowExtra();
  const sd = data.config && data.config.stats_default;
  if (["compact", "extended", "large"].includes(sd)) {
    statsDefaultView = sd;
  } else {
    let legacy = null;
    try { legacy = localStorage.getItem(STATS_DEFAULT_KEY); } catch (_) {}
    if (["compact", "extended", "large"].includes(legacy)) statsDefaultView = legacy;
  }
  loadStatsDefault();
  syncStatsDefaultBtns();
  if (!statsData) syncStatsView();
  return data;
}

function updateAuthWarning(haveToken) {
  const box = $("#auth-warning");
  if (!box) return;
  // предупреждение показываем только на вкладке добавления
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
    $("#auth-status").textContent = `Готово, uid ${st.uid}`;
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

// заполняет списки выбора плейлистов одинаковыми опциями
function fillPlaylistSelect(sel, data) {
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

async function loadPlaylists() {
  const sel = $("#playlist");
  const prev = sel.value; // выбранный плейлист, чтобы не скидывать на первый
  try {
    fillPlaylistSelect(sel, await api("/api/playlists"));
    // возвращаем прежний выбор, если такой плейлист ещё есть
    if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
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
    const row = document.createElement("div");
    row.className = "pl-track";
    const num = document.createElement("span");
    num.className = "num";
    num.textContent = i + 1;
    row.appendChild(num);
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = t.title || `#${t.id}`;
    row.appendChild(title);
    if (t.version) {
      const ver = document.createElement("span");
      ver.className = "ver";
      ver.textContent = `(${t.version})`;
      row.appendChild(ver);
    }
    if (t.artists) {
      const artists = document.createElement("span");
      artists.className = "artists";
      artists.textContent = `— ${t.artists}`;
      row.appendChild(artists);
    }
    const dur = document.createElement("span");
    dur.className = "dur";
    dur.textContent = fmtDur(t.duration_ms);
    row.appendChild(dur);
    list.appendChild(row);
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

// сохранённые альбомы: сворачиваемый блок, у каждой строки своя кнопка удаления
function renderSaved() {
  const box = $("#saved-list");
  const count = $("#saved-count");
  if (!box) return;
  box.innerHTML = "";
  const q = ($("#saved-filter").value || "").trim().toLowerCase();
  const albums = q
    ? savedAlbums.filter((a) => `${a.title || ""} ${a.artists || ""} ${a.id}`.toLowerCase().includes(q))
    : savedAlbums;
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
  const albums = q
    ? likedAlbums.filter((a) => `${a.title || ""} ${a.artists || ""} ${a.id}`.toLowerCase().includes(q))
    : likedAlbums;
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

function syncShowExtra() {
  const sel = $("#show-extra");
  if (sel) sel.value = showExtraMarks ? "1" : "0";
}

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
  const ids = [];
  document.querySelectorAll("#tracks-list input[type=checkbox]").forEach((cb) => {
    if (cb.checked) ids.push(Number(cb.value));
  });
  return ids;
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
    const row = document.createElement("label");
    const isExtra = !!t.extra && showExtraMarks;
    row.className = "track" + (isExtra ? " extra" : "") + (t.available === false ? " unavailable" : "");

    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = t.id;
    cb.checked = !isExtra; // по умолчанию не берём доп. треки (если пометка включена)
    cb.addEventListener("change", updateTracksStatus);
    row.appendChild(cb);

    const num = document.createElement("span");
    num.className = "num";
    num.textContent = t.index;
    row.appendChild(num);

    const title = document.createElement("span");
    title.className = "title";
    title.textContent = t.title;
    row.appendChild(title);

    if (t.version) {
      const ver = document.createElement("span");
      ver.className = "ver";
      ver.textContent = ` (${t.version})`;
      row.appendChild(ver);
    }
    if (isExtra) {
      const badge = document.createElement("span");
      badge.className = "badge";
      badge.textContent = "доп.";
      row.appendChild(badge);
    }
    list.appendChild(row);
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
  document.querySelectorAll("#tracks-list input[type=checkbox]").forEach((cb) => {
    const row = cb.closest(".track");
    cb.checked = !(row && row.classList.contains("extra"));
  });
  updateTracksStatus();
});

$("#btn-tracks-all").addEventListener("click", () => {
  document.querySelectorAll("#tracks-list input[type=checkbox]").forEach((cb) => {
    cb.checked = true;
  });
  updateTracksStatus();
});

$("#btn-tracks-clear").addEventListener("click", () => {
  document.querySelectorAll("#tracks-list input[type=checkbox]").forEach((cb) => {
    cb.checked = false;
  });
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
    const data = await api("/api/playlists");
    fillPlaylistSelect(sel, data);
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
        const row = document.createElement("label");
        row.className = "hist-track" + (t.extra ? " extra" : "") + (t.available === false ? " unavailable" : "");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.value = `${t.id}:${t.album_id}`;
        cb.checked = false;
        cb.addEventListener("change", updateHistoryStatus);
        row.appendChild(cb);
        const title = document.createElement("span");
        title.className = "title";
        title.textContent = t.title || `#${t.id}`;
        row.appendChild(title);
        const artists = document.createElement("span");
        artists.className = "artists";
        artists.textContent = t.artists || "";
        row.appendChild(artists);
        const dur = document.createElement("span");
        dur.className = "dur";
        dur.textContent = fmtDur(t.duration_ms);
        row.appendChild(dur);
        itemsBox.appendChild(row);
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
  document.querySelectorAll("#history-box input[type=checkbox]").forEach((cb) => { cb.checked = true; });
  updateHistoryStatus();
});

$("#btn-history-none").addEventListener("click", () => {
  document.querySelectorAll("#history-box input[type=checkbox]").forEach((cb) => { cb.checked = false; });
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
// хранится в конфиге (stats_default), чтоб переживать перезапуск приложения;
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

// ---------------------------------------------------------------- init
restoreTab();
loadConfig().then(() => {
  loadPlaylists().then(() => loadPlaylistPreview());
  loadHistoryPlaylists();
});
loadSaved();
