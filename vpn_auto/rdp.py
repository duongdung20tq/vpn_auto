"""Retry an RDP (mstsc) connection to a host until the remote desktop actually appears.

The host often drops the first handshakes (packet loss) even when ping works, so Connect has to
be pressed many times. This engine just opens mstsc and waits for the real session window; on
failure (error dialog, mstsc closing itself, or a timeout) it closes mstsc and retries - no TCP
pre-check, since that would get stuck "waiting" on a host that only answers every few tries.

Password auto-fill: when a password is given, the engine writes a temporary .rdp file with the
password encrypted by Windows DPAPI (the standard "password 51:b:" field) and every resource
redirection requested (clipboard, drives, printers, smart cards, COM ports, audio, POS devices).
Windows still shows a one-time "security warning" per launch with its own on/off toggle for each
resource (they default to OFF regardless of the .rdp file), so the engine ticks every toggle on
before clicking Connect. The temp .rdp file is deleted right after launch.
A plain `cmdkey` credential is NOT enough here because the target forces a credential prompt.
"connected" means the remote desktop window is shown, not merely that TCP 3389 is established.
Only mstsc instances this engine launched are ever closed.
"""
import binascii
import logging
import os
import re
import socket
import subprocess
import tempfile
import threading
import time

log = logging.getLogger(__name__)
NO_WINDOW = 0x08000000
BM_CLICK = 0x00F5
RDP_PORT = 3389

BM_GETCHECK = 0x00F0
BS_TYPE_MASK = 0x0F
BS_AUTOCHECKBOX = 0x03

try:
    import pywintypes
    import win32con
    import win32crypt
    import win32gui
    import win32process
    _HAVE_WIN32 = True
    # A window can close between being listed and being inspected (error 1400 "Invalid window
    # handle"); with several mstsc windows opening and closing that happens all the time.
    _WIN_ERRORS = (pywintypes.error,)
except ImportError:
    _HAVE_WIN32 = False
    _WIN_ERRORS = ()


# --- network -----------------------------------------------------------------

def split_host_port(target, default=RDP_PORT):
    """'10.0.0.5' -> ('10.0.0.5', 3389); '10.0.0.5:3390' -> ('10.0.0.5', 3390)."""
    target = target.strip()
    if ":" in target and target.rsplit(":", 1)[1].isdigit():
        host, port = target.rsplit(":", 1)
        return host, int(port)
    return target, default


def reachable(ip, port=RDP_PORT, timeout=2.0):
    host, port = split_host_port(ip, port)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def established(ip, port=RDP_PORT):
    host, port = split_host_port(ip, port)
    out = subprocess.run(["netstat", "-n"], capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    return bool(re.search(rf"\b{re.escape(host)}:{port}\b\s+ESTABLISHED", out))


# --- credentials / .rdp file -------------------------------------------------

def _password_blob(password):
    data = win32crypt.CryptProtectData(password.encode("utf-16-le"), "psw", None, None, None, 0)
    return binascii.hexlify(data).decode().upper()


def build_rdp_file(ip, username, password):
    """Write a temp .rdp that logs in with the given password and redirects nothing."""
    lines = [
        f"full address:s:{ip}",
        f"username:s:{username}",
        f"password 51:b:{_password_blob(password)}",
        "prompt for credentials:i:0",
        "authentication level:i:0",
        "redirectclipboard:i:1",     # copy/paste giữa máy ngoài và máy trong
        "redirectprinters:i:1",      # dùng máy in của máy ngoài
        "redirectsmartcards:i:1",    # dùng smart card / token của máy ngoài
        "redirectcomports:i:1",      # cổng COM của máy ngoài
        "devicestoredirect:s:*",     # mọi thiết bị cắm thêm (USB...) của máy ngoài
        "drivestoredirect:s:*",      # mọi ổ đĩa của máy ngoài
        "redirectposdevices:i:1",    # máy quét mã vạch / thiết bị POS
        "audiomode:i:0",             # phát âm thanh của máy trong ra loa máy ngoài
        "audiocapturemode:i:1",      # dùng micro của máy ngoài trong phiên remote
    ]
    fd, path = tempfile.mkstemp(suffix=".rdp", prefix="rdpauto_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def clear_credential(ip):
    """Remove any stale cmdkey credential for this host (cleanup only)."""
    subprocess.run(["cmdkey", f"/delete:TERMSRV/{ip}"], capture_output=True, creationflags=NO_WINDOW)


# --- mstsc -------------------------------------------------------------------

def launch(ip, username="", password=""):
    """Start mstsc. Returns (proc, rdp_path); rdp_path is a temp file to delete, or None."""
    if password and username:
        path = build_rdp_file(ip, username, password)
        return subprocess.Popen(["mstsc.exe", path]), path
    return subprocess.Popen(["mstsc.exe", f"/v:{ip}"]), None


def kill(proc):
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)


def _tops(pid=None):
    out = []

    def cb(h, _):
        try:
            if win32gui.IsWindowVisible(h) and (pid is None or win32process.GetWindowThreadProcessId(h)[1] == pid):
                out.append(h)
        except _WIN_ERRORS:
            pass  # closed while being listed
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except _WIN_ERRORS:
        pass
    return out


def _children(h):
    kids = []
    try:
        win32gui.EnumChildWindows(h, lambda c, a: a.append(c) or True, kids)
    except _WIN_ERRORS:
        pass  # the dialog closed
    return kids


def _class(h):
    """Window class name, or "" if the window is already gone."""
    try:
        return win32gui.GetClassName(h)
    except _WIN_ERRORS:
        return ""


def _text(h):
    """Window text, or "" if the window is already gone."""
    try:
        return win32gui.GetWindowText(h)
    except _WIN_ERRORS:
        return ""


def _enable_resource_toggles(dialog):
    """Tick on every resource-permission toggle (Clipboard, Drives, Printers, ...).

    The dialog shows one BS_AUTOCHECKBOX per resource (Clipboard, Drives, Printers, Smart cards,
    Ports, Microphones, PnP devices, POS devices...); they default to OFF no matter what the .rdp
    file's redirect*:i:1 asked for, so the user has to approve each one here. Connect/Cancel are
    plain push buttons (a different BS_ type), so filtering by button style finds only the toggles
    without depending on their control IDs, which differ by Windows build.
    """
    for c in _children(dialog):
        try:
            if win32gui.GetClassName(c) != "Button":
                continue
            style = win32gui.GetWindowLong(c, win32con.GWL_STYLE)
            if style & BS_TYPE_MASK != BS_AUTOCHECKBOX:
                continue
            if win32gui.SendMessage(c, BM_GETCHECK, 0, 0) == 0:  # BST_UNCHECKED
                win32gui.SendMessage(c, BM_CLICK, 0, 0)
        except _WIN_ERRORS:
            continue  # the dialog is closing


def accept_security_warning(pid, enable_resources=True):
    """Approve every resource toggle (unless told not to), then click Connect on the unsigned-.rdp
    'security warning'."""
    if not _HAVE_WIN32:
        return
    for h in _tops(pid):
        if _class(h) != "#32770" or "warning" not in _text(h).lower():
            continue
        try:
            if enable_resources:
                _enable_resource_toggles(h)
            btn = win32gui.GetDlgItem(h, 1)  # Connect
            if btn:
                win32gui.SendMessage(btn, BM_CLICK, 0, 0)
        except _WIN_ERRORS:
            continue  # the dialog closed meanwhile


_ERROR_TEXT = re.compile(r"can.?t connect|cannot connect|could not|unable|not be found|"
                         r"an internal error|not working|remote session was disconnected|"
                         r"không thể|lỗi|không tìm thấy", re.IGNORECASE)


def error_dialog(pid):
    """A mstsc 'can't connect' error message box (not the security warning) owned by this mstsc.

    Current Windows shows these errors as a TaskDialog ("See details" + OK): a #32770 whose text
    is drawn by a DirectUIHWND child, so no child window carries the message and the text check
    alone never fires (verified: only the OK button has readable text). The connecting/progress
    box and the security warning are plain dialogs without a DirectUIHWND, so its presence marks
    the error box. The text check stays for older builds that use classic Static controls.
    """
    if not _HAVE_WIN32:
        return False
    for h in _tops(pid):
        if _class(h) != "#32770" or "warning" in _text(h).lower():
            continue
        kids = _children(h)
        if any(_class(c) == "DirectUIHWND" for c in kids):
            return True
        if _ERROR_TEXT.search(" ".join(_text(c) for c in kids)):
            return True
    return False


def desktop_shown(pid):
    """True once the real remote session window (TscShellContainerClass) is displayed."""
    if not _HAVE_WIN32:
        return False
    for h in _tops(pid):
        if _class(h) != "TscShellContainerClass":
            continue
        try:
            left, top, right, bottom = win32gui.GetWindowRect(h)
        except _WIN_ERRORS:
            continue
        if right - left > 300 and bottom - top > 200:
            return True
    return False


def credential_prompt_present():
    """A Windows Security / credential prompt is up (password was rejected or not supplied)."""
    if not _HAVE_WIN32:
        return False
    for h in _tops():
        if "Credential" in _class(h) or _text(h) == "Windows Security":
            return True
    return False


class _Session:
    """One mstsc window of a connector: its own process, attempt count and outcome."""

    def __init__(self, index):
        self.index = index
        self.attempts = 0
        self.proc = None
        self.result = None  # 'connected' | 'ready' | 'wrong-cred' | 'stopped' | 'error'
        self.error = ""


class RdpConnector:
    """Retry an RDP connection in background threads until the desktop appears or stopped.

    With sessions > 1 (multi remote) it races that many mstsc windows to the same machine - one
    started every `stagger` seconds, each retrying on its own - to get through a lossy link
    faster. The first window to reach the desktop wins and every other window is closed at once.

    Every window uses the same account, and a window that finishes logging in after the winner
    takes the server session over (the winner's window is disconnected). So the others are killed
    immediately rather than when they next poll, and the winner is then watched for `settle_time`
    seconds: if it lost its session it is reconnected with that single window. Losing it again and
    again means someone else is using the account, so it gives up instead of fighting over it.

    The Windows Security prompt is not tied to one mstsc process, so a password prompt means the
    shared account was refused: all windows stop rather than keep retrying a bad password (which
    could lock the account). Multi remote needs a username + password so each window logs in alone.
    """

    STATES = ("idle", "connecting", "connected", "ready", "stopped", "error")
    MAX_RECONNECTS = 3

    def __init__(self, ip, username="", password="", *, sessions=1, stagger=5.0, probe_timeout=2.0,
                 probe_interval=3.0, connect_timeout=25.0, retry_delay=3.0, poll_interval=0.5,
                 settle_time=6.0, on_update=None):
        self.ip = ip.strip()
        self.username = username.strip()
        self.password = password
        self.sessions = max(1, int(sessions))
        self.stagger = stagger
        self.probe_timeout = probe_timeout
        self.probe_interval = probe_interval
        self.connect_timeout = connect_timeout
        self.retry_delay = retry_delay
        self.poll_interval = poll_interval
        self.settle_time = settle_time
        self.on_update = on_update or (lambda state, detail, attempt: None)
        self.state = "idle"
        self.attempts = 0  # attempt number of the latest update
        self._stop = threading.Event()  # halts every window still trying
        self._user_stopped = False
        self._lock = threading.Lock()
        self._win_lock = threading.Lock()
        self._gate_lock = threading.Lock()
        self._last_launch = 0.0
        self._thread = None
        self._slots = []  # one _Session per window started
        self._winner = None  # the session that reached the desktop first
        self._gave_up = ""  # why the winner could not keep its session, if it could not

    def _set(self, state, detail="", attempt=None):
        with self._lock:
            self.state = state
            if attempt is not None:
                self.attempts = attempt
            log.info("RDP %s: %s %s", self.ip, state, detail)
            self.on_update(state, detail, self.attempts)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._user_stopped = False
        self._thread = threading.Thread(target=self._run, name=f"rdp-{self.ip}", daemon=True)
        self._thread.start()

    def stop(self, close_session=False):
        self._user_stopped = True
        self._stop.set()
        if close_session:
            for s in list(self._slots):
                kill(s.proc)

    def _tag(self, s):
        """'Phiên 2/3: ' in multi remote, nothing for a single session (keeps the old log text)."""
        return f"Phiên {s.index}/{self.sessions}: " if self.sessions > 1 else ""

    def _start_worker(self, s):
        self._slots.append(s)
        t = threading.Thread(target=self._worker, args=(s,), name=f"rdp-{self.ip}-{s.index}", daemon=True)
        t.start()
        return t

    def _run(self):
        if not self.ip:
            self._set("error", "Chưa nhập IP")
            return
        if self.sessions > 1 and not (self.username and self.password):
            self._set("error", "Multi remote cần tài khoản và mật khẩu để tự đăng nhập từng phiên")
            return
        workers = []
        for index in range(1, self.sessions + 1):
            if index > 1 and self._stop.wait(self.stagger):
                break  # stopped (user, refused password or a window got in) before this one was due
            workers.append(self._start_worker(_Session(index)))
        for t in workers:
            t.join()
        if self._winner and self.sessions > 1:
            self._hold_winner()
        self._finish()

    def _worker(self, s):
        try:
            s.result = self._open_session(s)
        except Exception as exc:
            log.exception("RDP session %s failed", s.index)
            s.result, s.error = "error", str(exc)
        if s.result in ("wrong-cred", "error"):
            self._stop.set()  # same account in every window: retrying the others is pointless
            return
        if s.result != "connected":
            return
        with self._win_lock:
            won = self._winner is None
            if won:
                self._winner = s
                self._stop.set()
        if not won:  # got in at the same moment as the winner: keep only one session
            kill(s.proc)
            s.result = "stopped"
            return
        if self.sessions > 1:
            self._close_others(s)
            self._set("connecting", f"{self._tag(s)}đã vào desktop sau {s.attempts} lần - đã đóng các phiên "
                                    f"còn lại, đang kiểm tra phiên giữ vững...", s.attempts)

    def _close_others(self, keep):
        """Close every other window now instead of waiting for it to notice the stop: one that
        logs in after the winner would take the shared account's session away from the winner."""
        for other in list(self._slots):
            if other is not keep:
                kill(other.proc)

    def _hold_winner(self):
        """Check the winner keeps its session; if a late login took it over, reconnect it alone."""
        reconnects = 0
        while self._winner and not self._user_stopped:
            s = self._winner
            if self._kept(s):
                return
            kill(s.proc)  # closes the disconnect box too
            reconnects += 1
            if reconnects > self.MAX_RECONNECTS:
                self._winner = None
                self._gave_up = (f"Phiên liên tục bị ngắt sau khi vào - có thể có người khác đang dùng "
                                 f"tài khoản {self.username} trên {self.ip}")
                return
            self._set("connecting", f"{self._tag(s)}bị ngắt (phiên khác cùng tài khoản vừa chiếm) - "
                                    f"kết nối lại...", s.attempts)
            with self._win_lock:
                self._winner = None
            self._stop.clear()
            if self._user_stopped:  # stop() landed between the loop check and the clear
                self._stop.set()
            self._start_worker(_Session(s.index)).join()

    def _kept(self, s):
        """True if the window still holds its session after settle_time: still running and not
        showing a disconnect/error box. The desktop size is not checked - minimizing is fine."""
        deadline = time.time() + self.settle_time
        while time.time() < deadline:
            if self._user_stopped:
                return True
            if s.proc.poll() is not None or error_dialog(s.proc.pid):
                return False
            time.sleep(self.poll_interval)
        return True

    def _finish(self):
        results = [s.result for s in self._slots]
        bad = next((s for s in self._slots if s.result in ("wrong-cred", "error")), None)
        if self._winner:
            s = self._winner
            if self.sessions > 1:
                self._set("connected", f"{self._tag(s)}đã vào desktop {self.ip} sau {s.attempts} lần - "
                                       f"đã đóng các phiên còn lại", s.attempts)
            else:
                self._set("connected", f"Đã vào desktop {self.ip} sau {s.attempts} lần", s.attempts)
        elif self._gave_up:
            self._set("error", self._gave_up)
        elif bad and bad.result == "wrong-cred":
            self._set("error", f"{self._tag(bad)}Bị hỏi lại mật khẩu - kiểm tra tài khoản/mật khẩu")
        elif bad:
            self._set("error", bad.error)
        elif results == ["ready"]:
            s = self._slots[0]
            self._set("ready", f"Đã hiện ô nhập mật khẩu sau {s.attempts} lần - mời bạn nhập", s.attempts)
        else:
            self._set("stopped", "Đã dừng")

    def _open_session(self, s):
        """Retry one mstsc window until it ends in 'connected', 'ready', 'wrong-cred' or 'stopped'.

        No TCP pre-gate: a lossy host (packet loss on 3389) drops quick probes even though
        mstsc connects after a few tries. So we just launch mstsc and retry, like pressing
        Connect repeatedly, until the desktop (or, without a password, the login prompt) shows.
        """
        while not self._stop.is_set():
            if self.sessions > 1 and not self._launch_gate():
                break  # stopped while waiting for its turn
            s.attempts += 1
            self._set("connecting", f"{self._tag(s)}Đang kết nối RDP (lần {s.attempts})...", s.attempts)
            s.proc, rdp_path = launch(self.ip, self.username, self.password)
            try:
                result = self._wait_connected(s.proc)
            except BaseException:
                kill(s.proc)  # never leave a window behind: it could still log in later on its own
                raise
            finally:
                _safe_remove(rdp_path)
            if result in ("connected", "ready"):
                return result
            kill(s.proc)
            if result == "wrong-cred":
                return result
            s.proc = None
            if self._stop.is_set():
                break
            self._set("connecting", f"{self._tag(s)}Lần {s.attempts} chưa được, thử lại...", s.attempts)
            self._stop.wait(self.retry_delay)
        return "stopped"

    def _launch_gate(self):
        """Keep any two window launches - retries included - at least `stagger` seconds apart.

        A network drop fails every window at the same moment, and with the same retry delay they
        would all relaunch in lockstep (seen in a field log: both windows failing and relaunching in
        the same second), which wastes the parallel tries and makes two logins land together.
        Each caller books the next free slot on arrival (first come, first served), so a window
        that just started is not starved by windows that keep failing fast and asking again.
        Returns False if stopped while waiting.
        """
        with self._gate_lock:
            slot = max(time.time(), self._last_launch + self.stagger)
            self._last_launch = slot
        wait = slot - time.time()
        return not (wait > 0 and self._stop.wait(wait))

    def _wait_connected(self, proc):
        """One mstsc launch: 'connected' (desktop), 'ready' (login prompt, no password), 'wrong-cred',
        'failed' (error/closed), or 'timeout'."""
        deadline = time.time() + self.connect_timeout
        while time.time() < deadline and not self._stop.is_set():
            try:
                accept_security_warning(proc.pid)
                if desktop_shown(proc.pid):
                    return "connected"
                if credential_prompt_present():
                    return "wrong-cred" if self.password else "ready"
                if error_dialog(proc.pid):
                    return "failed"
            except _WIN_ERRORS:
                pass  # a window vanished mid-check: just look again on the next round
            if proc.poll() is not None:
                return "failed"
            self._stop.wait(self.poll_interval)  # wakes at once when another window gets in
        return "connected" if desktop_shown(proc.pid) else "timeout"


def _safe_remove(path):
    if path:
        try:
            os.remove(path)
        except OSError:
            pass
