// -----------------------------------------------------------------------
// F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
// -----------------------------------------------------------------------
// 3D model viewer: flat polygons sorted back to front (painter). A face's
// colour byte picks a pair of palette indices from X.EXE's face colour
// table, drawn as a 2x2 dither; values above 15 mark the object's shadow.
// Drag to rotate, wheel to zoom, arrow keys in the list to change model.
"use strict";

const Model3D = (() => {
  const M = { res: null, lib: null, sel: 0, rot: null, zoom: 1, drag: null, cache: {}, patterns: {},
              labels: {}, objs: null };

  // 3x3 rotation matrices as arrays of rows; dragging rotates about the screen
  // axes (a trackball), so the model turns freely in every direction
  function mul(a, b) {
    return a.map((r) => [0, 1, 2].map((j) => r[0] * b[0][j] + r[1] * b[1][j] + r[2] * b[2][j]));
  }
  function rotX(t) { const c = Math.cos(t), s = Math.sin(t); return [[1, 0, 0], [0, c, -s], [0, s, c]]; }
  function rotY(t) { const c = Math.cos(t), s = Math.sin(t); return [[c, 0, s], [0, 1, 0], [-s, 0, c]]; }
  function home() { M.rot = mul(rotX(-0.45), rotY(0.7)); M.zoom = 1; }
  home();

  function key(r) { return r.arc + "/" + r.idx; }
  function palette() { return paletteColours(parseInt($("m-pal").value, 10) || 0, false); }

  // the picture takes the room its box has (CSS: what is left beside the list, whose width is dragged)
  function fit() {
    const cv = $("m-canvas"), box = $("m-box");
    const w = Math.round(box.clientWidth), h = Math.round(box.clientHeight);
    if (!w || !h || (cv.width === w && cv.height === h)) return false;
    cv.width = w; cv.height = h;
    return true;
  }

  function init() {
    const cv = $("m-canvas");
    new ResizeObserver(() => { if (fit() && M.lib) draw(); }).observe($("m-box"));
    splitter($("m-split"), document.querySelector(".m-side"), "f29.modelListW", "left", () => {});
    cv.addEventListener("mousedown", (e) => { M.drag = [e.clientX, e.clientY]; cv.style.cursor = "grabbing"; });
    window.addEventListener("mouseup", () => { M.drag = null; cv.style.cursor = "grab"; });
    window.addEventListener("mousemove", (e) => {
      if (!M.drag) return;
      const dx = e.clientX - M.drag[0], dy = e.clientY - M.drag[1];
      M.drag = [e.clientX, e.clientY];
      M.rot = mul(rotX(-dy * 0.01), mul(rotY(dx * 0.01), M.rot));
      draw();
    });
    cv.addEventListener("wheel", (e) => {
      e.preventDefault();
      M.zoom = Math.max(0.2, Math.min(12, M.zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
      draw();
    }, { passive: false });
    ["m-pal", "m-part", "m-wire", "m-flip", "m-verts", "m-cull"].forEach((id) => $(id).addEventListener("change", () => {
      if (id === "m-pal") localStorage.setItem(keyOf("mpal2"), $("m-pal").value);
      draw();
    }));
    $("m-reset").onclick = () => { home(); draw(); };
    $("m-name").addEventListener("change", saveName);
    $("m-name").addEventListener("keydown", (e) => { if (e.key === "Enter") $("m-name").blur(); });
    $("m-obj-ul").onclick = () => { $("m-obj-file").value = ""; $("m-obj-file").click(); };
    $("m-obj-file").onchange = () => { const f = $("m-obj-file").files[0]; if (f) importObj(f); };
    $("m-fc-btn").onclick = () => { $("m-fc-panel").hidden = !$("m-fc-panel").hidden; fcPanel(); };
    $("m-fc-save").onclick = saveFc;
    $("m-list").addEventListener("keydown", (e) => {
      if (!M.lib) return;
      const rows = [...$("m-list").querySelectorAll("[data-i]")].map((d) => parseInt(d.dataset.i, 10));
      const k = rows.indexOf(M.sel);
      if (e.key === "ArrowDown") { select(rows[Math.min(rows.length - 1, k + 1)]); e.preventDefault(); }
      if (e.key === "ArrowUp") { select(rows[Math.max(0, k - 1)]); e.preventDefault(); }
    });
    for (const id of ["m-alpha", "m-group"]) {
      $(id).checked = localStorage.getItem("f29." + id) === "1";
      $(id).onchange = () => { localStorage.setItem("f29." + id, $(id).checked ? "1" : "0"); if (M.lib) { renderList(); select(M.sel); } };
    }
  }

  async function show(r) {
    if (M.res !== r) {
      M.res = r;
      M.lib = null;
      $("m-list").innerHTML = "";
      try {
        M.lib = M.cache[key(r)] || (M.cache[key(r)] = await api("/api/res/" + r.arc + "/" + r.idx + "/models"));
        M.labels = await api("/api/labels");
        if (!M.objs) M.objs = await api("/api/objects");
      } catch (e) { toast(e.message); return; }
      if (M.res !== r) return;
      M.sel = Math.min(parseInt(localStorage.getItem(keyOf("model", r)) || "0", 10) || 0, M.lib.models.length - 1);
      const p = localStorage.getItem(keyOf("mpal2"));
      const fl = (S.game.theatre_pals || {}).flight || [];
      $("m-pal").value = p !== null ? p : String(fl[0] || (S.game.palettes.length ? 1 : 0));   // flight palette, theatre 0
      renderList();
    } else if (M.lib) {
      // names may have been changed in another library since (the map shows them too)
      try { M.labels = await api("/api/labels"); } catch (e) { toast(e.message); return; }
      if (M.res !== r) return;
      renderList();
    }
    fillParts();
    fit();
    draw();
  }

  // The order of the list: by number (as in the file), or by name (unnamed last); grouped, each object
  // of the library is one entry - its full model with its levels of detail under it - and the entries
  // are put under the first word of their name. -> [{head} | {i, lod}]
  function listOrder() {
    const n = M.lib.models.length, alpha = $("m-alpha").checked, grouped = $("m-group").checked;
    const byName = (a, b) => {
      const x = a.name, y = b.name;
      return (!x) - (!y) || (alpha && x !== y ? x.localeCompare(y) : 0) || a.first - b.first;
    };
    if (!grouped) {
      const rows = [...Array(n).keys()].map((i) => ({ i, name: nameOf(i), first: i }));
      return rows.sort(byName).map((r) => ({ i: r.i }));
    }
    const objs = (M.res.arc === 1 && M.objs && M.objs.libs[String(M.res.idx)]) || [];
    const taken = new Set(), units = [];
    for (const o of objs) {
      const ms = o.models.filter((i) => i < n);
      if (!ms.length) continue;
      const best = o.best !== null && ms.includes(o.best) ? o.best : ms[ms.length - 1];
      ms.forEach((i) => taken.add(i));
      units.push({ models: [best].concat(ms.filter((i) => i !== best)), name: nameOf(best), first: Math.min(...ms) });
    }
    for (let i = 0; i < n; i++) if (!taken.has(i)) units.push({ models: [i], name: nameOf(i), first: i });
    const word = (u) => (u.name ? u.name.trim().toUpperCase().split(/\s+/)[0] : "");
    const groups = new Map();
    units.forEach((u) => { const w = word(u); if (!groups.has(w)) groups.set(w, []); groups.get(w).push(u); });
    const out = [];
    [...groups.keys()].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b)).forEach((w) => {
      const us = groups.get(w).sort(byName);
      out.push({ head: (w || t("legend_unnamed")) + " (" + us.length + ")" });
      us.forEach((u) => u.models.forEach((i, k) => out.push({ i, lod: k > 0 })));
    });
    return out;
  }

  function renderList() {
    const box = $("m-list");
    box.innerHTML = "";
    for (const row of listOrder()) {
      if (row.head !== undefined) {
        const h = document.createElement("div");
        h.className = "m-grp";
        h.textContent = row.head;
        box.appendChild(h);
        continue;
      }
      const i = row.i, m = M.lib.models[i];
      const d = document.createElement("div");
      d.dataset.i = i;
      d.className = (i === M.sel ? "sel" : "") + (row.lod ? " lod" : "");
      const a = document.createElement("span");
      a.textContent = "#" + i;
      const nm = document.createElement("span");
      nm.className = "m-nm";
      nm.textContent = nameOf(i);
      const b = document.createElement("span");
      b.textContent = m.verts.length + "/" + m.prims.length;
      if (m.unknown_bytes) b.className = "warn";
      d.append(a, nm, b);
      d.title = t("model_row", m.verts.length, m.prims.length);
      d.onclick = () => select(i);
      box.appendChild(d);
    }
  }

  // the name of model i: the user's, the editor's (MODEL_NAMES), else the name of the object it belongs to
  // (objects.py; a model other than the object's best one is a level of detail)
  function nameOf(i) {
    if (!M.res || !M.lib) return "";
    const own = M.labels["m" + M.res.idx + "/" + i];
    if (own) return own;
    const objs = (M.objs && M.objs.libs[String(M.res.idx)]) || [];
    const o = M.res.arc === 1 ? objs.find((x) => x.models.includes(i)) : null;
    if (!o) return "";
    const n = M.labels["m" + M.res.idx + "/" + o.best] || (o.name || "").replace(/\|/g, " ");
    return n && o.models.length > 1 && i !== o.best ? n + " LOD" : n;
  }

  async function saveName() {
    if (!M.res) return;
    try {
      M.labels = await api("/api/labels", { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ labels: { ["m" + M.res.idx + "/" + M.sel]: $("m-name").value } }) });
    } catch (e) { toast(e.message); return; }
    renderList();
    MapView.forgetLabels();          // the map shows the same names
    Missions.forgetLabels();
  }

  function select(i) {
    M.sel = i;
    localStorage.setItem(keyOf("model", M.res), String(i));
    [...$("m-list").querySelectorAll("[data-i]")].forEach((d) => d.classList.toggle("sel", d.dataset.i === String(i)));
    const row = $("m-list").querySelector('[data-i="' + i + '"]');
    if (row) row.scrollIntoView({ block: "nearest" });
    fillParts();
    draw();
  }

  async function importObj(file) {
    const r = M.res;
    try {
      const rep = await api("/api/res/" + r.arc + "/" + r.idx + "/model/" + M.sel + ".obj", { method: "POST", body: await file.text() });
      if (rep.mode === "replace") {
        let s = t("obj_replaced", rep.verts, rep.faces, rep.old_verts, rep.old_prims, rep.size, rep.old_size);
        if (rep.split) s += " " + t("obj_replaced_split", rep.split);
        if (rep.default) s += " " + t("obj_replaced_default", rep.default, rep.default_colour);
        toast(s + " " + t("obj_replaced_note"));
      } else toast(t("obj_imported", rep.matched, rep.prims));
      await reloadLib();
    } catch (e) { toast(e.message); }
  }

  async function reloadLib() {
    const r = M.res;
    delete M.cache[key(r)];
    M.lib = M.cache[key(r)] = await api("/api/res/" + r.arc + "/" + r.idx + "/models");
    renderList();
    fillParts();
    draw();
  }

  // the 34 face colour pairs of X.EXE: two palette indices dithered
  function fcPanel() {
    const box = $("m-fc-grid");
    if ($("m-fc-panel").hidden || !S.game) return;
    box.innerHTML = "";
    const pal = palette();
    (S.game.face_colours || []).forEach((p, k) => {
      const l = document.createElement("label");
      const i = document.createElement("i");
      i.style.background = p[0] < 16 && p[1] < 16
        ? "linear-gradient(90deg, rgb(" + pal[p[0]].join(",") + ") 50%, rgb(" + pal[p[1]].join(",") + ") 50%)" : special(p);
      l.append(document.createTextNode(String(k).padStart(2, "0")), i);
      p.forEach((v) => {
        const n = document.createElement("input");
        n.type = "number"; n.min = 0; n.max = 255; n.value = v;
        n.disabled = !S.game.mod;
        l.appendChild(n);
      });
      box.appendChild(l);
    });
  }

  async function saveFc() {
    const pairs = [...$("m-fc-grid").children].map((l) => [...l.querySelectorAll("input")].map((n) => parseInt(n.value, 10)));
    try {
      await refreshGame(await api("/api/face_colours", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pairs }) }));
      toast(t("fc_saved"));
      fcPanel();
      draw();
    } catch (e) { toast(e.message); }
  }

  function fillParts() {
    const sel = $("m-part");
    sel.innerHTML = "";
    const m = M.lib && M.lib.models[M.sel];
    const add = (v, text) => { const o = document.createElement("option"); o.value = v; o.textContent = text; sel.appendChild(o); };
    add("all", t("part_all"));
    if (m) for (let p = 0; p < m.parts; p++) add(String(p), t("part_n", p + 1));
    sel.disabled = !m || m.parts < 2;
  }

  const SPECIAL = [40, 40, 40];
  const SHADOW = "rgba(0, 0, 0, 0.45)";   // pairs above 15: 32 is the shadow under the object, 31 the cloud
  const CLOUD = "rgba(238, 242, 248, 0.75)";
  const special = (p) => (p[0] === 31 ? CLOUD : SHADOW);

  function pair(c) {
    const fc = S.game.face_colours || [];
    return fc[c] || [c & 15, c & 15];
  }

  function solid(c, pal) {
    const p = pair(c);
    return p[0] < 16 ? pal[p[0]] : SPECIAL;
  }

  function pattern(ctx, c, pal) {
    const k = c + ":" + $("m-pal").value;
    if (M.patterns[k]) return M.patterns[k];
    const p = pair(c);
    const a = p[0] < 16 ? pal[p[0]] : SPECIAL, b = p[1] < 16 ? pal[p[1]] : [0, 0, 0];
    const pc = document.createElement("canvas");
    pc.width = pc.height = 2;
    const g = pc.getContext("2d");
    g.fillStyle = rgb(a); g.fillRect(0, 0, 1, 1); g.fillRect(1, 1, 1, 1);
    g.fillStyle = rgb(b); g.fillRect(1, 0, 1, 1); g.fillRect(0, 1, 1, 1);
    return (M.patterns[k] = ctx.createPattern(pc, "repeat"));
  }

  function rgb(c) { return "rgb(" + c[0] + "," + c[1] + "," + c[2] + ")"; }

  function draw() {
    const cv = $("m-canvas");
    const ctx = cv.getContext("2d");
    ctx.clearRect(0, 0, cv.width, cv.height);
    if (!M.lib || !M.lib.models.length) { $("m-info").textContent = M.lib ? t("no_models") : ""; return; }
    const m = M.lib.models[M.sel];
    if (document.activeElement !== $("m-name")) {
      $("m-name").value = M.labels["m" + M.res.idx + "/" + M.sel] || "";
      $("m-name").placeholder = nameOf(M.sel) || t("model_name");
    }
    $("m-obj-dl").href = "/api/res/" + M.res.arc + "/" + M.res.idx + "/model/" + M.sel + ".obj";
    const pal = palette();
    const wire = $("m-wire").checked, flip = $("m-flip").checked ? 1 : -1;   // the game's Y grows downwards
    const part = $("m-part").value;
    // centre and size
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    m.verts.forEach((v) => v.forEach((c, i) => { lo[i] = Math.min(lo[i], c); hi[i] = Math.max(hi[i], c); }));
    const ctr = lo.map((l, i) => (l + hi[i]) / 2);
    let rad = 1;
    m.verts.forEach((v) => { rad = Math.max(rad, Math.hypot(v[0] - ctr[0], v[1] - ctr[1], v[2] - ctr[2])); });
    const sc = Math.min(cv.width, cv.height) * 0.45 / rad * M.zoom;
    const R = M.rot;
    const P = m.verts.map((v) => {
      const x = v[0] - ctr[0], y = (v[1] - ctr[1]) * flip, z = v[2] - ctr[2];
      const x1 = R[0][0] * x + R[0][1] * y + R[0][2] * z;
      const y2 = R[1][0] * x + R[1][1] * y + R[1][2] * z;
      const z2 = R[2][0] * x + R[2][1] * y + R[2][2] * z;
      return [cv.width / 2 + x1 * sc, cv.height / 2 - y2 * sc, z2];
    });
    // faces turned away are not drawn: the game's faces are one-sided, their front is given by the order
    // of their corners (a mirror - flip Y - turns that order round)
    const cull = $("m-cull").checked && !wire, front = Map3D.FRONT * flip * -1;
    // with the faces turned away left out, the faces go in the order of the file, as the game draws them
    // (the models are built for it); with all faces shown they are sorted by depth instead
    const prims = m.prims.filter((p) => (part === "all" || String(p.part) === part) &&
                                        !(cull && p.v.length >= 3 && Map3D.area(P, p.v) * front <= 0))
      .map((p) => ({ p, z: p.v.reduce((s, i) => s + P[i][2], 0) / p.v.length }));
    if (!cull) prims.sort((a, b) => b.z - a.z);
    ctx.lineJoin = "round";
    for (const { p } of prims) {
      const c = p.c === null || p.c === undefined ? 0 : p.c;
      const one = rgb(solid(c, pal));
      ctx.beginPath();
      p.v.forEach((i, k) => { if (k) ctx.lineTo(P[i][0], P[i][1]); else ctx.moveTo(P[i][0], P[i][1]); });
      if (p.v.length >= 3) {
        ctx.closePath();
        if (wire) { ctx.strokeStyle = one; ctx.lineWidth = 1; ctx.stroke(); }
        else if (pair(c)[0] > 15) { ctx.fillStyle = special(pair(c)); ctx.fill(); }
        else { ctx.fillStyle = pattern(ctx, c, pal); ctx.fill(); ctx.strokeStyle = "rgba(0,0,0,0.35)"; ctx.lineWidth = 0.5; ctx.stroke(); }
      } else if (p.v.length === 2) {
        ctx.strokeStyle = one; ctx.lineWidth = 1.5; ctx.stroke();
      } else {
        ctx.fillStyle = one;
        ctx.fillRect(P[p.v[0]][0] - 2, P[p.v[0]][1] - 2, 4, 4);
      }
    }
    if ($("m-verts").checked) {
      ctx.fillStyle = "#4ef08a";
      ctx.font = "10px Consolas, monospace";
      P.forEach((q, i) => { ctx.fillRect(q[0] - 1.5, q[1] - 1.5, 3, 3); ctx.fillText(String(i), q[0] + 3, q[1] - 3); });
    }
    $("m-info").textContent = t("model_info", M.sel, m.verts.length, m.prims.length, m.parts,
      "0x" + m.offset.toString(16).toUpperCase(), (hi[0] - lo[0]) + "\u00d7" + (hi[1] - lo[1]) + "\u00d7" + (hi[2] - lo[2]));
    const lines = [];
    if (m.header) lines.push(t("model_header") + " " + m.header);
    m.branches.forEach((b) => lines.push(t("model_branch", "0x" + b.offset.toString(16).toUpperCase(), b.part + 1,
      "0x" + b.target.toString(16).toUpperCase()) + " " + b.bytes));
    m.unknown.forEach((u) => lines.push(t("model_unknown", "0x" + u.offset.toString(16).toUpperCase(), u.size) + " " + u.bytes));
    lines.push(t("model_cover", M.lib.models.length, Math.round(100 * M.lib.covered / M.lib.size)));
    $("m-detail").textContent = lines.join("\n");
  }

  function reset() { M.res = null; M.lib = null; M.cache = {}; M.patterns = {}; }

  // after an edit: palettes and face colours may have changed
  function refresh() { M.patterns = {}; if (!$("m-fc-panel").hidden) fcPanel(); }

  return { init, show, draw, reset, refresh };
})();
