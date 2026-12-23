// -----------------------------------------------------------------------
// F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
// -----------------------------------------------------------------------
// Object placement of a theatre (placement.py): seen from above (X to the
// right, Z up) with zoom and panning, or in 3D (map3d.js). The type of a
// scenery record is an object of RETAL.01 #9, of a mission record an object
// of #10; the points after the scenery carry one object of #8 (objects.py).
// Names come from the user (kept in the settings file, /api/labels) or from
// the game where it has them (mission targets).
// Click an object to see it; in a mod drag it or type new values, then save.
"use strict";

const MapView = (() => {
  const V = { res: null, data: null, hidden: new Set(), cache: {}, bg: null, bgKey: "", bgPix: null, sel: null,
              drag: null, mode: "2d", zoom: 1, cx: 0, cz: 0, objs: null, libs: {}, itemsCache: null,
              labels: null, scenery: true, points: true, missions: new Set(), pinned: null, peek: null, spin: 0,
              open: new Set(), treeRows: new Map() };
  const LIB = { s: 9, m: 10, p: 8 };

  // The game flips the top bit of X and Z when it places an object (v1 0x45D2): the shown position is
  // the stored one ^ 0x8000, which puts the objects on the briefing map (stored 0 is the map's edge).
  function disp(a) { return ((a ^ 0x8000) << 16) >> 16; }
  const stored = disp;

  function init() {
    $("p-ground").addEventListener("change", draw);
    $("p-bg").addEventListener("change", () => { if (V.res) localStorage.setItem(keyOf("pbg", V.res), $("p-bg").value); loadBg(); });
    $("p-pal").addEventListener("change", () => { if (V.res) localStorage.setItem(keyOf("ppal3", V.res), $("p-pal").value); loadBg(); });
    $("p-m-all").onclick = () => { V.data.groups.forEach((g, i) => { if (i) V.missions.add(i); }); fillTree(); changed(); };
    $("p-m-none").onclick = () => { V.missions.clear(); fillTree(); changed(); };
    const cv = $("p-canvas");
    cv.addEventListener("mousemove", hover);
    cv.addEventListener("mousedown", down);
    cv.addEventListener("wheel", wheel, { passive: false });
    cv.addEventListener("dblclick", (e) => { if (V.mode === "3d") Map3D.dbl(e); });
    cv.addEventListener("contextmenu", (e) => e.preventDefault());
    cv.addEventListener("mouseleave", () => { if (V.peek) { V.peek = null; showObject(); } });
    window.addEventListener("mousemove", (e) => { if (V.mode === "3d") Map3D.move(e); });
    window.addEventListener("mouseup", up);
    new ResizeObserver(() => { if (fit() && V.data) draw(); }).observe($("p-box"));
    splitter($("p-split"), $("p-list"), "f29.mapListW", "right", () => {});
    ["p-t", "p-x", "p-y", "p-z"].forEach((id, k) => $(id).addEventListener("input", () => {
      if (!V.sel) return;
      const v = parseInt($(id).value, 10);
      if (!Number.isNaN(v)) { V.sel[k] = v; V.itemsCache = null; showObject(); draw(); }
    }));
    $("p-save").onclick = save;
    $("p-del").onclick = removeSel;
    $("p-add").onclick = startAdd;
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && V.adding) { V.adding = null; $("p-add").classList.remove("on"); draw(); }
    });
    $("p-2d").onclick = () => setMode("2d");
    $("p-3d").onclick = () => setMode("3d");
    $("p-home").onclick = () => { V.zoom = 1; V.cx = V.cz = 0; Map3D.home(); draw(); };
    $("p-show-model").onclick = () => {
      const o = shown();
      if (o && o.best !== null) openModel(1, o.lib, o.best);
    };
    $("p-centre").onclick = centre;
    $("p-next").onclick = nextOfType;
    $("p-set-type").onclick = setType;
    // the preview turns slowly while the map tab is open
    setInterval(() => {
      if ($("tab-map").hidden || !shown()) return;
      V.spin += 0.04;
      drawThumb();
    }, 60);
    Map3D.attach({ canvas: cv, items, pick: (it) => select(it ? it.rec : null, it ? it.g : null),
                   selected: () => (V.sel ? items().find((it) => it.rec === V.sel) : null),
                   palette: flightPalette, bg: groundColour });
  }

  function changed() { V.itemsCache = null; draw(); }

  function setMode(m) {
    V.mode = m;
    $("p-2d").classList.toggle("on", m === "2d");
    $("p-3d").classList.toggle("on", m === "3d");
    $("p-hint").textContent = t(m === "3d" ? "map_hint3d" : "map_hint2d");
    $("p-canvas").style.cursor = m === "3d" ? "grab" : "crosshair";
    localStorage.setItem("f29.mapmode", m);
    draw();
  }

  // the canvas takes the room its box has (CSS: what is left in the window beside the side panel and
  // the list of types, whose width is dragged with the bar) -> true when its size changed
  function fit() {
    const cv = $("p-canvas"), box = $("p-box");
    const w = Math.min(4096, Math.round(box.clientWidth)), h = Math.min(4096, Math.round(box.clientHeight));
    if (!w || !h || (cv.width === w && cv.height === h)) return false;
    cv.width = w; cv.height = h;
    return true;
  }

  // ---- data ------------------------------------------------------------

  async function show(r) {
    const fresh = V.res !== r;
    if (fresh) {
      V.res = r;
      V.data = null;
      V.hidden = new Set();
      V.sel = null;
      V.itemsCache = null;
      V.missions = new Set();
      V.pinned = V.peek = null;
      V.open = new Set();
      $("p-edit").hidden = true;
      $("p-obj").hidden = true;
      try {
        V.data = V.cache[r.idx] || (V.cache[r.idx] = await api("/api/res/" + r.arc + "/" + r.idx + "/placement"));
        if (!V.objs) V.objs = await api("/api/objects");
        if (!V.labels) { V.labels = await loadLabels(); V.colours = null; }
        if (!V.routes) V.routes = await api("/api/routes");
        if (!V.mm) V.mm = (await api("/api/missions")).missions;
        for (const lib of [8, 9, 10]) {
          if (!V.libs[lib]) V.libs[lib] = prepare(await api("/api/res/1/" + lib + "/models"));
        }
      } catch (e) { toast(e.message); return; }
      if (V.res !== r) return;
      fillBg(r);
      // placement #12-15 belongs to theatre 0-3: its map and map palette, unless chosen for this theatre
      const th = r.idx - 12, maps = (S.game.theatre_pals || {}).map || [];
      const sb = localStorage.getItem(keyOf("pbg", r));
      $("p-bg").value = sb !== null && [...$("p-bg").options].some((o) => o.value === sb) ? sb : "1/" + th;
      if (!$("p-bg").value) $("p-bg").value = "";
      const pp = localStorage.getItem(keyOf("ppal3", r));
      $("p-pal").value = pp !== null ? pp : String(maps[th] || 0);
      await loadBg();
    }
    const want = V.want;
    V.want = null;
    if (want && V.data) {
      if (want.group) V.missions.add(want.group);
      V.itemsCache = null;
    }
    fillTree();                          // again: labels follow the UI language
    fillAddGroups();
    legend();
    showObject();
    fit();
    setMode(localStorage.getItem("f29.mapmode") === "3d" ? "3d" : "2d");
    if (want && want.target && V.data) {
      const rec = V.data.groups[0].find((r) => r[1] === want.target[0] && r[3] === want.target[1]);
      if (rec) { select(rec, 0); centre(); }
    }
  }

  // the missions view (missions.js): show this mission group and its target when the map opens next;
  // target: stored [x, z] of a scenery object
  function focus(group, target) { V.want = { group, target }; V.res = null; }

  // names of objects: those of their full models, given in the libraries of 3D models (model3d.js); an
  // older editor kept names in this browser, they are not used any more
  async function loadLabels() {
    Object.keys(localStorage).filter((k) => k.startsWith("f29.label.")).forEach((k) => localStorage.removeItem(k));
    return api("/api/labels");
  }

  // centre and radius of each model (from its origin for placing, from its centre for pictures)
  function prepare(lib) {
    for (const m of lib.models) {
      const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
      let r = 1;
      for (const v of m.verts) {
        v.forEach((c, i) => { lo[i] = Math.min(lo[i], c); hi[i] = Math.max(hi[i], c); });
        r = Math.max(r, Math.hypot(v[0], v[1], v[2]));
      }
      m.centre = m.verts.length ? lo.map((l, i) => (l + hi[i]) / 2) : [0, 0, 0];
      m.radius = r;
      m.rc = Math.max(1, ...m.verts.map((v) => Math.hypot(v[0] - m.centre[0], v[1] - m.centre[1], v[2] - m.centre[2])));
    }
    return lib.models;
  }

  // the object a record shows: {lib, kind, i, best, code, name, models}
  function objectOf(rec, g) {
    if (!rec || !V.objs) return null;
    const kind = g === "p" ? "p" : g === 0 ? "s" : "m";
    const lib = LIB[kind];
    const i = kind === "p" ? V.objs.point[1] : rec[0];
    const o = (V.objs.libs[String(lib)] || [])[i];
    return o ? Object.assign({ lib, kind }, o) : null;
  }

  // an object is named by its full model: the same name as in the libraries of 3D models
  function nameKey(o) { return "m" + o.lib + "/" + o.best; }
  function userName(o) { return (o && o.best !== null && V.labels && V.labels[nameKey(o)]) || ""; }
  function gameName(o) { return o && o.name ? o.name.replace(/\|/g, " ") : ""; }
  function nameOf(o) { return userName(o) || gameName(o); }

  function keyOfRec(g, tp) { return g === "p" ? "p" : (g === 0 ? "s" : "m") + tp; }

  function records() {
    if (!V.data) return [];
    const out = [];
    V.data.groups.forEach((grp, i) => {
      if (i === 0 ? !V.scenery : !V.missions.has(i)) return;
      grp.forEach((r) => { if (!V.hidden.has(keyOfRec(i, r[0]))) out.push({ rec: r, g: i }); });
    });
    if (V.points && !V.hidden.has("p")) V.data.points.forEach((r) => out.push({ rec: r, g: "p" }));
    return out;
  }

  // what Map3D and the 2D view draw: records with their model, at the shown position
  function items() {
    if (V.itemsCache) return V.itemsCache;
    V.itemsCache = records().map(({ rec, g }) => {
      const o = objectOf(rec, g);
      const model = o && o.best !== null ? (V.libs[o.lib] || [])[o.best] : null;
      return { rec, g, x: disp(rec[1]), y: rec[2], z: disp(rec[3]), model, colour: typeColour(keyOfRec(g, rec[0])) };
    });
    return V.itemsCache;
  }

  function flightPalette() {
    const th = V.res ? V.res.idx - 12 : 0, fl = (S.game.theatre_pals || {}).flight || [];
    return paletteColours(fl[th] || 1, false);
  }

  // ---- side panel: the tree of groups and their placed objects ---------------

  // a group of the tree: 0 scenery, "p" points, 1.. missions
  function groupRecs(g) { return g === "p" ? V.data.points : V.data.groups[g]; }
  function groupOn(g) { return g === "p" ? V.points : g === 0 ? V.scenery : V.missions.has(g); }
  function setGroupOn(g, on) {
    if (g === "p") V.points = on;
    else if (g === 0) V.scenery = on;
    else if (on) V.missions.add(g);
    else V.missions.delete(g);
  }

  function fillTree() {
    const box = $("p-tree");
    const top = box.scrollTop;
    box.innerHTML = "";
    V.treeRows = new Map();
    const groups = [0, "p"].concat(V.data.groups.map((_, i) => i).slice(1));
    for (const g of groups) {
      const recs = groupRecs(g), open = V.open.has(g);
      const head = document.createElement("div");
      head.className = "tnode";
      const tw = document.createElement("button");
      tw.type = "button";
      tw.className = "twisty";
      tw.textContent = open ? "\u25be" : "\u25b8";
      tw.disabled = !recs.length;
      tw.onclick = () => { if (open) V.open.delete(g); else V.open.add(g); fillTree(); };
      const l = document.createElement("label");
      l.className = "check";
      const c = document.createElement("input");
      c.type = "checkbox";
      c.checked = groupOn(g);
      c.onchange = () => { setGroupOn(g, c.checked); changed(); };
      const name = g === "p" ? t("show_points") : g === 0 ? t("show_scenery") : t("group_mission", g);
      l.append(c, document.createTextNode(" " + name + " (" + recs.length + ")"));
      head.append(tw, l);
      box.appendChild(head);
      if (!open) continue;
      const list = document.createElement("div");
      list.className = "tlist";
      recs.forEach((rec, k) => {
        const key = keyOfRec(g, rec[0]), o = objectOf(rec, g);
        const row = document.createElement("div");
        row.className = "tinst" + (rec === V.sel ? " sel" : "") + (V.hidden.has(key) ? " off" : "");
        const sw = document.createElement("span");
        sw.className = "lsw";
        sw.style.background = typeColour(key);
        const nm = document.createElement("span");
        nm.className = "tname";
        nm.textContent = (g === "p" ? "" : "#" + rec[0] + " ") + (nameOf(o) || t("obj_noname"));
        const at = document.createElement("span");
        at.className = "tat";
        at.textContent = disp(rec[1]) + ", " + disp(rec[3]);
        row.append(sw, document.createTextNode(k + 1 + "."), nm, at);
        row.title = groupName(g) + " - 0x" + rec[4].toString(16).toUpperCase();
        row.onclick = () => { if (!groupOn(g)) { setGroupOn(g, true); c.checked = true; } V.hidden.delete(key); select(rec, g); };
        row.ondblclick = centre;
        row.onmouseenter = () => { V.peek = key; showObject(); };
        row.onmouseleave = () => { V.peek = null; showObject(); };
        list.appendChild(row);
        V.treeRows.set(rec, row);
      });
      box.appendChild(list);
    }
    box.scrollTop = top;
  }

  // the selected object's row: open its group and scroll the group's list to it
  function markTree() {
    if (!V.data) return;
    if (V.sel && !V.treeRows.has(V.sel)) { V.open.add(V.selGroup); fillTree(); }
    for (const [rec, row] of V.treeRows) row.classList.toggle("sel", rec === V.sel);
    const row = V.sel && V.treeRows.get(V.sel);
    if (row) {
      const list = row.parentElement;
      if (row.offsetTop < list.scrollTop || row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight) {
        list.scrollTop = row.offsetTop - list.clientHeight / 2;
      }
    }
  }

  // ---- background --------------------------------------------------------

  function fillBg(r) {
    const sel = $("p-bg");
    sel.innerHTML = "";
    const add = (v, text) => { const o = document.createElement("option"); o.value = v; o.textContent = text; sel.appendChild(o); };
    add("", t("bg_none"));
    S.game.resources.filter((x) => x.kind === "maps").forEach((x) =>
      add(x.arc + "/" + x.idx, "RETAL.0" + x.arc + " #" + x.idx + (x.arc === 1 && x.idx < 4 ? " - " + t("theatre_" + x.idx) : "")));
  }

  function loadBg() {
    const v = $("p-bg").value;
    const k = v + ":" + $("p-pal").value;
    V.bgPix = null;
    if (!v) { V.bg = null; V.bgKey = ""; draw(); return Promise.resolve(); }
    if (k === V.bgKey) { draw(); return Promise.resolve(); }
    return new Promise((ok) => {
      const [arc, idx] = v.split("/");
      const im = new Image();
      im.onload = () => { V.bg = im; V.bgKey = k; draw(); ok(); };
      im.onerror = () => { V.bg = null; ok(); };
      im.src = "/api/res/" + arc + "/" + idx + "/image.png?mode=planar&width=128&height=128&offset=0&pal=" + $("p-pal").value;
    });
  }

  // colour of the ground tile (i, j) of n x n from the background map, laid out as in the 2D view
  function groundColour() {
    if (!V.bg || !$("p-ground").checked) return null;
    if (!V.bgPix) {
      const c = document.createElement("canvas");
      c.width = V.bg.width; c.height = V.bg.height;
      const g = c.getContext("2d");
      g.drawImage(V.bg, 0, 0);
      V.bgPix = { w: c.width, h: c.height, d: g.getImageData(0, 0, c.width, c.height).data };
    }
    const P = V.bgPix;
    return (i, j, n) => {
      // the average of the map pixels under the tile
      const u0 = Math.floor(i / n * P.w), u1 = Math.max(u0 + 1, Math.floor((i + 1) / n * P.w));
      const v0 = Math.floor(j / n * P.h), v1 = Math.max(v0 + 1, Math.floor((j + 1) / n * P.h));
      const c = [0, 0, 0];
      let k = 0;
      for (let v = v0; v < v1; v++) {
        const row = P.h - 1 - v;
        for (let u = u0; u < u1; u++, k++) {
          const q = (row * P.w + u) * 4;
          c[0] += P.d[q]; c[1] += P.d[q + 1]; c[2] += P.d[q + 2];
        }
      }
      return c.map((x) => x / k * 0.85);
    };
  }

  // ---- 2D view: zoom around the mouse, drag the background to pan --------

  function scale(cv) { return Math.min(cv.width, cv.height) / 65536 * V.zoom; }   // the whole theatre fits

  function toCanvas(x, z, cv) {
    const s = scale(cv);
    const u = cv.width / 2 + (x - V.cx) * s;
    const dv = (z - V.cz) * s;
    return [u, cv.height / 2 - dv];
  }

  function toWorld(u, v, cv) {
    const s = scale(cv);
    const dz = (cv.height / 2 - v) / s;
    return [V.cx + (u - cv.width / 2) / s, V.cz + dz];
  }

  function mouse(e) {
    const cv = $("p-canvas");
    const b = cv.getBoundingClientRect();
    return [(e.clientX - b.left) * cv.width / b.width, (e.clientY - b.top) * cv.height / b.height];
  }

  function nearest(mx, my) {
    const cv = $("p-canvas");
    let best = null, bd = 64;
    for (const it of items()) {
      const [u, v] = toCanvas(it.x, it.z, cv);
      const d = (u - mx) ** 2 + (v - my) ** 2;
      if (d < bd) { bd = d; best = it; }
    }
    return best;
  }

  function down(e) {
    if (V.mode === "3d") { Map3D.down(e); return; }
    const [mx, my] = mouse(e);
    if (V.adding && e.button === 0) {
      const [x, z] = toWorld(mx, my, $("p-canvas"));
      placeAt(Math.round(x), Math.round(z));
      e.preventDefault();
      return;
    }
    const it = e.button === 0 ? nearest(mx, my) : null;
    if (it) {
      select(it.rec, it.g);
      V.drag = S.game.mod ? { obj: true, moved: false } : null;
    } else {
      V.drag = { pan: true, x: mx, y: my, moved: false };
    }
    e.preventDefault();
  }

  function up(e) {
    if (V.mode === "3d") { Map3D.up(e && e.target === $("p-canvas") ? e : null); return; }
    const d = V.drag;
    V.drag = null;
    if (!d) return;
    if (d.obj && d.moved) save();
    if (d.pan && !d.moved && e && e.target === $("p-canvas")) select(null, null);
  }

  function wheel(e) {
    e.preventDefault();
    if (V.mode === "3d") { Map3D.wheel(e); return; }
    const cv = $("p-canvas");
    const [mx, my] = mouse(e);
    const [wx, wz] = toWorld(mx, my, cv);
    V.zoom = Math.max(1, Math.min(256, V.zoom * Math.exp(-Math.max(-300, Math.min(300, e.deltaY)) * 0.0025)));
    const [nx, nz] = toWorld(mx, my, cv);
    V.cx += wx - nx;
    V.cz += wz - nz;
    clampView();
    draw();
  }

  function clampView() {
    const half = 32768 - 32768 / V.zoom;
    V.cx = Math.max(-half, Math.min(half, V.cx));
    V.cz = Math.max(-half, Math.min(half, V.cz));
  }

  function hover(e) {
    if (V.mode === "3d") return;
    const cv = $("p-canvas");
    const [mx, my] = mouse(e);
    if (V.drag && V.drag.pan) {
      const s = scale(cv);
      V.cx -= (mx - V.drag.x) / s;
      V.cz += (my - V.drag.y) / s;
      if (Math.abs(mx - V.drag.x) + Math.abs(my - V.drag.y) > 1) V.drag.moved = true;
      V.drag.x = mx; V.drag.y = my;
      clampView();
      draw();
      return;
    }
    if (V.drag && V.drag.obj && V.sel) {
      const clamp = (n) => Math.max(-32768, Math.min(32767, Math.round(n)));
      const [wx, wz] = toWorld(mx, my, cv);
      V.sel[1] = stored(clamp(wx));
      V.sel[3] = stored(clamp(wz));
      V.drag.moved = true;
      V.itemsCache = null;
      fillEdit();
      draw();
      return;
    }
    const it = nearest(mx, my);
    const pk = it ? keyOfRec(it.g, it.rec[0]) : null;
    if (pk !== V.peek) { V.peek = pk; showObject(); }
    if (!it) { $("p-hover").textContent = ""; return; }
    const o = objectOf(it.rec, it.g), r = it.rec;
    $("p-hover").textContent = t("map_hover", (nameOf(o) || t("obj_noname")) + (o ? " (" + o.lib + "/" + o.i + ")" : ""),
      r[1], r[2], r[3], groupName(it.g), "0x" + r[4].toString(16).toUpperCase());
  }

  function groupName(g) { return g === "p" ? t("group_points") : g === 0 ? t("group_scenery_short") : t("group_mission", g); }

  function draw() {
    if (V.mode === "3d") { Map3D.draw(); if (V.data) info(); return; }
    const cv = $("p-canvas");
    const ctx = cv.getContext("2d");
    ctx.fillStyle = "#06090c";
    ctx.fillRect(0, 0, cv.width, cv.height);
    if (V.bg) {
      const [x0, y0] = toCanvas(-32768, 32767, cv);
      const s = scale(cv);
      ctx.imageSmoothingEnabled = false;
      ctx.globalAlpha = 0.75;
      ctx.drawImage(V.bg, x0, y0, 65536 * s, 65536 * s);
      ctx.globalAlpha = 1;
    }
    ctx.strokeStyle = "rgba(89,216,255,0.12)";
    ctx.lineWidth = 1;
    for (let i = 1; i < 8; i++) {
      const [u] = toCanvas(-32768 + i * 8192, 0, cv), [, v] = toCanvas(0, -32768 + i * 8192, cv);
      ctx.beginPath(); ctx.moveTo(u, 0); ctx.lineTo(u, cv.height); ctx.moveTo(0, v); ctx.lineTo(cv.width, v); ctx.stroke();
    }
    const s = scale(cv), pal = flightPalette(), flip = -1;
    for (const it of items()) {
      const [u, v] = toCanvas(it.x, it.z, cv);
      if (u < -60 || v < -60 || u > cv.width + 60 || v > cv.height + 60) continue;
      const m = it.model;
      if (m && m.radius * s > 5) {
        // the model seen from above: the lowest faces first (Y grows downwards)
        const list = m.prims.filter((p) => p.v.length >= 2)
          .map((p) => ({ p, h: p.v.reduce((a, i) => a + m.verts[i][1], 0) / p.v.length })).sort((a, b) => b.h - a.h);
        for (const { p } of list) {
          const col = Map3D.colourOf(p.c || 0, pal);
          if (!col) continue;
          ctx.beginPath();
          p.v.forEach((i, k) => {
            const x = u + m.verts[i][0] * s, y = v + flip * m.verts[i][2] * s;
            if (k) ctx.lineTo(x, y); else ctx.moveTo(x, y);
          });
          if (p.v.length >= 3) { ctx.closePath(); ctx.fillStyle = Map3D.shade(col, 1); ctx.fill(); }
          else { ctx.strokeStyle = Map3D.shade(col, 1); ctx.stroke(); }
        }
        continue;
      }
      ctx.fillStyle = it.colour;
      if (it.g === 0) ctx.fillRect(u - 2, v - 2, 4, 4);
      else if (it.g === "p") { ctx.beginPath(); ctx.moveTo(u, v - 4); ctx.lineTo(u + 4, v + 3); ctx.lineTo(u - 4, v + 3); ctx.fill(); }
      else { ctx.beginPath(); ctx.arc(u, v, 3.5, 0, 7); ctx.fill(); ctx.strokeStyle = "#fff"; ctx.lineWidth = 1; ctx.stroke(); }
    }
    routeLayer(ctx, cv);
    if (V.pinned) {
      ctx.strokeStyle = "rgba(255,176,0,0.9)";
      ctx.lineWidth = 1.5;
      for (const it of items()) {
        if (keyOfRec(it.g, it.rec[0]) !== V.pinned) continue;
        const [u, v] = toCanvas(it.x, it.z, cv);
        ctx.beginPath(); ctx.arc(u, v, Math.max(6, it.model ? it.model.radius * s * 1.2 : 6), 0, 7); ctx.stroke();
      }
    }
    if (V.sel) {
      const [u, v] = toCanvas(disp(V.sel[1]), disp(V.sel[3]), cv);
      const it = items().find((x) => x.rec === V.sel);
      const r = Math.max(8, it && it.model ? it.model.radius * s * 1.2 : 8);
      ctx.strokeStyle = "#ffb000";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(u, v, Math.min(r, 600), 0, 7); ctx.stroke();
    }
    if (V.data) info();
  }

  // ---- routes of the shown mission groups (routes.py) ----

  function wrap(a) { return (a << 16) >> 16; }

  // the points an object goes through: its start, the route's points, back to the start at op 00
  function routePoints(ops, start) {
    const pts = [start];
    for (const o of ops) {
      if (o.op === 4 || o.op === 6) pts.push([wrap(start[0] + o.args[0]), wrap(start[1] + o.args[1])]);
      else if (o.op === 8) pts.push([o.args[0], o.args[1]]);
      else if (o.op === 0) pts.push(start);
    }
    return pts;
  }

  // what moves in mission group g of the theatre shown: [{rec, entry, routes, start}]
  function movers(g) {
    if (!V.routes || !V.routes.ok || !V.mm || !V.res) return [];
    const th = V.res.idx - 12;
    const m = V.mm.find((x) => x.theatre === th && x.group === g);
    const list = m && V.routes.lists[m.n];
    if (!list) return [];
    const lib = (V.objs && V.objs.libs["10"]) || [];
    const out = [];
    for (const rec of V.data.groups[g] || []) {
      const o = lib[rec[0]];
      const k = o ? list.find((e) => V.routes.entries[e] && V.routes.entries[e].code === o.code) : undefined;
      const e = k !== undefined ? V.routes.entries[k] : null;
      if (!e || !e.routes.length) continue;
      const rts = e.kind === "mission" ? [m.n === e.mission ? e.routes[0] : e.routes[1]] : e.routes;
      const sh = e.shift || 0;
      out.push({ rec, entry: e, routes: rts, start: [wrap(disp(rec[1]) + sh), wrap(disp(rec[3]) + sh)] });
    }
    return out;
  }

  function routeLayer(ctx, cv) {
    if (!V.data) return;
    ctx.save();
    for (const g of V.missions) {
      for (const mv of movers(g)) {
        const random = mv.routes.length > 1;
        for (const r of mv.routes) {
          const ops = V.routes.routes[r];
          if (!ops) continue;
          const pts = routePoints(ops, mv.start);
          ctx.strokeStyle = random ? "rgba(255,120,60,0.35)" : "rgba(255,120,60,0.85)";
          ctx.lineWidth = random ? 1 : 1.5;
          ctx.setLineDash(random ? [3, 3] : []);
          ctx.beginPath();
          // the world wraps at the edges (16-bit coordinates): the short way, drawn from both ends
          for (let i = 1; i < pts.length; i++) {
            const [x0, z0] = pts[i - 1], [x1, z1] = pts[i];
            const dx = wrap(x1 - x0), dz = wrap(z1 - z0);
            const seg = (ax, az, bx, bz) => {
              const [u0, v0] = toCanvas(ax, az, cv), [u1, v1] = toCanvas(bx, bz, cv);
              ctx.moveTo(u0, v0); ctx.lineTo(u1, v1);
            };
            seg(x0, z0, x0 + dx, z0 + dz);
            if (x0 + dx !== x1 || z0 + dz !== z1) seg(x1 - dx, z1 - dz, x1, z1);
          }
          ctx.stroke();
          ctx.fillStyle = ctx.strokeStyle;
          for (const [x, z] of pts.slice(1)) { const [u, v] = toCanvas(x, z, cv); ctx.fillRect(u - 1.5, v - 1.5, 3, 3); }
        }
      }
    }
    ctx.restore();
  }

  function info() {
    budget();
    $("p-addbox").hidden = !S.game.mod;
    $("p-ro-hint").hidden = !!S.game.mod;
    if (V.adding) $("p-hint").textContent = t("map_add_hint");
    else $("p-hint").textContent = t(V.mode === "3d" ? "map_hint3d" : "map_hint2d");
    $("p-info").textContent = t("map_info", items().length, V.data.groups.length - 1, V.data.points.length,
      V.mode === "2d" ? "\u00d7" + Math.round(V.zoom * 10) / 10 : "3D");
  }

  // ---- selection, object panel ---------------------------------------------

  function select(rec, g) {
    if (V.sel && V.sel !== rec && dirty()) V.sel.splice(0, 4, ...V.saved);   // typed values not saved: put back
    V.sel = rec || null;
    V.saved = V.sel ? V.sel.slice(0, 4) : null;
    V.selGroup = rec ? g : null;
    V.pinned = null;
    V.itemsCache = null;
    fillEdit();
    showObject();
    markTree();
    draw();
  }

  function dirty() {
    return V.sel && V.saved && V.sel.slice(0, 4).some((v, k) => v !== V.saved[k]);
  }

  function fillEdit() {
    $("p-edit").hidden = !V.sel;
    if (!V.sel) return;
    $("p-sel").textContent = t("map_sel", groupName(V.selGroup), "0x" + V.sel[4].toString(16).toUpperCase());
    ["p-t", "p-x", "p-y", "p-z"].forEach((id, k) => { $(id).value = V.sel[k]; $(id).disabled = !S.game.mod; });
    $("p-t").disabled = !S.game.mod || V.selGroup === "p";
    $("p-t").max = V.selGroup === 0 ? 99 : 19;
  }

  // the object in the preview: the one pointed at (list or map), else the type picked in the list,
  // else the selected object
  function shownKey() {
    if (V.peek) return V.peek;
    if (V.pinned) return V.pinned;
    return V.sel ? keyOfRec(V.selGroup, V.sel[0]) : null;
  }

  function objectOfKey(k) {
    if (!k) return null;
    return k === "p" ? objectOf([0], "p") : objectOf([parseInt(k.slice(1), 10)], k[0] === "s" ? 0 : 1);
  }

  function shown() { return objectOfKey(shownKey()); }

  function drawThumb() {
    const o = shown();
    Map3D.thumb($("p-thumb"), o && o.best !== null ? (V.libs[o.lib] || [])[o.best] : null, flightPalette(), 0.7 + V.spin);
  }

  function showObject() {
    const k = shownKey(), o = objectOfKey(k);
    $("p-obj").hidden = !o;
    if (!o) return;
    if (!V.peek) defaultAddGroup();
    $("p-obj-name").textContent = nameOf(o) || t("obj_noname");
    $("p-obj-meta").textContent = t("obj_meta", o.i, o.lib, o.code, o.models.length);
    $("p-obj-name").title = t("map_name_hint");
    $("p-show-model").disabled = o.best === null;
    $("p-centre").disabled = !V.sel;
    const selKey = V.sel ? keyOfRec(V.selGroup, V.sel[0]) : null;
    // a scenery type for a scenery object, a mission type for a mission object
    $("p-set-type").hidden = !(S.game.mod && V.sel && selKey !== k && k !== "p" && selKey[0] === k[0]);
    $("p-set-type").textContent = t("obj_set_type", k.slice(1));
    drawThumb();
  }

  function centre() {
    if (!V.sel) return;
    const it = items().find((x) => x.rec === V.sel);
    if (V.mode === "3d") {
      Map3D.focus(it || { x: disp(V.sel[1]), y: V.sel[2], z: disp(V.sel[3]), model: null });
      return;
    }
    V.zoom = Math.max(V.zoom, 8);
    V.cx = disp(V.sel[1]);
    V.cz = disp(V.sel[3]);
    clampView();
    draw();
  }

  // select the next placed object of the type in the preview and centre the view on it
  function nextOfType() {
    const k = shownKey();
    if (!k) return;
    const all = [];
    if (k === "p") V.data.points.forEach((r) => all.push([r, "p"]));
    else V.data.groups.forEach((g, i) => {
      if ((i === 0) === (k[0] === "s")) g.forEach((r) => { if (r[0] === parseInt(k.slice(1), 10)) all.push([r, i]); });
    });
    if (!all.length) return;
    const at = all.findIndex(([r]) => r === V.sel);
    const [rec, g] = all[(at + 1) % all.length];
    // make it visible
    if (!groupOn(g)) setGroupOn(g, true);
    V.hidden.delete(k);
    legend();
    fillTree();
    const pin = V.pinned;
    select(rec, g);
    V.pinned = pin;
    showObject();
    centre();
  }

  // ---- adding and removing objects (mod) -----------------------------------

  function fillAddGroups() {
    const sel = $("p-add-group"), was = sel.value;
    sel.innerHTML = "";
    const add = (v, text) => { const o = document.createElement("option"); o.value = v; o.textContent = text; sel.appendChild(o); };
    add("0", t("show_scenery"));
    add("-1", t("show_points"));
    V.data.groups.forEach((_, i) => { if (i) add(String(i), t("group_mission", i)); });
    if ([...sel.options].some((o) => o.value === was)) sel.value = was;
  }

  // the group an object of the type in the preview goes to by default
  function defaultAddGroup() {
    const k = shownKey();
    if (!k) return;
    if (k === "p") $("p-add-group").value = "-1";
    else if (k[0] === "s") $("p-add-group").value = "0";
    else if (parseInt($("p-add-group").value, 10) < 1) {
      const g = typeof V.selGroup === "number" && V.selGroup > 0 ? V.selGroup : [...V.missions][0] || 1;
      $("p-add-group").value = String(g);
    }
  }

  function startAdd() {
    const k = shownKey(), g = parseInt($("p-add-group").value, 10);
    const want = g === -1 ? "p" : g === 0 ? "s" : "m";
    if (want !== "p" && (!k || k[0] !== want)) { toast(t(want === "s" ? "map_add_pick_s" : "map_add_pick_m")); return; }
    V.adding = { group: g, type: want === "p" ? 0 : parseInt(k.slice(1), 10), key: want === "p" ? "p" : k };
    $("p-add").classList.add("on");
    if (V.mode !== "2d") setMode("2d");
    draw();
  }

  // the height of a new object: what the objects of its type have here (they stand on the ground at
  // their own height), clouds at the height of the other clouds
  function typicalY(a) {
    const ys = [];
    if (a.group === -1) V.data.points.forEach((r) => ys.push(r[2]));
    else V.data.groups.forEach((g, i) => {
      if ((i === 0) === (a.group === 0)) g.forEach((r) => { if (r[0] === a.type) ys.push(r[2]); });
    });
    if (!ys.length) return a.group === -1 ? -4000 : 0;
    ys.sort((p, q) => p - q);
    return ys[ys.length >> 1];
  }

  async function placeAt(x, z) {
    const a = V.adding, r = V.res;
    V.adding = null;
    $("p-add").classList.remove("on");
    try {
      const d = await api("/api/res/" + r.arc + "/" + r.idx + "/placement/add", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ group: a.group, type: a.type, x: stored(x), y: typicalY(a), z: stored(z) }) });
      V.data = V.cache[r.idx] = d;
      const g = a.group === -1 ? "p" : a.group;
      setGroupOn(g, true);
      V.hidden.delete(a.key);
      V.itemsCache = null;
      legend();
      const rec = (g === "p" ? d.points : d.groups[g]).find((x2) => x2[4] === d.added);
      select(rec, g);
      toast(t("map_added"));
    } catch (e) { toast(e.message); draw(); }
  }

  async function removeSel() {
    const r = V.res, s = V.sel;
    if (!s || !confirm(t("map_delete_ask", nameOf(objectOf(s, V.selGroup)) || "#" + s[0]))) return;
    try {
      const d = await api("/api/res/" + r.arc + "/" + r.idx + "/placement/delete", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ offset: s[4] }) });
      V.data = V.cache[r.idx] = d;
      V.sel = null;
      V.itemsCache = null;
      legend();
      fillEdit();
      showObject();
      draw();
      toast(t("map_deleted"));
    } catch (e) { toast(e.message); }
  }

  function budget() {
    const b = V.data && V.data.budget;
    $("p-budget").textContent = b ? t("map_budget", b.size, b.size_max, b.lib_end - 0x0A20, b.lib_max - 0x0A20,
                                       b.code_count, b.code_max) : "";
  }

  function setType() {
    const k = shownKey();
    if (!V.sel || !k || k === "p") return;
    V.sel[0] = parseInt(k.slice(1), 10);
    V.pinned = null;
    V.peek = null;
    V.itemsCache = null;
    save();
  }

  async function save() {
    const r = V.res, s = V.sel;
    if (!s) return;
    try {
      const d = await api("/api/res/" + r.arc + "/" + r.idx + "/placement", {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ records: [s.slice(0, 5)] }) });
      V.data = V.cache[r.idx] = d;
      const all = d.groups.flat().concat(d.points);
      V.sel = all.find((x) => x[4] === s[4]) || null;
      V.saved = V.sel ? V.sel.slice(0, 4) : null;
      V.itemsCache = null;
      legend();
      fillEdit();
      showObject();
      draw();
      toast(t("map_saved"));
    } catch (e) {
      toast(e.message);
      V.data = V.cache[r.idx] = await api("/api/res/" + r.arc + "/" + r.idx + "/placement");    // drop the change
      V.sel = null;
      V.itemsCache = null;
      fillEdit();
      showObject();
      fillTree();
      draw();
    }
  }

  // ---- the list of object types: show or hide, name -------------------------

  // Object types are grouped by the first word of their name (TREE, RIVER, ROAD...). A group has its own
  // hue, the same in every theatre (from the sorted list of all first words of the libraries); the types
  // of a group differ in lightness. Types without a name stay apart, in pale colours.
  function keyObject(k) {
    return k === "p" ? objectOf([0], "p") : objectOf([parseInt(k.slice(1), 10)], k[0] === "s" ? 0 : 1);
  }
  function wordOf(o) {
    const n = nameOf(o).trim().toUpperCase();
    return n ? n.split(/\s+/)[0] : "";
  }
  function colours() {
    if (V.colours) return V.colours;
    const byWord = new Map();
    const add = (k, o) => {
      const w = wordOf(o);
      if (!w) return;
      if (!byWord.has(w)) byWord.set(w, []);
      byWord.get(w).push(k);
    };
    if (V.objs) {
      add("p", keyObject("p"));
      for (const [lib, kind] of [[9, "s"], [10, "m"]]) {
        (V.objs.libs[String(lib)] || []).forEach((o) => add(kind + o.i, Object.assign({ lib }, o)));
      }
    }
    const words = [...byWord.keys()].sort();
    const map = new Map();
    const L = [56, 70, 44, 63, 50, 76];
    words.forEach((w, wi) => {
      const hue = (wi * 137.508) % 360;
      byWord.get(w).forEach((k, j) => {
        map.set(k, "hsl(" + Math.round(hue + [0, 7, -7][j % 3]) + ",80%," + L[j % L.length] + "%)");
      });
    });
    V.colours = map;
    return map;
  }
  function typeColour(key) {
    const c = colours().get(key);
    if (c) return c;
    const n = key === "p" ? 7 : parseInt(key.slice(1), 10) + (key[0] === "m" ? 113 : 0);
    return "hsl(" + ((n * 47) % 360) + ",22%," + (n & 1 ? 66 : 54) + "%)";
  }
  function groupColour(word) {
    if (!word) return "hsl(0,0%,55%)";
    const words = new Set();
    if (V.objs) {
      words.add(wordOf(keyObject("p")));
      for (const lib of [9, 10]) (V.objs.libs[String(lib)] || []).forEach((o) => words.add(wordOf(Object.assign({ lib }, o))));
    }
    words.delete("");
    const wi = [...words].sort().indexOf(word);
    return "hsl(" + Math.round((wi * 137.508) % 360) + ",80%,56%)";
  }

  function legend() {
    const box = $("p-legend");
    box.innerHTML = "";
    const count = {};
    V.data.groups.forEach((g, i) => g.forEach((r) => { const k = keyOfRec(i, r[0]); count[k] = (count[k] || 0) + 1; }));
    if (V.data.points.length) count.p = V.data.points.length;
    if (!V.lopen) V.lopen = new Set(JSON.parse(localStorage.getItem("f29.legendOpen") || "[]"));
    const saveOpen = () => localStorage.setItem("f29.legendOpen", JSON.stringify([...V.lopen]));
    const section = (title, keys) => {
      if (!keys.length) return;
      const h = document.createElement("div");
      h.className = "legend-title";
      h.textContent = title;
      box.appendChild(h);
      // groups by the first word of the name; one type alone is shown without a group
      const groups = new Map();
      for (const k of keys) {
        const w = wordOf(keyObject(k));
        if (!groups.has(w)) groups.set(w, []);
        groups.get(w).push(k);
      }
      const order = [...groups.keys()].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b));
      for (const w of order) {
        const ks = groups.get(w);
        if (ks.length === 1 && w) { typeRow(ks[0], box); continue; }
        const gid = title.slice(0, 1) + ":" + w;
        const open = V.lopen.has(gid) || (V.pinned !== null && ks.includes(V.pinned));
        const head = document.createElement("div");
        head.className = "lgroup";
        const tw = document.createElement("button");
        tw.type = "button";
        tw.className = "twisty";
        tw.textContent = open ? "\u25be" : "\u25b8";
        const vis = document.createElement("input");
        vis.type = "checkbox";
        const shown = ks.filter((k) => !V.hidden.has(k)).length;
        vis.checked = shown === ks.length;
        vis.indeterminate = shown > 0 && shown < ks.length;
        vis.title = t("obj_visible");
        vis.onchange = () => {
          ks.forEach((k) => { if (vis.checked) V.hidden.delete(k); else V.hidden.add(k); });
          changed();
          legend();
        };
        const sw = document.createElement("i");
        sw.style.background = groupColour(w);
        const nm = document.createElement("span");
        nm.className = "lgname";
        nm.textContent = w || t("legend_unnamed");
        const cnt = document.createElement("span");
        cnt.className = "lcnt";
        cnt.textContent = ks.length + " \u00b7 " + ks.reduce((s, k) => s + count[k], 0);
        cnt.title = t("legend_group_count");
        head.append(tw, vis, sw, nm, cnt);
        head.onclick = (e) => {
          if (e.target === vis) return;
          if (V.lopen.has(gid)) V.lopen.delete(gid); else V.lopen.add(gid);
          saveOpen();
          legend();
        };
        box.appendChild(head);
        if (!open) continue;
        const body = document.createElement("div");
        body.className = "lgbody";
        ks.forEach((k) => typeRow(k, body));
        box.appendChild(body);
      }
    };
    const typeRow = (k, parent) => {
      {
        const o = keyObject(k);
        const row = document.createElement("div");
        row.className = "lrow" + (V.hidden.has(k) ? " off" : "");
        const vis = document.createElement("input");
        vis.type = "checkbox";
        vis.checked = !V.hidden.has(k);
        vis.title = t("obj_visible");
        vis.onchange = () => {
          if (vis.checked) V.hidden.delete(k); else V.hidden.add(k);
          row.classList.toggle("off", !vis.checked);
          changed();
          fillTree();
        };
        const sw = document.createElement("i");
        sw.style.background = typeColour(k);
        const num = document.createElement("span");
        num.className = "lnum";
        num.textContent = o ? o.i : "?";
        const name = document.createElement("span");
        name.className = "lname" + (userName(o) ? "" : gameName(o) ? " named" : " none");
        name.textContent = nameOf(o) || t("legend_unnamed");
        name.title = (o ? t("obj_meta", o.i, o.lib, o.code, o.models.length) + "\n" : "") + t("map_name_hint");
        const cnt = document.createElement("span");
        cnt.className = "lcnt";
        cnt.textContent = count[k];
        row.append(vis, sw, num, name, cnt);
        row.classList.toggle("pinned", V.pinned === k);
        row.onmouseenter = () => { V.peek = k; showObject(); };
        row.onmouseleave = () => { V.peek = null; showObject(); };
        row.onclick = (e) => {
          if (e.target === vis) return;
          V.pinned = V.pinned === k ? null : k;
          [...box.querySelectorAll(".lrow")].forEach((x) => x.classList.remove("pinned"));
          row.classList.toggle("pinned", V.pinned === k);
          showObject();
          draw();
        };
        parent.appendChild(row);
      }
    };
    section(t("lib_scenery"), V.data.scenery_types.map((x) => "s" + x));
    section(t("lib_points", V.objs ? V.objs.point[1] : "?"), V.data.points.length ? ["p"] : []);
    section(t("lib_missions"), V.data.mission_types.map((x) => "m" + x));
    fillTree();                         // names and colours of the placed objects follow
  }

  function reset() {
    V.res = null; V.data = null; V.cache = {}; V.bg = null; V.bgKey = ""; V.bgPix = null; V.sel = null;
    V.objs = null; V.libs = {}; V.itemsCache = null; V.labels = null; V.colours = null; V.routes = null; V.mm = null;
  }

  // after an edit: models and face colours may have changed
  function refresh() { V.libs = {}; V.objs = null; V.itemsCache = null; V.res = null; V.routes = null; V.mm = null; }

  // names changed elsewhere (the model viewer): read them again when the map is shown next
  function forgetLabels() { V.labels = null; V.res = null; V.colours = null; V.itemsCache = null; }

  return { init, show, draw, reset, refresh, forgetLabels, focus };
})();
