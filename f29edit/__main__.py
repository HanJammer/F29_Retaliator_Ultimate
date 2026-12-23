# -----------------------------------------------------------------------
# F-29 Retaliator Ultimate, Han Jammer, Rusty Bits 2026
# -----------------------------------------------------------------------
"""`python -m f29edit [--game DIR] [--browser] [--no-open] [--port N]`

The server (uvicorn) runs in a thread; a pywebview window opens on top of
it, or the default web browser with --browser. The last game directory is
remembered in ~/.f29edit/settings.json.
"""
import argparse
import os
import socket
import sys
import threading
import time

import uvicorn

from f29edit.server import create_app

# pythonw has no console: sys.stdout and sys.stderr are None there
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

SETTINGS = os.path.join(os.path.expanduser("~"), ".f29edit", "settings.json")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class JsApi:
    """Available in the window as window.pywebview.api.*"""

    def __init__(self):
        self._window = None

    def pick_folder(self, start=""):
        import webview
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start or "")
        return res[0] if res else None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m f29edit", description="F-29 Editor - resource browser "
                                 "for F29 Retaliator (DOS)")
    ap.add_argument("--game", help="game directory (X.EXE, RETAL.00, RETAL.01); only read")
    ap.add_argument("--browser", action="store_true", help="open in the web browser instead of a window")
    ap.add_argument("--no-open", action="store_true", help="server only")
    ap.add_argument("--port", type=int, default=0, help="server port (default: a free one)")
    args = ap.parse_args(argv)

    app = create_app(args.game, SETTINGS)
    port = args.port or _free_port()
    url = "http://127.0.0.1:%d/" % port
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(200):
        if server.started or not th.is_alive():
            break
        time.sleep(0.05)
    if not server.started:
        print("server did not start (port %d in use?)" % port, file=sys.stderr)
        return 1
    print("F-29 Editor: %s" % url, flush=True)
    def in_browser(open_it=True):
        if open_it:
            import webbrowser
            webbrowser.open(url)
        while th.is_alive():
            th.join(0.5)

    try:
        if args.browser or args.no_open:
            in_browser(not args.no_open)
        else:
            try:
                import webview
                api = JsApi()
                webview.settings["ALLOW_DOWNLOADS"] = True      # "Save PNG/.bin" in the window
                api._window = webview.create_window("F-29 Editor", url, width=1280, height=860, js_api=api,
                                                   min_size=(960, 600), background_color="#0b0f14")
                webview.start()
            except Exception as e:      # no pywebview / WebView2 - fall back to the browser
                print("no app window (%s), opening the browser" % e, file=sys.stderr, flush=True)
                in_browser()
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        th.join(5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
