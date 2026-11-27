"""Before each connect attempt: log off other Windows sessions, then turn Remote Desktop off.
After the VPN connects: create a session for every local account, then turn RDP back on.

Replaces the old logout_all.bat: every session listed by `quser` is logged off
except Administrator and the account running the tool. Every step needs the app
to run as Administrator; failures are logged but never stop the connect.
"""
import logging
import os
import subprocess
import threading

from . import sessions

log = logging.getLogger(__name__)
NO_WINDOW = 0x08000000


def _run(args, timeout=30.0):
    """(returncode, output) of a console tool, without flashing a window."""
    result = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    out = (result.stdout or b"") + (result.stderr or b"")
    return result.returncode, out.decode("oem", "replace")


def parse_sessions(output):
    """[(username, session id)] from `quser` output; the header line is skipped."""
    sessions = []
    for line in output.splitlines()[1:]:
        tokens = line.replace(">", " ").split()
        if len(tokens) < 3:
            continue
        # SESSIONNAME is empty for disconnected sessions, so the ID is token 2 or 3.
        sid = tokens[1] if tokens[1].isdigit() else tokens[2]
        if sid.isdigit():
            sessions.append((tokens[0], int(sid)))
    return sessions


def default_keep():
    return {"administrator", os.environ.get("USERNAME", "").lower()} - {""}


def logoff_others(keep=None, run=_run):
    """Log off every session whose user is not in `keep` (case-insensitive). Returns the count."""
    keep = {name.lower() for name in (keep or default_keep())}
    try:
        _, out = run(["quser"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("Không đọc được danh sách phiên (quser): %s", exc)
        return 0
    count = 0
    for user, sid in parse_sessions(out):
        if user.lower() in keep:
            continue
        try:
            code, msg = run(["logoff", str(sid)])
        except (OSError, subprocess.TimeoutExpired) as exc:
            code, msg = -1, str(exc)
        if code == 0:
            count += 1
            log.info("Đã đăng xuất phiên %s (ID=%d)", user, sid)
        else:
            log.warning("Không đăng xuất được %s (ID=%d, cần quyền Administrator?): %s", user, sid, msg.strip())
    return count


# --- Remote Desktop off while connecting -----------------------------------
# Flow of one connect attempt:
#   log off other sessions -> RDP off -> VPN connects -> a session for every local
#   account (loopback RDP, external RDP blocked by firewall) -> RDP on.
# Writing HKLM / firewall needs the app to run as Administrator; failures are logged only.

RDP_KEY = r"SYSTEM\CurrentControlSet\Control\Terminal Server"
RDP_VALUE = "fDenyTSConnections"
RESTORE_STATES = ("connected", "paused", "locked")


def _read_deny():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RDP_KEY) as key:
        return int(winreg.QueryValueEx(key, RDP_VALUE)[0])


def _write_deny(deny):
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RDP_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, RDP_VALUE, 0, winreg.REG_DWORD, 1 if deny else 0)


def current_users(run=_run):
    """Lower-case names of the users that have a Windows session now."""
    try:
        _, out = run(["quser"])
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {user.lower() for user, _ in parse_sessions(out)}


class RdpGuard:
    """Turns RDP off for a connect attempt and back on afterwards, only if it was on before.

    When armed with the shared account password, "connected" first creates the account
    sessions in a background thread and only then turns RDP back on.
    """

    def __init__(self, read=_read_deny, write=_write_deny, maker=None, accounts=sessions.local_accounts,
                 fw_block=sessions.block_external, fw_unblock=sessions.unblock_external, users=current_users):
        self._read = read
        self._write = write
        self.maker = maker or sessions.SessionMaker()
        self._accounts = accounts
        self._fw_block = fw_block
        self._fw_unblock = fw_unblock
        self._users = users
        self.blocked = False
        self._pending = ""   # shared password: create sessions once the VPN is connected
        self._stop = threading.Event()
        self._worker = None
        self._warned_no_password = False

    def block(self):
        if self.blocked:
            return
        try:
            if self._read():
                return  # already off: not ours to turn back on
            self._write(True)
        except OSError as exc:
            log.warning("Không tắt được Remote Desktop (cần quyền Administrator?): %s", exc)
            return
        self.blocked = True
        log.info("Đã tắt Remote Desktop trong lúc kết nối VPN")

    def restore(self):
        if not self.blocked:
            return
        try:
            self._write(False)
        except OSError as exc:
            log.warning("Không bật lại được Remote Desktop: %s", exc)
            return
        self.blocked = False
        log.info("Đã bật lại Remote Desktop")

    # --- sessions after connect ---------------------------------------------

    def arm(self, create, password):
        """Called before each connect: create the account sessions after this attempt or not."""
        self._pending = password if create else ""
        if create and not password and not self._warned_no_password:
            self._warned_no_password = True
            log.warning("Chưa có mật khẩu chung tài khoản máy (session_password): bỏ qua bước tạo phiên")

    def busy(self):
        return self._worker is not None and self._worker.is_alive()

    def cancel(self, timeout=15.0):
        """Stop a session job still running (a new connect attempt is starting) and wait for it."""
        if self.busy():
            log.info("Dừng bước tạo phiên đang chạy")
            self._stop.set()
            self._worker.join(timeout)
            if self._worker.is_alive():
                log.warning("Bước tạo phiên chưa dừng sau %.0fs", timeout)
        self._worker = None

    def prepare(self):
        """Before logging the sessions off: no job running, loopback windows closed."""
        self.cancel()
        self.maker.close_all()

    def follow(self, state):
        """Called with each watchdog state: once the attempt is over, sessions (if armed) then RDP on."""
        if self.busy():
            return  # the job turns RDP back on when it is done
        if state == "connected" and self._pending:
            password, self._pending = self._pending, ""
            self._stop = threading.Event()
            self._worker = threading.Thread(target=self._create_sessions, args=(password, self._stop),
                                            name="sessions", daemon=True)
            self._worker.start()
        elif state in RESTORE_STATES:
            self._pending = ""
            self.restore()

    def _create_sessions(self, password, stop):
        """Firewall block -> RDP listener on -> sessions -> (RDP back off if it was off before the
        tool or the job was cancelled) -> firewall unblock -> RDP counts as restored."""
        temp_on = False
        self._fw_block()
        try:
            try:
                if self._read():
                    self._write(False)
                    temp_on = True
            except OSError as exc:
                log.warning("Không bật được Remote Desktop để tạo phiên: %s", exc)
            skip = default_keep() | self._users()
            self.maker.create_all(self._accounts(skip), password, stop)
        except Exception:
            log.exception("Lỗi khi tạo phiên cho các tài khoản")
        finally:
            if temp_on and (stop.is_set() or not self.blocked):
                try:
                    self._write(True)
                except OSError as exc:
                    log.warning("Không tắt lại được Remote Desktop: %s", exc)
            self._fw_unblock()
        if not stop.is_set() and self.blocked:
            self.blocked = False
            log.info("Đã bật lại Remote Desktop")

    def shutdown(self):
        """App exit: stop the job, drop the firewall rule, never leave RDP off. Windows stay open."""
        self.cancel()
        self._fw_unblock(quiet=True)
        self.restore()


rdp_guard = RdpGuard()


def before_connect(cfg):
    """Close our loopback windows, log off other sessions, RDP off, arm the session step."""
    rdp_guard.prepare()
    if cfg.logoff_others:
        logoff_others()
    if cfg.block_rdp:
        rdp_guard.block()
    rdp_guard.arm(cfg.create_sessions, cfg.session_password)
