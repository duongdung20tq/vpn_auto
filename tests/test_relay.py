"""RdpRelay: port proxy rules on a machine of the VPN machine's subnet."""
import socket
import time

import pytest

from vpn_auto import relay
from vpn_auto.relay import RelayError, Rule, TcpRow

SHOW = """
Listen on ipv4:             Connect to ipv4:

Address         Port        Address         Port
--------------- ----------  --------------- ----------
0.0.0.0         33837       10.15.83.37     3389
0.0.0.0         33812       10.15.83.12     3389
"""


def test_parse_rules_reads_data_rows_only():
    assert relay.parse_rules(SHOW) == [Rule("0.0.0.0", 33812, "10.15.83.12", 3389),
                                       Rule("0.0.0.0", 33837, "10.15.83.37", 3389)]
    assert relay.parse_rules("\r\n") == []  # no rule yet: netsh prints an empty line


def test_parse_rules_ignores_a_localized_header():
    out = "Lắng nghe ipv4:   Kết nối tới ipv4:\n\nĐịa chỉ   Cổng   Địa chỉ   Cổng\n-- -- -- --\n0.0.0.0 33837 10.15.83.37 3389\n"
    assert relay.parse_rules(out) == [Rule("0.0.0.0", 33837, "10.15.83.37", 3389)]


def test_suggest_port_uses_last_octet():
    assert relay.suggest_port("10.15.83.37") == 33837
    assert relay.suggest_port(" 10.15.83.255 ") == 34055
    assert relay.suggest_port("10.15.83") == 0


def test_pick_own_prefers_the_target_subnet():
    own = ["192.168.56.1", "10.15.83.38"]
    assert relay.pick_own(own, "10.15.83.37") == "10.15.83.38"
    assert relay.pick_own(own, "172.16.0.5") == "192.168.56.1"
    assert relay.pick_own([], "10.15.83.37") == "<IP máy này>"


@pytest.mark.parametrize("target, port, reason", [
    ("10.15.83", 33837, "không hợp lệ"),
    ("127.0.0.1", 33837, "máy khác"),
    ("10.15.83.38", 33838, "máy khác"),  # this machine
    ("10.15.83.37", 3389, "3389"),
    ("10.15.83.37", "abc", "phải là số"),
    ("10.15.83.37", 70000, "1 đến 65535"),
    ("10.15.83.50", 33837, "đang chuyển tới 10.15.83.37"),
    ("10.15.83.40", 33840, "chương trình khác"),
])
def test_check_rejects(target, port, reason):
    rules = [Rule("0.0.0.0", 33837, "10.15.83.37", 3389)]
    with pytest.raises(RelayError, match=reason):
        relay.check(target, port, 3389, rules, own=["10.15.83.38"], in_use=lambda p: p == 33840)


def test_check_accepts_and_cleans_up():
    assert relay.check(" 10.15.83.37 ", "33837", 3389, [], own=["10.15.83.38"]) == ("10.15.83.37", 33837, 3389)


class Run:
    def __init__(self, fail=(), codes=None):
        self.calls = []
        self.fail = fail
        self.codes = codes or {}

    def __call__(self, args):
        self.calls.append(args)
        key = " ".join(args[:4])
        if any(word in key for word in self.fail):
            return 1, "Access is denied."
        return self.codes.get(key, 0), ""


RULE = Rule("0.0.0.0", 33837, "10.15.83.37", 3389)
START = time.mktime((2026, 11, 30, 9, 15, 0, 0, 0, -1))  # 09:15:00 local


def test_enable_starts_service_adds_proxy_and_opens_firewall():
    run = Run(codes={"sc start iphlpsvc": 1056})  # already running is fine
    relay.enable(RULE, run=run)
    assert run.calls == [
        ["sc", "config", "iphlpsvc", "start=", "auto"],
        ["sc", "start", "iphlpsvc"],
        ["netsh", "interface", "portproxy", "add", "v4tov4", "listenaddress=0.0.0.0", "listenport=33837",
         "connectaddress=10.15.83.37", "connectport=3389"],
        ["netsh", "advfirewall", "firewall", "add", "rule", "name=VpnAuto-RdpRelay-33837", "dir=in",
         "action=allow", "protocol=TCP", "localport=33837"],
    ]


def test_enable_without_admin_raises():
    with pytest.raises(RelayError, match="Administrator"):
        relay.enable(RULE, run=Run(fail=("portproxy",)))


def test_disable_removes_proxy_and_both_firewall_names():
    run = Run()
    relay.disable(RULE, run=run)
    assert run.calls == [
        ["netsh", "interface", "portproxy", "delete", "v4tov4", "listenaddress=0.0.0.0", "listenport=33837"],
        ["netsh", "advfirewall", "firewall", "delete", "rule", "name=VpnAuto-RdpRelay-33837"],
        ["netsh", "advfirewall", "firewall", "delete", "rule", "name=RDP relay 33837 -> 10.15.83.37"],
    ]


def test_tcp_table_sees_a_real_listener_and_its_client():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        with socket.create_connection(("127.0.0.1", port)) as client:
            conn, _ = server.accept()
            with conn:
                table = relay.tcp_table()
                assert relay.listening(port, table)
                who = relay.clients(port, table)
                assert list(who) == ["127.0.0.1"]
                assert abs(who["127.0.0.1"] - time.time()) < 5  # Windows' own connection time
                assert relay.reachable("127.0.0.1", port)
    assert not relay.listening(port, relay.tcp_table())
    assert not relay.reachable("127.0.0.1", port, timeout=0.5)


# --- window ----------------------------------------------------------------------

class FakeSystem:
    def __init__(self):
        self.rules = [RULE]
        self.table = [TcpRow(relay.TCP_LISTEN, "0.0.0.0", 33837, "0.0.0.0", 0),
                      TcpRow(relay.TCP_ESTABLISHED, "10.15.83.38", 33837, "10.15.84.45", 51000, opened=START),
                      TcpRow(relay.TCP_ESTABLISHED, "10.15.83.38", 33837, "10.15.84.45", 51001, opened=START + 3),
                      TcpRow(relay.TCP_ESTABLISHED, "10.15.83.38", 51500, "10.15.83.37", 3389)]  # relay -> target
        self.target_up = True
        self.enabled, self.disabled = [], []

    def list_rules(self):
        return list(self.rules)

    def tcp_table(self):
        return list(self.table)

    def reachable(self, host, port):
        return self.target_up

    def enable(self, rule):
        self.enabled.append(rule)

    def disable(self, rule):
        self.disabled.append(rule)

    def own_ipv4(self):
        return ["192.168.56.1", "10.15.83.38"]

    def is_admin(self):
        return True

    names = {"10.15.83.37": "CSDLTH-FPT-ADMIN01", "10.15.84.45": "GS-DungDT60"}

    def host_name(self, ip):
        return self.names.get(ip, "")


@pytest.fixture
def window(tk_root, monkeypatch):
    import logging

    from vpn_auto import relay_ui

    system = FakeSystem()
    win = relay_ui.RelayWindow(tk_root, system=system, auto_refresh=False, clock=lambda: now[0])
    now = [START + 12 * 60 + 34]  # 09:27:34
    monkeypatch.setattr(win, "_background", lambda job: job())
    yield win, system, now
    win._closed.set()
    logging.getLogger().removeHandler(win._handler)
    for child in tk_root.winfo_children():
        child.destroy()


def test_window_lists_target_name_ip_state_and_count(window):
    win, system, _ = window
    rows = win.snapshot()
    win.show(rows)  # names not looked up yet: shown without waiting
    assert win.tree.item("33837")["values"] == [33837, "-", "10.15.83.37", "Đang chuyển tiếp", "1 máy"]
    assert "mstsc /v:10.15.83.38:33837" in win.hint.cget("text")
    assert win.names.resolve({"10.15.83.37", "10.15.84.45"})
    win.show(rows)
    assert win.tree.item("33837")["values"][1] == "CSDLTH-FPT-ADMIN01"
    system.target_up = False
    system.table = system.table[:1]
    win.show(win.snapshot())
    assert win.tree.item("33837")["values"][3].startswith("Máy đích chưa mở cổng")
    assert win.tree.item("33837")["values"][4] == "-"


def test_window_suggests_port_and_enables(window):
    win, system, _ = window
    system.rules = []
    win.target.set("10.15.83.12")
    assert win.port.get() == "33812"
    win._enable()
    assert system.enabled == [Rule("0.0.0.0", 33812, "10.15.83.12", 3389)]


def test_track_logs_who_starts_and_stops_remoting_with_names(window, caplog):
    import logging

    win, system, now = window
    win.names.resolve({"10.15.83.37", "10.15.84.45"})
    with caplog.at_level(logging.INFO):
        win.track(win.snapshot())
        win.track(win.snapshot())  # same clients: nothing new
        system.table = system.table[:1]  # the client left
        win.track(win.snapshot())
    assert [r.getMessage() for r in caplog.records] == [
        "Cổng 33837: GS-DungDT60 (10.15.84.45) bắt đầu remote vào CSDLTH-FPT-ADMIN01 (10.15.83.37) lúc 09:15:00",
        "Cổng 33837: GS-DungDT60 (10.15.84.45) đã ngắt sau 0:12:34",
    ]
    assert list(win.history) == [(33837, "10.15.84.45", START, now[0])]


def test_details_list_current_and_past_machines(window):
    win, system, now = window
    win.names.resolve({"10.15.83.37", "10.15.84.45"})
    rows = win.snapshot()
    win.track(rows)
    win.show(rows)
    win.tree.selection_set("33837")
    detail = win._open_details()
    assert detail.header.cget("text") == "Cổng 33837  →  CSDLTH-FPT-ADMIN01 (10.15.83.37)"
    current = [detail.current.item(i)["values"] for i in detail.current.get_children()]
    assert current == [["GS-DungDT60", "10.15.84.45", "09:15:00", "0:12:34"]]  # earliest of its 2 connections

    now[0] += 60
    system.table = system.table[:1]
    rows = win.snapshot()
    win.track(rows)
    win.show(rows)  # an open detail window follows every refresh
    assert detail.current.get_children() == ()
    past = [detail.past.item(i)["values"] for i in detail.past.get_children()]
    assert past == [["GS-DungDT60", "10.15.84.45", "09:15:00", "09:28:34", "0:13:34"]]

    system.rules = []  # forwarding turned off elsewhere
    win.show(win.snapshot())
    assert detail.state.cget("text") == "Trạng thái: Đã tắt chuyển tiếp này"
    detail.close()
    assert win.details == {}


def test_fmt_time_and_duration():
    from vpn_auto.relay_ui import fmt_duration, fmt_time
    assert fmt_time(START, START + 60) == "09:15:00"
    assert fmt_time(START, START + 86400) == "30/11 09:15"
    assert fmt_time(None, START) == "?"
    assert fmt_duration(3 * 3600 + 5 * 60 + 9) == "3:05:09"


def test_host_name_short_name_or_empty():
    assert relay.host_name("10.15.83.37", lookup=lambda ip: ("CSDLTH-FPT-ADMIN01.fis.vn", [], [ip])) \
        == "CSDLTH-FPT-ADMIN01"
    assert relay.host_name("10.15.83.99", lookup=lambda ip: (ip, [], [ip])) == ""

    def missing(ip):
        raise socket.herror(11004, "host not found")
    assert relay.host_name("10.15.83.99", lookup=missing) == ""


def test_name_cache_looks_up_once_until_expired():
    calls, now = [], [0.0]

    def lookup(ip):
        calls.append(ip)
        return "" if len(calls) == 1 else "PC-A"

    cache = relay.NameCache(lookup=lookup, ttl=600, clock=lambda: now[0])
    assert cache.get("10.0.0.1") == ""  # never blocks
    assert not cache.resolve({"10.0.0.1"})  # failed lookup: still no name
    assert not cache.resolve({"10.0.0.1"}) and calls == ["10.0.0.1"]  # kept, not asked again
    now[0] = 601
    assert cache.resolve({"10.0.0.1"}) and cache.get("10.0.0.1") == "PC-A"


def test_typed_port_is_not_overwritten_by_the_suggestion(window):
    win, _, _ = window
    win.port.set("40000")
    win.target.set("10.15.83.12")
    assert win.port.get() == "40000"
