// -----------------------------------------------------------------------
// F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
// -----------------------------------------------------------------------
// What wins each mission and its score (missions.py, /api/missions). A
// condition counts destroyed objects of one code ("kill": at least n, "all":
// none left) or names one placed scenery object of the mission's theatre
// ("hit", by code and position). All conditions must hold. The editor keeps
// the 98 missions in the page and sends them together on save. Only objects
// the game can destroy are offered (strength >= 0, objects.py) unless asked.
// Each card also shows how the mission's objects move (routes.py, /api/routes):
// for every placed object that can move, the behaviour the mission gives it
// (standing still, flying, firing missiles, a route) and the routes' points,
// which can be changed in place (a route may be shared by several missions).
"use strict";

const Missions = (() => {
  const M = { data: null, saved: "", objs: null, labels: null, places: {}, filter: "", routes: null, rsaved: "" };
  const CODES = 0x97;                  // the game counts destroyed objects of codes below this
  const PLACEMENT = 12;                // theatre t places its objects in RETAL.01 #12 + t

  async function show() {
    $("res-view").hidden = true;
    $("texts-view").hidden = true;
    $("missions-view").hidden = false;
    $("view").classList.remove("fill");
    try {
      if (!M.data) {
        M.data = await api("/api/missions");
        M.saved = JSON.stringify(edits());
      }
      if (!M.routes) {
        M.routes = await api("/api/routes");
        M.rsaved = JSON.stringify(routeEdits());
      }
      if (!M.objs) M.objs = await api("/api/objects");
      if (!M.labels) M.labels = await api("/api/labels");
      for (let th = 0; th < 4; th++) {
        if (!M.places[th]) M.places[th] = await api("/api/res/1/" + (PLACEMENT + th) + "/placement");
      }
    } catch (e) { toast(e.message); return; }
    fillTheatres();
    draw();
  }

  function reset() { M.data = null; M.saved = ""; M.routes = null; M.rsaved = ""; refresh(); }

  // after an edit: objects, their placement and names may have changed (the missions stay as edited)
  function refresh() {
    if (!changed()) { M.data = null; M.routes = null; }   // names (texts) may have changed; edits not saved stay
    M.objs = null; M.labels = null; M.places = {}; M.codes = null;
  }

  // ---- names ----------------------------------------------------------

  function objName(o) {
    const user = o.best !== null && o.best !== undefined && M.labels ? M.labels["m" + o.lib + "/" + o.best] : "";
    return user || (o.name ? o.name.replace(/\|/g, " ") : "");
  }

  // objects of the libraries by code: those of the missions (#10) first, then the scenery (#9)
  function byCode() {
    if (M.codes) return M.codes;
    const out = new Map();
    for (const lib of [10, 9]) {
      (M.objs.libs[String(lib)] || []).forEach((o) => {
        const x = Object.assign({ lib }, o);
        if (!out.has(o.code)) out.set(o.code, []);
        out.get(o.code).push(x);
      });
    }
    M.codes = out;
    return out;
  }

  function codeName(code) {
    const list = byCode().get(code) || [];
    for (const o of list) { const n = objName(o); if (n) return n; }
    return "";
  }

  function codeLabel(code) {
    const n = codeName(code);
    return (n || t("legend_unnamed")) + " (" + t("missions_code", code) + ")";
  }

  function disp(a) { return ((a ^ 0x8000) << 16) >> 16; }      // as the map shows it (mapview.js)

  // can the game destroy it (objects.py: a negative strength is terrain, rivers, roads)
  function solid(o) { return typeof o.strength === "number" && o.strength < 0; }
  function showAll() { return $("mi-solid").checked; }

  // a code can be destroyed when an object of it can (mission objects and scenery)
  function codeSolid(code) {
    const list = byCode().get(code) || [];
    return list.length > 0 && list.every(solid);
  }

  // scenery objects placed in theatre th: [{x, z, code, name, points, solid}]
  function targets(th) {
    const p = M.places[th];
    if (!p) return [];
    const lib = M.objs.libs["9"] || [];
    return p.groups[0].map((r) => {
      const o = lib[r[0]];
      return o ? { x: r[1], z: r[3], code: o.code, name: objName(Object.assign({ lib: 9 }, o)), points: o.points,
                   solid: solid(o) } : null;
    }).filter((x) => x && (showAll() || !x.solid))
      .sort((a, b) => (a.name || "~").localeCompare(b.name || "~") || a.code - b.code || disp(a.x) - disp(b.x) || disp(a.z) - disp(b.z));
  }

  // ---- the list ----------------------------------------------------------

  function fillTheatres() {
    const sel = $("mi-theatre");
    const keep = sel.value;
    sel.innerHTML = "";
    const add = (v, text) => { const o = document.createElement("option"); o.value = v; o.textContent = text; sel.appendChild(o); };
    add("", t("texts_all"));
    [3, 0, 1, 2].forEach((th) => add(String(th), t("theatre_" + th)));
    add("x", t("missions_other"));
    sel.value = [...sel.options].some((o) => o.value === keep) ? keep : "";
  }

  function edits() { return M.data ? M.data.missions.map((m) => ({ conds: m.conds, score: m.score })) : []; }

  function routeEdits() {
    if (!M.routes || !M.routes.ok) return {};
    return { lists: M.routes.lists.slice(1, 99), routes: M.routes.routes };
  }

  function condsChanged() { return !!M.data && JSON.stringify(edits()) !== M.saved; }
  function routesChanged() { return !!M.routes && JSON.stringify(routeEdits()) !== M.rsaved; }

  function changed() { return condsChanged() || routesChanged(); }

  function markDirty() {
    const ch = changed();
    if (!M.data) return;
    $("mi-save").disabled = !ch || !S.game.mod;
    $("mi-undo").disabled = !ch;
    $("mi-info").textContent = t("missions_info", M.data.used, M.data.size) +
      (M.routes && M.routes.ok ? ", " + t("routes_pool", M.routes.pool_used, M.routes.pool) : "") +
      (ch ? " - " + t("missions_unsaved") : "");
  }

  function draw() {
    const box = $("mi-list");
    box.innerHTML = "";
    if (!M.data) return;
    if (!M.data.ok) { box.textContent = t("err_no_missions"); return; }
    const th = $("mi-theatre").value, q = $("mi-find").value.trim().toUpperCase();
    let head = null;
    for (const m of M.data.missions) {
      if (th === "x" ? m.theatre !== null : th !== "" && String(m.theatre) !== th) continue;
      if (q && !(m.name.includes(q) || String(m.n) === q)) continue;
      const h = m.theatre === null ? t("missions_other") : t("theatre_" + m.theatre);
      if (h !== head) {
        head = h;
        const el = document.createElement("div");
        el.className = "tx-group";
        el.textContent = h;
        box.appendChild(el);
      }
      box.appendChild(card(m));
    }
    markDirty();
  }

  function card(m) {
    const ro = !S.game.mod;
    const el = document.createElement("div");
    el.className = "mi-card";
    const top = document.createElement("div");
    top.className = "mi-top";
    const title = document.createElement("b");
    title.textContent = m.n + ". " + (m.name || "-");
    const where = document.createElement("span");
    where.className = "muted";
    where.textContent = m.theatre === null ? t("missions_special") : t("missions_where", t("theatre_" + m.theatre), m.group);
    top.append(title, where);
    if (m.theatre !== null) top.appendChild(button(t("missions_map"), () => openMap(m, null)));
    const score = document.createElement("label");
    score.className = "mi-score";
    const sc = number(m.score, 0, 255, (v) => { m.score = v; markDirty(); });
    sc.disabled = ro;
    score.append(document.createTextNode(t("missions_score") + " "), sc);
    score.title = t("missions_score_hint");
    top.appendChild(score);
    el.appendChild(top);
    if (!m.conds.length) {
      const none = document.createElement("div");
      none.className = "muted mi-none";
      none.textContent = t("missions_none");
      el.appendChild(none);
    }
    m.conds.forEach((c, k) => el.appendChild(condRow(m, c, k, ro)));
    if (!ro) {
      const add = button(t("missions_add"), () => {
        m.conds.push({ kind: "kill", count: 1, code: firstCode(m) });
        redraw();
      });
      add.className = "mi-add";
      el.appendChild(add);
    }
    const mv = movement(m, ro);
    if (mv) el.appendChild(mv);
    return el;
  }

  // ---- how the objects move (routes.py) -------------------------------------

  function entries() { return M.routes && M.routes.ok ? M.routes.entries : []; }

  // routes numbered by address, as the editor names them
  function routeNo(a) {
    return Object.keys(M.routes.routes).map(Number).sort((x, y) => x - y).indexOf(a) + 1;
  }

  function hex(a) { return "0x" + a.toString(16).toUpperCase(); }

  // the routes an entry gives an object in mission m
  function entryRoutes(e, m) {
    if (e.kind === "mission") return [m.n === e.mission ? e.routes[0] : e.routes[1]];
    return e.routes;
  }

  function entryText(e, m) {
    const rs = entryRoutes(e, m).map(routeNo);
    if (e.kind === "ai") return t("routes_ai");
    if (e.kind === "launcher") return t("routes_launcher");
    if (e.kind === "random") return t("routes_random", rs.join(", "));
    if (e.kind === "route" || e.kind === "mission") return t("routes_route", rs[0]);
    return t("routes_none");
  }

  // code -> how many #10 objects of it the mission's group places (every code)
  function placedAll(m) {
    const out = new Map();
    const p = m.theatre !== null ? M.places[m.theatre] : null;
    const lib = M.objs.libs["10"] || [];
    for (const r of (p && p.groups[m.group]) || []) {
      const o = lib[r[0]];
      if (o) out.set(o.code, (out.get(o.code) || 0) + 1);
    }
    return out;
  }

  function movement(m, ro) {
    if (!M.routes || !M.routes.ok || m.theatre === null) return null;
    const list = M.routes.lists[m.n];
    if (!list) return null;
    const ents = entries();
    const placed = placedAll(m);
    const codes = [...placed.keys()].filter((c) => ents.some((e) => e.code === c)).sort((a, b) => a - b);
    if (!codes.length) return null;
    const box = document.createElement("div");
    box.className = "mi-move";
    const head = document.createElement("div");
    head.className = "muted";
    head.textContent = t("routes_title");
    head.title = t("routes_hint");
    box.appendChild(head);
    const shown = new Set();
    for (const code of codes) {
      const row = document.createElement("div");
      row.className = "mi-cond";
      const name = document.createElement("span");
      name.className = "mi-what";
      name.textContent = codeLabel(code) + " x" + placed.get(code);
      const sel = document.createElement("select");
      sel.className = "mi-obj";
      const cur = list.find((k) => ents[k] && ents[k].code === code);
      const add = (v, text) => { const o = document.createElement("option"); o.value = v; o.textContent = text; sel.appendChild(o); };
      add("", t("routes_none"));
      ents.forEach((e) => { if (e.code === code) add(String(e.i), entryText(e, m)); });
      sel.value = cur === undefined ? "" : String(cur);
      sel.disabled = ro;
      sel.onchange = () => { setEntry(m, code, sel.value === "" ? null : parseInt(sel.value, 10)); redraw(); };
      row.append(name, sel);
      box.appendChild(row);
      if (cur !== undefined) for (const r of entryRoutes(ents[cur], m)) shown.add(r);
    }
    for (const a of [...shown].sort((x, y) => x - y)) box.appendChild(routeBox(a, ro));
    return box;
  }

  // mission m's objects of this code get entry k (null: they stand still); other codes keep theirs
  function setEntry(m, code, k) {
    const ents = entries();
    const old = M.routes.lists[m.n];
    // in place of the entry it had (the game takes the first of its code), else first
    const at = Math.max(0, old.findIndex((x) => ents[x] && ents[x].code === code));
    let list = old.filter((x, i) => i < at || !ents[x] || ents[x].code !== code);
    if (k !== null) list.splice(Math.min(at, list.length), 0, k);
    if (!list.length) {
      // a list cannot be empty: one entry for a code the mission does not place
      const placed = placedAll(m);
      const free = ents.find((e) => !placed.has(e.code));
      list = [free ? free.i : 0];
    }
    M.routes.lists[m.n] = list;
  }

  // missions whose objects use route a
  function routeUsers(a) {
    const out = [];
    for (const m of M.data.missions) {
      const list = M.routes.lists[m.n] || [];
      const placed = placedAll(m);
      if (list.some((k) => entries()[k] && placed.has(entries()[k].code) && entryRoutes(entries()[k], m).includes(a))) out.push(m.n);
    }
    return out;
  }

  const OPS = { 0: "op_back", 2: "op_speed", 4: "op_rel", 6: "op_rel_y", 8: "op_abs", 10: "op_wait", 12: "op_turn",
                14: "op_repeat", 16: "op_end_repeat", 18: "op_reset", 20: "op_fire", 22: "op_fire2", 24: "op_end" };
  const RANGE = { B: [0, 255], b: [-128, 127], h: [-32768, 32767] };
  const FMT = { 2: "B", 4: "hh", 6: "hhh", 8: "hh", 10: "Bb", 12: "h", 14: "B" };

  function routeBox(a, ro) {
    const ops = M.routes.routes[a];
    const det = document.createElement("details");
    det.className = "mi-route";
    const sum = document.createElement("summary");
    const users = routeUsers(a);
    sum.textContent = t("routes_route", routeNo(a)) + " (" + hex(a) + ") - " + t("routes_ops", ops.length) +
      (users.length > 1 ? " - " + t("routes_shared", users.join(", ")) : "");
    det.appendChild(sum);
    det.open = !!M.openRoutes && M.openRoutes.has(a);
    det.ontoggle = () => { M.openRoutes = M.openRoutes || new Set(); if (det.open) M.openRoutes.add(a); else M.openRoutes.delete(a); };
    ops.forEach((o) => {
      const row = document.createElement("div");
      row.className = "mi-op";
      const lab = document.createElement("span");
      lab.textContent = t("routes_" + OPS[o.op]);
      row.appendChild(lab);
      (FMT[o.op] || "").split("").forEach((c, i) => {
        const [lo, hi] = RANGE[c];
        const n = number(o.args[i], lo, hi, (v) => { o.args[i] = v; markDirty(); });
        n.disabled = ro;
        row.appendChild(n);
      });
      det.appendChild(row);
    });
    return det;
  }

  function condRow(m, c, k, ro) {
    const row = document.createElement("div");
    row.className = "mi-cond";
    const kind = document.createElement("select");
    for (const v of ["kill", "all", "hit"]) {
      const o = document.createElement("option");
      o.value = v;
      o.textContent = t("missions_k_" + v);
      kind.appendChild(o);
    }
    kind.value = c.kind;
    kind.disabled = ro;
    kind.onchange = () => {
      const nc = { kind: kind.value };
      if (kind.value === "hit") {
        const tg = m.theatre !== null ? targets(m.theatre)[0] : null;
        Object.assign(nc, tg ? { code: tg.code, x: tg.x, z: tg.z, mark: 0xFD } : { code: 0, x: 0, z: 0, mark: 0xFD });
      } else {
        nc.code = c.kind !== "hit" && c.code < CODES ? c.code : firstCode(m);
        if (kind.value === "kill") nc.count = c.count || 1;
      }
      m.conds[k] = nc;
      redraw();
    };
    row.appendChild(kind);
    if (c.kind === "kill") {
      const n = number(c.count, 1, 127, (v) => { c.count = v; markDirty(); });
      n.disabled = ro;
      n.title = t("missions_count");
      row.appendChild(n);
    }
    if (c.kind === "hit") row.appendChild(targetSelect(m, c, ro));
    else row.appendChild(codeSelect(m, c, ro));
    if (c.kind === "hit" && m.theatre !== null) row.appendChild(button(t("missions_map"), () => openMap(m, c)));
    if (!ro) {
      const del = button("x", () => { m.conds.splice(k, 1); redraw(); });
      del.title = t("missions_del");
      row.appendChild(del);
    }
    return row;
  }

  // objects of the mission's own group first (with how many it places), then all others by name
  function codeSelect(m, c, ro) {
    const sel = document.createElement("select");
    sel.className = "mi-obj";
    const own = placedCodes(m);
    const scen = sceneryCodes(m);
    own.forEach((n, k) => scen.delete(k));
    const codes = [...byCode().keys()].filter((x) => x < CODES && !own.has(x) && !scen.has(x) && (showAll() || !codeSolid(x)));
    if (!own.has(c.code) && !scen.has(c.code) && !codes.includes(c.code)) codes.push(c.code);
    const byName = (a, b) => (codeName(a) || "~").localeCompare(codeName(b) || "~") || a - b;
    codes.sort(byName);
    const part = (label, list, count) => {
      if (!list.length) return;
      const g = document.createElement("optgroup");
      g.label = label;
      for (const code of list) {
        const o = document.createElement("option");
        o.value = String(code);
        o.textContent = codeLabel(code) + (count ? " - " + t("missions_placed", count.get(code)) : "") +
          (codeSolid(code) ? " (" + t("missions_solid") + ")" : "");
        g.appendChild(o);
      }
      sel.appendChild(g);
    };
    part(t("missions_own"), [...own.keys()].sort(byName), own);
    part(t("missions_scenery"), [...scen.keys()].sort(byName), scen);
    part(t("missions_others"), codes, null);
    sel.value = String(c.code);
    sel.disabled = ro;
    const warn = () => sel.classList.toggle("warn", codeSolid(c.code));
    warn();
    sel.onchange = () => { c.code = parseInt(sel.value, 10); warn(); markDirty(); };
    return sel;
  }

  function targetSelect(m, c, ro) {
    const sel = document.createElement("select");
    sel.className = "mi-obj";
    const list = m.theatre !== null ? targets(m.theatre) : [];
    let at = list.findIndex((x) => x.x === c.x && x.z === c.z && x.code === c.code);
    if (at < 0) {
      // not on the map, or filtered out: still the condition's target
      const all = m.theatre !== null ? (M.places[m.theatre] ? targetsAll(m.theatre) : []) : [];
      const hit = all.find((x) => x.x === c.x && x.z === c.z && x.code === c.code);
      list.unshift(hit || { x: c.x, z: c.z, code: c.code, name: codeName(c.code), missing: true, solid: codeSolid(c.code) });
      at = 0;
    }
    list.forEach((x, i) => {
      const o = document.createElement("option");
      o.value = String(i);
      const notes = [];
      if (x.points) notes.push(t("missions_pts", x.points));
      if (x.missing) notes.push(t("missions_missing"));
      if (x.solid) notes.push(t("missions_solid"));
      o.textContent = (x.name || t("legend_unnamed")) + " - " + t("missions_at", disp(x.x), disp(x.z)) +
        (notes.length ? " (" + notes.join(", ") + ")" : "");
      sel.appendChild(o);
    });
    sel.value = String(at);
    sel.disabled = ro;
    sel.title = t("missions_hit_hint");
    const warn = (x) => sel.classList.toggle("warn", !!(x.missing || x.solid));
    warn(list[at]);
    sel.onchange = () => {
      const x = list[parseInt(sel.value, 10)];
      Object.assign(c, { code: x.code, x: x.x, z: x.z });
      warn(x);
      markDirty();
    };
    return sel;
  }

  // code -> how many objects of it the mission's own group places (#10 objects, counted codes only)
  function placedCodes(m) {
    const out = new Map();
    const p = m.theatre !== null ? M.places[m.theatre] : null;
    const grp = p && p.groups[m.group];
    const lib = M.objs.libs["10"] || [];
    for (const r of grp || []) {
      const o = lib[r[0]];
      if (o && o.code < CODES) out.set(o.code, (out.get(o.code) || 0) + 1);
    }
    return out;
  }

  // all scenery objects of theatre th, whatever the filter
  function targetsAll(th) {
    const box = $("mi-solid"), was = box.checked;
    box.checked = true;
    const out = targets(th);
    box.checked = was;
    return out;
  }

  // code -> how many scenery objects of it the mission's theatre places (#9 objects, counted codes only)
  function sceneryCodes(m) {
    const out = new Map();
    for (const x of m.theatre !== null ? targets(m.theatre) : []) {
      if (x.code < CODES && !x.solid) out.set(x.code, (out.get(x.code) || 0) + 1);
    }
    return out;
  }

  // for a new condition: the object the mission places most, else the first counted code
  function firstCode(m) {
    const own = [...placedCodes(m).entries()].sort((a, b) => b[1] - a[1]);
    if (own.length) return own[0][0];
    const codes = [...byCode().keys()].filter((x) => x < CODES && !codeSolid(x));
    return codes.length ? Math.min(...codes) : 0;
  }

  function number(v, lo, hi, set) {
    const el = document.createElement("input");
    el.type = "number";
    el.min = lo;
    el.max = hi;
    el.value = v;
    el.className = "mi-num";
    el.oninput = () => {
      const n = parseInt(el.value, 10);
      const ok = n >= lo && n <= hi;
      el.classList.toggle("bad", !ok);
      if (ok) set(n);
    };
    return el;
  }

  function button(text, fn) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = text;
    b.onclick = fn;
    return b;
  }

  function redraw() {
    const y = $("view").scrollTop;
    draw();
    $("view").scrollTop = y;
  }

  // ---- actions -----------------------------------------------------------

  function openMap(m, c) {
    const r = S.game.resources.find((x) => x.arc === 1 && x.idx === PLACEMENT + m.theatre);
    if (!r) return;
    MapView.focus(m.group, c ? [c.x, c.z] : null);
    localStorage.setItem(keyOf("tab", r), "map");
    select(r);
  }

  async function save() {
    try {
      const y = $("view").scrollTop;
      const put = (url, body) => api(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      let r = null;
      // the lists first: they are the part that may not fit
      if (routesChanged()) {
        const old = JSON.parse(M.rsaved);
        if (JSON.stringify(routeEdits().lists) !== JSON.stringify(old.lists)) await put("/api/routes/lists", { lists: routeEdits().lists });
        for (const [a, ops] of Object.entries(M.routes.routes)) {
          if (JSON.stringify(ops) !== JSON.stringify(old.routes[a])) await put("/api/routes/" + a, { ops });
        }
      }
      if (condsChanged()) r = await put("/api/missions", { missions: edits() });
      await refreshGame();
      M.data = r || null;
      M.routes = null;
      await show();
      M.saved = JSON.stringify(edits());
      M.rsaved = JSON.stringify(routeEdits());
      draw();
      $("view").scrollTop = y;
      toast(t("missions_saved"));
    } catch (e) { toast(e.message); }
  }

  function undo() {
    M.data = null;
    M.routes = null;
    show();
  }

  function init() {
    $("mi-save").onclick = save;
    $("mi-undo").onclick = undo;
    $("mi-theatre").onchange = draw;
    $("mi-find").addEventListener("input", draw);
    $("mi-solid").checked = localStorage.getItem("f29.missions.all") === "1";
    $("mi-solid").onchange = () => { localStorage.setItem("f29.missions.all", $("mi-solid").checked ? "1" : "0"); redraw(); };
  }

  // names changed elsewhere (the model viewer)
  function forgetLabels() { M.labels = null; M.codes = null; }

  return { init, show, reset, refresh, forgetLabels };
})();
