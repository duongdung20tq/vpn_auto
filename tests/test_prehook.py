import threading

from vpn_auto import prehook
from vpn_auto.prehook import logoff_others as real_logoff_others  # conftest stubs the module attribute


QUSER = """\
 USERNAME              SESSIONNAME        ID  STATE   IDLE TIME  LOGON TIME
>Administrator         console             1  Active      none   10/14/2026 8:00 AM
 dungdt                rdp-tcp#3           2  Active         5   10/14/2026 9:00 AM
 guest                                     3  Disc          1:02  10/14/2026 7:00 AM
"""


def test_parse_sessions_handles_disconnected():
    assert prehook.parse_sessions(QUSER) == [("Administrator", 1), ("dungdt", 2), ("guest", 3)]


def test_logoff_others_keeps_admin_and_me():
    calls = []

    def run(args):
        calls.append(args)
        return (0, QUSER) if args == ["quser"] else (0, "")

    assert real_logoff_others(keep={"ADMINISTRATOR", "dungdt"}, run=run) == 1
    assert calls == [["quser"], ["logoff", "3"]]


def test_logoff_failure_does_not_raise():
    def run(args):
        if args == ["quser"]:
            return 0, QUSER
        return 1, "Access is denied."

    assert real_logoff_others(keep={"administrator"}, run=run) == 0


def test_quser_missing_does_not_raise():
    def run(args):
        raise FileNotFoundError("quser")

    assert real_logoff_others(keep={"administrator"}, run=run) == 0


class FakeReg:
    def __init__(self, deny=0, fail=False):
        self.deny = deny
        self.fail = fail
        self.writes = []

    def read(self):
        return self.deny

    def write(self, deny):
        if self.fail:
            raise PermissionError("access denied")
        self.deny = int(deny)
        self.writes.append(int(deny))


def test_rdp_blocked_until_connected():
    reg = FakeReg(deny=0)
    guard = prehook.RdpGuard(reg.read, reg.write)
    guard.block()
    guard.block()  # second attempt does not write again
    assert reg.deny == 1 and reg.writes == [1]
    guard.follow("connecting")
    guard.follow("disconnected")
    assert reg.deny == 1
    guard.follow("connected")
    assert reg.deny == 0 and reg.writes == [1, 0]


def test_rdp_already_off_is_left_off():
    reg = FakeReg(deny=1)
    guard = prehook.RdpGuard(reg.read, reg.write)
    guard.block()
    guard.follow("connected")
    assert reg.deny == 1 and reg.writes == []


def test_rdp_restored_on_pause_and_lock():
    for state in ("paused", "locked"):
        reg = FakeReg(deny=0)
        guard = prehook.RdpGuard(reg.read, reg.write)
        guard.block()
        guard.follow(state)
        assert reg.deny == 0


def test_rdp_write_failure_does_not_raise():
    reg = FakeReg(deny=0, fail=True)
    guard = prehook.RdpGuard(reg.read, reg.write)
    guard.block()
    assert not guard.blocked


def test_before_connect_respects_flags(monkeypatch):
    from vpn_auto.config import Config
    reg = FakeReg(deny=0)
    logoffs = []
    monkeypatch.setattr(prehook, "rdp_guard", prehook.RdpGuard(reg.read, reg.write))
    monkeypatch.setattr(prehook, "logoff_others", lambda: logoffs.append(1))
    prehook.before_connect(Config(logoff_others=False, block_rdp=False))
    assert reg.writes == [] and logoffs == []
    prehook.before_connect(Config(logoff_others=True, block_rdp=True))
    assert reg.writes == [1] and logoffs == [1]


# --- sessions after connect, then RDP on --------------------------------------

class Recorder:
    """Fake registry + firewall + session maker that log every step in order."""

    def __init__(self, deny=0, hold=False):
        self.deny = deny
        self.events = []
        self.hold = hold  # create_all waits until stopped
        self.started = threading.Event()

    def read(self):
        return self.deny

    def write(self, deny):
        self.deny = int(deny)
        self.events.append(f"rdp={'off' if deny else 'on'}")

    def fw_block(self):
        self.events.append("fw-block")
        return True

    def fw_unblock(self, quiet=False):
        self.events.append("fw-unblock")
        return True

    def accounts(self, skip):
        self.skip = skip
        return ["ketoan1", "ketoan2"]

    def create_all(self, names, password, stop):
        self.events.append(f"create:{','.join(names)}:{password}")
        self.started.set()
        if self.hold:
            stop.wait(5)
        return names, []

    def close_all(self):
        self.events.append("close-windows")

    def guard(self, users=frozenset({"administrator"})):
        return prehook.RdpGuard(self.read, self.write, maker=self, accounts=self.accounts,
                                fw_block=self.fw_block, fw_unblock=self.fw_unblock, users=lambda: set(users))


def _cfg(**kw):
    from vpn_auto.config import Config
    values = dict(logoff_others=True, block_rdp=True, create_sessions=True, session_password="pw")
    values.update(kw)
    return Config(**values)


def _connect(monkeypatch, rec, cfg, users=frozenset({"administrator"})):
    guard = rec.guard(users)
    monkeypatch.setattr(prehook, "rdp_guard", guard)
    monkeypatch.setattr(prehook, "logoff_others", lambda: rec.events.append("logoff"))
    prehook.before_connect(cfg)
    return guard


def _wait(guard):
    guard._worker.join(5)
    assert not guard.busy()


def test_flow_logoff_rdp_off_vpn_sessions_then_rdp_on(monkeypatch):
    monkeypatch.setenv("USERNAME", "vpnadmin")
    rec = Recorder(deny=0)
    guard = _connect(monkeypatch, rec, _cfg(), users={"administrator", "dangdung"})
    guard.follow("connecting")
    assert rec.events == ["close-windows", "logoff", "rdp=off"]
    guard.follow("connected")
    _wait(guard)
    assert rec.events == ["close-windows", "logoff", "rdp=off",
                          "fw-block", "rdp=on", "create:ketoan1,ketoan2:pw", "fw-unblock"]
    assert {"administrator", "vpnadmin", "dangdung"} <= rec.skip
    assert rec.deny == 0 and not guard.blocked
    guard.follow("connected")  # later ticks: nothing more
    assert rec.events[-1] == "fw-unblock"


def test_rdp_stays_off_while_sessions_are_created(monkeypatch):
    rec = Recorder(deny=0, hold=True)
    guard = _connect(monkeypatch, rec, _cfg())
    guard.follow("connected")
    assert rec.started.wait(5)
    assert "fw-unblock" not in rec.events and guard.blocked  # outsiders still blocked
    guard.follow("paused")  # does not cut the job short
    assert guard.busy()
    guard.shutdown()  # exit mid-job: job puts RDP back off, drops the rule; exit turns RDP on
    assert rec.events[-4:] == ["rdp=off", "fw-unblock", "fw-unblock", "rdp=on"]
    assert rec.deny == 0 and not guard.blocked


def test_no_password_restores_rdp_right_away(monkeypatch):
    rec = Recorder(deny=0)
    guard = _connect(monkeypatch, rec, _cfg(session_password=""))
    guard.follow("connected")
    assert not guard.busy()
    assert rec.events == ["close-windows", "logoff", "rdp=off", "rdp=on"]


def test_sessions_disabled_restores_rdp_right_away(monkeypatch):
    rec = Recorder(deny=0)
    guard = _connect(monkeypatch, rec, _cfg(create_sessions=False))
    guard.follow("connected")
    assert not guard.busy() and rec.events[-1] == "rdp=on"


def test_new_attempt_cancels_running_job_and_keeps_rdp_off(monkeypatch):
    rec = Recorder(deny=0, hold=True)
    guard = _connect(monkeypatch, rec, _cfg())
    guard.follow("connected")
    assert rec.started.wait(5)
    rec.events.clear()
    prehook.before_connect(_cfg())  # VPN dropped while creating sessions: reconnect
    assert rec.events == ["rdp=off", "fw-unblock", "close-windows", "logoff"]
    assert rec.deny == 1 and guard.blocked


def test_rdp_off_before_tool_is_opened_for_sessions_then_off_again(monkeypatch):
    rec = Recorder(deny=1)
    guard = _connect(monkeypatch, rec, _cfg())
    assert not guard.blocked
    guard.follow("connected")
    _wait(guard)
    assert rec.events[-4:] == ["rdp=on", "create:ketoan1,ketoan2:pw", "rdp=off", "fw-unblock"]
    assert rec.deny == 1


def test_pause_before_connected_drops_pending_sessions(monkeypatch):
    rec = Recorder(deny=0)
    guard = _connect(monkeypatch, rec, _cfg())
    guard.follow("paused")
    guard.follow("connected")
    assert not guard.busy() and not any(e.startswith("create") for e in rec.events)
    assert rec.deny == 0
