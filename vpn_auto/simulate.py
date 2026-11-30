"""Test the steps around a VPN connect on a machine without VPN or token.

Default mode leaves Remote Desktop alone (registry and firewall untouched) and runs the real
logoff and the real loopback session logins, so session creation can be tested on its own.
--toggle-rdp also runs the real RDP off/on + firewall steps.

A fake VPN engine stands in for vpncli; everything else is the production code: the Cisco
watchdog loop and prehook (log off other sessions -> RDP off -> VPN "connects" -> a session for
every local account -> RDP on). The VPN connects a few seconds after each attempt, and keys
make it drop, pause or resume, so every RDP transition can be watched on the real machine.

--dry-run keeps registry, firewall, sessions and mstsc untouched: it reads the real state
(RDP value, quser, local accounts) and logs what would be done instead.
"""
import argparse
import getpass
import logging
import logging.handlers
import os
import socket
import subprocess
import sys
import time

from . import config as config_mod
from . import prehook, sessions
from .cisco import ConnectResult, State
from .cisco_watchdog import CiscoWatchdog

log = logging.getLogger("simulate")
POLICY_KEY = r"SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services"
PORT_KEY = r"SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp"
KEYS_HELP = "Phím: d = VPN rớt | p = Ngắt kết nối (tạm dừng) | r = Kết nối lại | s = trạng thái RDP | q = thoát"


class FakeVpn:
    """Cisco engine stand-in: start_connect() succeeds `connect_seconds` later (the first
    `fail_first` attempts fail); drop() is the tunnel going down."""

    def __init__(self, connect_seconds=10.0, fail_first=0, clock=time.monotonic):
        self.connect_seconds = connect_seconds
        self.fail_left = fail_first
        self.clock = clock
        self.phase = "idle"
        self._state = State.DISCONNECTED
        self._until = None
        self._result = None

    def update(self, server, group, username, password):
        pass

    def token_present(self):
        return True

    def token_errors(self):
        return []

    def find_pin_dialog(self):
        return 0

    def fill_pin(self, dialog, pin):
        return True

    def launch_ui(self, minimized=True):
        log.info("[giả lập] không có giao diện VPN thật")

    def start_connect(self):
        self._until = self.clock() + self.connect_seconds
        self.phase = f"[giả lập] đang kết nối, xong sau {self.connect_seconds:.0f}s"

    def connecting(self):
        if self._until is None:
            return False
        if self.clock() < self._until:
            return True
        self._until = None
        if self.fail_left > 0:
            self.fail_left -= 1
            self._result = ConnectResult(False, False, "[giả lập] kết nối thất bại")
        else:
            self._state = State.CONNECTED
            self._result = ConnectResult(True, False, "[giả lập] đã kết nối")
        return False

    def take_result(self):
        result, self._result = self._result, None
        return result

    def state(self):
        return State.CONNECTING if self._until is not None else self._state

    def disconnect(self):
        self._until = None
        self._state = State.DISCONNECTED

    drop = disconnect


# --- dry-run stand-ins: read the real machine, change nothing ------------------

class DryRegistry:
    def __init__(self, deny):
        self.deny = int(deny)

    def read(self):
        return self.deny

    def write(self, deny):
        self.deny = int(deny)
        log.info("[dry-run] registry %s = %d (RDP %s)", prehook.RDP_VALUE, self.deny, "TẮT" if deny else "BẬT")


class DryMaker:
    """Logs the accounts that would get a session, one second each."""

    def __init__(self):
        self.windows = {}

    def create_all(self, names, password, stop):
        log.info("[dry-run] sẽ tạo phiên cho %d tài khoản: %s", len(names), ", ".join(names) or "-")
        for name in names:
            if stop.wait(1.0):
                return list(self.windows), []
            self.windows[name] = None
            log.info("[dry-run] (giả) đã tạo phiên %s", name)
        return list(names), []

    def close_all(self):
        if self.windows:
            log.info("[dry-run] sẽ đóng cửa sổ mstsc: %s", ", ".join(self.windows))
        self.windows.clear()


def dry_logoff():
    keep = prehook.default_keep()
    own = prehook.current_session_id()
    targets = [(u, sid) for u, sid in prehook.parse_sessions(_quser()) if u.lower() not in keep and sid != own]
    log.info("[dry-run] sẽ đăng xuất: %s", ", ".join(f"{u} (ID={sid})" for u, sid in targets) or "không có phiên nào")
    return 0


def dry_guard(toggle_rdp):
    """In-memory registry and logged firewall; without toggle_rdp, RDP counts as on and nothing is logged."""
    if not toggle_rdp:
        reg = DryRegistry(0)
        return prehook.RdpGuard(read=reg.read, write=reg.write, maker=DryMaker(), accounts=sessions.local_accounts,
                                fw_block=lambda: True, fw_unblock=lambda quiet=False: True,
                                users=prehook.current_users, ready=lambda stop: 0.0), reg
    try:
        deny = prehook._read_deny()
    except OSError:
        deny = 0
    reg = DryRegistry(deny)
    guard = prehook.RdpGuard(
        read=reg.read, write=reg.write, maker=DryMaker(), accounts=sessions.local_accounts,
        fw_block=lambda: log.info("[dry-run] sẽ thêm rule firewall %s", sessions.FIREWALL_RULE) or True,
        fw_unblock=lambda quiet=False: log.info("[dry-run] sẽ gỡ rule firewall %s", sessions.FIREWALL_RULE) or True,
        users=prehook.current_users, ready=lambda stop: 0.0)
    return guard, reg


def keep_rdp_guard():
    """Real session maker and accounts; RDP counts as on and the firewall is never touched."""
    return prehook.RdpGuard(read=lambda: 0, write=lambda deny: None, accounts=sessions.local_accounts,
                            fw_block=lambda: True, fw_unblock=lambda quiet=False: True,
                            users=prehook.current_users)


# --- RDP status ------------------------------------------------------------------

def _quser():
    try:
        return prehook._run(["quser"])[1]
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _reg_value(key, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def _listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def _firewall_rule_present():
    try:
        code, _ = prehook._run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={sessions.FIREWALL_RULE}"])
        return code == 0
    except (OSError, subprocess.TimeoutExpired):
        return None


def rdp_status(guard, dry_reg=None):
    """Lines describing RDP right now (registry, listener, firewall rule, sessions, kept windows)."""
    deny = _reg_value(prehook.RDP_KEY, prehook.RDP_VALUE)
    policy = _reg_value(POLICY_KEY, prehook.RDP_VALUE)
    port = _reg_value(PORT_KEY, "PortNumber") or 3389
    fw = _firewall_rule_present()
    users = ", ".join(f"{u}(ID={sid})" for u, sid in prehook.parse_sessions(_quser())) or "-"
    lines = [
        f"RDP registry : {prehook.RDP_VALUE}={deny} -> {'TẮT' if deny else 'BẬT'}"
        + (f"   | dry-run giả: {'TẮT' if dry_reg.deny else 'BẬT'}" if dry_reg else ""),
        f"Cổng {port:<8}: {'ĐANG NGHE (RDP nhận kết nối)' if _listening(port) else 'không nghe'}"
        + ("   (!) cổng khác 3389: rule firewall của tool chỉ chặn 3389" if port != 3389 else ""),
        f"Firewall     : rule {sessions.FIREWALL_RULE} "
        + {True: "CÓ (chặn RDP từ ngoài)", False: "không có", None: "không đọc được"}[fw],
        f"Phiên Windows: {users}",
        f"File đánh dấu: {'CÓ (tool đã tắt RDP, chưa bật lại)' if prehook._marker_path().exists() else 'không'}",
    ]
    if guard is not None:
        lines.append(f"Tool         : blocked={guard.blocked} | đang tạo phiên={guard.busy()} | "
                     f"cửa sổ mstsc giữ: {', '.join(guard.maker.windows) or '-'}")
    if policy is not None:
        lines.append(f"(!) Group Policy ép {prehook.RDP_VALUE}={policy}: registry của tool không có tác dụng")
    return lines


def print_status(guard, dry_reg=None, title="Trạng thái RDP"):
    print(f"----- {title} ({time.strftime('%H:%M:%S')}) -----")
    for line in rdp_status(guard, dry_reg):
        print("  " + line)
    if guard is not None:
        print("  " + KEYS_HELP)
    sys.stdout.flush()


# --- main --------------------------------------------------------------------------

def _is_admin():
    import ctypes
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def _setup_logging():
    path = config_mod.app_dir() / "vpn_auto_sim.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-7s %(message)s",
                        datefmt="%H:%M:%S", handlers=[
                            logging.StreamHandler(sys.stdout),
                            logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2,
                                                                 encoding="utf-8")])
    return path


def _sim_config(args):
    """The saved config with the VPN fields faked in memory (never saved)."""
    cfg = config_mod.load()
    cfg.backend = config_mod.BACKEND_CISCO
    cfg.server, cfg.group = "vpn-gia-lap", "gia-lap"
    cfg.username, cfg.password, cfg.pin = cfg.username or "gia-lap", "gia-lap", "0000"
    cfg.auto_connect = True
    cfg.network_check = False
    cfg.state_poll = 0.0
    cfg.check_interval = 1.0
    cfg.backoff_base = args.backoff
    if args.no_logoff:
        cfg.logoff_others = False
    if args.no_sessions:
        cfg.create_sessions = False
    password = os.environ.get("VPN_AUTO_SESSION_PASSWORD", "")
    if cfg.create_sessions and not password:
        saved = "Enter = dùng mật khẩu đã lưu" if cfg.session_password else "Enter = bỏ qua bước tạo phiên"
        password = getpass.getpass(f"Mật khẩu chung các tài khoản Windows ({saved}): ")
    cfg.session_password = password or cfg.session_password
    return cfg


def _plan(cfg, args, guard, dry_reg):
    print("=" * 78)
    print("GIẢ LẬP VPN - test đăng xuất + tạo phiên (không cần VPN, token)")
    print("=" * 78)
    if args.dry_run:
        mode = "DRY-RUN - chỉ đọc máy, KHÔNG đổi gì" + (" (giả lập cả bật/tắt RDP)" if args.toggle_rdp else "")
    elif args.toggle_rdp:
        mode = "THẬT + bật/tắt RDP - đổi registry RDP, firewall, đăng xuất phiên, mở mstsc"
    else:
        mode = "THẬT - đăng xuất phiên, mở mstsc tạo phiên; KHÔNG đụng registry RDP và firewall"
    print("Chế độ       : " + mode)
    print(f"VPN giả      : kết nối sau {args.connect_seconds:.0f}s"
          + (f", {args.fail_first} lần đầu thất bại" if args.fail_first else ""))
    keep, own = prehook.default_keep(), prehook.current_session_id()
    targets = [f"{u}(ID={sid})" for u, sid in prehook.parse_sessions(_quser()) if u.lower() not in keep and sid != own]
    print("Đăng xuất    : " + (", ".join(targets) or "không có phiên nào" if cfg.logoff_others else "tắt")
          + (f"   (giữ: {', '.join(sorted(keep))}, phiên ID={own})" if cfg.logoff_others else ""))
    print("Bật/tắt RDP  : " + ("bật" if cfg.block_rdp else "BỎ QUA (giữ nguyên Remote Desktop như hiện tại)"))
    if cfg.create_sessions and cfg.session_password:
        names = sessions.local_accounts(prehook.default_keep() | prehook.current_users())
        print(f"Tạo phiên    : {', '.join(names) or 'không có tài khoản nào'} (mật khẩu chung: đã nhập)")
    else:
        print("Tạo phiên    : " + ("tắt" if not cfg.create_sessions else "bỏ qua (chưa có mật khẩu chung)"))
    print(f"Log          : {config_mod.app_dir() / 'vpn_auto_sim.log'}")
    print_status(guard, dry_reg, "Trước khi chạy")
    if not args.dry_run and not args.toggle_rdp and not sessions.listener_up():
        print("(!) Cổng 3389 KHÔNG NGHE: tạo phiên sẽ bị bỏ qua. Bật Remote Desktop trước "
              "(Settings > System > Remote Desktop: tắt rồi bật lại), kiểm tra bằng --status.")


def _handle_key(key, dog, fake, guard, dry_reg):
    """False when the user asked to quit."""
    key = key.lower()
    if key == "q":
        return False
    if key == "d":
        log.info("[giả lập] >>> VPN RỚT")
        fake.drop()
        dog._state_time = 0.0  # re-read the state on the next tick
    elif key == "p":
        log.info("[giả lập] >>> bấm Ngắt kết nối")
        dog.disconnect()
    elif key == "r":
        log.info("[giả lập] >>> bấm Kết nối ngay")
        dog.resume()
    elif key == "s":
        print_status(guard, dry_reg)
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(prog="VpnAutoSim", description="Giả lập VPN để test tắt/bật RDP và tạo phiên")
    parser.add_argument("--status", action="store_true", help="chỉ in trạng thái RDP của máy rồi thoát")
    parser.add_argument("--dry-run", action="store_true", help="chỉ đọc máy và ghi log việc sẽ làm, không đổi gì")
    parser.add_argument("--toggle-rdp", action="store_true",
                        help="test cả bước tắt/bật Remote Desktop + firewall (mặc định bỏ qua)")
    parser.add_argument("--connect-seconds", type=float, default=10.0, help="VPN giả kết nối sau bao nhiêu giây")
    parser.add_argument("--fail-first", type=int, default=0, help="số lần kết nối đầu tiên giả lập thất bại")
    parser.add_argument("--backoff", type=float, default=5.0, help="giây chờ trước khi thử lại sau thất bại")
    parser.add_argument("--no-logoff", action="store_true", help="không đăng xuất các phiên khác")
    parser.add_argument("--no-sessions", action="store_true", help="không tạo phiên cho các tài khoản")
    parser.add_argument("--yes", action="store_true", help="không hỏi xác nhận trước khi chạy")
    parser.add_argument("--max-seconds", type=float, default=0, help="tự thoát sau bấy nhiêu giây (0 = không)")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Vietnamese text through a pipe
    except (AttributeError, ValueError):
        pass
    args = parser.parse_args(argv)
    if args.status:
        print_status(None, title="Trạng thái RDP máy này")
        if not args.yes:
            input("Nhấn Enter để đóng... ")
        return 0
    log_path = _setup_logging()
    if not args.dry_run and not _is_admin():
        print("Chế độ THẬT cần chạy bằng quyền Administrator (chuột phải -> Run as administrator).")
        print("Hoặc chạy thử không đổi gì: VpnAutoSim.exe --dry-run")
        return 2

    cfg = _sim_config(args)
    if not args.toggle_rdp:
        cfg.block_rdp = False
    if args.dry_run:
        guard, dry_reg = dry_guard(args.toggle_rdp)
        prehook.rdp_guard = guard
        prehook.logoff_others = dry_logoff
    elif args.toggle_rdp:
        guard, dry_reg = prehook.rdp_guard, None
        prehook.startup_cleanup()
    else:
        guard, dry_reg = keep_rdp_guard(), None
        prehook.rdp_guard = guard
    _plan(cfg, args, guard, dry_reg)
    if not args.yes:
        try:
            input("Nhấn Enter để bắt đầu (Ctrl+C để hủy)... ")
        except (KeyboardInterrupt, EOFError):
            return 1

    fake = FakeVpn(args.connect_seconds, args.fail_first)
    dog = CiscoWatchdog(fake, cfg, reachable=lambda server: True)
    log.info("Bắt đầu giả lập; log ghi vào %s", log_path)
    last_state, was_busy = None, False
    started = time.monotonic()
    try:
        import msvcrt
    except ImportError:
        msvcrt = None
    try:
        running = True
        while running:
            snapshot = dog.tick()
            busy = guard.busy()
            if snapshot.state != last_state or busy != was_busy:
                title = f"VPN: {snapshot.state}" + (" | đang tạo phiên" if busy else "")
                if was_busy and not busy:
                    title += " | tạo phiên xong"
                print_status(guard, dry_reg, title)
                last_state, was_busy = snapshot.state, busy
            if args.max_seconds and time.monotonic() - started >= args.max_seconds:
                break
            deadline = time.monotonic() + cfg.check_interval
            while running and time.monotonic() < deadline:
                if msvcrt and msvcrt.kbhit():
                    running = _handle_key(msvcrt.getwch(), dog, fake, guard, dry_reg)
                time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        log.info("Thoát giả lập: dừng tạo phiên" + (", gỡ firewall, bật lại RDP (như khi thoát tool)"
                                                   if args.toggle_rdp else " (cửa sổ mstsc đã tạo vẫn giữ)"))
        guard.shutdown()
        print_status(guard, dry_reg, "Sau khi thoát")
    return 0


if __name__ == "__main__":
    sys.exit(main())
