import pytest

from vpn_auto import prehook


class NoSessions:
    """Stand-in for SessionMaker: never starts mstsc."""

    def __init__(self):
        self.created = []
        self.closed = 0

    def create_all(self, names, password, stop):
        self.created.append((list(names), password))
        return list(names), []

    def close_all(self):
        self.closed += 1


@pytest.fixture(scope="session")
def tk_root():
    # One Tk() for the whole test run, shared by every window test: creating the Tcl interpreter
    # again after destroying one is flaky on this machine (intermittent "couldn't read
    # ttk/panedwindow.tcl" / "ttk/button.tcl" although the files are there).
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture(autouse=True)
def _no_real_session_changes(monkeypatch):
    """Tests must never log off sessions, toggle Remote Desktop, touch the firewall or open mstsc."""
    state = {"deny": 0}
    monkeypatch.setattr(prehook, "rdp_guard", prehook.RdpGuard(
        read=lambda: state["deny"], write=lambda deny: state.update(deny=int(deny)),
        maker=NoSessions(), accounts=lambda skip: [], fw_block=lambda: True,
        fw_unblock=lambda quiet=False: True, users=lambda: set(), ready=lambda stop: 0.0))
    monkeypatch.setattr(prehook, "logoff_others", lambda: 0)
    monkeypatch.setattr(prehook, "current_session_id", lambda: 0)  # session 0 never shows in quser
