# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""HTTP API of the F-29 Editor (FastAPI) plus the static UI.

Errors come back as {"detail": {"code": ..., "args": [...]}}; the UI turns
the code into Polish or English text (static/js/i18n.js).
"""
import io
import json
import os
import re

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel

from f29edit import ROOT, __version__, edits, gfx, missions, mod, objects, routes, texts
from f29edit.game import Game, GameError, resolve_pal, sprite_set

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
# Names of objects ("lib/object") and models ("m<lib>/<model>") that ship with the editor: given by the
# user from the game's screens. The user's own names (settings) override them.
NAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "names.json")


def default_names():
    try:
        return json.load(open(NAMES, encoding="utf-8"))
    except (OSError, ValueError):
        return {}



class OpenReq(BaseModel):
    path: str


class TextReq(BaseModel):
    text: str


class PaletteReq(BaseModel):
    rgb: list
    ega: list | None = None


class PairsReq(BaseModel):
    pairs: list


class ModelReq(BaseModel):
    verts: list | None = None
    colours: list | None = None


class PlacementReq(BaseModel):
    records: list


class PlacementAddReq(BaseModel):
    group: int            # 0 scenery, -1 the points (clouds), 1.. a mission
    type: int = 0
    x: int
    y: int
    z: int


class PlacementDelReq(BaseModel):
    offset: int


class MissionsReq(BaseModel):
    missions: list         # 98 x {"conds": [...], "score": n} (missions.py)


class ListsReq(BaseModel):
    lists: list            # 98 lists of behaviour entries (routes.py)


class RouteReq(BaseModel):
    ops: list              # the route's ops with new numbers (routes.py)


class LabelsReq(BaseModel):
    labels: dict          # {"lib/object": name} or {"m<lib>/<model>": name}; an empty name removes it


def sheet_colours(g, pal, ega):
    """colours_for(item) of a sprite sheet: a sprite drawn with a fixed
    palette (a menu screen) keeps it, flight sprites take the chosen one,
    two-bit ones are grey."""
    def colours_for(it):
        if it[2] == "plane2":
            return gfx.GREY4
        p = it[6]
        if p == "memorial":
            p = resolve_pal(p, g.theatre_pals)
        return gfx.palette_for(g, p if isinstance(p, int) else pal, ega)
    return colours_for


def view_colours(g, mode, pal, ega):
    colours = gfx.GREY256 if mode == "byte" and pal == 0 else gfx.palette_for(g, pal, ega)
    if mode == "plane2" and pal == 0:
        colours = gfx.GREY4
    if mode == "byte" and pal:
        colours = colours + gfx.GREY256[len(colours):]
    return colours


def install_key(root=ROOT):
    """Key of this copy of the editor in the shared settings file (~/.f29edit is one per user)."""
    return os.path.normcase(os.path.abspath(root))


def _inside(path, root):
    try:
        return os.path.commonpath([install_key(path), install_key(root)]) == install_key(root)
    except ValueError:                           # different drives
        return False


def default_game(settings, root=ROOT):
    """The game folder to open at start: the one this copy of the editor opened last (each copy -
    a release unpacked somewhere else, say - remembers its own), F29_DIR, or game/RETAL next to it.
    The old single "game" entry counts only when it lies inside this copy."""
    mine = (settings.get("games") or {}).get(install_key(root))
    old = settings.get("game")
    if not mine and old and _inside(old, root):
        mine = old
    for cand in (mine, os.environ.get("F29_DIR"), os.path.join(root, "game", "RETAL")):
        if cand and os.path.isfile(os.path.join(cand, "X.EXE")):
            return cand
    return None


def create_app(game_dir=None, settings_path=None):
    app = FastAPI(title="F-29 Editor", version=__version__)
    state = {"game": None, "settings": {}}
    if settings_path and os.path.isfile(settings_path):
        try:
            state["settings"] = json.load(open(settings_path, encoding="utf-8"))
        except (OSError, ValueError):
            state["settings"] = {}

    def save_settings():
        if not settings_path:
            return
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(state["settings"], f, indent=1)

    def open_game(path):
        state["game"] = Game(path)
        games = state["settings"].get("games")
        if not isinstance(games, dict):
            games = state["settings"]["games"] = {}
        games[install_key()] = state["game"].path
        state["settings"].pop("game", None)      # the old entry, shared by every copy
        save_settings()

    start = game_dir or default_game(state["settings"])
    if start:
        try:
            open_game(start)
        except GameError:
            state["game"] = None

    @app.exception_handler(GameError)
    def _game_error(_req, e):
        return JSONResponse({"detail": {"code": e.code, "args": e.args_}}, status_code=400)

    def game():
        if state["game"] is None:
            raise HTTPException(409, {"code": "no_game", "args": []})
        return state["game"]

    @app.get("/api/game")
    def get_game():
        g = state["game"]
        if g is None:
            return {"path": None, "suggest": state["settings"].get("game") or ""}
        return g.summary()

    @app.post("/api/game")
    def post_game(req: OpenReq):
        open_game(req.path.strip().strip('"'))
        return state["game"].summary()

    @app.post("/api/mod")
    def post_mod(req: OpenReq):
        """Copy the open game to a new mod directory and open that."""
        g = game()
        open_game(mod.create(g.path, req.path.strip().strip('"')))
        return state["game"].summary()

    def edit_mod(resources=None, exe_patches=None):
        g = game()
        if not mod.is_mod(g.path):
            raise GameError("not_mod", g.path)
        sizes = mod.apply(g.path, resources, exe_patches)
        open_game(g.path)
        return sizes

    def models_of(arc, idx):
        g = game()
        if g.find(arc, idx)["kind"] != "models":
            raise HTTPException(400, {"code": "not_models", "args": ["%d/%d" % (arc, idx)]})
        return g

    @app.put("/api/palette/{n}")
    def put_palette(n: int, req: PaletteReq):
        edit_mod(exe_patches=edits.palette_patches(game(), n, req.rgb, req.ega))
        return state["game"].summary()

    def texts_of(g):
        """Texts of the open game; a mod's are where they are in its source."""
        if getattr(g, "_texts", None) is None:
            t = texts.Texts(g.img)
            layout = None
            src = mod.source_of(g.path) if mod.is_mod(g.path) else None
            if src:
                try:
                    layout = texts.Texts(Game(src).img).scan()
                except (GameError, OSError):
                    layout = None
            g._texts = (t, t.scan(layout))
        return g._texts

    @app.get("/api/texts")
    def get_texts():
        """The texts of X.EXE the editor can change (see texts.py)."""
        t, lst = texts_of(game())
        return {"ok": t.ok, "texts": lst}

    @app.put("/api/texts/{at}")
    def put_text(at: int, req: TextReq):
        t, lst = texts_of(game())
        s = next((x for x in lst if x["at"] == at), None)
        if s is None:
            raise GameError("no_text", at)
        patches = t.patch(s, req.text)
        if patches:
            edit_mod(exe_patches=patches)
        return get_texts()

    @app.get("/api/missions")
    def get_missions():
        """What wins each mission, its score, name and theatre (missions.py)."""
        return missions.parse(game().img)

    @app.put("/api/missions")
    def put_missions(req: MissionsReq):
        edit_mod(exe_patches=missions.patches(game().img, req.missions))
        return get_missions()

    @app.get("/api/routes")
    def get_routes():
        """How the objects of each mission move: behaviour entries, routes, the missions' lists (routes.py)."""
        return routes.parse(game().img)

    @app.put("/api/routes/lists")
    def put_route_lists(req: ListsReq):
        patches = routes.list_patches(game().img, req.lists)
        if patches:
            edit_mod(exe_patches=patches)
        return get_routes()

    @app.put("/api/routes/{address}")
    def put_route(address: int, req: RouteReq):
        patches = routes.route_patches(game().img, address, req.ops)
        if patches:
            edit_mod(exe_patches=patches)
        return get_routes()

    @app.put("/api/face_colours")
    def put_face_colours(req: PairsReq):
        edit_mod(exe_patches=edits.face_colour_patches(game(), req.pairs))
        return state["game"].summary()

    @app.put("/api/res/{arc}/{idx}/model/{i}")
    def put_model(arc: int, idx: int, i: int, req: ModelReq):
        g = models_of(arc, idx)
        new = edits.model_bytes(g.data(arc, idx), i, req.verts, req.colours, len(g.face_colours),
                                g.models(arc, idx))
        edit_mod({(arc, idx): new})
        return state["game"].models(arc, idx)["models"][i]

    @app.get("/api/res/{arc}/{idx}/model/{i}.obj")
    def get_model_obj(arc: int, idx: int, i: int):
        g = models_of(arc, idx)
        lib = g.models(arc, idx)["models"]
        if not 0 <= i < len(lib):
            raise GameError("no_model", i)
        name = "retal%02d_%02d_model%03d" % (arc, idx, i)
        return PlainTextResponse(edits.obj_export(lib[i], name), media_type="text/plain",
                                 headers={"Content-Disposition": 'attachment; filename="%s.obj"' % name})

    @app.post("/api/res/{arc}/{idx}/model/{i}.obj")
    async def post_model_obj(arc: int, idx: int, i: int, request: Request):
        g = models_of(arc, idx)
        lib = g.models(arc, idx)["models"]
        if not 0 <= i < len(lib):
            raise GameError("no_model", i)
        text = (await request.body()).decode("utf-8", "replace")
        if edits.obj_fits(lib[i], text):            # the same model with moved vertices or new colours
            verts, colours, report = edits.obj_import(lib[i], text)
            new = edits.model_bytes(g.data(arc, idx), i, verts, colours, len(g.face_colours),
                                    g.models(arc, idx))
            edit_mod({(arc, idx): new})
            return dict(report, mode="update")
        # a new shape: the whole model is rebuilt from the OBJ; faces without a cNN material get the
        # colour most faces of the old model have
        old = [p["c"] for p in lib[i]["prims"] if p["c"] is not None and len(p["v"]) >= 3]
        default = max(set(old), key=old.count) if old else 1
        body, report = edits.obj_model(text, default, len(g.face_colours))
        new = edits.model_replace(g.data(arc, idx), i, body, g.models(arc, idx))
        check_libraries(g, idx, new)
        edit_mod({(arc, idx): new})
        return dict(report, mode="replace", old_verts=len(lib[i]["verts"]), old_prims=len(lib[i]["prims"]),
                    size=len(body), old_size=lib[i]["end"] - lib[i]["offset"])

    def check_libraries(g, lib, data):
        """Refuse a library (RETAL.01 #lib, new bytes) the game has no memory for in some theatre."""
        from f29edit import placement
        libs = {k: objects.sizes(data if k == lib else g.data(1, k)) for k in objects.LIBS}
        libs["raw"] = {k: len(data if k == lib else g.data(1, k)) for k in objects.LIBS}
        for r in g.resources:
            if r["kind"] != "placement":
                continue
            b = placement.budget(placement.parse(g.data(r["arc"], r["idx"])), libs)
            if b["lib_end"] > b["lib_max"]:
                raise GameError("model_lib_full", r["title"] or r["idx"], b["lib_end"] - b["lib_max"])

    @app.put("/api/res/{arc}/{idx}/placement")
    def put_placement(arc: int, idx: int, req: PlacementReq):
        g = game()
        if g.find(arc, idx)["kind"] != "placement":
            raise HTTPException(400, {"code": "not_placement", "args": ["%d/%d" % (arc, idx)]})
        edit_mod({(arc, idx): edits.placement_bytes(g.data(arc, idx), req.records)})
        return state["game"].placement(arc, idx)

    def placement_of(arc, idx):
        g = game()
        if g.find(arc, idx)["kind"] != "placement":
            raise HTTPException(400, {"code": "not_placement", "args": ["%d/%d" % (arc, idx)]})
        return g

    @app.post("/api/res/{arc}/{idx}/placement/add")
    def add_placement(arc: int, idx: int, req: PlacementAddReq):
        g = placement_of(arc, idx)
        new, at = edits.placement_add(g.data(arc, idx), req.group, [req.type, req.x, req.y, req.z],
                                      g.placement_libs())
        edit_mod({(arc, idx): new})
        return dict(state["game"].placement(arc, idx), added=at)

    @app.post("/api/res/{arc}/{idx}/placement/delete")
    def delete_placement(arc: int, idx: int, req: PlacementDelReq):
        g = placement_of(arc, idx)
        edit_mod({(arc, idx): edits.placement_delete(g.data(arc, idx), req.offset, g.placement_libs())})
        return state["game"].placement(arc, idx)

    @app.get("/api/res/{arc}/{idx}/raw")
    def res_raw(arc: int, idx: int, packed: bool = False):
        g = game()
        data = g.packed(arc, idx) if packed else g.data(arc, idx)
        name = "retal%02d_%02d%s.bin" % (arc, idx, "_rle" if packed else "")
        return Response(data, media_type="application/octet-stream",
                        headers={"Content-Disposition": 'attachment; filename="%s"' % name})

    @app.get("/api/res/{arc}/{idx}/hex")
    def res_hex(arc: int, idx: int, offset: int = Query(0, ge=0), length: int = Query(4096, ge=16, le=65536)):
        data = game().data(arc, idx)
        return {"size": len(data), "offset": offset, "lines": gfx.hexdump(data, offset, length)}

    @app.get("/api/res/{arc}/{idx}/models")
    def res_models(arc: int, idx: int):
        g = game()
        if g.find(arc, idx)["kind"] != "models":
            raise HTTPException(400, {"code": "not_models", "args": ["%d/%d" % (arc, idx)]})
        return g.models(arc, idx)

    @app.get("/api/objects")
    def get_objects():
        """Object libraries RETAL.01 #8-#11 (objects.py): models of each object, code, name if the game
        has one (mission targets), and which library the placement types count in."""
        g = game()
        if getattr(g, "_objects", None) is None:
            t, lst = texts_of(g)
            _recs, names_at = objects.targets(g.img)
            names = [s["text"] for s in sorted((s for s in lst if s.get("group") == names_at and s["kind"] == "list"),
                                               key=lambda s: s["at"])]
            by_code = objects.names_by_code(g.img, names)
            libs = {}
            for i in objects.LIBS:
                if g.find(1, i)["kind"] != "models":
                    continue
                objs = objects.library(g.data(1, i), g.models(1, i)["models"])
                for o in objs:
                    o["name"] = by_code.get(o["code"])
                libs[str(i)] = objs
            g._objects = dict(libs=libs, scenery=9, missions=10, point=[8, objects.point_object(g.img)])
        return g._objects

    def own_labels():
        """The user's names of models. Names are given in the libraries of 3D models only: an object
        is named by its full model. Names that older editors kept for objects ("lib/object") and their
        leftovers (labels_replaced) are dropped from the settings."""
        settings = state["settings"]
        labels = settings.get("labels", {})
        if "labels_replaced" in settings or any(not k.startswith("m") for k in labels):
            labels = {k: v for k, v in labels.items() if k.startswith("m")}
            settings["labels"] = labels
            settings.pop("labels_replaced", None)
            save_settings()
        return labels

    @app.get("/api/labels")
    def get_labels():
        """Names of models ("m<lib>/<model>"; an object is named by its full model): the editor's
        (names.json) and over them the user's own, kept in the settings file. The game has names for a
        few objects only (objects.py)."""
        return dict(default_names(), **own_labels())

    @app.put("/api/labels")
    def put_labels(req: LabelsReq):
        labels = dict(own_labels())
        for k, v in req.labels.items():
            parts = str(k).split("/")
            if not str(k).startswith("m") or len(parts) != 2 or not all(x.isdigit() for x in (parts[0][1:], parts[1])):
                raise GameError("bad_value", "label", k)
            v = str(v or "").strip()[:40]
            if v:
                labels[k] = v
            else:
                labels.pop(k, None)
        state["settings"]["labels"] = labels
        save_settings()
        return get_labels()

    @app.get("/api/res/{arc}/{idx}/placement")
    def res_placement(arc: int, idx: int):
        g = game()
        if g.find(arc, idx)["kind"] != "placement":
            raise HTTPException(400, {"code": "not_placement", "args": ["%d/%d" % (arc, idx)]})
        return g.placement(arc, idx)

    @app.get("/api/res/{arc}/{idx}/image.png")
    def res_image(arc: int, idx: int, mode: str = "planar", width: int = Query(320, ge=8, le=gfx.MAX_W),
                  offset: int = Query(0, ge=0), height: int = Query(0, ge=0), pal: int = 0,
                  ega: bool = False, zoom: int = Query(1, ge=1, le=8), download: bool = False,
                  group: str = ""):
        g = game()
        if mode == "sheet":
            r = g.find(arc, idx)
            items = [it for it in sprite_set(r) if not group or it[0] == group]
            if not items:
                raise HTTPException(400, {"code": "no_sprites", "args": []})
            # types 4 and 5 are drawn with a mask: colour 3 is see-through (X.EXE 0xD4FD)
            png, w, h = gfx.sheet(lambda it: g.data(*(it[8] or (arc, idx))), items,
                                  sheet_colours(g, pal, ega), zoom, 3 if r["type"] in (4, 5) else None)
            headers = {"X-Image-Size": "%dx%d" % (w, h), "Cache-Control": "no-store"}
            if download:
                headers["Content-Disposition"] = 'attachment; filename="retal%02d_%02d_%s.png"' % (arc, idx, group or "sheet")
            return Response(png, media_type="image/png", headers=headers)
        if mode not in gfx.MODES:
            raise HTTPException(400, {"code": "bad_mode", "args": [mode]})
        px = gfx.decode(g.data(arc, idx), mode, width, offset, height)
        colours = view_colours(g, mode, pal, ega)
        headers = {"X-Image-Size": "%dx%d" % (px.shape[1], px.shape[0]), "Cache-Control": "no-store"}
        if download:
            headers["Content-Disposition"] = 'attachment; filename="retal%02d_%02d.png"' % (arc, idx)
        return Response(gfx.to_png(px, colours, zoom), media_type="image/png", headers=headers)

    @app.post("/api/res/{arc}/{idx}/image.png")
    async def res_image_import(arc: int, idx: int, request: Request, mode: str = "planar",
                               width: int = Query(320, ge=8, le=gfx.MAX_W), offset: int = Query(0, ge=0),
                               height: int = Query(0, ge=0), pal: int = 0, ega: bool = False, group: str = ""):
        """Replace the pixels of a view (or a sprite sheet) with a PNG of
        the same size, as the GET of the same view gave it."""
        g = game()
        r = g.find(arc, idx)
        try:
            im = Image.open(io.BytesIO(await request.body()))
            im.load()
        except (UnidentifiedImageError, OSError) as e:
            raise GameError("bad_png", e) from e
        if mode == "sheet":
            items = [it for it in sprite_set(r) if not group or it[0] == group]
            if not items:
                raise GameError("no_sprites")
            try:
                parts, bad = gfx.sheet_import(im, items, sheet_colours(g, pal, ega),
                                              3 if r["type"] in (4, 5) else None,
                                              lambda it: g.data(*(it[8] or (arc, idx))))
            except ValueError as e:
                raise GameError("png_size", e, "%dx%d" % gfx.sheet_layout(items)[:2]) from e
        else:
            if mode not in ("planar", "plane2"):
                raise GameError("bad_mode", mode)
            old = gfx.decode(g.data(arc, idx), mode, width, offset, height)
            rows, w = old.shape
            try:
                im = gfx.unzoom(im, w, rows)
            except ValueError as e:
                raise GameError("png_size", e, "%dx%d" % (w, rows)) from e
            colours = view_colours(g, mode, pal, ega)
            px, bad = gfx.to_indices(im, colours, 4 if mode == "plane2" else 16, old=old)
            parts = [((None,) * 8 + (None,), offset, gfx.encode(px, mode))]
        new = {}
        for it, off, data in parts:
            key = it[8] or (arc, idx)
            buf = new.setdefault(key, bytearray(g.data(*key)))
            buf[off:off + len(data)] = data
        sizes = edit_mod({k: bytes(v) for k, v in new.items()})
        return {"inexact": bad, "packed": {"%d/%d" % k: v for k, v in sizes.items()}}

    @app.get("/")
    def index():
        """index.html with ?v=<newest change of the UI files> on its scripts and styles, so a browser that kept
        an older copy of them (or of the page) takes the new ones."""
        stamp = 0
        for base, _dirs, files in os.walk(STATIC):
            for f in files:
                stamp = max(stamp, int(os.path.getmtime(os.path.join(base, f))))
        html = open(os.path.join(STATIC, "index.html"), encoding="utf-8").read()
        html = re.sub(r'((?:src|href)="(?:js|css)/[^"?]+)"', r'\1?v=%d"' % stamp, html)
        return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})

    app.mount("/", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def no_stale_ui(request: Request, call_next):
        """The UI files change with the editor: the browser must ask again each time (an old index.html
        with a new script breaks the page), the ETag keeps that cheap."""
        resp = await call_next(request)
        if not request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp
    return app
