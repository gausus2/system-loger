"""System Loger: Linux log viewer with optional explicit service editing."""
import datetime
import webbrowser
import shutil
import os
import shlex
from pathlib import Path
import glob
import re
import json
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, filedialog, messagebox, simpledialog
from .JournalUnitTypes import display_sender, manager_unit_label, unit_type
from .WarpJournal import message_text, effective_priority
from .LogHighlight import classify_line
from . import LnavColors, Appearance, Remote, SystemStatus, AIDiagnostics, DesktopIcons, FindLog

VERSION = "0.1.35"
VERSION_DATE = "2026-12-13"
VERSION_NOTE = "Use systemctl edit --full for full service unit editing instead of --force."
README_URL = "https://github.com/gausus2/system-loger/blob/main/README.md"



def build_info():
    """Read the revision captured by install.sh; support running from Git too."""
    folder = Path(__file__).resolve().parent
    try:
        commit, date = (folder / "build-info.txt").read_text(encoding="utf-8").splitlines()[:2]
        return commit, date
    except (OSError, ValueError):
        try:
            result = subprocess.run(["git", "-C", str(folder), "show", "-s", "--format=%H%n%cs", "HEAD"], capture_output=True, text=True, timeout=2, check=True)
            commit, date = result.stdout.splitlines()[:2]
            return commit, date
        except (OSError, ValueError, subprocess.SubprocessError):
            return "unknown", "unknown"


LEVELS = ("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE", "INFO", "DEBUG")

# Namespace discovery reused from System Monitoring Center (GPL-3.0).
def discover_namespaces():
    """Find named journals from journal directories and journald instances."""
    found = set()
    for root in ("/var/log/journal", "/run/log/journal"):
        for path in glob.glob(root + "/*.*"):
            name = path.rsplit("/", 1)[-1]
            if re.fullmatch(r"[0-9a-fA-F]{32}\.[A-Za-z0-9_.-]+", name):
                found.add(name.split(".", 1)[1])
    try:
        result = subprocess.run(
            ["systemctl", "list-units", "--all", "--type=service",
             "--plain", "--no-legend", "systemd-journald@*.service"],
            capture_output=True, text=True, timeout=2, check=False,
        )
        for line in result.stdout.splitlines():
            unit = line.split(None, 1)[0] if line.strip() else ""
            match = re.fullmatch(r"systemd-journald@([A-Za-z0-9_.-]+)\.service", unit)
            if match:
                found.add(match.group(1))
    except (OSError, subprocess.TimeoutExpired):
        pass
    return sorted(found, key=str.casefold)


def discover_users(connection, namespace="Default"):
    """Account names plus numeric UIDs present in accessible journal records."""
    users = {}
    commands = [["getent", "passwd"], ["loginctl", "list-users", "--no-legend", "--no-pager"]]
    journal = ["journalctl", "--no-pager", "--quiet", "--field=_UID"]
    if namespace != "Default":
        journal.append("--namespace=" + namespace)
    commands.append(journal)
    for index, cmd in enumerate(commands):
        try:
            result = Remote.run(connection, cmd, timeout=12 if connection else 5)
            if result.returncode:
                continue
            for line in result.stdout.splitlines():
                if index == 0:
                    parts = line.split(":")
                    if len(parts) >= 3 and parts[2].isdigit():
                        users[int(parts[2])] = parts[0]
                elif index == 1:
                    parts = line.split()
                    if len(parts) >= 2 and parts[0].isdigit():
                        users.setdefault(int(parts[0]), parts[1])
                elif line.strip().isdigit():
                    users.setdefault(int(line.strip()), "UID")
        except (OSError, subprocess.TimeoutExpired):
            continue
    # Regular user IDs first, then system accounts; alphabetical in each group.
    return dict(sorted(users.items(), key=lambda item: (item[0] < 1000, item[1].casefold(), item[0])))


USER_UNIT_FIELDS = ("_SYSTEMD_USER_UNIT", "USER_UNIT", "_SYSTEMD_UNIT", "UNIT", "OBJECT_SYSTEMD_USER_UNIT", "OBJECT_SYSTEMD_UNIT")


def discover_units(source, namespace, connection=None, user_uid=None):
    """Combine installed, loaded and historical journal unit names."""
    found = {}
    if source == "File":
        return {}
    manager = ["systemctl", "--full"] + (["--user"] if source == "User" else [])
    journal = ["journalctl", "--no-pager", "--quiet"]
    if source != "User":
        journal.append("--system")
    elif user_uid is not None:
        journal.append("_UID=" + str(user_uid))
    if namespace != "Default":
        journal.append("--namespace=" + namespace)
    commands = [
        manager + ["list-unit-files", "--no-legend", "--no-pager"],
        manager + ["list-units", "--all", "--plain", "--no-legend", "--no-pager"],
    ]
    fields = USER_UNIT_FIELDS if source == "User" else ("_SYSTEMD_UNIT", "UNIT", "OBJECT_SYSTEMD_UNIT")
    if source == "User":
        # Read the same UID-filtered records as the log view, instead of relying
        # on journalctl --field enumeration with matches.
        cmd = journal + ["--all", "--output=json", "--output-fields=" + ",".join(fields)]
        try:
            with Remote.stream(connection, cmd, timeout=120) as (lines, state):
                for line in lines:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    for field in fields:
                        name = item.get(field)
                        if isinstance(name, str) and re.fullmatch(r"[^/\s]+\.[a-z][a-z0-9-]*", name):
                            found.setdefault(name, {})
        except (OSError, subprocess.TimeoutExpired, RuntimeError):
            pass  # Retain any units already discovered before an interrupted read.
        return dict(sorted(found.items(), key=lambda item: (not item[0].endswith(".service"), item[0].casefold())))
    commands += [journal + ["--field=" + field] for field in fields]
    for cmd in commands:
        try:
            run = Remote.run(connection, cmd, timeout=12 if connection else 5)
            if run.returncode:
                continue
            for line in run.stdout.splitlines():
                parts = line.split()
                if parts and re.fullmatch(r"[^/\s]+\.[a-z][a-z0-9-]*", parts[0]):
                    states = found.setdefault(parts[0], {})
                    if "list-unit-files" in cmd and len(parts) >= 2:
                        states["enabled"] = parts[1]
                    elif "list-units" in cmd and len(parts) >= 4:
                        states["active"] = parts[2]
                        states["sub"] = parts[3]
        except (OSError, subprocess.TimeoutExpired):
            continue
    return dict(sorted(found.items(), key=lambda item: (not item[0].endswith(".service"), item[0].casefold())))


def journal_command(source, boot, since, priority, unit, namespace, search, count, first=False, until="", file_path=None, user_uid=None):
    cmd = ["journalctl", "--no-pager", "--all", "--output=json"]
    if count is not None:
        cmd.append("--lines=" + ("+" if first else "") + str(count))
    if search and not first and count is not None:
        cmd.append("--reverse")
    if file_path is not None:
        cmd.append("--file=" + glob.escape(file_path))
        namespace = "Default"
    elif source == "Kernel":
        cmd.append("--dmesg")
    elif source != "User":
        cmd.append("--system")
    if boot != "All":
        cmd.append("--boot="+boot)
    for key, value in (("since", since), ("until", until), ("priority", priority),
                       ("namespace", namespace), ("grep", search)):
        if value and (key != "priority" or value != "All") and (key != "namespace" or value != "Default"):
            cmd.append("--"+key+"="+value)
    names = [name for name in ([unit] if isinstance(unit, str) else unit) if name]
    if source == "User":
        uid_match = ["_UID=" + str(user_uid)] if user_uid is not None else []
        if names:
            # OR across journal fields, AND with the selected UID in every group.
            for index, field in enumerate(USER_UNIT_FIELDS):
                if index:
                    cmd.append("+")
                cmd.extend(field + "=" + name for name in names)
                cmd.extend(uid_match)
        else:
            cmd.extend(uid_match)
    else:
        cmd.extend("--unit=" + name for name in names)
    return cmd

def monotonic_prefix(item):
    """Journal receipt time since boot, stored in integer microseconds."""
    try:
        value = int(item["__MONOTONIC_TIMESTAMP"])
        if value >= 0:
            seconds, micros = divmod(value, 1000000)
            hours, remainder = divmod(seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            return f"[{hours:04d}:{minutes:02d}:{seconds:02d}.{micros:06d}]  "
    except (KeyError, TypeError, ValueError):
        pass
    return "[----:--:--.------]  "


def read_journal(cmd, connection=None, show_user=False, user_names=None, include_unit=False, timeout=None, monotonic=False):
    if show_user and user_names is None:
        user_names = {}
    if show_user and not user_names:
        try:
            accounts = Remote.run(connection, ["getent", "passwd"], timeout=12 if connection else 5)
            if accounts.returncode == 0:
                for line in accounts.stdout.splitlines():
                    parts = line.split(":")
                    if len(parts) >= 3 and parts[2].isdigit():
                        user_names[parts[2]] = parts[0]
        except (OSError, subprocess.TimeoutExpired):
            pass
    rows = []
    with Remote.stream(connection, cmd, timeout=timeout if timeout is not None else (60 if connection else 30)) as (lines, state):
        for line in lines:
            try:
                item = json.loads(line)
                stamp = datetime.datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"])/1e6).strftime("%Y-%m-%d %H:%M:%S")
                level = effective_priority(item)
                msg = message_text(item.get("MESSAGE", ""))
                user_prefix = ""
                if show_user:
                    uid = str(item.get("_UID", "?"))
                    name = user_names.get(uid)
                    user_prefix = f"[{name or ('UID ' + uid)}]  "
                boot_time = monotonic_prefix(item) if monotonic else ""
                row = (f"{boot_time}{stamp}  {LEVELS[level]:6}  {user_prefix}{display_sender(item)}: {msg}", "error" if level <= 3 else "warning" if level == 4 else "notice" if level == 5 else "normal")
                if include_unit:
                    unit = manager_unit_label(item) or item.get("_SYSTEMD_UNIT")
                    if unit_type(unit) not in ("service", "mount", "socket", "timer", "target", "device", "swap", "path", "automount", "slice", "scope") or not re.fullmatch(r"[A-Za-z0-9_:@.\\-]+", unit or "") or unit.startswith("-"):
                        unit = None
                    row += (unit,)
                rows.append(row)
            except (ValueError, KeyError, TypeError, OverflowError, OSError):
                continue
    if "--reverse" in cmd:
        rows.reverse()
    return rows

def is_journal_file(path):
    with open(path, "rb") as stream:
        return stream.read(8) == b"LPKSHHRH"


def read_file(path, count, search, first=False, journal_cmd=None, monotonic=False):
    from collections import deque
    from itertools import islice
    import gzip
    import re
    if is_journal_file(path):
        if journal_cmd is None:
            journal_cmd = journal_command("File", "All", "", "All", (), "Default", search, count, first, file_path=path)
        return read_journal(journal_cmd, monotonic=monotonic)
    pattern = re.compile(search, re.IGNORECASE) if search else None
    with open(path, "rb") as probe:
        compressed = probe.read(2) == b"\x1f\x8b"
    opener = gzip.open if compressed else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as stream:
        matches = (line.rstrip("\n") for line in stream if not pattern or pattern.search(line))
        lines = list(islice(matches, count)) if first else deque(matches, maxlen=count)
    return [(line, classify_line(line)) for line in lines]

class TimeRangeDialog(simpledialog.Dialog):
    def __init__(self, parent):
        self.result = None
        super().__init__(parent, title="Between")

    def body(self, frame):
        now = datetime.datetime.now()
        fmt = "%Y-%m-%d %H:%M:%S"
        ttk.Label(frame, text="YYYY-MM-DD HH:MM:SS (local time)").grid(row=0, column=0, columnspan=2, pady=5)
        self.start = ttk.Entry(frame, width=24)
        self.end = ttk.Entry(frame, width=24)
        for row, label, entry, value in (
            (1, "From", self.start, now - datetime.timedelta(hours=1)),
            (2, "To", self.end, now),
        ):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=5, pady=3)
            entry.grid(row=row, column=1, padx=5, pady=3)
            entry.insert(0, value.strftime(fmt))
        return self.start

    def validate(self):
        try:
            start = datetime.datetime.fromisoformat(self.start.get().strip())
            end = datetime.datetime.fromisoformat(self.end.get().strip())
            if start.tzinfo or end.tzinfo or start > end:
                raise ValueError
        except ValueError:
            messagebox.showerror("Between", "Enter valid local dates and times, From <= To.", parent=self)
            return False
        self.result = (start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S"))
        return True


class UnitPicker(tk.Toplevel):
    """Searchable multi-select; changing search never clears checked units."""
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.selected = set(app.active_units)
        self.query = tk.StringVar()
        self.summary = tk.StringVar()
        self.title("Select units")
        self.geometry("850x550")
        self.minsize(480, 300)
        self.transient(app.root)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda event: self.close())
        header = ttk.Frame(self, padding=8)
        header.pack(fill="x")
        ttk.Label(header, text="Search units / status").pack(side="left")
        search = ttk.Entry(header, textvariable=self.query)
        search.pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(header, text="Clear search", command=lambda: self.query.set("")).pack(side="left")
        pane = ttk.Frame(self, padding=(8, 0))
        pane.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(pane, columns=("unit", "status"), show="headings", selectmode="extended")
        self.tree.heading("unit", text="Unit")
        self.tree.heading("status", text="Status")
        self.tree.column("unit", width=540, minwidth=200)
        self.tree.column("status", width=220, minwidth=100)
        scroll = ttk.Scrollbar(pane, command=self.tree.yview)
        horizontal = ttk.Scrollbar(pane, orient="horizontal", command=self.tree.xview)
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.tree.bind("<Button-1>", self.click)
        self.tree.bind("<space>", self.toggle_focused)
        self.tree.bind("<Control-c>", self.copy_rows)
        self.tree.bind("<Control-a>", self.select_visible)
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Copy selected", command=self.copy_rows)
        menu.add_command(label="Copy all", command=lambda: self.copy_rows(all_rows=True))
        self.tree.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        bottom = ttk.Frame(self, padding=8)
        bottom.pack(fill="x")
        ttk.Label(bottom, textvariable=self.summary).pack(side="left")
        ttk.Button(bottom, text="Clear all", command=self.clear).pack(side="left", padx=8)
        ttk.Button(bottom, text="Apply", command=self.apply).pack(side="right")
        ttk.Button(bottom, text="Cancel", command=self.close).pack(side="right", padx=5)
        self.query.trace_add("write", lambda *args: self.render())
        self.render()
        search.focus_set()

    def render(self):
        self.tree.delete(*self.tree.get_children())
        names = self.app.matching_units(self.query.get())
        for name in names:
            status = self.app.unit_label(name).split("  [", 1)[-1].rstrip("]")
            self.tree.insert("", "end", iid=name,
                             values=(("☑ " if name in self.selected else "☐ ") + name, status))
        loading = self.app.unit_context() in self.app.unit_jobs
        self.summary.set(f"{len(self.selected)} selected · {len(names)} shown" + (" · Loading..." if loading else ""))

    def toggle(self, name):
        if not name:
            return
        if name in self.selected:
            self.selected.remove(name)
        else:
            self.selected.add(name)
        self.tree.set(name, "unit", ("☑ " if name in self.selected else "☐ ") + name)
        self.summary.set(f"{len(self.selected)} selected · {len(self.tree.get_children())} shown")

    def click(self, event):
        name = self.tree.identify_row(event.y)
        if name and self.tree.identify_column(event.x) == "#1" and not (event.state & 5):
            self.toggle(name)

    def toggle_focused(self, event=None):
        self.toggle(self.tree.focus())
        return "break"

    def select_visible(self, event=None):
        self.tree.selection_set(self.tree.get_children())
        return "break"

    def copy_rows(self, event=None, all_rows=False):
        names = self.tree.get_children() if all_rows else self.tree.selection()
        self.app.clipboard("\n".join(name + "\t" + self.tree.set(name, "status") for name in names))
        return "break"

    def clear(self):
        self.selected.clear()
        self.render()

    def apply(self):
        self.app.apply_units(self.selected)
        self.close()

    def close(self):
        self.app.unit_dialog = None
        self.destroy()


def system_dark_theme(root):
    """Read desktop color preference, falling back to the native Tk palette."""
    commands = [
        (["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"], "scheme"),
        (["xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName"], "theme"),
        (["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"], "theme"),
    ]
    import os
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "xfce" in desktop:
        commands[0], commands[1] = commands[1], commands[0]
    for command, kind in commands:
        try:
            run = subprocess.run(command, capture_output=True, text=True, timeout=1)
            if run.returncode:
                continue
            value = run.stdout.strip().strip("'\"").lower()
            if kind == "scheme":
                if value == "prefer-dark":
                    return True
                if value == "prefer-light":
                    return False
            elif value:
                return "dark" in value or "black" in value
        except (OSError, subprocess.TimeoutExpired):
            continue
    color = ttk.Style(root).lookup("TEntry", "fieldbackground") or root.cget("background")
    try:
        red, green, blue = root.winfo_rgb(color)
        return (0.2126 * red + 0.7152 * green + 0.0722 * blue) < 32768
    except tk.TclError:
        return False


class App:
    def __init__(self, root):
        self.root = root
        root.title("System Loger " + VERSION)
        root.geometry("1150x720")
        root.minsize(650, 400)
        self.results = queue.Queue()
        self.busy = False
        self.pending_refresh = False
        self.pending_jump = None
        self.find_window = None
        self.line_units = {}
        self.path = None
        self.connection = None
        self.connection_results = queue.Queue()
        self.remote_namespaces = []
        self.connection_label = tk.StringVar(value="Local")
        self.connection_pending = False
        self.saved_connections = Remote.load_connections()
        self.connection_generation = 0
        config = Appearance.load()
        self.appearance = config
        self.auto_scale = float(root.tk.call("tk", "scaling"))
        self.system_fonts = {name: tkfont.nametofont(name).cget("size") for name in tkfont.names(root) if name.startswith("Tk")}
        self.icon_buttons = []
        self.icons = None
        self.apply_display_settings()
        self.theme_mode = tk.StringVar(value=config["log"])
        self.gui_mode = tk.StringVar(value=config["gui"])
        self.system_dark = system_dark_theme(root)
        self.gui_theme = Appearance.GuiTheme(root)
        self.dark = self.system_dark if self.theme_mode.get() == "System" else self.theme_mode.get() == "Dark"
        self.syntax_colors = tk.BooleanVar(value=True)
        self.monotonic_time = tk.BooleanVar(value=False)
        self.live = False
        self.live_job = None
        self.source = tk.StringVar(value="System")
        self.user_choice = tk.StringVar(value="All users")
        self.user_map = {}
        self.user_results = queue.Queue()
        self.user_jobs = set()
        self.boot = tk.StringVar(value="0")
        self.since = tk.StringVar(value="All")
        self.since_value = ""
        self.until_value = ""
        self.previous_since = "All"
        self.time_presets = {"All": "", "Last 5 minutes": "-5min", "Last 15 minutes": "-15min",
                             "Last 30 minutes": "-30min", "Last 1 hour": "-1h", "Last 3 hours": "-3h",
                             "Last 6 hours": "-6h", "Last 12 hours": "-12h", "Last 24 hours": "-24h",
                             "Last 2 days": "-2d", "Last 7 days": "-7d", "Last 30 days": "-30d"}
        self.time_choices = list(self.time_presets) + ["Custom...", "Between..."]
        self.priority = tk.StringVar(value="All")
        self.unit = tk.StringVar(value="All units")
        self.active_units = []
        self.unit_dialog = None
        self.unit_cache = {}
        self.unit_jobs = set()
        self.unit_results = queue.Queue()
        self.namespace = tk.StringVar(value="Default")
        self.search = tk.StringVar()
        self.count = tk.StringVar(value="All")
        self.line_choices = ["All", "First 10", "First 100", "First 1000",
                             "Last 10", "Last 100", "Last 1000", "Custom..."]
        self.previous_count = "All"
        self.status = tk.StringVar(value="Ready")
        hostbar = ttk.Frame(root, padding=(8, 5, 8, 0))
        hostbar.pack(fill="x")
        self.icon_button(hostbar, "Open log", "document-open", self.open_file).pack(side="left")
        self.ssh_menu = tk.Menu(hostbar, tearoff=False)
        ssh_button = ttk.Menubutton(hostbar, text="SSH...", menu=self.ssh_menu)
        self.icon_buttons.append((ssh_button, "network-server"))
        ssh_button.pack(side="right")
        self.refresh_ssh_menu()
        self.icon_button(hostbar, "Local", "computer", lambda: self.set_connection(None)).pack(side="right", padx=4)
        toolbar = ttk.Frame(root, padding=8)
        toolbar.pack(fill="x")
        fields = [("Source", self.source, ["System", "Kernel", "User"], 10),
                  ("Boot", self.boot, ["All", "0", "-1", "-2", "-3"], 6),
                  ("Since", self.since, self.time_choices, 22),
                  ("Priority", self.priority, ["All", "emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"], 9),
                  ("Unit", self.unit, ["All"], 24),
                  ("Namespace", self.namespace, ["Default", "*"], 14),
                  ("Lines", self.count, self.line_choices, 13)]
        self.unit_font = tkfont.nametofont("TkDefaultFont").copy()
        self.unit_font.configure(size=max(8, abs(self.unit_font.cget("size")) - 2))
        for i, (label, var, values, width) in enumerate(fields):
            row = 2 if var is self.unit else 0
            column = 0 if var is self.unit else i - (1 if i > 4 else 0)
            span = 6 if var is self.unit else 1
            ttk.Label(toolbar, text=label).grid(row=row, column=column, sticky="w", padx=3, pady=(4, 0) if row else 0)
            widget = ttk.Combobox(toolbar, textvariable=var, values=values, width=width, state="readonly") if values else ttk.Entry(toolbar, textvariable=var, width=width)
            if var is self.unit:
                widget.destroy()
                widget = ttk.Button(toolbar, textvariable=self.unit, command=self.open_unit_choices)
                self.unit_menu = widget
            if var is self.namespace:
                self.namespace_menu = widget
                widget.configure(postcommand=self.refresh_namespaces)
                widget.bind("<<ComboboxSelected>>", lambda e: self.change_unit_context())
            if var is self.source:
                widget.bind("<<ComboboxSelected>>", lambda e: self.change_unit_context())
            if var is self.since:
                self.since_menu = widget
                widget.bind("<<ComboboxSelected>>", self.select_time)
            if var is self.count:
                self.lines_menu = widget
                widget.bind("<<ComboboxSelected>>", self.select_lines)
            widget.grid(row=row + 1, column=column, columnspan=span, sticky="ew", padx=3)
        self.user_row = ttk.Frame(toolbar)
        ttk.Label(self.user_row, text="User").pack(side="left", padx=3)
        self.user_menu = ttk.Combobox(self.user_row, textvariable=self.user_choice, values=["All users"], state="readonly", width=32, postcommand=self.load_users)
        self.user_menu.pack(side="left", fill="x", expand=True, padx=3)
        self.user_menu.bind("<<ComboboxSelected>>", lambda e: self.change_unit_context())
        toolbar.columnconfigure(2, weight=1)
        bar = ttk.Frame(root, padding=(8, 0, 8, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Filter / regex").pack(side="left")
        entry = ttk.Entry(bar, textvariable=self.search)
        entry.pack(side="left", fill="x", expand=True, padx=5)
        entry.bind("<Return>", lambda e: self.refresh())
        for label, fn in (("Refresh", self.refresh),
                          ("Copy all", self.copy_all), ("Export", self.export),
                          ):
            self.icon_button(bar, label, {"Refresh": "view-refresh", "Copy all": "edit-copy", "Export": "document-save"}[label], fn).pack(side="left", padx=2)
        ttk.Checkbutton(bar, text="Colors", variable=self.syntax_colors, command=self.apply_theme).pack(side="left", padx=2)
        ttk.Checkbutton(bar, text="Boot time", variable=self.monotonic_time, command=self.request_refresh).pack(side="left", padx=2)
        self.live_button = self.icon_button(bar, "Auto refresh", "media-playback-start", self.toggle_live)
        self.live_button.pack(side="left", padx=2)
        panel = ttk.Frame(root)
        panel.pack(fill="both", expand=True, padx=8)
        self.log_font = tkfont.nametofont("TkFixedFont").copy()
        self.default_font_size = self.log_font.cget("size")
        self.apply_display_settings()
        self.view = tk.Text(panel, wrap="none", font=self.log_font, undo=False)
        self.log_header = tk.Canvas(panel, highlightthickness=0, bd=0)
        self.header_label = self.log_header.create_text(0, 0, anchor="nw", font=self.log_font, text="Date / Time          Level   Unit / Process: Message")
        self.log_header.grid(row=0, column=0, sticky="ew")
        sy = ttk.Scrollbar(panel, command=self.view.yview)
        sx = ttk.Scrollbar(panel, orient="horizontal", command=self.view.xview)
        def scroll_header(first, last):
            sx.set(first, last)
            self.position_log_header(first, last)
        self.view.configure(yscrollcommand=sy.set, xscrollcommand=scroll_header, state="disabled")
        self.view.grid(row=1, column=0, sticky="nsew")
        sy.grid(row=1, column=1, sticky="ns")
        sx.grid(row=2, column=0, sticky="ew")
        self.log_header.bind("<Configure>", lambda event: self.position_log_header(*self.view.xview()))
        panel.rowconfigure(1, weight=1)
        panel.columnconfigure(0, weight=1)
        self.view.bind("<Button-3>", self.log_context_menu)
        self.view.bind("<Control-a>", self.select_all)
        self.view.bind("<Control-c>", self.copy_selected)
        root.bind("<Control-f>", self.open_find)
        for key in ("plus", "equal", "KP_Add"):
            root.bind("<Control-" + key + ">", lambda e: self.zoom(1))
        for key in ("minus", "KP_Subtract"):
            root.bind("<Control-" + key + ">", lambda e: self.zoom(-1))
        root.bind("<Control-0>", lambda e: self.zoom(0))
        self.view.bind("<Control-Button-4>", lambda e: self.zoom(1))
        self.view.bind("<Control-Button-5>", lambda e: self.zoom(-1))
        self.view.bind("<Control-MouseWheel>", self.zoom_wheel)
        self.bind_severity_navigation(self.view, self.status, main=True)
        footer = ttk.Frame(root, padding=4)
        footer.pack(fill="x")
        self.icon_button(footer, "Settings", "preferences-system", self.open_settings).pack(side="right")
        self.icon_button(footer, "System Status", "utilities-system-monitor", lambda: SystemStatus.StatusWindow(self)).pack(side="right", padx=4)
        self.icon_button(footer, "User Status", "system-users", lambda: SystemStatus.StatusWindow(self, user_mode=True)).pack(side="right", padx=4)
        self.icon_button(footer, "Find", "edit-find", self.open_find).pack(side="right", padx=4)
        self.error_count = tk.StringVar(value="Errors: —")
        self.warning_count = tk.StringVar(value="Warnings: —")
        ttk.Label(footer, textvariable=self.warning_count, padding=4, style="Warning.TLabel").pack(side="right")
        ttk.Label(footer, textvariable=self.error_count, padding=4, style="Error.TLabel").pack(side="right")
        ttk.Label(footer, text="Host:", padding=(4, 4, 0, 4)).pack(side="left")
        ttk.Label(footer, textvariable=self.connection_label, padding=(4, 4, 8, 4)).pack(side="left")
        ttk.Separator(footer, orient="vertical").pack(side="left", fill="y", pady=4)
        self.status_font = tkfont.nametofont("TkDefaultFont").copy()
        self.status_font.configure(weight="bold")
        ttk.Label(footer, textvariable=self.status, padding=4, font=self.status_font).pack(side="left", fill="x", expand=True)
        self.make_nav_hint(root).pack(fill="x")
        self.gui_theme.apply(self.gui_mode.get(), self.system_dark)
        self.apply_theme()
        self.refresh_icons()
        root.after(100, self.poll)
        self.load_units()
        self.refresh()

    def log_context_menu(self, event):
        if not hasattr(self, "log_menu"):
            self.log_menu = tk.Menu(self.root, tearoff=False)
        menu = self.log_menu
        menu.delete(0, "end")
        line = int(self.view.index(f"@{event.x},{event.y}").split(".")[0])
        context = getattr(self, "display_context", None)
        unit = self.line_units.get(line) if not self.busy and context and context[2] in ("System", "Kernel") else None
        if unit:
            connection, namespace, _ = context
            menu.add_command(label="Unit: " + unit, state="disabled")
            menu.add_command(label="Show unit status", command=lambda: self.open_unit_detail(connection, namespace, unit, False))
            menu.add_command(label="Show all unit journal entries", command=lambda: self.open_unit_detail(connection, namespace, unit, True))
            if unit.endswith(".service"):
                menu.add_separator()
                menu.add_command(label="Edit service (override)...", command=lambda: self.edit_service(connection, unit, False))
                menu.add_command(label="Edit service (--full)...", command=lambda: self.edit_service(connection, unit, True))
            menu.add_separator()
        menu.add_command(label="Copy selected", command=self.copy_selected)
        menu.add_command(label="Copy all", command=self.copy_all)
        menu.add_command(label="Select all", command=self.select_all)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def edit_service(self, connection, unit, full):
        # An interactive terminal is required for the editor and sudo prompts.
        # Never use the background, read-only SSH transport for editing.
        if not re.fullmatch(r"[A-Za-z0-9_:@.\\-]+\.service", unit) or unit.startswith("-"):
            return
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
        # Prefer the system terminal interface on Debian/Ubuntu.
        default_terminal = shutil.which("x-terminal-emulator")
        if default_terminal:
            terminal = os.path.realpath(default_terminal)
        elif shutil.which("xdg-terminal-exec"):
            terminal = "xdg-terminal-exec"
        elif "xfce" in desktop and shutil.which("exo-open"):
            terminal = "exo-open"
        else:
            messagebox.showerror("Edit service", "No default terminal launcher found (exo-open, xdg-terminal-exec or x-terminal-emulator).", parent=self.root)
            return
        edit = ["sudo", "systemctl", "edit"]
        if full:
            edit.append("--full")
        edit += ["--", unit]
        host = "Local"
        if connection:
            target, port = connection
            host = target + (":" + str(port) if port else "")
            if target.startswith("root@"):
                edit = edit[1:]
            argv = ["ssh", "-tt", "-o", "ConnectTimeout=5"]
            if port:
                argv += ["-p", str(port)]
            argv += ["--", target, shlex.join(edit)]
        else:
            argv = edit
        mode_note = ("Edit the complete unit file (systemd may create a full replacement in /etc/systemd/system). "
                     if full else "Edit a drop-in override file. ")
        if not messagebox.askyesno("Edit service",
                f"Host: {host}\nCommand: {shlex.join(edit)}\n\n"
                + mode_note +
                "This can modify systemd configuration. Changes are saved only if you save in the editor. "
                "The service will not be restarted automatically by System Loger. Continue?",
                parent=self.root):
            return
        # Pass the editor command directly to the preferred terminal launcher.
        env = os.environ.copy()
        warnings = env.get("PYTHONWARNINGS", "")
        env["PYTHONWARNINGS"] = (warnings + "," if warnings else "") + "ignore::SyntaxWarning"
        try:
            terminal_name = os.path.basename(terminal)
            if terminal_name == "exo-open":
                launch = [terminal, "--launch", "TerminalEmulator", shlex.join(argv)]
            elif terminal_name in ("xdg-terminal-exec", "gnome-terminal", "kgx"):
                launch = [terminal, "--"] + argv
            elif terminal_name in ("terminator", "xfce4-terminal", "mate-terminal", "lxterminal", "tilix", "qterminal"):
                launch = [terminal, "-e", shlex.join(argv)]
            else:
                # Debian x-terminal-emulator convention: -e followed by argv.
                launch = [terminal, "-e"] + argv
            process = subprocess.Popen(launch, env=env)
        except OSError as exc:
            messagebox.showerror("Edit service", str(exc), parent=self.root)
            return
        results = queue.Queue()
        def watch_terminal():
            results.put(process.wait())
        def check_terminal():
            try:
                rc = results.get_nowait()
            except queue.Empty:
                self.root.after(250, check_terminal)
                return
            if rc != 0:
                messagebox.showerror("Terminal startup / exit", f"{terminal} exited with code {rc}.", parent=self.root)
        threading.Thread(target=watch_terminal, daemon=True).start()
        self.root.after(250, check_terminal)

    def open_unit_detail(self, connection, namespace, unit, journal):
        # Use the host and namespace of the displayed entry, not current filters.
        host = connection[0] + (":" + str(connection[1]) if connection[1] else "") if connection else "Local"
        if journal:
            cmd = ["journalctl", "--no-pager", "--all", "--output=json", "--unit=" + unit]
            if namespace != "Default":
                cmd.append("--namespace=" + namespace)
        else:
            cmd = ["systemctl", "--no-pager", "--full", "status", "--", unit]
        win = tk.Toplevel(self.root)
        win.title(("Unit journal" if journal else "Unit status") + " - " + unit + " - " + host)
        win.geometry("950x600")
        status = tk.StringVar(value="Reading " + ("all retained journal entries..." if journal else "current status..."))
        ttk.Label(win, textvariable=status, padding=6).pack(fill="x")
        frame = ttk.Frame(win, padding=6)
        frame.pack(fill="both", expand=True)
        view = tk.Text(frame, wrap="none", font=self.log_font, state="disabled")
        self.apply_log_theme(view)
        sy = ttk.Scrollbar(frame, command=view.yview)
        sx = ttk.Scrollbar(frame, orient="horizontal", command=view.xview)
        view.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        view.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        footer = ttk.Frame(win, padding=6)
        footer.pack(fill="x")
        ttk.Button(footer, text="Copy all", command=lambda: self.clipboard(view.get("1.0", "end-1c"))).pack(side="right")
        self.make_nav_hint(footer).pack(side="left")
        def select_all(event):
            view.tag_add("sel", "1.0", "end-1c")
            return "break"
        view.bind("<Control-a>", select_all)
        for key in ("plus", "equal", "KP_Add"):
            win.bind("<Control-" + key + ">", lambda e: self.zoom(1))
        for key in ("minus", "KP_Subtract"):
            win.bind("<Control-" + key + ">", lambda e: self.zoom(-1))
        win.bind("<Control-0>", lambda e: self.zoom(0))
        view.bind("<Control-Button-4>", lambda e: self.zoom(1))
        view.bind("<Control-Button-5>", lambda e: self.zoom(-1))
        view.bind("<Control-MouseWheel>", self.zoom_wheel)
        self.bind_severity_navigation(view, status)
        results = queue.Queue()
        monotonic = self.monotonic_time.get()
        def worker():
            try:
                if journal:
                    rows = read_journal(cmd, connection, timeout=120, monotonic=monotonic)
                    rc = 0
                else:
                    result = Remote.run(connection, cmd, timeout=20)
                    output = result.stdout + ("\n" + result.stderr if result.stderr else "")
                    rows = [(line, classify_line(line)) for line in output.splitlines()]
                    rc = result.returncode
                if not rows:
                    rows = [("No output.", "normal")]
                results.put(([(line, tag, tuple(LnavColors.spans(line))) for line, tag in rows], rc))
            except Exception as exc:
                results.put(([(str(exc), "error", ())], -1))
        def render(rows, rc, offset=0):
            import time
            deadline = time.monotonic() + .015
            view.configure(state="normal")
            while offset < len(rows):
                line, tag, spans = rows[offset]
                start = view.index("end-1c")
                view.insert("end", line + "\n", tag)
                for a, b, style in spans:
                    view.tag_add("syntax_" + style, f"{start}+{a}c", f"{start}+{b}c")
                offset += 1
                if time.monotonic() >= deadline:
                    break
            view.configure(state="disabled")
            if offset < len(rows):
                status.set(f"Rendering {offset}/{len(rows)} entries...")
                win.after(5, lambda: render(rows, rc, offset))
            else:
                status.set("Complete" if rc == 0 else "Command exit code: " + str(rc) + " (see output)")
        def poll():
            try:
                rows, rc = results.get_nowait()
            except queue.Empty:
                win.after(100, poll)
                return
            render(rows, rc)
        threading.Thread(target=worker, daemon=True).start()
        win.after(100, poll)

    def refresh_ssh_menu(self):
        self.ssh_menu.delete(0, "end")
        for connection in self.saved_connections:
            label = connection[0] + (":" + str(connection[1]) if connection[1] else "")
            self.ssh_menu.add_command(label=label, command=lambda c=connection: self.connect_ssh(c))
        if self.saved_connections:
            self.ssh_menu.add_separator()
        self.ssh_menu.add_command(label="New SSH connection...", command=self.open_connection)
        if self.saved_connections:
            remove = tk.Menu(self.ssh_menu, tearoff=False)
            for connection in self.saved_connections:
                label = connection[0] + (":" + str(connection[1]) if connection[1] else "")
                remove.add_command(label=label, command=lambda c=connection: self.remove_connection(c))
            self.ssh_menu.add_cascade(label="Remove saved connection", menu=remove)
            self.ssh_remove_menu = remove

    def remove_connection(self, connection):
        updated = [c for c in self.saved_connections if c != connection]
        try:
            Remote.save_connections(updated)
        except OSError as exc:
            messagebox.showerror("SSH connections", str(exc), parent=self.root)
            return
        self.saved_connections = updated
        self.refresh_ssh_menu()

    def remember_connection(self, connection):
        if connection in self.saved_connections:
            return
        updated = self.saved_connections + [connection]
        try:
            Remote.save_connections(updated)
        except OSError as exc:
            messagebox.showwarning("SSH connections", "Connected, but could not save connection: " + str(exc), parent=self.root)
            return
        self.saved_connections = updated
        self.refresh_ssh_menu()

    def connect_ssh(self, connection):
        if self.connection_pending:
            return
        self.connection_pending = True
        generation = self.connection_generation
        self.status.set("Connecting to " + connection[0] + "...")
        def worker():
            try:
                result = Remote.run(connection, ["journalctl", "--version"], timeout=15)
                if result.returncode:
                    raise RuntimeError(result.stderr.strip() or "SSH or journalctl failed")
                self.connection_results.put((generation, connection, [], None))
            except Exception as exc:
                self.connection_results.put((generation, connection, [], str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def open_connection(self):
        if self.connection_pending:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("SSH connection")
        dialog.transient(self.root)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        host = tk.StringVar(value=self.connection[0] if self.connection else "")
        port = tk.StringVar(value=str(self.connection[1] or "") if self.connection else "")
        for row, (label, value) in enumerate((("Host / user@host", host), ("Port (optional)", port))):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Entry(frame, textvariable=value, width=32).grid(row=row, column=1, padx=5)
        ttk.Label(frame, text="Uses SSH keys / agent and known_hosts.").grid(row=2, column=0, columnspan=2, pady=6)
        def connect():
            try:
                connection = Remote.target(host.get(), port.get())
            except ValueError as exc:
                messagebox.showerror("SSH", str(exc), parent=dialog)
                return
            dialog.destroy()
            self.connect_ssh(connection)
        ttk.Button(frame, text="Connect", command=connect).grid(row=3, column=1, sticky="e")
        ttk.Button(frame, text="Cancel", command=dialog.destroy).grid(row=3, column=0)
        dialog.grab_set()

    def set_connection(self, connection, refresh=True):
        self.pending_jump = None
        self.connection_generation += 1
        if self.live:
            self.toggle_live()
        self.connection = connection
        self.remote_namespaces = []
        self.connection_label.set(connection[0] + (":" + str(connection[1]) if connection[1] else "") if connection else "Local")
        self.source.set("System")
        self.user_choice.set("All users")
        self.user_map = {}
        self.user_menu.configure(values=["All users"])
        self.user_row.grid_remove()
        self.namespace.set("Default")
        self.active_units = []
        self.unit.set("All units")
        self.unit_cache.clear()
        self.view.configure(state="normal")
        self.view.delete("1.0", "end")
        self.view.configure(state="disabled")
        self.load_units(force=True)
        if connection:
            generation = self.connection_generation
            def worker():
                try:
                    names = Remote.namespaces(connection)
                except Exception:
                    names = []
                self.connection_results.put((generation, connection, names, "namespaces"))
            threading.Thread(target=worker, daemon=True).start()
        if refresh:
            self.request_refresh()

    def selected_uid(self):
        return self.user_map.get(self.user_choice.get()) if self.source.get() == "User" else None

    def load_users(self):
        key = (self.connection_generation, self.connection, self.namespace.get())
        if key in self.user_jobs:
            return
        self.user_jobs.add(key)
        def worker():
            self.user_results.put((key, discover_users(key[1], key[2])))
        threading.Thread(target=worker, daemon=True).start()

    def unit_context(self):
        return self.source.get(), self.namespace.get(), self.connection, self.selected_uid()

    def load_units(self, force=False):
        key = self.unit_context()
        if key in self.unit_jobs or (key in self.unit_cache and not force):
            return
        self.unit_jobs.add(key)
        def worker():
            self.unit_results.put((key, discover_units(*key)))
        threading.Thread(target=worker, daemon=True).start()

    def change_unit_context(self):
        if self.source.get() == "User":
            self.user_row.grid(row=4, column=0, columnspan=6, sticky="ew", pady=(4, 0))
            self.load_users()
        else:
            self.user_row.grid_remove()
        self.unit.set("All units")
        self.active_units = []
        self.load_units()
        self.request_refresh()

    def request_refresh(self):
        if self.busy:
            self.pending_refresh = True
        else:
            self.refresh()

    def matching_units(self, query=""):
        needle = query.strip().casefold()
        names = self.unit_cache.get(self.unit_context(), {})
        if not needle or needle == "all":
            matches = list(names)
        else:
            matches = [name for name in names if needle in name.casefold() or needle in self.unit_label(name).casefold()]

        def sort_key(name):
            states = names[name]
            failed = states.get("active") == "failed" or states.get("sub") == "failed"
            enabled = states.get("enabled") in ("enabled", "enabled-runtime")
            return (0 if failed else 1 if enabled else 2,
                    not name.endswith(".service"), name.casefold())

        return sorted(matches, key=sort_key)

    def unit_label(self, name):
        states = self.unit_cache.get(self.unit_context(), {}).get(name, {})
        active, sub = states.get("active"), states.get("sub")
        runtime = "failed" if active == "failed" else sub or active
        status = " / ".join(x for x in (states.get("enabled"), runtime) if x)
        return name + "  [" + (status or "unknown") + "]"

    def open_unit_choices(self):
        if self.unit_dialog is not None:
            self.unit_dialog.lift()
            return
        self.load_units(force=True)
        dialog = UnitPicker(self)
        self.unit_dialog = dialog
        dialog.grab_set()

    def apply_units(self, names):
        self.active_units = sorted(names, key=str.casefold)
        self.unit.set(", ".join(self.active_units) if self.active_units else "All units")
        self.request_refresh()

    def select_time(self, event=None):
        selection = self.since.get()
        if selection in self.time_presets:
            start, end = self.time_presets[selection], ""
        elif selection == "Custom...":
            value = simpledialog.askstring(
                "Custom time", "5min / 2h / 3d\nOr: YYYY-MM-DD HH:MM:SS",
                parent=self.root)
            if value is None or not value.strip():
                self.since.set(self.previous_since)
                return
            start = value.strip()
            if re.fullmatch(r"\d+\s*(?:min|m|h|d|s|w)", start):
                start = "-" + start.replace(" ", "")
            end = ""
            selection = "Since " + start
        elif selection == "Between...":
            dialog = TimeRangeDialog(self.root)
            if dialog.result is None:
                self.since.set(self.previous_since)
                return
            start, end = dialog.result
            selection = start + " — " + end
        else:
            return
        self.since_value, self.until_value = start, end
        self.previous_since = selection
        choices = self.time_choices if selection in self.time_choices else self.time_choices + [selection]
        self.since_menu.configure(values=choices)
        self.since.set(selection)
        self.request_refresh()

    def select_lines(self, event=None):
        selection = self.count.get()
        if selection == "Custom...":
            while True:
                value = simpledialog.askstring(
                    "Custom lines",
                    "-100 first\n100 last",
                    parent=self.root)
                if value is None:
                    self.count.set(self.previous_count)
                    return
                try:
                    count = int(value.strip())
                    if count == 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Custom lines", "Enter a non-zero integer.", parent=self.root)
                    continue
                break
            selection = ("First " if count < 0 else "Last ") + str(abs(count))
            self.count.set(selection)
            if selection not in self.line_choices:
                self.lines_menu.configure(values=self.line_choices[:-1] + [selection, "Custom..."])
        self.previous_count = selection
        if selection == "All" and self.live:
            self.toggle_live()
        if self.busy:
            self.pending_refresh = True
        else:
            self.refresh()

    def refresh_namespaces(self):
        names = self.remote_namespaces if self.connection else discover_namespaces()
        self.namespace_menu.configure(values=["Default", "*"] + names)

    def make_nav_hint(self, parent):
        frame = ttk.Frame(parent, padding=(8, 2, 8, 4))
        for label, style in (("e / E: Error", "Error.TLabel"),
                             ("w / W: Warning", "Warning.TLabel"),
                             ("i / I: Notice", "Notice.TLabel"),
                             ("(Next / Previous)", "TLabel")):
            ttk.Label(frame, text=label, style=style).pack(side="left", padx=(0, 12))
        return frame

    def bind_severity_navigation(self, view, status, main=False):
        # Bind only to the log text, never to search or settings entries.
        for key, tag, backwards in (("e", "error", False), ("E", "error", True),
                                    ("w", "warning", False), ("W", "warning", True),
                                    ("i", "notice", False), ("I", "notice", True)):
            view.bind("<KeyPress-" + key + ">",
                      lambda event, t=tag, b=backwards: self.jump_severity(view, status, t, b, main))

    def jump_severity(self, view, status, tag, backwards, main=False):
        if main and self.busy:
            return "break"
        if main and self.live:
            self.toggle_live()
        # Tk merges adjacent entries carrying the same tag into one range.
        # Check the immediate neighbouring line before searching other ranges.
        origin = view.index("insert linestart")
        candidate = view.index(origin + (" -1line" if backwards else " +1line"))
        target = None
        if view.compare(candidate, "<" if backwards else ">", origin) and view.compare(candidate, "<", "end-1c"):
            if tag in view.tag_names(candidate):
                target = candidate
            elif backwards:
                match = view.tag_prevrange(tag, candidate, "1.0")
                if match:
                    target = view.index(match[1] + " -1c linestart")
            else:
                match = view.tag_nextrange(tag, candidate, "end")
                if match:
                    target = view.index(match[0] + " linestart")
        if target is None:
            status.set("No " + ("previous " if backwards else "next ") + tag + " in displayed log")
            return "break"
        view.tag_remove("sel", "1.0", "end")
        view.tag_add("sel", target, target + " lineend")
        view.mark_set("insert", target)
        view.see(target)
        view.focus_set()
        status.set(("Previous " if backwards else "Next ") + tag + " — line " + target.split(".")[0])
        return "break"

    def zoom(self, step):
        current = self.log_font.cget("size")
        size = self.default_font_size if step == 0 else (1 if current > 0 else -1) * max(6, min(36, abs(current) + step))
        self.log_font.configure(size=size)
        self.resize_log_header()
        return "break"

    def zoom_wheel(self, event):
        if event.delta:
            self.zoom(1 if event.delta > 0 else -1)
        return "break"

    def open_find(self, event=None):
        if self.live:
            self.toggle_live()
        if self.find_window is None:
            self.find_window = FindLog.FindWindow(self)
        else:
            self.find_window.focus_search()
        return "break"

    def select_all(self, event=None):
        self.view.tag_add("sel", "1.0", "end-1c")
        return "break"

    def clipboard(self, value):
        self.root.clipboard_clear()
        self.root.clipboard_append(value)

    def copy_selected(self, event=None):
        if self.view.tag_ranges("sel"):
            self.clipboard(self.view.get("sel.first", "sel.last"))
        return "break"

    def copy_all(self):
        self.clipboard(self.view.get("1.0", "end-1c"))

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as stream:
                    stream.write(self.view.get("1.0", "end-1c"))
            except OSError as exc:
                messagebox.showerror("Export", str(exc))

    def apply_theme(self):
        self.apply_log_theme(self.view)
        self.log_header.configure(background="#30343b" if self.dark else "#e2e5e9")
        self.log_header.itemconfigure(self.header_label, fill="#e2e5e9" if self.dark else "#202020")
        self.resize_log_header()

    def resize_log_header(self):
        self.log_header.configure(height=self.log_font.metrics("linespace") + 6)
        self.position_log_header(*self.view.xview())

    def position_log_header(self, first, last):
        # Keep the header horizontally aligned with the unwrapped Text view.
        inset = sum(self.view.winfo_pixels(self.view.cget(key)) for key in ("padx", "borderwidth", "highlightthickness"))
        width = max(1, self.view.winfo_width() - 2 * inset)
        fraction = float(last) - float(first)
        offset = round(float(first) * width / fraction) if fraction > 0 else 0
        self.log_header.coords(self.header_label, inset - offset, 3)

    def set_log_header(self, journal, monotonic, show_user):
        if journal:
            boot = f"{'Boot time (h:m:s.us)':21}" if monotonic else ""
            sender = "User / Unit / Process: Message" if show_user else "Unit / Process: Message"
            label = f"{boot}{'Date / Time':19}  {'Level':6}  {sender}"
        else:
            label = "Log file contents"
        self.log_header.itemconfigure(self.header_label, text=label)
        self.resize_log_header()

    def apply_log_theme(self, view):
        bg, fg = ("#171a20", "#d9dce1") if self.dark else ("#ffffff", "#202020")
        view.configure(background=bg, foreground=fg, selectbackground="#34699a", selectforeground="white")
        view.tag_configure("error", foreground="#ff8585" if self.dark else "#a00000")
        view.tag_configure("warning", foreground="#e8c46d" if self.dark else "#805200")
        view.tag_configure("success", foreground="#85dba7" if self.dark else "#006b2a")
        view.tag_configure("notice", foreground=fg)
        enabled = self.syntax_colors.get()
        for name, colors in LnavColors.PALETTE.items():
            view.tag_configure("syntax_" + name, foreground=colors[0 if self.dark else 1] if enabled else fg)
        for i, colors in enumerate(LnavColors.IDENTIFIERS):
            view.tag_configure("syntax_id" + str(i), foreground=colors[0 if self.dark else 1] if enabled else fg)
        for name in ("error", "warning", "success"):
            if not enabled:
                view.tag_configure(name, foreground=fg)
        view.tag_raise("sel")
        if view is self.view and self.find_window is not None:
            view.tag_raise("find_all")
            view.tag_raise("find_current")

    def apply_display_settings(self):
        cfg = self.appearance
        scale = self.auto_scale if cfg["scale"] == "Auto" else 96 / 72 * int(cfg["scale"][:-1]) / 100
        self.root.tk.call("tk", "scaling", scale)
        for name, original in self.system_fonts.items():
            font = tkfont.nametofont(name)
            if name == "TkFixedFont":
                value = cfg["log_size"]
            else:
                value = cfg["gui_size"]
            font.configure(size=original if value == "System" else int(value))
        if hasattr(self, "log_font"):
            self.default_font_size = tkfont.nametofont("TkFixedFont").cget("size")
            self.log_font.configure(size=self.default_font_size)
        if hasattr(self, "log_header"):
            self.resize_log_header()
        if hasattr(self, "unit_font"):
            self.unit_font.configure(size=max(8, abs(tkfont.nametofont("TkDefaultFont").cget("size")) - 2))
        if hasattr(self, "status_font"):
            self.status_font.configure(size=tkfont.nametofont("TkDefaultFont").cget("size"))

    def icon_button(self, parent, label, icon, command):
        button = ttk.Button(parent, text=label, command=command)
        self.icon_buttons.append((button, icon))
        return button

    def refresh_icons(self):
        if self.appearance["icons"] == "System" and self.icons is None:
            self.icons = DesktopIcons.Icons(self.root)
        size = max(12, min(32, round(12 * float(self.root.tk.call("tk", "scaling")))))
        for button, name in self.icon_buttons:
            image = self.icons.get(name, size) if self.appearance["icons"] == "System" else None
            button.configure(image=image if image is not None else "", compound="left")

    def open_settings(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Settings")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)
        commit, commit_date = build_info()
        ttk.Label(frame, text="System Loger " + VERSION, font=("TkDefaultFont", 13, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))
        ttk.Label(frame, text="Version date: " + VERSION_DATE).grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Last commit: " + commit[:12] + " (" + commit_date + ")").grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text=VERSION_NOTE, wraplength=440, justify="left").grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        link = "https://github.com/gausus2/system-loger/blob/" + commit + "/README.md" if re.fullmatch(r"[0-9a-f]{40}", commit) else README_URL
        ttk.Button(frame, text="GitHub README", command=lambda: webbrowser.open(link)).grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Separator(frame).grid(row=5, column=0, columnspan=2, sticky="ew", pady=4)
        gui = tk.StringVar(value=self.gui_mode.get())
        log = tk.StringVar(value=self.theme_mode.get())
        icons = tk.StringVar(value=self.appearance["icons"])
        gui_size = tk.StringVar(value=self.appearance["gui_size"])
        scale = tk.StringVar(value=self.appearance["scale"])
        log_size = tk.StringVar(value=self.appearance["log_size"])
        fields = (("GUI theme", gui, Appearance.MODES),
                  ("Icon theme", icons, ("System", "None")),
                  ("GUI font size (pt)", gui_size, Appearance.SIZES),
                  ("GUI scaling (%)", scale, Appearance.SCALES),
                  ("Log theme", log, Appearance.MODES),
                  ("Log font size (pt)", log_size, Appearance.SIZES))
        for row, (label, value, choices) in enumerate(fields, start=6):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=5, pady=3)
            widget = ttk.Combobox(frame, textvariable=value, values=choices, state="normal" if value is scale else "readonly", width=14)
            widget.grid(row=row, column=1, padx=5)
        dpi = self.root.winfo_fpixels("1i")
        ttk.Label(frame, text=f"Display: {self.root.winfo_screenwidth()} × {self.root.winfo_screenheight()} | Tk DPI: {dpi:.0f} | Tk scaling: {dpi/72:.2f}").grid(row=12, column=0, columnspan=2, sticky="w", pady=6)
        if self.icons:
            ttk.Label(frame, text="System icon theme: " + self.icons.theme).grid(row=13, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="GUI scaling: select a preset or type any whole percentage from 75 to 200. Some fixed pixel spacing may not scale.", wraplength=440).grid(row=14, column=0, columnspan=2, sticky="w", pady=4)
        def apply():
            scaling = Appearance.normalize_scale(scale.get())
            if scaling is None:
                messagebox.showerror("GUI scaling", "Enter Auto or a whole percentage between 75 and 200.", parent=dialog)
                return
            options = dict(icons=icons.get(), gui_size=gui_size.get(), scale=scaling, log_size=log_size.get())
            try:
                Appearance.save(gui.get(), log.get(), **options)
            except OSError as exc:
                messagebox.showerror("Settings", str(exc), parent=dialog)
                return
            self.appearance.update(options)
            self.gui_mode.set(gui.get())
            self.theme_mode.set(log.get())
            self.apply_display_settings()
            self.theme()
            self.refresh_icons()
            dialog.destroy()
        ttk.Button(frame, text="AI Diagnostics...", command=lambda: AIDiagnostics.save_settings(dialog, self)).grid(row=15, column=0, columnspan=2, pady=6)
        ttk.Button(frame, text="Cancel", command=dialog.destroy).grid(row=16, column=0, pady=6)
        ttk.Button(frame, text="Apply", command=apply).grid(row=16, column=1, pady=6)
        dialog.grab_set()

    def theme(self):
        self.system_dark = system_dark_theme(self.root)
        self.gui_theme.apply(self.gui_mode.get(), self.system_dark)
        mode = self.theme_mode.get()
        self.dark = self.system_dark if mode == "System" else mode == "Dark"
        self.apply_theme()

    def open_file(self):
        if self.connection:
            messagebox.showinfo("Open log", "File browsing is local only. Select Local first.", parent=self.root)
            return
        path = filedialog.askopenfilename(initialdir="/var/log")
        if path:
            self.path = path
            self.source.set("File")
            self.user_row.grid_remove()
            self.active_units = []
            self.unit.set("All units")
            self.boot.set("All")
            self.request_refresh()

    def refresh(self):
        if self.busy:
            return
        source, path, search = self.source.get(), self.path, self.search.get()
        connection = self.connection
        generation = self.connection_generation
        if connection and source == "File":
            self.status.set("Remote file browsing is not supported yet")
            return
        selection = self.count.get()
        first = selection.startswith("First ")
        count = None if selection == "All" else int(selection.split()[-1])
        if source == "File" and not path:
            self.status.set("Select a log file with Open log")
            return
        cmd = journal_command(source, self.boot.get(), self.since_value, self.priority.get(),
                              tuple(self.active_units), self.namespace.get(), search, count, first, self.until_value,
                              file_path=path if source == "File" else None, user_uid=self.selected_uid())
        monotonic = self.monotonic_time.get()
        show_user = source == "User" and self.selected_uid() is None
        user_names = {str(uid): label.rsplit(" (", 1)[0] for label, uid in self.user_map.items() if not label.startswith("UID (")}
        self.display_context = (connection, self.namespace.get(), source)
        self.display_uid = self.selected_uid()
        self.busy = True
        if self.find_window is not None:
            self.find_window.clear()
            self.find_window.summary.set("Log is loading...")
        self.status.set("Reading logs...")
        self.error_count.set("Errors: —")
        self.warning_count.set("Warnings: —")
        def worker():
            try:
                journal = source != "File" or is_journal_file(path)
                rows = [(line, tag, None) for line, tag in read_file(path, count, search, first, cmd, monotonic=monotonic)] if source == "File" else read_journal(cmd, connection, show_user, user_names, include_unit=True, monotonic=monotonic)
                prepared = [(line, tag, tuple(LnavColors.spans(line)), unit) for line, tag, unit in rows]
                self.results.put((generation, prepared, None, (journal, monotonic, show_user)))
            except Exception as exc:
                self.results.put((generation, [], str(exc), None))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while True:
            try:
                key, users = self.user_results.get_nowait()
            except queue.Empty:
                break
            self.user_jobs.discard(key)
            if key != (self.connection_generation, self.connection, self.namespace.get()):
                continue
            old_uid = self.selected_uid()
            self.user_map = {f"{name} ({uid})": uid for uid, name in users.items()}
            self.user_menu.configure(values=["All users"] + list(self.user_map))
            if old_uid is not None:
                label = next((label for label, uid in self.user_map.items() if uid == old_uid), None)
                if label is None:
                    label = f"UID ({old_uid})"
                    self.user_map[label] = old_uid
                    self.user_menu.configure(values=["All users"] + list(self.user_map))
                self.user_choice.set(label)
        while True:
            try:
                generation, connection, names, error = self.connection_results.get_nowait()
            except queue.Empty:
                break
            if error != "namespaces":
                self.connection_pending = False
            if generation != self.connection_generation:
                continue
            if error == "namespaces":
                self.remote_namespaces = names
            elif error:
                self.status.set(error)
                messagebox.showerror("SSH connection", error, parent=self.root)
            else:
                self.set_connection(connection)
                self.remember_connection(connection)
        while True:
            try:
                key, units = self.unit_results.get_nowait()
            except queue.Empty:
                break
            self.unit_jobs.discard(key)
            self.unit_cache[key] = units
            if key == self.unit_context() and self.unit_dialog is not None:
                self.unit_dialog.render()
        try:
            generation, rows, error, header = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            if generation != self.connection_generation:
                self.busy = False
                self.pending_refresh = False
                self.refresh()
                self.root.after(100, self.poll)
                return
            self.line_units.clear()
            if error:
                self.log_header.itemconfigure(self.header_label, text="Journal / log read error")
                self.display_context = None
                self.pending_jump = None
                self.busy = False
                self.view.configure(state="normal")
                self.view.delete("1.0", "end")
                self.view.insert("end", error, "error")
                self.view.configure(state="disabled")
                self.status.set(error)
                if self.find_window is not None:
                    self.find_window.summary.set("Log read failed")
            else:
                self.set_log_header(*header)
                self.view.configure(state="normal")
                self.view.delete("1.0", "end")
                self.view.configure(state="disabled")
                self.status.set(f"Rendering {len(rows)} entries...")
                self.render_rows(rows, generation)
                self.root.after(100, self.poll)
                return
            if self.pending_refresh:
                self.pending_refresh = False
                self.refresh()
        self.root.after(100, self.poll)

    def render_rows(self, rows, generation, offset=0, errors=0, warnings=0):
        """Render short batches, yielding to Tk between them."""
        if generation != self.connection_generation:
            self.busy = False
            self.pending_refresh = False
            self.refresh()
            return
        import time
        deadline = time.monotonic() + .015
        self.view.configure(state="normal")
        while offset < len(rows):
            line, tag, spans, unit = rows[offset]
            start = self.view.index("end-1c")
            self.view.insert("end", line+"\n", tag)
            if unit:
                first_line = int(start.split(".")[0])
                for number in range(first_line, first_line + line.count("\n") + 1):
                    self.line_units[number] = unit
            for a, b, style in spans:
                self.view.tag_add("syntax_" + style, f"{start}+{a}c", f"{start}+{b}c")
            errors += tag == "error"
            warnings += tag == "warning"
            offset += 1
            if time.monotonic() >= deadline:
                break
        self.view.configure(state="disabled")
        if offset < len(rows):
            self.status.set(f"Rendering {offset}/{len(rows)} entries...")
            self.root.after(5, lambda: self.render_rows(rows, generation, offset, errors, warnings))
            return
        self.view.see("1.0" if self.count.get().startswith("First ") or self.count.get() == "All" else "end")
        self.status.set(f"{len(rows)} entries shown")
        self.error_count.set(f"Errors: {errors}")
        self.warning_count.set(f"Warnings: {warnings}")
        self.busy = False
        if self.find_window is not None:
            self.find_window.changed()
        if self.pending_jump is not None:
            target = self.pending_jump
            self.pending_jump = None
            error = self.jump_to_message(*target, reload=False)
            if error:
                messagebox.showinfo("Jump to journal", error, parent=self.root)
        if self.pending_refresh:
            self.pending_refresh = False
            self.refresh()

    def load_jump_interval(self, target):
        connection, namespace, stamp, level, sender, message, user_mode, user_uid = target
        if self.connection_pending:
            return "An SSH connection is still pending. Try again when it is ready."
        if self.live:
            self.toggle_live()
        if connection != self.connection:
            self.set_connection(connection, refresh=False)
        self.namespace.set(namespace)
        self.source.set("User" if user_mode else "System")
        if user_mode:
            self.user_row.grid(row=4, column=0, columnspan=6, sticky="ew", pady=(4, 0))
            label = next((name for name, uid in self.user_map.items() if uid == user_uid), None) if user_uid is not None else "All users"
            if label is None:
                label = f"UID ({user_uid})"
                self.user_map[label] = user_uid
                self.user_menu.configure(values=["All users"] + list(self.user_map))
            self.user_choice.set(label)
            self.load_users()
        else:
            self.user_row.grid_remove()
        self.boot.set("All")
        self.priority.set("All")
        self.active_units = []
        self.unit.set("All units")
        self.search.set("")
        self.count.set("All")
        self.previous_count = "All"
        start = datetime.datetime.fromtimestamp(stamp - 60).strftime("%Y-%m-%d %H:%M:%S")
        end = datetime.datetime.fromtimestamp(stamp + 61).strftime("%Y-%m-%d %H:%M:%S")
        self.since_value = "@" + str(int(stamp) - 60)
        self.until_value = "@" + str(int(stamp) + 61)
        self.previous_since = start + " — " + end
        self.since_menu.configure(values=self.time_choices + [self.previous_since])
        self.since.set(self.previous_since)
        self.pending_refresh = False
        self.pending_jump = target
        self.root.deiconify()
        self.root.lift()
        self.refresh()
        return None

    def jump_to_message(self, connection, namespace, stamp, level, sender, message, user_mode=False, user_uid=None, reload=True):
        """Find the displayed entry, or load a short interval around it."""
        if self.busy:
            return "The main journal is still loading. Try again when it is ready."
        context = getattr(self, "display_context", None)
        target = (connection, namespace, stamp, level, sender, message, user_mode, user_uid)
        if not context or context[:2] != (connection, namespace) or context[2] == "File" or (user_mode and (context[2] != "User" or self.display_uid != user_uid)):
            return self.load_jump_interval(target) if reload else "The journal context changed before the message could be selected."
        prefix = datetime.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S")
        prefix += f"  {LEVELS[level]:6}  "
        expected = sender + ": " + message + "\n"
        pos = "1.0"
        while True:
            index = self.view.search(prefix, pos, stopindex="end", exact=True)
            if not index:
                if reload:
                    return self.load_jump_interval(target)
                if not user_mode and context[2] == "System":
                    # System Status scans all accessible records, including user journals.
                    return self.load_jump_interval((connection, namespace, stamp, level, sender, message, True, None))
                return "Message not found in the reloaded journal interval. It may no longer be accessible."
            pos = self.view.index(index + "+1c")
            line_start = self.view.index(index + " linestart")
            before = self.view.get(line_start, index)
            if before and not re.fullmatch(r"\[(?:\d{4,}:\d{2}:\d{2}\.\d{6}|----:--:--\.------)\]  ", before):
                continue
            body = self.view.get(index + f"+{len(prefix)}c", index + f"+{len(prefix) + len(expected) + 256}c")
            if context[2] == "User" and body.startswith("["):
                end = body.find("]  ")
                if end >= 0:
                    body = body[end+3:]
            if not body.startswith(expected):
                continue
            if self.live:
                self.toggle_live()
            self.view.tag_remove("sel", "1.0", "end")
            self.view.tag_add("sel", line_start, index + f"+{len(prefix)}c lineend")
            self.view.mark_set("insert", line_start)
            self.view.see(line_start)
            self.root.deiconify()
            self.root.lift()
            self.view.focus_set()
            return None

    def toggle_live(self):
        if not self.live and self.count.get() == "All":
            self.status.set("Auto refresh is disabled for All entries")
            return
        self.live = not self.live
        self.live_button.configure(text="Pause refresh" if self.live else "Auto refresh")
        if self.live:
            self.tick()
        elif self.live_job is not None:
            self.root.after_cancel(self.live_job)
            self.live_job = None

    def tick(self):
        if self.live:
            if not self.view.tag_ranges("sel"):
                self.refresh()
            self.live_job = self.root.after(3000, self.tick)

def main():
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
