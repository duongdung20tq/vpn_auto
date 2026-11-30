"""Window of RdpRelay.exe: forward Remote Desktop from this machine to VPN machines of its subnet."""
import collections
import logging
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from types import SimpleNamespace

from . import relay

TITLE = "RDP Relay"
POLL_MS = 300
REFRESH_SECONDS = 5.0
HISTORY_SIZE = 200
STATE_UP = "Đang chuyển tiếp"
STATE_TARGET_DOWN = "Máy đích chưa mở cổng"
TARGET_DOWN_WHY = " (VPN Auto đang kết nối VPN / tạo phiên, hoặc máy đích tắt)"
STATE_NOT_RUNNING = "Chưa chạy - kiểm tra dịch vụ IP Helper"
STATE_GONE = "Đã tắt chuyển tiếp này"
SELECT_FIRST = "Chọn một dòng trong danh sách trước."

log = logging.getLogger(__name__)


def default_system():
    """Everything the window touches on the machine; tests pass a fake instead."""
    return SimpleNamespace(list_rules=relay.list_rules, tcp_table=relay.tcp_table, reachable=relay.reachable,
                           enable=relay.enable, disable=relay.disable, own_ipv4=relay.own_ipv4,
                           is_admin=relay.is_admin, host_name=relay.host_name)


def fmt_time(ts, now):
    """HH:MM:SS for today, dd/mm HH:MM for an earlier day, '?' when unknown."""
    if ts is None:
        return "?"
    t = time.localtime(ts)
    return time.strftime("%H:%M:%S" if t[:3] == time.localtime(now)[:3] else "%d/%m %H:%M", t)


def fmt_duration(seconds):
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"


def state_text(up, ok):
    return STATE_NOT_RUNNING if not up else (STATE_UP if ok else STATE_TARGET_DOWN)


def _tree(parent, columns, height):
    tree = ttk.Treeview(parent, columns=[c for c, _, _ in columns], show="headings", height=height)
    for col, text, width in columns:
        tree.heading(col, text=text)
        tree.column(col, width=width, anchor="w")
    return tree


class _QueueHandler(logging.Handler):
    def __init__(self, sink):
        super().__init__(logging.INFO)
        self.sink = sink
        self.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))

    def emit(self, record):
        self.sink.put(self.format(record))


class RelayWindow:
    def __init__(self, root, system=None, auto_refresh=True, clock=time.time):
        self.root = root
        self.sys = system or default_system()
        self.clock = clock
        self.calls = queue.Queue()     # callables to run on the Tk thread
        self.log_lines = queue.Queue()
        self.rows = []                 # last snapshot: [(rule, listening, target ok, {client ip: since})]
        self.own = self.sys.own_ipv4()
        self.names = relay.NameCache(lookup=self.sys.host_name)
        self.history = collections.deque(maxlen=HISTORY_SIZE)  # (port, ip, since, until), oldest first
        self.details = {}              # listen port -> open DetailWindow
        self._seen = {}                # listen port -> {client ip: since} at the last refresh
        self._wake = threading.Event()
        self._closed = threading.Event()
        self._suggesting = False
        self._port_touched = False
        self._handler = _QueueHandler(self.log_lines)
        logging.getLogger().addHandler(self._handler)

        root.title("RDP Relay - chuyển tiếp Remote Desktop tới máy chạy VPN")
        root.minsize(820, 540)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        if auto_refresh:
            threading.Thread(target=self._refresh_loop, name="relay-refresh", daemon=True).start()
        root.after(POLL_MS, self._drain)

    @property
    def rules(self):
        return [rule for rule, *_ in self.rows]

    # --- layout ----------------------------------------------------------------

    def _build(self):
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(3, weight=1)

        if not self.sys.is_admin():
            ttk.Label(outer, foreground="#d23232", wraplength=640,
                      text="Chưa chạy bằng quyền Administrator: không bật/tắt được chuyển tiếp. "
                           "Chuột phải RdpRelay.exe -> Run as administrator.").grid(row=0, column=0, sticky="w")

        add = ttk.LabelFrame(outer, text="Bật chuyển tiếp tới máy chạy VPN", padding=10)
        add.grid(row=1, column=0, sticky="we", pady=(6, 8))
        add.columnconfigure(1, weight=1)
        self.target = tk.StringVar()
        self.port = tk.StringVar()
        self.target.trace_add("write", lambda *_: self._suggest_port())
        self.port.trace_add("write", lambda *_: self._on_port_typed())
        ttk.Label(add, text="IP máy chạy VPN").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=4)
        ttk.Entry(add, textvariable=self.target).grid(row=0, column=1, sticky="we", pady=4)
        ttk.Label(add, text="vd: 10.15.83.37", foreground="#777").grid(row=0, column=2, sticky="w", padx=8)
        ttk.Label(add, text="Cổng mở trên máy này").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=4)
        ttk.Entry(add, textvariable=self.port, width=10).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(add, text="tự gợi ý 33800 + số cuối IP", foreground="#777").grid(row=1, column=2, sticky="w", padx=8)
        ttk.Button(add, text="Bật chuyển tiếp", command=self._enable).grid(row=2, column=0, sticky="w", pady=(6, 0))

        live = ttk.LabelFrame(outer, text="Đang chuyển tiếp", padding=10)
        live.grid(row=2, column=0, sticky="we")
        live.columnconfigure(0, weight=1)
        self.tree = _tree(live, (("port", "Cổng mở", 70), ("name", "Tên máy đích", 200), ("ip", "IP máy đích", 120),
                                 ("state", "Trạng thái", 300), ("count", "Đang remote", 90)), height=5)
        self.tree.grid(row=0, column=0, sticky="we")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._update_hint())
        self.tree.bind("<Double-1>", lambda _: self._open_details())
        buttons = ttk.Frame(live)
        buttons.grid(row=1, column=0, sticky="we", pady=(8, 0))
        ttk.Button(buttons, text="Xem chi tiết", command=self._open_details).pack(side="left")
        ttk.Button(buttons, text="Copy lệnh remote", command=self._copy).pack(side="left", padx=6)
        ttk.Button(buttons, text="Làm mới", command=self._wake.set).pack(side="left")
        ttk.Button(buttons, text="Tắt dòng đã chọn", command=self._disable).pack(side="right")
        self.hint = ttk.Label(live, text="", font=("Consolas", 10))
        self.hint.grid(row=2, column=0, sticky="w", pady=(8, 0))

        logs = ttk.LabelFrame(outer, text="Nhật ký", padding=10)
        logs.grid(row=3, column=0, sticky="nsew", pady=(8, 0))
        logs.columnconfigure(0, weight=1)
        logs.rowconfigure(0, weight=1)
        self.log = tk.Text(logs, height=6, state="disabled", font=("Consolas", 9))
        self.log.grid(row=0, column=0, sticky="nsew")

        ttk.Label(outer, foreground="#777", wraplength=780,
                  text="Đóng app KHÔNG tắt chuyển tiếp: Windows vẫn chuyển tiếp, kể cả sau khi khởi động lại máy. "
                       "Muốn dừng: chọn dòng rồi bấm Tắt. Máy này không được bật VPN. Khi remote, đăng nhập bằng "
                       "tài khoản của máy đích. Nhấp đúp một dòng để xem máy nào đang remote qua."
                  ).grid(row=4, column=0, sticky="w", pady=(8, 0))

    # --- form ------------------------------------------------------------------

    def _suggest_port(self):
        port = relay.suggest_port(self.target.get())
        if port and not self._port_touched:
            self._suggesting = True
            self.port.set(str(port))
            self._suggesting = False

    def _on_port_typed(self):
        if not self._suggesting:
            self._port_touched = bool(self.port.get().strip())

    # --- actions ---------------------------------------------------------------

    def _background(self, job):
        def work():
            try:
                job()
            except relay.RelayError as exc:
                self.calls.put(lambda: messagebox.showerror(TITLE, str(exc), parent=self.root))
            except Exception:
                log.exception("Lỗi khi bật/tắt chuyển tiếp")
            finally:
                self._wake.set()
        threading.Thread(target=work, name="relay-action", daemon=True).start()

    def _enable(self):
        try:
            table = self.sys.tcp_table()
            target, port, target_port = relay.check(
                self.target.get(), self.port.get(), relay.RDP_PORT, self.sys.list_rules(), self.own,
                in_use=lambda p: relay.listening(p, table))
        except relay.RelayError as exc:
            messagebox.showerror(TITLE, str(exc), parent=self.root)
            return
        rule = relay.Rule(relay.LISTEN_ALL, port, target, target_port)
        self._background(lambda: self.sys.enable(rule))
        self._port_touched = False

    def _selected(self):
        sel = self.tree.selection()
        rules = self.rules
        port = int(sel[0]) if sel else (rules[0].listen_port if len(rules) == 1 else None)
        return next((r for r in rules if r.listen_port == port), None)

    def _disable(self):
        rule = self._selected()
        if rule is None:
            messagebox.showinfo(TITLE, SELECT_FIRST, parent=self.root)
            return
        if messagebox.askyesno(TITLE, f"Tắt chuyển tiếp cổng {rule.listen_port} -> {self.target_label(rule)}?\n"
                               "Người đang remote qua cổng này sẽ bị ngắt.", parent=self.root):
            self._background(lambda: self.sys.disable(rule))

    def command(self, rule):
        return f"mstsc /v:{relay.pick_own(self.own, rule.target)}:{rule.listen_port}"

    def copy_command(self, rule):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.command(rule))

    def _copy(self):
        rule = self._selected()
        if rule is None:
            messagebox.showinfo(TITLE, SELECT_FIRST, parent=self.root)
            return
        self.copy_command(rule)

    def _open_details(self):
        rule = self._selected()
        if rule is None:
            messagebox.showinfo(TITLE, SELECT_FIRST, parent=self.root)
            return
        detail = self.details.get(rule.listen_port)
        if detail is None:
            detail = self.details[rule.listen_port] = DetailWindow(self, rule)
        detail.update(self._row(rule.listen_port))
        detail.top.lift()
        return detail

    # --- live state ------------------------------------------------------------

    def snapshot(self):
        """[(rule, listening, target reachable or None, {client ip: since})] - runs off the Tk thread."""
        table = self.sys.tcp_table()
        rows = []
        for rule in self.sys.list_rules():
            up = relay.listening(rule.listen_port, table)
            ok = self.sys.reachable(rule.target, rule.target_port) if up else None
            rows.append((rule, up, ok, relay.clients(rule.listen_port, table)))
        return rows

    def _refresh_loop(self):
        while not self._closed.is_set():
            try:
                rows = self.snapshot()
                self.calls.put(lambda rows=rows: self.show(rows))  # at once, with the names known so far
                ips = {rule.target for rule, *_ in rows} | {ip for *_, who in rows for ip in who}
                self.names.resolve(ips)  # slow only for IPs not seen before
                self.calls.put(lambda rows=rows: (self.track(rows), self.show(rows)))
            except Exception:
                log.exception("Không đọc được trạng thái chuyển tiếp")
            self._wake.wait(REFRESH_SECONDS)
            self._wake.clear()

    def name(self, ip):
        return self.names.get(ip)

    def label(self, ip):
        return relay.label(ip, self.name(ip))

    def target_label(self, rule):
        port = "" if rule.target_port == relay.RDP_PORT else f":{rule.target_port}"
        return relay.label(f"{rule.target}{port}", self.name(rule.target))

    def since(self, port, ip, who):
        """When `ip` started remoting through `port`: Windows' connection time, else first seen."""
        return who.get(ip) or self._seen.get(port, {}).get(ip)

    def track(self, rows):
        """Log who starts / stops remoting through each port and keep the history (Tk thread)."""
        now = self.clock()
        present = set()
        for rule, _, _, who in rows:
            port = rule.listen_port
            before = self._seen.get(port, {})
            current = {ip: who[ip] or before.get(ip) or now for ip in who}
            for ip in sorted(set(current) - set(before)):
                log.info("Cổng %d: %s bắt đầu remote vào %s lúc %s", port, self.label(ip),
                         self.target_label(rule), fmt_time(current[ip], now))
            for ip in sorted(set(before) - set(current)):
                self._left(port, ip, before[ip], now)
            self._seen[port] = current
            present.add(port)
        for port in set(self._seen) - present:  # forwarding turned off: everyone on it is gone
            for ip, since in self._seen.pop(port).items():
                self._left(port, ip, since, now)

    def _left(self, port, ip, since, now):
        self.history.append((port, ip, since, now))
        log.info("Cổng %d: %s đã ngắt sau %s", port, self.label(ip), fmt_duration(now - since))

    def _row(self, port):
        return next((row for row in self.rows if row[0].listen_port == port), None)

    def show(self, rows):
        selected = self.tree.selection()
        self.rows = rows
        self.tree.delete(*self.tree.get_children())
        for rule, up, ok, who in rows:
            port = "" if rule.target_port == relay.RDP_PORT else f":{rule.target_port}"
            self.tree.insert("", "end", iid=str(rule.listen_port), values=(
                rule.listen_port, self.name(rule.target) or "-", f"{rule.target}{port}", state_text(up, ok),
                f"{len(who)} máy" if who else "-"))
        keep = [iid for iid in selected if self.tree.exists(iid)]
        if keep:
            self.tree.selection_set(keep)
        self._update_hint()
        for port, detail in list(self.details.items()):
            detail.update(self._row(port))

    def _update_hint(self):
        rule = self._selected() or (self.rules[0] if self.rules else None)
        self.hint.configure(text=f"Từ máy khác remote bằng:  {self.command(rule)}" if rule else
                            "Chưa có chuyển tiếp nào. Nhập IP máy chạy VPN rồi bấm Bật chuyển tiếp.")

    def _drain(self):
        while not self.calls.empty():
            self.calls.get_nowait()()
        lines = []
        while not self.log_lines.empty():
            lines.append(self.log_lines.get_nowait())
        if lines:
            self.log.configure(state="normal")
            self.log.insert("end", "\n".join(lines) + "\n")
            self.log.configure(state="disabled")
            self.log.see("end")
        if not self._closed.is_set():
            self.root.after(POLL_MS, self._drain)

    def close(self):
        self._closed.set()
        self._wake.set()
        logging.getLogger().removeHandler(self._handler)
        self.root.destroy()


class DetailWindow:
    """One forwarding: the machines remoting through it now, and the ones that left since the app opened."""

    def __init__(self, owner, rule):
        self.owner = owner
        self.rule = rule
        self.top = tk.Toplevel(owner.root)
        self.top.title(f"Chi tiết cổng {rule.listen_port}")
        self.top.minsize(640, 440)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(self.top, padding=12)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)
        frame.rowconfigure(4, weight=1)

        self.header = ttk.Label(frame, font=("Segoe UI", 11, "bold"))
        self.header.grid(row=0, column=0, sticky="w")
        self.state = ttk.Label(frame)
        self.state.grid(row=1, column=0, sticky="w", pady=(4, 0))
        cmd = ttk.Frame(frame)
        cmd.grid(row=2, column=0, sticky="we", pady=(6, 8))
        self.cmd = ttk.Label(cmd, font=("Consolas", 10))
        self.cmd.pack(side="left")
        ttk.Button(cmd, text="Copy", command=lambda: owner.copy_command(self.rule)).pack(side="left", padx=8)

        now_box = ttk.LabelFrame(frame, text="Đang remote qua", padding=8)
        now_box.grid(row=3, column=0, sticky="nsew")
        now_box.columnconfigure(0, weight=1)
        now_box.rowconfigure(0, weight=1)
        self.current = _tree(now_box, (("name", "Tên máy", 220), ("ip", "IP", 130),
                                       ("since", "Bắt đầu lúc", 120), ("duration", "Đã remote", 100)), height=5)
        self.current.grid(row=0, column=0, sticky="nsew")

        past_box = ttk.LabelFrame(frame, text="Đã remote rồi ngắt (từ lúc mở app)", padding=8)
        past_box.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
        past_box.columnconfigure(0, weight=1)
        past_box.rowconfigure(0, weight=1)
        self.past = _tree(past_box, (("name", "Tên máy", 200), ("ip", "IP", 120), ("since", "Bắt đầu", 100),
                                     ("until", "Kết thúc", 100), ("duration", "Thời lượng", 90)), height=5)
        self.past.grid(row=0, column=0, sticky="nsew")

        ttk.Button(frame, text="Đóng", command=self.close).grid(row=5, column=0, sticky="e", pady=(8, 0))

    def update(self, row):
        owner, port, now = self.owner, self.rule.listen_port, self.owner.clock()
        if row is not None:
            self.rule = row[0]
        self.header.configure(text=f"Cổng {port}  →  {owner.target_label(self.rule)}")
        state = state_text(row[1], row[2]) if row else STATE_GONE
        self.state.configure(text="Trạng thái: " + state + (TARGET_DOWN_WHY if state == STATE_TARGET_DOWN else ""))
        self.cmd.configure(text=f"Từ máy khác remote bằng:  {owner.command(self.rule)}")

        who = row[3] if row else {}
        self.current.delete(*self.current.get_children())
        for ip in who:
            since = owner.since(port, ip, who)
            self.current.insert("", "end", values=(owner.name(ip) or "-", ip, fmt_time(since, now),
                                                   fmt_duration(now - since) if since else "?"))

        self.past.delete(*self.past.get_children())
        for p, ip, since, until in reversed(owner.history):
            if p == port:
                self.past.insert("", "end", values=(owner.name(ip) or "-", ip, fmt_time(since, now),
                                                    fmt_time(until, now), fmt_duration(until - since)))

    def close(self):
        self.owner.details.pop(self.rule.listen_port, None)
        self.top.destroy()


def run():
    root = tk.Tk()
    RelayWindow(root)
    root.mainloop()
