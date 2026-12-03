"""Read-only journal statistics for the selected local or SSH host."""
import datetime
import json
import queue
import re
import threading
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from collections import Counter
from . import Remote, JournalTimeline, AIDiagnostics
from .WarpJournal import effective_priority, message_text
from .JournalUnitTypes import display_sender

PERIODS = {"Last 10 minutes": "-10min", "Last hour": "-1h", "Last 24 hours": "-24h", "Last 7 days": "-7d", "Current boot": None, "All retained": None}
LEVELS = ("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE", "INFO", "DEBUG")

def format_occurrence(bounds):
    """Show a single timestamp or the first/last occurrence in viewer local time."""
    if not bounds:
        return "Time unavailable"
    first, last = (datetime.datetime.fromtimestamp(value / 1e6).strftime("%Y-%m-%d %H:%M:%S") for value in bounds)
    return first if first == last else f"First: {first} | Last: {last}"


def scan(connection, period, namespace, custom_since=None):
    cmd = ["journalctl", "--no-pager", "--all", "--output=json",
           "--output-fields=PRIORITY,MESSAGE,SYSLOG_IDENTIFIER,_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT,_COMM"]
    since = custom_since if custom_since is not None else PERIODS[period]
    if since:
        cmd.append("--since=" + since)
    elif period == "Current boot":
        cmd.append("--boot=0")
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    counts = Counter()
    repeated = Counter()
    senders = Counter()
    occurrences = {}
    events = Counter()
    canonical = {}
    first_stamp = last_stamp = None
    skipped = 0
    with Remote.stream(connection, cmd, timeout=120) as (lines, state):
        for line in lines:
            try:
                item = json.loads(line)
                level = effective_priority(item)
                counts[level] += 1
                try:
                    stamp = int(item['__REALTIME_TIMESTAMP'])
                    seconds = stamp / 1e6
                    datetime.datetime.fromtimestamp(seconds)
                    first_stamp = seconds if first_stamp is None else min(first_stamp, seconds)
                    last_stamp = seconds if last_stamp is None else max(last_stamp, seconds)
                except (KeyError, ValueError, TypeError, OverflowError, OSError):
                    stamp = None
                if level <= 4:
                    sender = display_sender(item)
                    msg = message_text(item.get("MESSAGE", ""))
                    key = (level, sender, msg)
                    key = canonical.setdefault(key, key)
                    repeated[key] += 1
                    senders[(level, sender)] += 1
                    if stamp is None:
                        continue
                    events[(int(seconds), key)] += 1
                    first, last = occurrences.get(key, (stamp, stamp))
                    occurrences[key] = (min(first, stamp), max(last, stamp))
            except (ValueError, TypeError, KeyError):
                skipped += 1
    failed = Remote.run(connection, ["systemctl", "--failed", "--no-pager", "--plain", "--no-legend"], timeout=15)
    timeline = JournalTimeline.build(((stamp, *key, count) for (stamp, key), count in events.items()), first_stamp, last_stamp, since)
    return counts, repeated, senders, occurrences, timeline, skipped, state["stderr"], failed.stdout.strip() if failed.returncode == 0 else (failed.stderr.strip() or "Failed-unit check unavailable")

class StatusWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.connection = app.connection
        self.namespace = app.namespace.get()
        self.title("System Status - " + app.connection_label.get())
        self.geometry("1000x650")
        self.minsize(600, 400)
        self.results = queue.Queue()
        self.period = tk.StringVar(value="Last 24 hours")
        self.summary = tk.StringVar(value="Ready")
        self.error_summary = tk.StringVar()
        self.warning_summary = tk.StringVar()
        bar = ttk.Frame(self, padding=8)
        bar.pack(fill="x")
        ttk.Label(bar, text="Host: " + app.connection_label.get() + "   Namespace: " + self.namespace).pack(side="left")
        self.run_button = ttk.Button(bar, text="Scan", command=self.start)
        self.run_button.pack(side="right")
        self.custom_since = None
        self.previous_period = self.period.get()
        self.period_menu = ttk.Combobox(bar, textvariable=self.period, values=list(PERIODS) + ["Custom..."], state="readonly", width=24)
        self.period_menu.pack(side="right", padx=6)
        self.period_menu.bind("<<ComboboxSelected>>", self.select_period)
        summary_bar = ttk.Frame(self, padding=8)
        summary_bar.pack(fill="x")
        ttk.Label(summary_bar, textvariable=self.summary).pack(side="left")
        ttk.Label(summary_bar, textvariable=self.error_summary, style="Error.TLabel").pack(side="left", padx=(8, 0))
        ttk.Label(summary_bar, textvariable=self.warning_summary, style="Warning.TLabel").pack(side="left", padx=(8, 0))
        self.timeline = JournalTimeline.Timeline(self, app)
        self.timeline.pack(fill="x")
        frame = ttk.Frame(self, padding=8)
        frame.pack(fill="both", expand=True)
        self.view = tk.Text(frame, wrap="none", font=app.log_font, state="disabled")
        scroll = ttk.Scrollbar(frame, command=self.view.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self.view.xview)
        self.view.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.view.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        bg, fg = ("#171a20", "#d9dce1") if app.dark else ("#ffffff", "#202020")
        self.view.configure(background=bg, foreground=fg)
        self.view.tag_configure("error", foreground="#ff8585" if app.dark else "#a00000")
        self.view.tag_configure("warning", foreground="#e8c46d" if app.dark else "#805200")
        for key in ("plus", "equal", "KP_Add"):
            self.bind("<Control-" + key + ">", lambda e: app.zoom(1))
        for key in ("minus", "KP_Subtract"):
            self.bind("<Control-" + key + ">", lambda e: app.zoom(-1))
        self.bind("<Control-0>", lambda e: app.zoom(0))
        self.view.bind("<Control-Button-4>", lambda e: app.zoom(1))
        self.view.bind("<Control-Button-5>", lambda e: app.zoom(-1))
        self.view.bind("<Control-MouseWheel>", app.zoom_wheel)
        self.view.bind("<Control-a>", self.select_all)
        self.view.bind("<Control-c>", self.copy_selected)
        footer = ttk.Frame(self, padding=6)
        footer.pack(fill="x")
        ttk.Button(footer, text="Copy all", command=lambda: app.clipboard(self.view.get("1.0", "end-1c"))).pack(side="right")
        self.ai_button = ttk.Button(footer, text="AI Diagnostics", command=self.open_ai, state="disabled")
        self.ai_button.pack(side="right", padx=6)
        self.start()

    def open_ai(self):
        report = f"Namespace: {self.namespace}\n{self.summary.get()} | {self.error_summary.get()} | {self.warning_summary.get()}\n\n"
        report += self.view.get("1.0", "end-1c")
        AIDiagnostics.AIWindow(self, self.app, report)

    def select_all(self, event=None):
        self.view.tag_add("sel", "1.0", "end-1c")
        return "break"

    def copy_selected(self, event=None):
        if self.view.tag_ranges("sel"):
            self.app.clipboard(self.view.get("sel.first", "sel.last"))
        return "break"

    def select_period(self, event=None):
        selection = self.period.get()
        if selection == "Custom...":
            value = simpledialog.askstring("Custom time",
                "Time since: 5min / 2h / 3d\nOr YYYY-MM-DD HH:MM:SS",
                parent=self)
            if not value or not value.strip():
                self.period.set(self.previous_period)
                return
            value = value.strip()
            if re.fullmatch(r"[+-]?\d+\s*(?:min|m|h|d|s|w)", value):
                value = "-" + value.lstrip("+-").replace(" ", "")
            else:
                try:
                    date = datetime.datetime.fromisoformat(value)
                    if date.tzinfo is not None:
                        raise ValueError
                    value = "@" + str(int(date.timestamp()))
                except (ValueError, OverflowError, OSError):
                    messagebox.showerror("Custom time", "Enter a duration or a valid local date/time.", parent=self)
                    self.period.set(self.previous_period)
                    return
            self.custom_since = value
            selection = "Since " + (datetime.datetime.fromtimestamp(int(value[1:])).strftime("%Y-%m-%d %H:%M:%S") if value.startswith("@") else value)
            self.period_menu.configure(values=list(PERIODS) + [selection, "Custom..."])
            self.period.set(selection)
        self.previous_period = selection

    def start(self):
        self.ai_button.configure(state="disabled")
        self.run_button.configure(state="disabled")
        self.period_menu.configure(state="disabled")
        period = self.period.get()
        custom_since = self.custom_since if period not in PERIODS else None
        self.timeline.set_data(None)
        self.summary.set("Scanning " + period + "...")
        self.error_summary.set("")
        self.warning_summary.set("")
        def worker():
            try:
                self.results.put((period, scan(self.connection, period, self.namespace, custom_since), None))
            except Exception as exc:
                self.results.put((period, None, str(exc)))
        threading.Thread(target=worker, daemon=True).start()
        self.after(100, self.poll)

    def poll(self):
        try:
            period, data, error = self.results.get_nowait()
        except queue.Empty:
            self.after(100, self.poll)
            return
        self.run_button.configure(state="normal")
        self.period_menu.configure(state="readonly")
        self.view.configure(state="normal")
        self.view.delete("1.0", "end")
        def line(value="", tag=""):
            self.view.insert("end", value + "\n", tag)
        if error:
            self.summary.set("Scan failed")
            line(error, "error")
        else:
            self.ai_button.configure(state="normal")
            counts, repeated, senders, occurrences, timeline, skipped, notice, failed = data
            self.timeline.set_data(timeline)
            errors = sum(counts[i] for i in range(4))
            warnings = counts[4]
            self.summary.set(f"{period} | {sum(counts.values())} entries")
            self.error_summary.set(f"{errors} errors")
            self.warning_summary.set(f"{warnings} warnings")
            line("JOURNAL PRIORITIES")
            for i, name in enumerate(LEVELS):
                line(f"{name:8} {counts[i]:>10,}", "error" if i <= 3 else "warning" if i == 4 else "")
            line()
            line("CURRENT FAILED SYSTEM UNITS")
            line(failed or "No failed units reported.")
            line()
            line("TOP 20 SOURCES BY SEVERITY AND COUNT")
            for (level, sender), count in senders.most_common(20):
                line(f"{count:>8,}  {LEVELS[level]:6}  {sender}", "error" if level <= 3 else "warning")
            line()
            line("TOP 30 REPEATED ERROR / WARNING MESSAGES (local time)")
            for (level, sender, msg), count in repeated.most_common(30):
                display_msg = msg.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\r")
                line(f"{count:>8,}  {LEVELS[level]:6}  {sender}: {display_msg}", "error" if level <= 3 else "warning")
                line(" " * 18 + format_occurrence(occurrences.get((level, sender, msg))))
            line()
            line("Counts describe accessible journal entries, not unique faults or a health verdict.")
            if skipped:
                line(f"Skipped unreadable records: {skipped}", "warning")
            if notice:
                line(notice, "warning")
        self.view.configure(state="disabled")
