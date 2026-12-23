// -----------------------------------------------------------------------
// F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
// -----------------------------------------------------------------------
// A theatre in 3D: every placed object drawn with its model (the most
// detailed one of the object) on the ground plane, painter's algorithm on a
// 2D canvas. World and model coordinates share their units; the game's Y
// grows downwards, so the height is -Y. X east, height up, Z north is a
// left-handed frame: the camera's right is up x forward (forward x up would
// show the theatre mirrored). Mouse: left drag turns the camera
// around its target, right drag (or Shift) moves the target, the wheel
// zooms, a click picks an object, a double click flies to it.
"use strict";

const Map3D = (() => {
  const C = { yaw: 0.6, pitch: 0.55, dist: 60000, tx: 0, ty: 0, tz: 0, fov: 1.0, drag: null, moved: false };
  let host = null;     // { canvas, items(), pick(item), palette(), bg() } from MapView

  function colourOf(c, pal) {
    const fc = (S.game && S.game.face_colours) || [];
    const p = fc[c] || [c & 15, c & 15];
    // pairs above 15 are not colours: 32 (pair 32/32) darkens what lies under it - the shadow under an
    // object - and 33 (31/31) is the cloud; both are drawn see-through here
    if (p[0] === 31) return CLOUD;
    if (p[0] > 15) return SHADOW;
    const a = pal[p[0]] || [128, 128, 128], b = p[1] < 16 ? pal[p[1]] || a : [0, 0, 0];
    return [(a[0] + b[0]) >> 1, (a[1] + b[1]) >> 1, (a[2] + b[2]) >> 1];
  }
  const SHADOW = [0, 0, 0, 0.4], CLOUD = [238, 242, 248, 0.6];

  // a colour [r, g, b] or [r, g, b, alpha] for CSS, darkened by k (fog)
  function shade(c, k) {
    const rgb = Math.round(c[0] * k) + "," + Math.round(c[1] * k) + "," + Math.round(c[2] * k);
    return c.length > 3 ? "rgba(" + rgb + "," + c[3] + ")" : "rgb(" + rgb + ")";
  }

  function camera(cv) {
    const cp = Math.cos(C.pitch), sp = Math.sin(C.pitch);
    const ex = C.tx + C.dist * cp * Math.sin(C.yaw), ey = C.ty + C.dist * sp, ez = C.tz + C.dist * cp * Math.cos(C.yaw);
    let fx = C.tx - ex, fy = C.ty - ey, fz = C.tz - ez;
    const fl = Math.hypot(fx, fy, fz) || 1;
    fx /= fl; fy /= fl; fz /= fl;
    let rx = fz, rz = -fx;                            // right = up(0,1,0) x forward
    const rl = Math.hypot(rx, rz) || 1;
    rx /= rl; rz /= rl;
    const ux = fy * rz, uy = fz * rx - fx * rz, uz = -fy * rx;   // up = forward x right
    const f = cv.height / 2 / Math.tan(C.fov / 2);
    return { ex, ey, ez, fx, fy, fz, rx, rz, ux, uy, uz, f, w: cv.width, h: cv.height };
  }

  const NEAR = 20;

  // world (x, height, z) -> camera space [right, up, depth]
  function toCam(K, x, h, z) {
    const dx = x - K.ex, dy = h - K.ey, dz = z - K.ez;
    return [dx * K.rx + dz * K.rz, dx * K.ux + dy * K.uy + dz * K.uz, dx * K.fx + dy * K.fy + dz * K.fz];
  }
  function toScreen(K, c) { return [K.w / 2 + c[0] * K.f / c[2], K.h / 2 - c[1] * K.f / c[2], c[2]]; }

  // world (x, height, z) -> [u, v, depth] or null behind the camera
  function project(K, x, h, z) {
    const c = toCam(K, x, h, z);
    return c[2] < NEAR ? null : toScreen(K, c);
  }

  // a polygon (camera space) cut at the near plane -> screen points, or null when nothing is left
  function clipCam(K, cam) {
    const out = [];
    for (let k = 0; k < cam.length; k++) {
      const a = cam[k], b = cam[(k + 1) % cam.length];
      if (a[2] >= NEAR) out.push(a);
      if ((a[2] >= NEAR) !== (b[2] >= NEAR)) {
        const t = (NEAR - a[2]) / (b[2] - a[2]);
        out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, NEAR]);
      }
    }
    return out.length < 3 ? null : out.map((c) => toScreen(K, c));
  }

  // twice the signed area of a projected face (screen y grows down); its sign says which side we see
  function area(P, v) {
    let s = 0;
    for (let k = 0; k < v.length; k++) {
      const a = P[v[k]], b = P[v[(k + 1) % v.length]];
      s += a[0] * b[1] - b[0] * a[1];
    }
    return s;
  }
  function areaOf(pts) { return area(pts, pts.map((_, k) => k)); }
  const FRONT = 1;          // the sign of area() for a face seen from its front (the game's faces are one-sided)
  const GROUND = 2;         // faces with every corner this close to the ground lie on it

  // The order of drawing, as a painter:
  // 1. the ground tiles, from the farthest;
  // 2. every face lying on the ground, of every object (fields, lakes, roads, aprons, the foot of a
  //    building): first those of objects that are flat as a whole, then the feet of the others; the bigger
  //    face first, so a road lies on a field and a marking on a runway, whatever the camera does;
  // 3. the faces above the ground, object by object from the farthest, each object's in the order of the
  //    model file without the faces turned away - as the game draws them: its models are built so
  //    (a column before the wall it stands on, a roof after the walls), sorting them by depth is not.
  // Sorting all faces of the scene by their distance fails for big flat faces (a lake nearer than a tower
  // by its middle would cover the tower). Faces reaching behind the camera are cut at the near plane.
  function draw() {
    if (!host) return;
    const cv = host.canvas, ctx = cv.getContext("2d");
    const K = camera(cv);
    const sky = ctx.createLinearGradient(0, 0, 0, cv.height);
    sky.addColorStop(0, "#1b3550"); sky.addColorStop(1, "#6f8fa8");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, cv.width, cv.height);
    const tiles = [];
    ground(K, tiles);
    tiles.sort((a, b) => b.depth - a.depth);
    const pal = host.palette();
    const dots = [], flat = [], solids = [];
    let seq = 0;
    for (const it of host.items()) {
      const m = it.model;
      const o = toCam(K, it.x, -it.y, it.z);
      const r = m ? m.radius : 50;
      if (o[2] < NEAR - 2 * r) continue;                      // wholly behind the camera
      if (!m || (o[2] >= NEAR && r * K.f / o[2] < 1.5)) {
        if (o[2] >= NEAR) dots.push([toScreen(K, o), it]);
        continue;
      }
      const W = m.verts.map((v) => [it.x + v[0], -(it.y + v[1]), it.z + v[2]]);
      const Cm = W.map((w) => toCam(K, w[0], w[1], w[2]));
      const onGround = W.every((w) => Math.abs(w[1]) <= GROUND);
      const up = [];
      for (const p of m.prims) {
        const col = colourOf(p.c || 0, pal);
        if (!col) continue;
        let pts;
        if (p.v.length >= 3) {
          pts = clipCam(K, p.v.map((i) => Cm[i]));
          if (!pts || areaOf(pts) * FRONT <= 0) continue;
        } else {
          if (p.v.some((i) => Cm[i][2] < NEAR)) continue;
          pts = p.v.map((i) => toScreen(K, Cm[i]));
        }
        const depth = pts.reduce((s, q) => s + q[2], 0) / pts.length;
        const q = { pts, depth, col, item: it, line: p.v.length < 3 };
        if (p.v.length >= 3 && p.v.every((i) => Math.abs(W[i][1]) <= GROUND)) {
          let a = 0;
          p.v.forEach((i, k) => { const b = W[p.v[(k + 1) % p.v.length]]; a += W[i][0] * b[2] - b[0] * W[i][2]; });
          q.cls = col === SHADOW ? 2 : onGround ? 0 : 1;          // shadows over all ground faces
          q.size = Math.abs(a);
          q.seq = seq++;
          flat.push(q);
        } else {
          up.push(q);
        }
      }
      if (up.length) solids.push({ polys: up, d: o[2] });
    }
    flat.sort((a, b) => a.cls - b.cls || b.size - a.size || a.seq - b.seq);
    solids.sort((a, b) => b.d - a.d);
    const polys = tiles.concat(flat, ...solids.map((o) => o.polys));
    ctx.lineJoin = "round";
    for (const q of polys) {
      const fog = q.col === CLOUD ? 1 : Math.max(0.35, 1 - (q.ground ? q.fogAt : q.depth) / 140000);
      ctx.beginPath();
      q.pts.forEach((p, k) => (k ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
      if (q.line) {
        ctx.strokeStyle = shade(q.col, fog); ctx.lineWidth = 1; ctx.stroke();
      } else {
        ctx.closePath();
        ctx.fillStyle = shade(q.col, fog);
        ctx.fill();
        if (!q.ground && q.col.length < 4) { ctx.strokeStyle = "rgba(0,0,0,0.25)"; ctx.lineWidth = 0.5; ctx.stroke(); }
      }
    }
    for (const [c, it] of dots) {
      ctx.fillStyle = it.colour;
      ctx.fillRect(c[0] - 1, c[1] - 1, 2, 2);
    }
    const sel = host.selected();
    if (sel) {
      const c = project(K, sel.x, -sel.y, sel.z);
      if (c) {
        ctx.strokeStyle = "#ffb000"; ctx.lineWidth = 2;
        const r = Math.max(8, ((sel.model ? sel.model.radius : 50) * K.f / c[2]) * 1.2);
        ctx.beginPath(); ctx.arc(c[0], c[1], Math.min(r, 400), 0, 7); ctx.stroke();
      }
    }
  }

  // a ground polygon cut at the near plane (tiles reach behind the camera)
  function clipped(K, corners) { return clipCam(K, corners.map(([x, z]) => toCam(K, x, 0, z))); }

  // the ground: 64 x 64 tiles over the whole theatre, plain as in the game or coloured from the briefing
  // map (drawn by hand: its rivers and lakes are within a tile or two of the objects)
  function ground(K, polys) {
    const N = 64, S0 = 65536 / N, img = host.bg();
    for (let i = 0; i < N; i++) {
      for (let j = 0; j < N; j++) {
        const x0 = -32768 + i * S0, z0 = -32768 + j * S0;
        const pts = clipped(K, [[x0, z0], [x0 + S0, z0], [x0 + S0, z0 + S0], [x0, z0 + S0]]);
        if (!pts) continue;
        let col = (i + j) & 1 ? [92, 84, 60] : [96, 88, 63];
        if (img) col = img(i, j, N) || col;
        const depth = pts.reduce((s, p) => s + p[2], 0) / pts.length;
        polys.push({ pts, depth, fogAt: depth, col, ground: true });
      }
    }
  }

  function pickAt(mx, my) {
    const K = camera(host.canvas);
    let best = null, bd = 18 * 18;
    for (const it of host.items()) {
      const c = project(K, it.x, -it.y, it.z);
      if (!c) continue;
      const d = (c[0] - mx) ** 2 + (c[1] - my) ** 2;
      if (d < bd) { bd = d; best = it; }
    }
    return best;
  }

  function mouse(e) {
    const cv = host.canvas, b = cv.getBoundingClientRect();
    return [(e.clientX - b.left) * cv.width / b.width, (e.clientY - b.top) * cv.height / b.height];
  }

  function down(e) {
    const [x, y] = mouse(e);
    C.drag = { x, y, pan: e.button === 2 || e.shiftKey };
    C.moved = false;
    e.preventDefault();
  }

  function move(e) {
    if (!C.drag) return false;
    const [x, y] = mouse(e);
    const dx = x - C.drag.x, dy = y - C.drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 2) C.moved = true;
    C.drag.x = x; C.drag.y = y;
    if (C.drag.pan) {
      const k = C.dist / 600;
      C.tx -= (-Math.cos(C.yaw) * dx + Math.sin(C.yaw) * dy) * k;
      C.tz -= (Math.sin(C.yaw) * dx + Math.cos(C.yaw) * dy) * k;
      C.tx = Math.max(-40000, Math.min(40000, C.tx));
      C.tz = Math.max(-40000, Math.min(40000, C.tz));
    } else {
      C.yaw += dx * 0.008;
      C.pitch = Math.max(0.05, Math.min(1.5, C.pitch + dy * 0.006));
    }
    draw();
    return true;
  }

  function up(e) {
    if (!C.drag) return;
    const click = !C.moved;
    C.drag = null;
    if (click && e) {
      const [x, y] = mouse(e);
      host.pick(pickAt(x, y));
    }
  }

  function wheel(e) {
    C.dist = Math.max(120, Math.min(150000, C.dist * Math.exp(Math.max(-300, Math.min(300, e.deltaY)) * 0.002)));
    e.preventDefault();
    draw();
  }

  function dbl(e) {
    const [x, y] = mouse(e);
    const it = pickAt(x, y);
    if (it) focus(it);
  }

  function focus(it) {
    C.tx = it.x; C.tz = it.z; C.ty = -it.y;
    C.dist = Math.max(400, (it.model ? it.model.radius : 100) * 8);
    draw();
  }

  function home() { C.yaw = 0.6; C.pitch = 0.55; C.dist = 60000; C.tx = C.ty = C.tz = 0; }

  function attach(h) { host = h; }

  // a small picture of one model (the object panel), looking from above at an angle
  function thumb(cv, m, pal, yawAt) {
    const ctx = cv.getContext("2d");
    ctx.clearRect(0, 0, cv.width, cv.height);
    if (!m) return;
    const yaw = yawAt === undefined ? 0.7 : yawAt, pitch = 0.5, cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), spp = Math.sin(pitch);
    const sc = Math.min(cv.width, cv.height) * 0.42 / (m.rc || 1);
    const P = m.verts.map((v) => {
      const x = v[0] - m.centre[0], h = -(v[1] - m.centre[1]), z = v[2] - m.centre[2];
      const x1 = x * cy - z * sy, z1 = x * sy + z * cy;
      const y2 = h * cp - z1 * spp, d = h * spp + z1 * cp;
      return [cv.width / 2 - x1 * sc, cv.height / 2 - y2 * sc, d];      // left-handed, as above
    });
    const list = m.prims.filter((p) => p.v.length < 3 || area(P, p.v) * FRONT * -1 > 0);   // the game's order
    for (const p of list) {
      const col = colourOf(p.c || 0, pal);
      if (!col) continue;
      ctx.beginPath();
      p.v.forEach((i, k) => (k ? ctx.lineTo(P[i][0], P[i][1]) : ctx.moveTo(P[i][0], P[i][1])));
      if (p.v.length >= 3) {
        ctx.closePath(); ctx.fillStyle = shade(col, 1); ctx.fill();
        if (col.length < 4) { ctx.strokeStyle = "rgba(0,0,0,0.3)"; ctx.lineWidth = 0.5; ctx.stroke(); }
      } else { ctx.strokeStyle = shade(col, 1); ctx.stroke(); }
    }
  }

  return { attach, draw, down, move, up, wheel, dbl, focus, home, thumb, colourOf, shade, area, FRONT };
})();
