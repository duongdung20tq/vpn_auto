"""Fake VPN through the real Cisco watchdog and RdpGuard: every RDP transition of the connect flow."""
from vpn_auto import prehook
from vpn_auto.cisco_watchdog import CiscoWatchdog
from vpn_auto.config import BACKEND_CISCO, Config
from vpn_auto.simulate import FakeVpn


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Machine:
    """Registry + firewall + session maker + logoff, recording each step in order."""

    def __init__(self, deny=0):
        self.deny = deny
        self.events = []
        self.windows = {}

    def read(self):
        return self.deny

    def write(self, deny):
        self.deny = int(deny)
        self.events.append("rdp=off" if deny else "rdp=on")

    def create_all(self, names, password, stop):
        self.events.append(f"sessions:{','.join(names)}")
        return names, []

    def close_all(self):
        pass

    def guard(self, marker=None):
        return prehook.RdpGuard(self.read, self.write, maker=self, accounts=lambda skip: ["ketoan1", "ketoan2"],
                                fw_block=lambda: True, fw_unblock=lambda quiet=False: True, users=lambda: set(),
                                marker=marker, ready=lambda stop: 0.0)


def _setup(monkeypatch, machine, clock, marker=None, **fake_kw):
    guard = machine.guard(marker)
    monkeypatch.setattr(prehook, "rdp_guard", guard)
    monkeypatch.setattr(prehook, "logoff_others", lambda: machine.events.append("logoff"))
    cfg = Config(backend=BACKEND_CISCO, server="vpn-gia-lap", username="u", password="p", pin="0",
                 network_check=False, state_poll=0.0, backoff_base=5.0, session_password="pw")
    fake = FakeVpn(clock=clock, **fake_kw)
    return guard, fake, CiscoWatchdog(fake, cfg, clock=clock, reachable=lambda s: True)


def _tick(dog, guard, clock, seconds=1.0):
    clock.now += seconds
    state = dog.tick().state
    if guard._worker:
        guard._worker.join(5)
    return state


def test_connect_drop_reconnect_turns_rdp_off_then_on(monkeypatch):
    clock, machine = Clock(), Machine()
    guard, fake, dog = _setup(monkeypatch, machine, clock, connect_seconds=10)
    assert _tick(dog, guard, clock) == "connecting"
    assert machine.events == ["logoff", "rdp=off"] and machine.deny == 1
    assert _tick(dog, guard, clock, 5) == "connecting" and machine.deny == 1
    assert _tick(dog, guard, clock, 6) == "connected"
    assert machine.events == ["logoff", "rdp=off", "rdp=on", "sessions:ketoan1,ketoan2"]
    assert machine.deny == 0 and not guard.blocked

    fake.drop()
    assert _tick(dog, guard, clock) == "connecting"
    assert machine.deny == 1 and machine.events[-2:] == ["logoff", "rdp=off"]
    assert _tick(dog, guard, clock, 11) == "connected"
    assert machine.deny == 0 and machine.events[-1] == "sessions:ketoan1,ketoan2"


def test_failed_attempts_keep_rdp_off_until_connected(monkeypatch):
    clock, machine = Clock(), Machine()
    guard, fake, dog = _setup(monkeypatch, machine, clock, connect_seconds=2, fail_first=1)
    _tick(dog, guard, clock)
    assert _tick(dog, guard, clock, 3) == "disconnected" and machine.deny == 1
    assert _tick(dog, guard, clock, 6) == "connecting" and machine.deny == 1
    assert _tick(dog, guard, clock, 3) == "connected" and machine.deny == 0
    assert machine.events.count("rdp=off") == 1  # a retry does not toggle RDP again


def test_disconnect_button_turns_rdp_on(monkeypatch):
    clock, machine = Clock(), Machine()
    guard, fake, dog = _setup(monkeypatch, machine, clock, connect_seconds=10)
    _tick(dog, guard, clock)
    assert machine.deny == 1
    dog.disconnect()
    assert _tick(dog, guard, clock) == "paused"
    assert machine.deny == 0 and not any(e.startswith("sessions") for e in machine.events)


def test_killed_run_then_new_run_turns_rdp_back_on(monkeypatch, tmp_path):
    clock, machine, marker = Clock(), Machine(), tmp_path / "rdp_off"
    guard, fake, dog = _setup(monkeypatch, machine, clock, marker=lambda: marker, connect_seconds=10)
    _tick(dog, guard, clock)
    assert machine.deny == 1 and marker.exists()  # killed here: RDP stays off on disk

    guard, fake, dog = _setup(monkeypatch, machine, clock, marker=lambda: marker, connect_seconds=10)
    guard.recover()
    _tick(dog, guard, clock)
    assert _tick(dog, guard, clock, 11) == "connected"
    assert machine.deny == 0 and not marker.exists()
    assert machine.events[-2:] == ["rdp=on", "sessions:ketoan1,ketoan2"]


def test_default_sim_mode_creates_sessions_without_touching_rdp(monkeypatch):
    from vpn_auto import simulate
    guard = simulate.keep_rdp_guard()
    touched, created = [], []

    class Maker:
        windows = {}

        def create_all(self, names, password, stop):
            created.append((list(names), password))
            return names, []

        def close_all(self):
            pass

    guard.maker, guard._accounts, guard._users = Maker(), (lambda skip: ["ketoan1"]), (lambda: set())
    guard._ready = lambda stop: 0.0
    guard._write = lambda deny: touched.append(("rdp", deny))
    guard._fw_block = lambda: touched.append("fw-block") or True
    guard._fw_unblock = lambda quiet=False: touched.append("fw-unblock") or True
    monkeypatch.setattr(prehook, "rdp_guard", guard)
    monkeypatch.setattr(prehook, "logoff_others", lambda: touched.append("logoff"))
    prehook.before_connect(Config(block_rdp=False, logoff_others=True, create_sessions=True, session_password="pw"))
    guard.follow("connected")
    guard._worker.join(5)
    assert created == [(["ketoan1"], "pw")]
    assert ("rdp", True) not in touched and ("rdp", False) not in touched  # registry never written
    assert touched.count("logoff") == 1
