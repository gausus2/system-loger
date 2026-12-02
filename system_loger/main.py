"""System Loger: independent read-only Linux log viewer."""
import datetime
import glob
import re
import json
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, filedialog, messagebox, simpledialog
from .JournalUnitTypes import display_sender
from .WarpJournal import message_text, effective_priority
from .LogHighlight import classify_line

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


def journal_command(source, boot, since, priority, unit, namespace, search, count, first=False):
    cmd = ["journalctl", "--no-pager", "--output=json"]
    if count is not None:
        cmd.append("--lines=" + ("+" if first else "") + str(count))
    if search and not first and count is not None:
        cmd.append("--reverse")
    if source == "Kernel":
        cmd.append("--dmesg")
    elif source == "User":
        cmd.append("--user")
    else:
        cmd.append("--system")
    if boot != "All":
        cmd.append("--boot="+boot)
    for key, value in (("since", since), ("priority", priority), ("unit", unit),
                       ("namespace", namespace), ("grep", search)):
        if value and (key != "priority" or value != "All") and (key != "namespace" or value != "Default"):
            cmd.append("--"+key+"="+value)
    return cmd

def read_journal(cmd):
    run = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30)
    if run.returncode and not (run.returncode == 1 and not run.stderr.strip()):
        raise RuntimeError(run.stderr.strip() or "journalctl failed")
    rows = []
    for line in run.stdout.splitlines():
        try:
            item = json.loads(line)
            stamp = datetime.datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"])/1e6).strftime("%Y-%m-%d %H:%M:%S")
            level = effective_priority(item)
            msg = message_text(item.get("MESSAGE", ""))
            rows.append((f"{stamp}  {LEVELS[level]:6}  {display_sender(item)}: {msg}", "error" if level <= 3 else "warning" if level == 4 else "normal"))
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            continue
    if "--reverse" in cmd:
        rows.reverse()
    return rows

def read_file(path, count, search, first=False):
    from collections import deque
    from itertools import islice
    import gzip
    import re
    pattern = re.compile(search, re.IGNORECASE) if search else None
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as stream:
        matches = (line.rstrip("\n") for line in stream if not pattern or pattern.search(line))
        lines = list(islice(matches, count)) if first else deque(matches, maxlen=count)
    return [(line, classify_line(line)) for line in lines]

class App:
    def __init__(self, root):
        self.root = root
        root.title("System Loger 0.1.0")
        root.geometry("1150x720")
        root.minsize(650, 400)
        self.results = queue.Queue()
        self.busy = False
        self.pending_refresh = False
        self.path = None
        self.dark = True
        self.live = False
        self.live_job = None
        self.source = tk.StringVar(value="System")
        self.boot = tk.StringVar(value="0")
        self.since = tk.StringVar()
        self.priority = tk.StringVar(value="All")
        self.unit = tk.StringVar()
        self.namespace = tk.StringVar(value="Default")
        self.search = tk.StringVar()
        self.count = tk.StringVar(value="Last 1000")
        self.line_choices = ["All", "First 10", "First 100", "First 1000",
                             "Last 10", "Last 100", "Last 1000", "Custom..."]
        self.previous_count = "Last 1000"
        self.status = tk.StringVar(value="Ready")
        toolbar = ttk.Frame(root, padding=8)
        toolbar.pack(fill="x")
        fields = [("Source", self.source, ["System", "Kernel", "User", "File"], 10),
                  ("Boot", self.boot, ["All", "0", "-1", "-2", "-3"], 6),
                  ("Since", self.since, None, 18),
                  ("Priority", self.priority, ["All", "emerg", "alert", "crit", "err", "warning", "notice", "info", "debug"], 9),
                  ("Unit", self.unit, None, 20),
                  ("Namespace", self.namespace, ["Default", "*"], 14),
                  ("Lines", self.count, self.line_choices, 13)]
        for i, (label, var, values, width) in enumerate(fields):
            ttk.Label(toolbar, text=label).grid(row=0, column=i, sticky="w", padx=3)
            widget = ttk.Combobox(toolbar, textvariable=var, values=values, width=width, state="readonly") if values else ttk.Entry(toolbar, textvariable=var, width=width)
            if var is self.namespace:
                self.namespace_menu = widget
                widget.configure(postcommand=self.refresh_namespaces)
                widget.bind("<<ComboboxSelected>>", lambda e: self.refresh())
            if var is self.count:
                self.lines_menu = widget
                widget.bind("<<ComboboxSelected>>", self.select_lines)
            widget.grid(row=1, column=i, sticky="ew", padx=3)
        bar = ttk.Frame(root, padding=(8, 0, 8, 8))
        bar.pack(fill="x")
        ttk.Label(bar, text="Search / regex").pack(side="left")
        entry = ttk.Entry(bar, textvariable=self.search)
        entry.pack(side="left", fill="x", expand=True, padx=5)
        entry.bind("<Return>", lambda e: self.refresh())
        for label, fn in (("Refresh", self.refresh), ("Open log", self.open_file),
                          ("Copy all", self.copy_all), ("Export", self.export),
                          ("Theme", self.theme)):
            ttk.Button(bar, text=label, command=fn).pack(side="left", padx=2)
        self.live_button = ttk.Button(bar, text="Auto refresh", command=self.toggle_live)
        self.live_button.pack(side="left", padx=2)
        panel = ttk.Frame(root)
        panel.pack(fill="both", expand=True, padx=8)
        self.log_font = tkfont.nametofont("TkFixedFont").copy()
        self.default_font_size = abs(self.log_font.cget("size"))
        self.view = tk.Text(panel, wrap="none", font=self.log_font, undo=False)
        sy = ttk.Scrollbar(panel, command=self.view.yview)
        sx = ttk.Scrollbar(panel, orient="horizontal", command=self.view.xview)
        self.view.configure(yscrollcommand=sy.set, xscrollcommand=sx.set, state="disabled")
        self.view.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        menu = tk.Menu(root, tearoff=False)
        menu.add_command(label="Copy selected", command=self.copy_selected)
        menu.add_command(label="Copy all", command=self.copy_all)
        menu.add_command(label="Select all", command=self.select_all)
        self.view.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        self.view.bind("<Control-a>", self.select_all)
        self.view.bind("<Control-c>", self.copy_selected)
        for key in ("plus", "equal", "KP_Add"):
            root.bind("<Control-" + key + ">", lambda e: self.zoom(1))
        for key in ("minus", "KP_Subtract"):
            root.bind("<Control-" + key + ">", lambda e: self.zoom(-1))
        root.bind("<Control-0>", lambda e: self.zoom(0))
        self.view.bind("<Control-Button-4>", lambda e: self.zoom(1))
        self.view.bind("<Control-Button-5>", lambda e: self.zoom(-1))
        self.view.bind("<Control-MouseWheel>", self.zoom_wheel)
        ttk.Label(root, textvariable=self.status, padding=8).pack(fill="x")
        self.apply_theme()
        root.after(100, self.poll)
        self.refresh()

    def select_lines(self, event=None):
        selection = self.count.get()
        if selection == "Custom...":
            while True:
                value = simpledialog.askstring(
                    "Custom lines",
                    "Enter number of entries:\n-100 = First 100\n+100 = Last 100\n100 = Last 100",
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
        self.namespace_menu.configure(values=["Default", "*"] + discover_namespaces())

    def zoom(self, step):
        size = abs(self.log_font.cget("size"))
        size = self.default_font_size if step == 0 else max(6, min(36, size + step))
        self.log_font.configure(size=size)
        return "break"

    def zoom_wheel(self, event):
        if event.delta:
            self.zoom(1 if event.delta > 0 else -1)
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
        bg, fg = ("#171a20", "#d9dce1") if self.dark else ("#ffffff", "#202020")
        self.view.configure(background=bg, foreground=fg, selectbackground="#34699a", selectforeground="white")
        self.view.tag_configure("error", foreground="#ff8585" if self.dark else "#a00000")
        self.view.tag_configure("warning", foreground="#e8c46d" if self.dark else "#805200")
        self.view.tag_configure("success", foreground="#85dba7" if self.dark else "#006b2a")

    def theme(self):
        self.dark = not self.dark
        self.apply_theme()

    def open_file(self):
        path = filedialog.askopenfilename(initialdir="/var/log")
        if path:
            self.path = path
            self.source.set("File")
            self.refresh()

    def refresh(self):
        if self.busy:
            return
        source, path, search = self.source.get(), self.path, self.search.get()
        selection = self.count.get()
        first = selection.startswith("First ")
        count = None if selection == "All" else int(selection.split()[-1])
        if source == "File" and not path:
            self.status.set("Select a log file with Open log")
            return
        cmd = journal_command(source, self.boot.get(), self.since.get(), self.priority.get(),
                              self.unit.get(), self.namespace.get(), search, count, first)
        self.busy = True
        self.status.set("Reading logs...")
        def worker():
            try:
                rows = read_file(path, count, search, first) if source == "File" else read_journal(cmd)
                self.results.put((rows, None))
            except Exception as exc:
                self.results.put(([], str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            rows, error = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            if error:
                self.status.set(error)
            else:
                self.view.configure(state="normal")
                self.view.delete("1.0", "end")
                for line, tag in rows:
                    self.view.insert("end", line+"\n", tag)
                self.view.configure(state="disabled")
                self.view.see("1.0" if self.count.get().startswith("First ") or self.count.get() == "All" else "end")
                self.status.set(f"{len(rows)} entries")
            if self.pending_refresh:
                self.pending_refresh = False
                self.refresh()
        self.root.after(100, self.poll)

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
