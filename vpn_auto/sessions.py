"""After the VPN connects: open a Windows session for every enabled local account.

Each account is signed in through a loopback RDP connection (mstsc -> 127.0.0.2) with the
shared password from the config, and its mstsc window is kept open so the session stays Active.
The loopback login needs the RDP listener on, so while sessions are being created a Windows
Firewall rule blocks RDP (TCP+UDP 3389) from every address except loopback; removing the rule
is the moment Remote Desktop opens to the outside again.

Requires the app to run as Administrator (firewall + registry) and a Windows edition that allows
several concurrent RDP sessions. A refused password is never retried for the same account until
the shared password changes, so reconnect cycles cannot lock the accounts.
"""
import logging
import os
import socket
import subprocess
import tempfile
import time

from . import rdp

log = logging.getLogger(__name__)
NO_WINDOW = 0x08000000

LOOPBACK = "127.0.0.2"  # 127.0.0.1/localhost is refused by mstsc as "this computer"
RDP_PORT = 3389
BUILTIN_ACCOUNTS = {"administrator", "guest", "defaultaccount", "wdagutilityaccount"}

FIREWALL_RULE = "VpnAuto-BlockExternalRDP"
# Every source address except loopback (127.0.0.0/8 and ::1), so only the local mstsc gets in.
NON_LOOPBACK = ("0.0.0.0-126.255.255.255,128.0.0.0-255.255.255.255,"
                "::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff")


def _run(args, timeout=30.0):
    result = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    out = (result.stdout or b"") + (result.stderr or b"")
    return result.returncode, out.decode("oem", "replace")


# --- accounts ------------------------------------------------------------------

def _net_user_enum():
    """[(name, flags)] of the normal local accounts (NetUserEnum level 1)."""
    import win32net
    import win32netcon

    users, resume = [], 0
    while True:
        data, _, resume = win32net.NetUserEnum(None, 1, win32netcon.FILTER_NORMAL_ACCOUNT, resume)
        users += [(u["name"], u["flags"]) for u in data]
        if not resume:
            return users


UF_ACCOUNTDISABLE = 0x0002
UF_LOCKOUT = 0x0010


def local_accounts(skip=(), enum=_net_user_enum):
    """Enabled, unlocked local accounts, minus built-ins and the names in `skip` (case-insensitive)."""
    skip = {name.lower() for name in skip} | BUILTIN_ACCOUNTS
    try:
        users = enum()
    except Exception as exc:
        log.warning("Không liệt kê được tài khoản trên máy: %s", exc)
        return []
    return [name for name, flags in users
            if not flags & (UF_ACCOUNTDISABLE | UF_LOCKOUT) and name.lower() not in skip]


# --- firewall: RDP for loopback only -------------------------------------------

def block_external(run=_run):
    """Add the block rule (TCP and UDP 3389, non-loopback sources). True if both were added."""
    ok = True
    for proto in ("TCP", "UDP"):
        try:
            code, msg = run(["netsh", "advfirewall", "firewall", "add", "rule", f"name={FIREWALL_RULE}",
                             "dir=in", "action=block", f"protocol={proto}", "localport=3389",
                             f"remoteip={NON_LOOPBACK}"])
        except (OSError, subprocess.TimeoutExpired) as exc:
            code, msg = -1, str(exc)
        if code != 0:
            ok = False
            log.warning("Không thêm được rule firewall chặn RDP %s (cần quyền Administrator?): %s",
                        proto, msg.strip())
    if ok:
        log.info("Đã chặn RDP từ bên ngoài bằng firewall trong lúc tạo phiên")
    return ok


def unblock_external(run=_run, quiet=False):
    """Delete every rule named FIREWALL_RULE. `quiet`: no warning when there was none (startup cleanup)."""
    try:
        code, msg = run(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={FIREWALL_RULE}"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        code, msg = -1, str(exc)
    if code == 0:
        log.info("Đã gỡ rule firewall chặn RDP")
        return True
    if not quiet:
        log.warning("Không gỡ được rule firewall %s: %s", FIREWALL_RULE, msg.strip())
    return False


# --- RDP listener ----------------------------------------------------------------

def listener_up(port=RDP_PORT, timeout=1.0):
    """True when the RDP listener accepts a TCP connection on loopback."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_listener(stop, timeout=60.0, poll=1.0, up=listener_up, clock=time.monotonic):
    """Seconds until the RDP listener accepts connections, or None (timeout or stop).

    Turning RDP on in the registry does not open the port at once; a loopback login sent
    before the listener is up fails within a second (observed on the test machine).
    """
    start = clock()
    while True:
        if up():
            return clock() - start
        if clock() - start >= timeout or stop.wait(poll):
            return None


# --- loopback login --------------------------------------------------------------

def build_rdp_file(username, password, host=LOOPBACK):
    """Temp .rdp for a loopback login: windowed, no device redirection (the token stays local)."""
    account = f"{os.environ.get('COMPUTERNAME', '.')}\\{username}"
    lines = [
        f"full address:s:{host}",
        f"username:s:{account}",
        f"password 51:b:{rdp._password_blob(password)}",
        "prompt for credentials:i:0",
        "authentication level:i:0",
        "screen mode id:i:1",
        "desktopwidth:i:1024",
        "desktopheight:i:768",
        "autoreconnection enabled:i:0",  # never grab the session back from a real RDP user
        "redirectclipboard:i:0",
        "redirectprinters:i:0",
        "redirectsmartcards:i:0",
        "redirectcomports:i:0",
        "audiomode:i:2",
    ]
    fd, path = tempfile.mkstemp(suffix=".rdp", prefix="vpnauto_session_")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def _wait_desktop(proc, stop, timeout, poll=0.5):
    """'connected' | 'wrong-cred' | 'failed' | 'timeout' | 'stopped' for one mstsc launch."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if stop.is_set():
            return "stopped"
        try:
            rdp.accept_security_warning(proc.pid, enable_resources=False)
            if rdp.desktop_shown(proc.pid):
                return "connected"
            if rdp.credential_prompt_present():
                return "wrong-cred"
            if rdp.error_dialog(proc.pid):
                log.info("mstsc hiện hộp lỗi kết nối")
                return "failed"
        except rdp._WIN_ERRORS:
            pass  # a window vanished mid-check
        if proc.poll() is not None:
            log.info("mstsc tự thoát (mã %s)", proc.returncode)
            return "failed"
        stop.wait(poll)
    return "connected" if rdp.desktop_shown(proc.pid) else "timeout"


def login(username, password, stop, timeout):
    """One loopback attempt: (result, proc). The window is killed unless result is 'connected'."""
    path = build_rdp_file(username, password)
    proc = None
    try:
        proc = subprocess.Popen(["mstsc.exe", path])
        result = _wait_desktop(proc, stop, timeout)
    except BaseException:
        rdp.kill(proc)
        raise
    finally:
        rdp._safe_remove(path)
    if result != "connected":
        rdp.kill(proc)
    return result, proc


class SessionMaker:
    """Signs accounts in one after another and keeps their mstsc windows open."""

    def __init__(self, login=login, attempts=3, timeout=120.0, retry_delay=5.0, gap=2.0):
        self._login = login
        self.attempts = attempts
        self.timeout = timeout
        self.retry_delay = retry_delay
        self.gap = gap
        self.windows = {}       # username -> mstsc Popen kept open
        self._rejected = set()  # accounts that refused the shared password
        self._password = None

    def create_all(self, names, password, stop):
        """Open a session for each name. Returns (created, failed) name lists."""
        if password != self._password:  # new shared password: refused accounts get one more try
            self._password = password
            self._rejected.clear()
        todo = [n for n in names if n.lower() not in self._rejected]
        for name in sorted(set(names) - set(todo)):
            log.warning("Bỏ qua %s: lần trước đã từ chối mật khẩu chung", name)
        if not todo:
            log.info("Không có tài khoản nào cần tạo phiên")
            return [], []
        log.info("Tạo phiên cho %d tài khoản: %s", len(todo), ", ".join(todo))
        created, failed = [], []
        for i, name in enumerate(todo):
            if i and stop.wait(self.gap):
                break
            if self._open(name, password, stop):
                created.append(name)
            elif not stop.is_set():
                failed.append(name)
            if stop.is_set():
                break
        log.info("Đã tạo phiên %d/%d tài khoản%s", len(created), len(todo),
                 f"; lỗi: {', '.join(failed)}" if failed else "")
        return created, failed

    def _open(self, name, password, stop):
        for attempt in range(1, self.attempts + 1):
            if stop.is_set():
                return False
            result, proc = self._login(name, password, stop, self.timeout)
            if result == "connected":
                self.windows[name] = proc
                log.info("Đã tạo phiên cho %s (lần %d)", name, attempt)
                return True
            if result == "wrong-cred":
                self._rejected.add(name.lower())
                log.warning("%s từ chối mật khẩu chung - bỏ qua, không thử lại để tránh khóa tài khoản", name)
                return False
            if result == "stopped":
                return False
            log.warning("Tạo phiên %s lần %d chưa được (%s)", name, attempt, result)
            if attempt < self.attempts and stop.wait(self.retry_delay):
                return False
        return False

    def close_all(self):
        """Close the loopback windows opened earlier (their sessions are about to be logged off)."""
        for proc in self.windows.values():
            rdp.kill(proc)
        self.windows.clear()
