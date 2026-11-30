"""RDP relay: run on a machine in the same subnet as a VPN machine, without VPN itself.

Cisco Secure Client on the VPN machine (full tunnel + local LAN access) only answers hosts of its
own subnet, so RDP from another subnet times out. This machine relays the connection:
<this machine>:<listen port> -> <VPN machine>:3389, and the VPN machine sees a neighbour.

The forwarding is Windows' own port proxy (`netsh interface portproxy`, run by the IP Helper
service): it keeps working with the app closed and after a restart, and stops only when the rule
is deleted. Each rule gets an inbound firewall rule for its listen port. Needs Administrator.
"""
import ctypes
import ipaddress
import logging
import re
import socket
import struct
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass

log = logging.getLogger(__name__)
NO_WINDOW = 0x08000000

RDP_PORT = 3389
PORT_BASE = 33800  # suggested listen port = 33800 + last octet of the target (10.15.83.37 -> 33837)
LISTEN_ALL = "0.0.0.0"
SERVICE = "iphlpsvc"  # IP Helper: runs the port proxy
FIREWALL_PREFIX = "VpnAuto-RdpRelay-"
_ROW = re.compile(r"^\s*(\S+)\s+(\d+)\s+(\S+)\s+(\d+)\s*$")


class RelayError(Exception):
    """A rule cannot be added; the message is shown to the user as is."""


@dataclass(frozen=True)
class Rule:
    listen_addr: str
    listen_port: int
    target: str
    target_port: int


def _run(args, timeout=30.0):
    result = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
    out = (result.stdout or b"") + (result.stderr or b"")
    return result.returncode, out.decode("oem", "replace")


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def own_ipv4():
    """IPv4 addresses of this machine (for the 'connect from another machine' hint)."""
    try:
        addrs = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return [a for a in addrs if not a.startswith(("127.", "169.254."))]


def pick_own(own, target):
    """This machine's address in the target's /24 (what other machines should connect to)."""
    try:
        net = ipaddress.IPv4Network(f"{target}/24", strict=False)
    except ValueError:
        net = None
    for addr in own:
        if net is not None and ipaddress.IPv4Address(addr) in net:
            return addr
    return own[0] if own else "<IP máy này>"


def suggest_port(target):
    """33800 + last octet of the target; 0 when the target is not an IPv4 address yet."""
    try:
        return PORT_BASE + ipaddress.IPv4Address(target.strip()).packed[-1]
    except ValueError:
        return 0


# --- rules ---------------------------------------------------------------------

def parse_rules(output):
    """Rules from `netsh interface portproxy show v4tov4`. Only the data rows are read
    (address, port, address, port), so a localized header does not matter."""
    rules = []
    for line in output.splitlines():
        m = _ROW.match(line)
        if m:
            rules.append(Rule(m.group(1), int(m.group(2)), m.group(3), int(m.group(4))))
    return sorted(rules, key=lambda r: r.listen_port)


def list_rules(run=_run):
    try:
        _, out = run(["netsh", "interface", "portproxy", "show", "v4tov4"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("Không đọc được danh sách chuyển tiếp: %s", exc)
        return []
    return parse_rules(out)


def _port(value, name):
    try:
        port = int(str(value).strip())
    except ValueError:
        raise RelayError(f"{name} phải là số") from None
    if not 1 <= port <= 65535:
        raise RelayError(f"{name} phải từ 1 đến 65535")
    return port


def check(target, listen_port, target_port, rules, own=(), in_use=lambda port: False):
    """(target, listen_port, target_port) cleaned up, or RelayError with the reason."""
    try:
        ip = ipaddress.IPv4Address(str(target).strip())
    except ValueError:
        raise RelayError("IP máy đích không hợp lệ (vd: 10.15.83.37)") from None
    if ip.is_loopback or ip.is_unspecified or str(ip) in own:
        raise RelayError("Máy đích phải là máy khác (máy chạy VPN), không phải máy này")
    listen_port = _port(listen_port, "Cổng mở")
    target_port = _port(target_port, "Cổng đích")
    if listen_port == RDP_PORT:
        raise RelayError("Cổng mở không được là 3389: trùng Remote Desktop của chính máy này")
    for rule in rules:
        if rule.listen_port == listen_port:
            raise RelayError(f"Cổng {listen_port} đang chuyển tới {rule.target}:{rule.target_port}")
    if in_use(listen_port):
        raise RelayError(f"Cổng {listen_port} đang có chương trình khác dùng, chọn cổng khác")
    return str(ip), listen_port, target_port


def _firewall_names(rule):
    # The second name is the rule created by the manual setup script given earlier.
    return (f"{FIREWALL_PREFIX}{rule.listen_port}", f"RDP relay {rule.listen_port} -> {rule.target}")


def _ensure_service(run):
    run(["sc", "config", SERVICE, "start=", "auto"])
    code, msg = run(["sc", "start", SERVICE])
    if code not in (0, 1056):  # 1056: already running
        log.warning("Không bật được dịch vụ IP Helper (%s): %s", SERVICE, msg.strip())


def enable(rule, run=_run):
    """Start forwarding `rule`: IP Helper on (auto start), port proxy rule, firewall open."""
    _ensure_service(run)
    code, msg = run(["netsh", "interface", "portproxy", "add", "v4tov4",
                     f"listenaddress={rule.listen_addr}", f"listenport={rule.listen_port}",
                     f"connectaddress={rule.target}", f"connectport={rule.target_port}"])
    if code != 0:
        raise RelayError(f"Không tạo được chuyển tiếp (cần quyền Administrator?): {msg.strip()}")
    code, msg = run(["netsh", "advfirewall", "firewall", "add", "rule", f"name={_firewall_names(rule)[0]}",
                     "dir=in", "action=allow", "protocol=TCP", f"localport={rule.listen_port}"])
    if code != 0:
        log.warning("Không mở được cổng %d trên firewall: %s", rule.listen_port, msg.strip())
    log.info("Đã bật chuyển tiếp cổng %d -> %s:%d", rule.listen_port, rule.target, rule.target_port)


def disable(rule, run=_run):
    """Stop forwarding `rule` and close its firewall port."""
    code, msg = run(["netsh", "interface", "portproxy", "delete", "v4tov4",
                     f"listenaddress={rule.listen_addr}", f"listenport={rule.listen_port}"])
    if code != 0:
        raise RelayError(f"Không xóa được chuyển tiếp (cần quyền Administrator?): {msg.strip()}")
    for name in _firewall_names(rule):
        run(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={name}"])
    log.info("Đã tắt chuyển tiếp cổng %d -> %s:%d", rule.listen_port, rule.target, rule.target_port)


# --- live state ------------------------------------------------------------------

TCP_LISTEN = 2
TCP_ESTABLISHED = 5
_TCP_TABLE_OWNER_MODULE_ALL = 8  # rows carry the time each connection was opened
_FILETIME_EPOCH = 116444736000000000  # 1601-01-01 -> 1970-01-01 in 100 ns units


@dataclass(frozen=True)
class TcpRow:
    state: int
    local_ip: str
    local_port: int
    remote_ip: str
    remote_port: int
    opened: float | None = None  # epoch seconds, None when Windows did not record it


class _TcpRowModule(ctypes.Structure):
    _fields_ = [("state", wintypes.DWORD), ("local_addr", wintypes.DWORD), ("local_port", wintypes.DWORD),
                ("remote_addr", wintypes.DWORD), ("remote_port", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("created", ctypes.c_longlong), ("module", ctypes.c_ulonglong * 16)]


class _TcpTableModule(ctypes.Structure):
    _fields_ = [("count", wintypes.DWORD), ("rows", _TcpRowModule * 1)]


def _ip(dword):
    return socket.inet_ntoa(struct.pack("<I", dword))  # stored in network byte order


def _opened(filetime):
    return (filetime - _FILETIME_EPOCH) / 1e7 if filetime > _FILETIME_EPOCH else None


def tcp_table():
    """Every IPv4 TCP endpoint of this machine as TcpRow."""
    get = ctypes.windll.iphlpapi.GetExtendedTcpTable
    size = wintypes.DWORD(0)
    for _ in range(5):  # the table can grow between the size query and the read
        buf = ctypes.create_string_buffer(size.value or 1)
        err = get(buf, ctypes.byref(size), False, socket.AF_INET, _TCP_TABLE_OWNER_MODULE_ALL, 0)
        if err == 0:
            break
        if err != 122:  # ERROR_INSUFFICIENT_BUFFER
            return []
    else:
        return []
    count = wintypes.DWORD.from_buffer(buf).value
    rows = (_TcpRowModule * count).from_buffer(buf, _TcpTableModule.rows.offset)
    return [TcpRow(r.state, _ip(r.local_addr), socket.ntohs(r.local_port & 0xFFFF), _ip(r.remote_addr),
                   socket.ntohs(r.remote_port & 0xFFFF), _opened(r.created)) for r in rows]


def listening(port, table):
    return any(row.state == TCP_LISTEN and row.local_port == port for row in table)


def clients(port, table):
    """{remote IP: when its earliest open connection started (epoch s) or None} of the machines
    connected to this machine on `port` now, i.e. remoting through the relay."""
    found = {}
    for row in table:
        if row.state == TCP_ESTABLISHED and row.local_port == port:
            known = [t for t in (found.get(row.remote_ip), row.opened) if t]
            found[row.remote_ip] = min(known) if known else None
    return dict(sorted(found.items()))


def host_name(ip, lookup=socket.gethostbyaddr):
    """Computer name of `ip` from reverse DNS (CSDLTH-FPT-ADMIN01.fis.vn -> CSDLTH-FPT-ADMIN01), or ''."""
    try:
        name = lookup(ip)[0]
    except OSError:
        return ""
    return "" if name == ip else name.split(".", 1)[0]


def label(ip, name):
    return f"{name} ({ip})" if name else ip


class NameCache:
    """IP -> computer name. A first lookup took ~4.6 s on the office network, so lookups run off the
    UI thread and every answer, a failed one included, is kept for `ttl` seconds."""

    def __init__(self, lookup=host_name, ttl=600.0, clock=time.monotonic):
        self._lookup = lookup
        self._ttl = ttl
        self._clock = clock
        self._names = {}  # ip -> (name, looked up at)

    def get(self, ip):
        """Cached name, '' while unknown. Never blocks."""
        return self._names.get(ip, ("", 0.0))[0]

    def resolve(self, ips):
        """Look up the IPs not cached yet or expired (slow). True when a shown name changed."""
        changed = False
        for ip in sorted(ips):
            cached = self._names.get(ip)
            if cached and self._clock() - cached[1] < self._ttl:
                continue
            name = self._lookup(ip)
            changed |= name != (cached[0] if cached else "")
            self._names[ip] = (name, self._clock())
        return changed


def reachable(host, port, timeout=2.0):
    """True when host:port accepts a TCP connection from this machine."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
