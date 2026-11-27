"""'Thắp hương' page: a small offline HTML altar to pass the time while RDP Auto keeps retrying.

The page is written to the app data folder and opened in the default browser. Everything is
inline (no fonts, scripts or images from the network) so it works on machines without internet.
While it is open, RDP Auto keeps a tiny status script next to it that the page polls, so it can
show the live connection state and celebrate once the remote desktop is reached.
"""
import html
import json
import os
import time
import webbrowser

from .config import app_dir
from .incense_page import PAGE

FILE_NAME = "thap_huong.html"
STATUS_FILE = "thap_huong_status.js"


def render(ip=""):
    return PAGE.replace("__IP__", html.escape(ip.strip() or "máy cần kết nối"))


def open_page(ip=""):
    """Write the page for this IP and open it in the default browser. Returns the file path."""
    path = app_dir() / FILE_NAME
    path.write_text(render(ip), encoding="utf-8")
    webbrowser.open(path.as_uri())
    return path


def write_status(state, detail="", ip=""):
    """Publish RDP Auto's state for the open page (it loads this file as a script every ~1.5s).

    Written to a temp file and swapped in, so the page never reads a half-written script.
    """
    data = {"state": state, "detail": detail, "ip": ip, "time": time.strftime("%H:%M:%S")}
    path = app_dir() / STATUS_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"window.rdpStatus && window.rdpStatus({json.dumps(data)});\n", encoding="utf-8")
    os.replace(tmp, path)
    return path
