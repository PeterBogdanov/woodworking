"""Start boardcam from an installed package.

  boardcam [--port N] [--no-browser]   start the server and open the browser
  boardcam doctor | generate | ...     any command of `python3 -m boardcam`

User data goes to ~/boardcam-data. BOARDCAM_DATA_DIR changes the place, BOARDCAM_OPENSCAD selects another OpenSCAD.
"""

import argparse
import http.client
import os
import socket
import sys
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "app")
OPENSCAD = os.path.join(HERE, "openscad", "openscad.com" if os.name == "nt" else "AppRun")
PORT = 8080
PORTS_TO_TRY = 20


def set_defaults(environ):
    environ.setdefault("BOARDCAM_DATA_DIR", os.path.join("~", "boardcam-data"))
    environ.setdefault("BOARDCAM_OPENSCAD", OPENSCAD)


def who_listens(port):
    """-> None (the port is free), "boardcam" or "other"."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    except OSError:
        return None
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/api/locales")
        server = conn.getresponse().getheader("Server") or ""
    except (OSError, http.client.HTTPException):
        return "other"
    finally:
        conn.close()
    return "boardcam" if server.startswith("boardcam/") else "other"


def choose_port(first, listener=who_listens):
    """-> (port, True if boardcam already runs there). Ports taken by other programs are skipped."""
    for port in range(first, first + PORTS_TO_TRY):
        who = listener(port)
        if who != "other":
            return port, who == "boardcam"
    raise SystemExit("boardcam: ports %d-%d are taken by other programs, use --port" % (first, port))


def open_browser(url):
    # without a display webbrowser would start a text browser in this terminal
    if os.name == "nt" or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        webbrowser.open(url)


def open_browser_when_ready(port, url):
    for _ in range(100):
        if who_listens(port):
            return open_browser(url)
        time.sleep(0.2)


def main(argv):
    sys.dont_write_bytecode = True      # nothing is written to the installation directory
    sys.path.insert(0, APP)
    set_defaults(os.environ)
    if argv and not argv[0].startswith("-"):
        from boardcam.__main__ import main as command
        return command(["--root", APP] + argv)
    ap = argparse.ArgumentParser(prog="boardcam", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=PORT, help="first port to try (default %d)" % PORT)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)
    port, running = choose_port(args.port)
    url = "http://127.0.0.1:%d/" % port
    if running:
        print("boardcam is already running: " + url)
        if not args.no_browser:
            open_browser(url)
        return 0
    if not args.no_browser:
        threading.Thread(target=open_browser_when_ready, args=(port, url), daemon=True).start()
    from boardcam.server import serve
    return serve(APP, port)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
