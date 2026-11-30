import threading

import pytest

from vpn_auto import sessions


UF_DISABLED, UF_LOCKED = sessions.UF_ACCOUNTDISABLE, sessions.UF_LOCKOUT
USERS = [("Administrator", 0), ("Guest", UF_DISABLED), ("DefaultAccount", 0), ("WDAGUtilityAccount", 0),
         ("ketoan1", 0), ("ketoan2", 0), ("nghiviec", UF_DISABLED), ("bikhoa", UF_LOCKED), ("dungdt", 0)]


def test_local_accounts_keeps_enabled_normal_users_only():
    assert sessions.local_accounts(skip={"DUNGDT"}, enum=lambda: USERS) == ["ketoan1", "ketoan2"]


def test_local_accounts_enum_failure_is_empty():
    def boom():
        raise OSError("access denied")
    assert sessions.local_accounts(enum=boom) == []


def test_firewall_block_tcp_and_udp_except_loopback():
    calls = []
    assert sessions.block_external(run=lambda args: calls.append(args) or (0, "Ok."))
    assert [a[a.index("dir=in") - 1] for a in calls] == [f"name={sessions.FIREWALL_RULE}"] * 2
    assert {next(x for x in a if x.startswith("protocol=")) for a in calls} == {"protocol=TCP", "protocol=UDP"}
    for args in calls:
        assert "action=block" in args and "localport=3389" in args
        remote = next(x for x in args if x.startswith("remoteip="))
        assert "127." not in remote and "::1," not in remote and not remote.endswith("::1")


def test_firewall_block_failure_reported():
    assert not sessions.block_external(run=lambda args: (1, "requires elevation"))


def test_firewall_unblock_deletes_by_name():
    calls = []
    assert sessions.unblock_external(run=lambda args: calls.append(args) or (0, ""))
    assert calls == [["netsh", "advfirewall", "firewall", "delete", "rule", f"name={sessions.FIREWALL_RULE}"]]
    assert not sessions.unblock_external(run=lambda args: (1, "No rules match"), quiet=True)


def test_rdp_file_is_loopback_without_redirection(monkeypatch):
    monkeypatch.setattr(sessions.rdp, "_password_blob", lambda pw: "BLOB")
    monkeypatch.setenv("COMPUTERNAME", "MAY01")
    path = sessions.build_rdp_file("ketoan1", "x")
    try:
        text = open(path, encoding="utf-8").read()
    finally:
        sessions.rdp._safe_remove(path)
    assert "full address:s:127.0.0.2" in text
    assert "username:s:MAY01\\ketoan1" in text and "password 51:b:BLOB" in text
    assert "redirectsmartcards:i:0" in text and "autoreconnection enabled:i:0" in text


class FakeProc:
    def __init__(self, name):
        self.name = name


class FakeLogin:
    def __init__(self, results):
        self.results = {k: list(v) for k, v in results.items()}
        self.calls = []

    def __call__(self, name, password, stop, timeout):
        self.calls.append(name)
        return self.results[name].pop(0), FakeProc(name)


def maker(login):
    return sessions.SessionMaker(login=login, attempts=3, retry_delay=0, gap=0)


def test_creates_every_account_and_keeps_windows():
    login = FakeLogin({"a": ["connected"], "b": ["connected"]})
    m = maker(login)
    assert m.create_all(["a", "b"], "pw", threading.Event()) == (["a", "b"], [])
    assert sorted(m.windows) == ["a", "b"]


def test_failed_login_is_retried_up_to_attempts():
    login = FakeLogin({"a": ["failed", "timeout", "connected"], "b": ["failed"] * 3})
    m = maker(login)
    assert m.create_all(["a", "b"], "pw", threading.Event()) == (["a"], ["b"])
    assert login.calls == ["a"] * 3 + ["b"] * 3


def test_wrong_password_never_retried_until_password_changes():
    login = FakeLogin({"a": ["wrong-cred", "connected"], "b": ["connected", "connected"]})
    m = maker(login)
    assert m.create_all(["a", "b"], "pw", threading.Event()) == (["b"], ["a"])
    assert login.calls == ["a", "b"]
    m.windows.clear()
    m.create_all(["a"], "pw", threading.Event())  # same password: skipped
    assert login.calls == ["a", "b"]
    assert m.create_all(["a"], "new-pw", threading.Event()) == (["a"], [])


def test_stop_halts_remaining_accounts():
    stop = threading.Event()

    def login(name, password, stop_, timeout):
        stop.set()
        return "stopped", FakeProc(name)

    m = maker(login)
    assert m.create_all(["a", "b"], "pw", stop) == ([], [])


def test_close_all_kills_kept_windows(monkeypatch):
    killed = []
    monkeypatch.setattr(sessions.rdp, "kill", lambda proc: killed.append(proc.name))
    m = maker(FakeLogin({"a": ["connected"]}))
    m.create_all(["a"], "pw", threading.Event())
    m.close_all()
    assert killed == ["a"] and m.windows == {}


@pytest.mark.parametrize("result", ["failed", "timeout", "wrong-cred", "stopped"])
def test_login_kills_window_unless_connected(monkeypatch, result):
    killed, removed = [], []
    monkeypatch.setattr(sessions, "build_rdp_file", lambda u, p: "tmp.rdp")
    monkeypatch.setattr(sessions.subprocess, "Popen", lambda args: FakeProc("mstsc"))
    monkeypatch.setattr(sessions, "_wait_desktop", lambda proc, stop, timeout: result)
    monkeypatch.setattr(sessions.rdp, "kill", lambda proc: killed.append(proc))
    monkeypatch.setattr(sessions.rdp, "_safe_remove", removed.append)
    got, proc = sessions.login("a", "pw", threading.Event(), 1)
    assert got == result and killed == [proc] and removed == ["tmp.rdp"]


class StepClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class NoWaitStop:
    """stop.wait() advances the fake clock instead of sleeping."""

    def __init__(self, clock):
        self.clock = clock

    def wait(self, seconds):
        self.clock.now += seconds
        return False


def test_wait_listener_returns_seconds_once_port_opens():
    clock = StepClock()
    opens_at = iter([False, False, True])
    assert sessions.wait_listener(NoWaitStop(clock), timeout=60, poll=1, up=lambda: next(opens_at), clock=clock) == 2.0


def test_wait_listener_gives_up_after_timeout():
    clock = StepClock()
    assert sessions.wait_listener(NoWaitStop(clock), timeout=5, poll=1, up=lambda: False, clock=clock) is None


def test_wait_listener_stops_when_cancelled():
    stop = threading.Event()
    stop.set()
    assert sessions.wait_listener(stop, timeout=60, poll=1, up=lambda: False) is None
