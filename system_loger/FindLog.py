"""Non-modal literal search in the currently displayed log."""
import time
import tkinter as tk
from tkinter import ttk

class FindWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.view = app.view
        self.title("Find in log")
        self.transient(app.root)
        self.resizable(True, False)
        self.query = tk.StringVar()
        self.summary = tk.StringVar(value="Enter text to find")
        self.mark_all = tk.BooleanVar(value=False)
        self.case = tk.BooleanVar(value=False)
        self.current = None
        self.job = None
        self.generation = 0
        frame = ttk.Frame(self, padding=10)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Find").grid(row=0, column=0, sticky="w")
        self.entry = ttk.Entry(frame, textvariable=self.query, width=36)
        self.entry.grid(row=0, column=1, columnspan=3, sticky="ew", padx=5)
        frame.columnconfigure(1, weight=1)
        ttk.Button(frame, text="Previous", command=lambda: self.find(True)).grid(row=1, column=0, pady=6)
        ttk.Button(frame, text="Next", command=self.find).grid(row=1, column=1, sticky="w")
        ttk.Checkbutton(frame, text="Mark all", variable=self.mark_all, command=self.highlight).grid(row=1, column=2, padx=5)
        ttk.Checkbutton(frame, text="Match case", variable=self.case, command=self.changed).grid(row=1, column=3)
        ttk.Label(frame, textvariable=self.summary).grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Button(frame, text="Close", command=self.close).grid(row=2, column=3, sticky="e")
        self.view.tag_configure("find_all", background="#e8c46d", foreground="#171a20")
        self.view.tag_configure("find_current", background="#e99136", foreground="#171a20")
        self.view.tag_raise("find_all")
        self.view.tag_raise("find_current")
        self.query.trace_add("write", lambda *_: self.changed())
        self.bind("<Return>", lambda event: self.key_find(False))
        self.bind("<Shift-Return>", lambda event: self.key_find(True))
        self.bind("<Escape>", lambda event: self.close())
        self.bind("<Control-f>", lambda event: self.focus_search())
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.focus_search()

    def focus_search(self):
        self.lift()
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        return "break"

    def key_find(self, backwards):
        self.find(backwards)
        return "break"

    def cancel_job(self):
        self.generation += 1
        if self.job is not None:
            self.after_cancel(self.job)
            self.job = None

    def clear(self):
        self.cancel_job()
        self.current = None
        for tag in ("find_current", "find_all"):
            self.view.tag_remove(tag, "1.0", "end")

    def changed(self):
        self.clear()
        if not self.query.get():
            self.summary.set("Enter text to find")
            return
        self.find()
        self.highlight()

    def find(self, backwards=False):
        if self.app.busy:
            self.summary.set("Log is loading...")
            return
        query = self.query.get()
        if not query:
            return
        count = tk.IntVar(master=self)
        options = dict(nocase=not self.case.get(), count=count, backwards=backwards, exact=True)
        start = (self.current[0] if backwards else self.current[1]) if self.current else ("end-1c" if backwards else "1.0")
        stop = "1.0" if backwards else "end-1c"
        index = self.view.search(query, start, stopindex=stop, **options)
        if not index:
            index = self.view.search(query, "end-1c" if backwards else "1.0", stopindex=stop, **options)
        # A backwards search can exclude a match at the very first character.
        if not index and backwards:
            first = self.view.search(query, "1.0", stopindex="end-1c", nocase=not self.case.get(), count=count, exact=True)
            if first == "1.0":
                index = first
        self.view.tag_remove("find_current", "1.0", "end")
        if not index:
            self.current = None
            self.summary.set("No matches")
            return
        end = self.view.index(f"{index}+{count.get()}c")
        self.current = (index, end)
        self.view.tag_add("find_current", index, end)
        self.view.tag_raise("find_current")
        self.view.mark_set("insert", index)
        self.view.see(index)
        self.summary.set("Match at line " + index.split(".")[0])

    def highlight(self):
        self.cancel_job()
        self.view.tag_remove("find_all", "1.0", "end")
        if not self.mark_all.get() or not self.query.get() or self.app.busy:
            return
        query = self.query.get()
        generation = self.generation
        count = tk.IntVar(master=self)
        def batch(start="1.0", total=0):
            self.job = None
            if generation != self.generation:
                return
            deadline = time.monotonic() + .012
            while time.monotonic() < deadline:
                index = self.view.search(query, start, stopindex="end-1c", exact=True, nocase=not self.case.get(), count=count)
                if not index:
                    self.summary.set(f"{total} matches")
                    return
                start = self.view.index(f"{index}+{max(1, count.get())}c")
                self.view.tag_add("find_all", index, start)
                total += 1
            self.job = self.after(5, lambda: batch(start, total))
        batch()

    def close(self):
        self.clear()
        self.app.find_window = None
        self.destroy()
        self.view.focus_set()
