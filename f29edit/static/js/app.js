// -----------------------------------------------------------------------
// F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
// -----------------------------------------------------------------------
// F-29 Editor UI: resource list, image and hex views. View settings are
// remembered per resource (and per X.EXE) in localStorage.
"use strict";

const $ = (id) => document.getElementById(id);
const S = { lang: localStorage.getItem("f29.lang") || (/^pl\b/i.test(navigator.language || "") ? "pl" : "en"), game: null, sel: null, tab: "image", hexOff: 0,
            grouped: localStorage.getItem("f29.grouped") === "1" };
const WIDTHS = [320, 256, 160, 128, 64, 48, 32, 24, 16, 8];
const HEX_PAGE = 4096;
const VIEW_KEY = "view2";          // bumped when the default views change, so old saved views go

// A bar to drag the width of a panel with the mouse; the width is kept in localStorage under key.
// side: the panel lies to the "left" or "right" of the bar.
function splitter(bar, panel, key, side, onChange) {
  const saved = parseInt(localStorage.getItem(key) || "", 10);
  if (saved > 0) panel.style.width = saved + "px";
  bar.addEventListener("mousedown", (e) => {
    e.preventDefault();
    const x0 = e.clientX, w0 = panel.getBoundingClientRect().width;
    document.body.classList.add("resizing");
    const move = (ev) => {
      const dx = ev.clientX - x0;
      const w = Math.round(Math.max(200, Math.min(window.innerWidth * 0.6, w0 + (side === "left" ? dx : -dx))));
      panel.style.width = w + "px";
      onChange();
    };
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      document.body.classList.remove("resizing");
      localStorage.setItem(key, String(Math.round(panel.getBoundingClientRect().width)));
      onChange();
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  });
}

function t(key, ...args) {
  const d = window.I18N[S.lang] || window.I18N.pl;
  let s = d[key] !== undefined ? d[key] : key;
  args.forEach((a, i) => { s = s.split("{" + i + "}").join(a); });
  return s;
}

function applyLang() {
  document.documentElement.lang = S.lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll("[data-i18n-title]").forEach((el) => { el.title = t(el.dataset.i18nTitle); });
  document.querySelectorAll("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
  document.querySelectorAll("[data-lang]").forEach((b) => b.classList.toggle("on", b.dataset.lang === S.lang));
  if (S.game) { fillPalettes(); renderList(); showGameInfo(); if (S.sel) showResource(false); }
}

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast.tm);
  toast.tm = setTimeout(() => { el.hidden = true; }, 6000);
}

function errText(detail) {
  if (detail && detail.code) return t("err_" + detail.code, ...(detail.args || []));
  return t("err_other", typeof detail === "string" ? detail : JSON.stringify(detail));
}

async function api(path, opts) {
  let r;
  try { r = await fetch(path, opts); } catch (e) { throw new Error(t("err_network")); }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(errText(body.detail));
  return body;
}

// ---- game -------------------------------------------------------------

async function loadGame() {
  const g = await api("/api/game");
  if (!g.path) { $("game-path").value = g.suggest || ""; setGame(null); return; }
  setGame(g);
}

async function openGame(path) {
  try { setGame(await api("/api/game", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) })); }
  catch (e) { toast(e.message); }
}

function setGame(g) {
  S.game = g;
  Model3D.reset();
  MapView.reset();
  S.sel = null;
  $("empty").hidden = !!g;
  $("res-view").hidden = true;
  $("texts-view").hidden = true;
  $("missions-view").hidden = true;
  Missions.reset();
  S.texts = null;
  if (g) $("game-path").value = g.path;
  fillPalettes();
  renderList();
  showGameInfo();
  if (g && g.resources.length) {
    const last = JSON.parse(localStorage.getItem(keyOf("sel")) || "null");
    const r = last && (last[0] === TEXTS.arc ? (last[1] === MISSIONS.idx ? MISSIONS : TEXTS)
                                             : g.resources.find((x) => x.arc === last[0] && x.idx === last[1]));
    select(r || g.resources[0]);
  }
}

function showGameInfo() {
  const g = S.game;
  const badge = $("mod-badge");
  badge.hidden = !g;
  $("mod-create").hidden = !g || g.mod;
  document.querySelectorAll("#ul-png, .mod-only").forEach((el) => { el.hidden = !g || !g.mod; });
  // loading an OBJ is shown in the original too, greyed out, so it can be found
  $("m-obj-ul").disabled = !g || !g.mod;
  $("m-obj-ul").title = g && g.mod ? t("load_obj_hint") : t("load_obj_mod");
  if (!g) { $("game-info").textContent = ""; return; }
  const v = g.version === "SB" ? t("version_SB") : t("version", g.version);
  $("game-info").textContent = v + " \u00b7 " + t("palettes", g.palettes.length);
  badge.textContent = g.mod ? t("mod_badge") : t("orig_badge");
  badge.title = g.mod ? t("mod_from", g.source || "?") : t("orig_title");
  badge.classList.toggle("orig", !g.mod);
}

// a mod's X.EXE changes with every edit (the archive index): its saved
// views go by its directory instead
function keyOf(what, r) {
  const id = S.game ? (S.game.mod ? "mod:" + S.game.path : S.game.exe_md5.slice(0, 8)) : "-";
  const base = "f29." + id + "." + what;
  return r ? base + "." + r.arc + "." + r.idx : base;
}

async function createMod() {
  const g = S.game;
  const path = window.prompt(t("mod_prompt"), g.path.replace(/[\\/]+$/, "") + "_MOD");
  if (!path) return;
  try {
    setGame(await api("/api/mod", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) }));
    toast(t("mod_created", S.game.path));
  } catch (e) { toast(e.message); }
}

// the game again after an edit, keeping the resource and the view
async function refreshGame(g) {
  g = g || await api("/api/game");
  const sel = S.sel;
  S.game = g;
  Model3D.refresh();
  MapView.refresh();
  Missions.refresh();
  renderList();
  showGameInfo();
  const r = sel && g.resources.find((x) => x.arc === sel.arc && x.idx === sel.idx);
  if (r) {
    S.sel = r;
    if (r._row) r._row.classList.add("sel");
    $("res-meta").textContent = t("meta", r.type, resName(r), r.size.toLocaleString(), r.packed.toLocaleString(), r.off.toLocaleString());
    drawImage();
  }
}

async function importPng(file) {
  const r = S.sel;
  const v = view();
  if (!["planar", "plane2", "sheet"].includes(v.mode)) { toast(t("err_bad_mode", v.mode)); return; }
  try {
    const res = await api(imgUrl(r, v, {}), { method: "POST", headers: { "Content-Type": "image/png" }, body: file });
    const packed = Object.entries(res.packed).map(([k, n]) => k + ": " + n.toLocaleString() + " B").join(", ");
    toast(t("imported", packed || "-") + (res.inexact ? "\n" + t("imported_inexact", res.inexact) : ""));
    await refreshGame();
  } catch (e) { toast(e.message); }
}

// ---- list -------------------------------------------------------------

// the sound driver overlay (RETAL.00 #15) is code: the SB patch replaces
// it, the editor leaves it out
const GROUPS = ["screens", "cockpit", "sprites", "theatres", "models", "other"];

// the resources in the order of the list: by archive, or (an option) by what they hold
function listed() {
  if (!S.game) return [];
  const list = S.game.resources.filter((r) => r.kind !== "sound");
  if (!S.grouped) return list;
  const g = (r) => GROUPS.indexOf(r.group || "other");
  return list.slice().sort((a, b) => g(a) - g(b) || (a.order || 0) - (b.order || 0) || a.arc - b.arc || a.idx - b.idx);
}

function headOf(r) { return S.grouped ? t("group_" + (r.group || "other")) : "RETAL.0" + r.arc; }

// X.EXE's texts are not an archive resource: a row of their own on top
const TEXTS = { arc: "exe", idx: "texts", kind: "texts" };
const MISSIONS = { arc: "exe", idx: "missions", kind: "missions" };
const EXE_ROWS = [TEXTS, MISSIONS];

// "kind / title"
function resName(r) {
  return t("kind_" + r.kind) + (r.title ? " / " + r.title : "");
}

function renderList() {
  const box = $("res-list");
  box.innerHTML = "";
  if (!S.game) return;
  const h = document.createElement("div");
  h.className = "arc-head";
  h.textContent = "X.EXE";
  box.appendChild(h);
  for (const x of EXE_ROWS) {
    const tr = document.createElement("div");
    tr.className = "res" + (S.sel === x ? " sel" : "");
    tr.innerHTML = '<span class="n"></span><span class="t"></span><span class="kind-texts">' + t("kind_" + x.kind) + '</span><span class="s"></span>';
    tr.onclick = () => select(x);
    x._row = tr;
    box.appendChild(tr);
  }
  let head = null;
  for (const r of listed()) {
    if (headOf(r) !== head) {
      head = headOf(r);
      const h = document.createElement("div");
      h.className = "arc-head";
      h.textContent = head;
      box.appendChild(h);
    }
    const row = document.createElement("div");
    row.className = "res" + (S.sel === r ? " sel" : "");
    row.innerHTML = '<span class="n">' + (S.grouped ? r.arc + "/" : "#") + r.idx + '</span><span class="t">' + r.type +
      '</span><span class="kind-' + r.kind + '">' + resName(r) + '</span><span class="s">' +
      r.size.toLocaleString() + '</span>';
    row.title = t("type") + " " + r.type;
    row.onclick = () => select(r);
    r._row = row;
    box.appendChild(row);
  }
}

function select(r) {
  if (S.sel && S.sel._row) S.sel._row.classList.remove("sel");
  S.sel = r;
  if (r._row) { r._row.classList.add("sel"); r._row.scrollIntoView({ block: "nearest" }); }
  localStorage.setItem(keyOf("sel"), JSON.stringify([r.arc, r.idx]));
  S.hexOff = 0;
  $("gallery").hidden = true;
  if (r === TEXTS) { showTexts(); return; }
  if (r === MISSIONS) { Missions.show(); return; }
  loadView(r);
  showResource(true);
}

// jump to model i of resource arc/idx (the map's "show model")
function openModel(arc, idx, i) {
  const r = S.game && S.game.resources.find((x) => x.arc === arc && x.idx === idx);
  if (!r) return;
  localStorage.setItem(keyOf("model", r), String(i));
  localStorage.setItem(keyOf("tab", r), "models");
  select(r);
}

function move(d) {
  if (!S.game) return;
  const list = EXE_ROWS.concat(listed());
  const i = S.sel ? list.indexOf(S.sel) : -1;
  const n = Math.max(0, Math.min(list.length - 1, i + d));
  if (list[n] && list[n] !== S.sel) select(list[n]);
}

// ---- texts of X.EXE ---------------------------------------------------
// One textarea per string; a new line shows the game's line break (code
// 04, "|" in the API). {..} are control codes: they stay as they are.

async function showTexts() {
  $("res-view").hidden = true;
  $("missions-view").hidden = true;
  $("texts-view").hidden = false;
  $("view").classList.remove("fill");
  if (!S.texts) {
    try { S.texts = (await api("/api/texts")).texts; }
    catch (e) { toast(e.message); return; }
  }
  drawTexts();
}

function textKind(s) {
  return s.kind === "word" ? "word" : s.kind === "list" ? "list" : "screen";
}

function drawTexts() {
  const box = $("tx-list");
  box.innerHTML = "";
  if (!S.texts) return;
  const q = $("tx-find").value.trim().toUpperCase();
  const kind = $("tx-kind").value;
  const rows = S.texts.filter((s) => (!kind || textKind(s) === kind) && (!q || s.text.includes(q)));
  $("tx-info").textContent = t("texts_count", rows.length, S.texts.length);
  let group = null;
  for (const s of rows) {
    const g = textKind(s) === "list" ? "list:" + s.group : textKind(s);
    if (g !== group) {
      group = g;
      const h = document.createElement("div");
      h.className = "tx-group";
      h.textContent = g.startsWith("list:") ? t("texts_list_at", "0x" + s.group.toString(16).toUpperCase()) : t("texts_g_" + g);
      box.appendChild(h);
    }
    box.appendChild(textRow(s));
  }
}

function textRow(s) {
  const row = document.createElement("div");
  row.className = "tx-row";
  const a = document.createElement("div");
  a.className = "a";
  a.textContent = "0x" + s.at.toString(16).toUpperCase();
  if (s.kind === "word") {
    const b = document.createElement("b");
    b.textContent = t("texts_word", s.used_by);
    a.appendChild(b);
  }
  const ta = document.createElement("textarea");
  const shown = s.text.replace(/\|/g, "\n");
  ta.value = shown;
  ta.rows = Math.min(8, shown.split("\n").length);
  ta.spellcheck = false;
  ta.readOnly = !S.game.mod;
  const side = document.createElement("div");
  side.className = "s";
  const size = document.createElement("span");
  size.textContent = t("texts_bytes", s.size);
  side.appendChild(size);
  if (S.game.mod) {
    const save = document.createElement("button");
    save.type = "button";
    save.textContent = t("save");
    save.disabled = true;
    ta.oninput = () => { const ch = ta.value !== shown; ta.classList.toggle("changed", ch); save.disabled = !ch; };
    save.onclick = () => saveText(s, ta.value.toUpperCase().replace(/\r?\n/g, "|"));
    side.appendChild(save);
  }
  row.append(a, ta, side);
  return row;
}

async function saveText(s, text) {
  try {
    const r = await api("/api/texts/" + s.at, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    const y = window.scrollY;
    await refreshGame();
    S.texts = r.texts;
    showTexts();
    window.scrollTo(0, y);
    toast(t("texts_saved"));
  } catch (e) { toast(e.message); }
}

// ---- resource view ----------------------------------------------------

function defaults(r) {
  const pal = S.game.palettes.length ? 1 : 0;
  const v = r.views && r.views[0];
  if (v) return { mode: v.mode, width: v.width, offset: v.offset, height: v.height, pal: v.pal, ega: false };
  return { mode: "byte", width: 64, offset: 0, height: 0, pal: 0, ega: false };
}

const TABS_BY_KIND = { models: "models", placement: "map" };

function tabsFor(r) {
  // placement and models as a picture are noise
  const tabs = r.kind === "placement" || r.kind === "models" ? ["hex"] : ["image", "hex"];
  if (TABS_BY_KIND[r.kind]) tabs.unshift(TABS_BY_KIND[r.kind]);
  return tabs;
}

function loadView(r) {
  const v = Object.assign(defaults(r), JSON.parse(localStorage.getItem(keyOf(VIEW_KEY, r)) || "{}"));
  $("c-mode").value = v.mode;
  $("c-width").value = v.width;
  $("c-offset").value = v.offset;
  $("c-height").value = v.height;
  $("c-pal").value = String(v.pal);
  $("c-ega").checked = v.ega;
  const tabs = tabsFor(r);
  const saved = localStorage.getItem(keyOf("tab", r));
  S.tab = tabs.includes(saved) ? saved : (TABS_BY_KIND[r.kind] || (r.views && r.views.length ? "image" : "hex"));
}

function view() {
  return {
    mode: $("c-mode").value,
    width: Math.max(8, Math.min(2048, (parseInt($("c-width").value, 10) || 320) & ~7)),
    offset: Math.max(0, parseInt($("c-offset").value, 10) || 0),
    height: Math.max(0, parseInt($("c-height").value, 10) || 0),
    pal: parseInt($("c-pal").value, 10) || 0,
    ega: $("c-ega").checked,
    group: $("c-mode").value === "sheet" ? S.group || "" : "",
  };
}

function bytesPerRow(v) {
  return { planar: v.width / 2, planes: v.width / 2, words: v.width / 2, plane2: v.width / 4, nibble: v.width / 2, byte: v.width, mono: v.width / 8 }[v.mode] || "-";
}

function imgUrl(r, v, extra) {
  const q = new URLSearchParams({ mode: v.mode, width: v.width, offset: v.offset, height: v.height, pal: v.pal, ega: v.ega ? 1 : 0 });
  if (v.group) q.set("group", v.group);
  for (const k in extra || {}) q.set(k, extra[k]);
  return "/api/res/" + r.arc + "/" + r.idx + "/image.png?" + q.toString();
}

function showResource() {
  const r = S.sel;
  if (!r) return;
  if (r === TEXTS) { showTexts(); return; }
  if (r === MISSIONS) { Missions.show(); return; }
  $("texts-view").hidden = true;
  $("missions-view").hidden = true;
  $("res-view").hidden = false;
  $("res-title").textContent = "RETAL.0" + r.arc + " #" + r.idx;
  $("res-meta").textContent = t("meta", r.type, resName(r), r.size.toLocaleString(), r.packed.toLocaleString(), r.off.toLocaleString());
  $("dl-bin").href = "/api/res/" + r.arc + "/" + r.idx + "/raw";
  $("dl-rle").href = "/api/res/" + r.arc + "/" + r.idx + "/raw?packed=1";
  const tabs = tabsFor(r);
  document.querySelectorAll(".tabs button").forEach((b) => {
    b.classList.toggle("on", b.dataset.tab === S.tab);
    b.hidden = !tabs.includes(b.dataset.tab);
  });
  ["image", "hex", "models", "map"].forEach((k) => { $("tab-" + k).hidden = S.tab !== k; });
  $("view").classList.toggle("fill", S.tab === "models" || S.tab === "map");
  drawViews(r);
  if (S.tab === "image") drawImage();
  else if (S.tab === "hex") drawHex();
  else if (S.tab === "models") Model3D.show(r);
  else if (S.tab === "map") MapView.show(r);
}

function drawViews(r) {
  const box = $("views");
  box.innerHTML = "";
  (r.views || []).forEach((v) => {
    const b = document.createElement("button");
    b.type = "button";
    const h = v.frames > 1 ? v.height / v.frames : v.height;
    b.textContent = t("view_" + v.name) + (v.mode === "sheet" ? "" : " \u00b7 " + v.width + (h ? "\u00d7" + h : "") + (v.frames > 1 ? " \u00d7" + v.frames : ""));
    b.title = v.mode === "sheet" ? "" : t("view_at", v.offset);
    b.onclick = () => {
      S.group = v.group || "";
      $("c-mode").value = v.mode;
      $("c-width").value = v.width;
      $("c-offset").value = v.offset;
      $("c-height").value = v.height;
      $("c-pal").value = String(v.pal);
      drawImage();
    };
    box.appendChild(b);
  });
}

function drawImage() {
  const r = S.sel;
  const v = view();
  localStorage.setItem(keyOf(VIEW_KEY, r), JSON.stringify(v));
  const zoom = parseInt($("c-zoom").value, 10) || 1;
  const img = $("img");
  img.onload = () => {
    const w = img.naturalWidth / zoom, h = img.naturalHeight / zoom;
    $("img-info").textContent = t("img_size", w, h, bytesPerRow(v));
  };
  img.src = imgUrl(r, v, { zoom });
  $("dl-png").href = imgUrl(r, v, { download: 1 });
  drawSwatches(v);
  if (!$("gallery").hidden) drawGallery();
}

function colours(v) {
  const g = S.game;
  if (v.mode === "plane2" && !v.pal) return GREY4;
  if (v.pal > 0 && v.pal <= g.palettes.length) {
    const p = g.palettes[v.pal - 1];
    return v.ega ? p.ega.map((c) => CGA16[c]) : p.rgb;
  }
  return CGA16;
}

const CGA16 = [[0, 0, 0], [0, 0, 170], [0, 170, 0], [0, 170, 170], [170, 0, 0], [170, 0, 170], [170, 85, 0], [170, 170, 170],
  [85, 85, 85], [85, 85, 255], [85, 255, 85], [85, 255, 255], [255, 85, 85], [255, 85, 255], [255, 255, 85], [255, 255, 255]];
// two-bit graphics get their colours from the code that draws them (gfx.GREY4)
const GREY4 = [[0, 0, 0], [96, 96, 96], [176, 176, 176], [255, 255, 255]].concat(CGA16.slice(4));

function drawSwatches(v) {
  const box = $("swatches");
  box.innerHTML = "";
  if (v.mode === "byte" && v.pal === 0) return;
  const p = v.pal > 0 && !v.ega ? S.game.palettes[v.pal - 1] : null;
  const editable = !!(S.game.mod && p && v.mode !== "plane2");
  box.classList.toggle("editable", editable);
  colours(v).forEach((c, i) => {
    const s = document.createElement("span");
    s.style.background = "rgb(" + c.join(",") + ")";
    s.textContent = i;
    s.title = i + ": #" + c.map((x) => x.toString(16).padStart(2, "0")).join("");
    if (editable) {
      if (p.kind && !(p.own || []).includes(i)) s.title += "\n" + t("pal_shared", p.base);
      s.title += "\n" + t("pal_click");
      s.onclick = () => pickColour(v.pal, i, c);
    }
    box.appendChild(s);
  });
}

function hex(c) { return "#" + c.map((x) => x.toString(16).padStart(2, "0")).join(""); }

// change colour i of palette n (1-based) in the mod's X.EXE
function pickColour(n, i, c) {
  const inp = $("pal-color");
  inp.value = hex(c);
  inp.onchange = async () => {
    const v = inp.value;
    const rgb = S.game.palettes[n - 1].rgb.map((x) => x.slice());
    rgb[i] = [1, 3, 5].map((k) => parseInt(v.slice(k, k + 2), 16));
    try {
      await refreshGame(await api("/api/palette/" + n, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rgb }) }));
      toast(t("pal_saved", n, i));
    } catch (e) { toast(e.message); }
  };
  inp.click();
}

function drawGallery() {
  const box = $("gallery");
  const r = S.sel;
  const v = view();
  box.innerHTML = "";
  const n = S.game.palettes.length;
  for (let p = 0; p <= n; p++) {
    const f = document.createElement("figure");
    f.className = p === v.pal ? "on" : "";
    const im = document.createElement("img");
    im.loading = "lazy";
    im.src = imgUrl(r, Object.assign({}, v, { pal: p }), { height: v.height || 200 });
    const c = document.createElement("figcaption");
    c.textContent = p ? palName(S.game.palettes[p - 1], p - 1) : t("pal_cga");
    f.append(im, c);
    f.onclick = () => { $("c-pal").value = String(p); drawImage(); };
    box.appendChild(f);
  }
}

function fillPalettes() {
  [$("c-pal"), ...document.querySelectorAll(".pal-select")].forEach((sel) => {
    const cur = sel.value;
    sel.innerHTML = "";
    const add = (val, text) => { const o = document.createElement("option"); o.value = String(val); o.textContent = text; sel.appendChild(o); };
    add(0, t("pal_cga"));
    if (S.game) S.game.palettes.forEach((p, i) => add(i + 1, palName(p, i)));
    if (cur) sel.value = cur;
  });
}

// X.EXE palette i, or a theatre palette built from one
function palName(p, i) {
  if (p.kind === "memorial") return t("pal_memorial", p.base);
  if (p.kind) return t("pal_" + p.kind, t("theatre_" + p.theatre), p.base);
  return t("pal_n", i + 1);
}

// colours of palette p (0 = CGA), as [r, g, b] lists
function paletteColours(p, ega) {
  return colours({ pal: p, ega: !!ega });
}

async function drawHex() {
  const r = S.sel;
  $("h-offset").value = S.hexOff;
  try {
    const h = await api("/api/res/" + r.arc + "/" + r.idx + "/hex?offset=" + S.hexOff + "&length=" + HEX_PAGE);
    if (S.sel !== r) return;
    $("h-info").textContent = t("hex_info", h.size.toLocaleString());
    const w = Math.max(4, h.size.toString(16).length);
    $("hex").innerHTML = h.lines.map((l) => '<span class="o">' + l[0].toString(16).toUpperCase().padStart(w, "0") +
      '</span>  ' + l[1].padEnd(47, " ") + '  <span class="a">' + escapeHtml(l[2]) + '</span>').join("\n");
  } catch (e) { toast(e.message); }
}

function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// ---- wiring -----------------------------------------------------------

function init() {
  const pre = $("w-presets");
  WIDTHS.forEach((w) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = w;
    b.onclick = () => { $("c-width").value = w; drawImage(); };
    pre.appendChild(b);
  });
  ["c-mode", "c-width", "c-offset", "c-height", "c-pal", "c-ega", "c-zoom"].forEach((id) => {
    $(id).addEventListener("change", drawImage);
  });
  document.querySelectorAll("[data-nudge]").forEach((b) => {
    b.onclick = () => {
      const v = view();
      const k = b.dataset.nudge;
      const step = k.endsWith("row") ? bytesPerRow(v) : 1;
      $("c-offset").value = Math.max(0, v.offset + (k[0] === "-" ? -step : step));
      drawImage();
    };
  });
  $("pal-gallery-btn").onclick = () => {
    const g = $("gallery");
    g.hidden = !g.hidden;
    if (!g.hidden) drawGallery();
  };
  document.querySelectorAll(".tabs button").forEach((b) => {
    b.onclick = () => { S.tab = b.dataset.tab; if (S.sel) localStorage.setItem(keyOf("tab", S.sel), S.tab); showResource(); };
  });
  $("h-prev").onclick = () => { S.hexOff = Math.max(0, S.hexOff - HEX_PAGE); drawHex(); };
  $("h-next").onclick = () => { if (S.hexOff + HEX_PAGE < S.sel.size) { S.hexOff += HEX_PAGE; drawHex(); } };
  $("h-offset").addEventListener("change", () => { S.hexOff = Math.max(0, parseInt($("h-offset").value, 10) || 0) & ~15; drawHex(); });
  $("open-form").addEventListener("submit", (e) => { e.preventDefault(); openGame($("game-path").value); });
  document.querySelectorAll("[data-lang]").forEach((b) => {
    b.onclick = () => { S.lang = b.dataset.lang; localStorage.setItem("f29.lang", S.lang); applyLang(); };
  });
  $("res-grouped").checked = S.grouped;
  $("res-grouped").onchange = () => {
    S.grouped = $("res-grouped").checked;
    localStorage.setItem("f29.grouped", S.grouped ? "1" : "0");
    renderList();
    if (S.sel && S.sel._row) S.sel._row.scrollIntoView({ block: "nearest" });
  };
  Model3D.init();
  MapView.init();
  Missions.init();
  $("tx-find").addEventListener("input", drawTexts);
  $("tx-kind").addEventListener("change", drawTexts);
  $("res-list").addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { move(1); e.preventDefault(); }
    if (e.key === "ArrowUp") { move(-1); e.preventDefault(); }
  });
  $("mod-create").onclick = createMod;
  $("ul-png").onclick = () => { $("ul-file").value = ""; $("ul-file").click(); };
  $("ul-file").onchange = () => { const f = $("ul-file").files[0]; if (f) importPng(f); };
  window.addEventListener("pywebviewready", () => {
    const b = $("browse");
    b.hidden = false;
    b.onclick = async () => {
      const p = await window.pywebview.api.pick_folder($("game-path").value);
      if (p) { $("game-path").value = p; openGame(p); }
    };
  });
  applyLang();
  loadGame().catch((e) => toast(e.message));
}

window.addEventListener("DOMContentLoaded", init);
