"""Compact, clickable journal severity timeline using Tk Canvas."""
import datetime
import math
import tkinter as tk
from tkinter import ttk, messagebox
from collections import Counter

def build(events, first, last, since, boots=()):
    # Events are (epoch seconds, priority, source, message).
    end = max(last or 0, datetime.datetime.now().timestamp())
    start = first if first is not None else end - 600
    if since:
        if since.startswith("@"):
            start = int(since[1:])
        else:
            import re
            m = re.fullmatch(r"-(\d+)(min|m|h|d|s|w)", since)
            if m:
                start = end - int(m[1]) * {"s":1,"m":60,"min":60,"h":3600,"d":86400,"w":604800}[m[2]]
    if first is not None:
        start = min(start, first)
    if not since and boots:
        start = min(start, min(boots))
    if start >= end:
        end = start + 1
    span = end - start
    step = next((v for v in (1, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400, 172800, 604800) if v >= span / 60), math.ceil(span / 60))
    n = max(1, math.ceil(span / step))
    bins = [Counter() for _ in range(n)]
    firsts = [{} for _ in range(n)]
    for stamp, level, sender, msg, count in events:
        i = min(n-1, max(0, int((stamp-start)/step)))
        key = (level, sender, msg)
        bins[i][key] += count
        firsts[i][key] = min(stamp, firsts[i].get(key, stamp))
    return start, end, step, bins, firsts, sorted(t for t in boots if start <= t <= end)

class Timeline(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(8, 0))
        self.bg, self.fg = ("#171a20", "#d9dce1") if app.dark else ("#ffffff", "#202020")
        self.red, self.yellow = ("#ff8585", "#e8c46d") if app.dark else ("#a00000", "#b08000")
        self.green = "#85dba7" if app.dark else "#006b2a"
        self.data = None
        self.selected = None
        header = ttk.Frame(self)
        header.pack(fill="x")
        ttk.Label(header, text="Journal timeline (local time)").pack(side="left")
        ttk.Label(header, text="Errors", style="Error.TLabel").pack(side="left", padx=10)
        ttk.Label(header, text="Warnings", style="Warning.TLabel").pack(side="left")
        ttk.Label(header, text="Boot (approx.)", foreground=self.green).pack(side="left", padx=10)
        self.canvas = tk.Canvas(self, height=195, background=self.bg, highlightthickness=0)
        self.canvas.pack(fill="x")
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Button-1>", self.click)
        self.hint = tk.StringVar(value="Click a bar for details or a boot marker for time. Double-click a message in TOP 30 to jump to the journal.")
        ttk.Label(self, textvariable=self.hint).pack(anchor="w")
        self.app = app
        self.connection = parent.connection
        self.namespace = parent.namespace

    def set_data(self, data):
        self.data = data
        self.selected = None
        self.hint.set("Click a bar for details or a boot marker for time. Double-click a message in TOP 30 to jump to the journal.")
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        if not self.data:
            return
        start, end, step, bins, firsts, boots = self.data
        w, h = c.winfo_width(), c.winfo_height()
        left, right, top, bottom = 45, w-12, 10, h-75
        if right <= left or bottom <= top:
            return
        values = [(sum(v for (l, _, _), v in b.items() if l <= 3), sum(v for (l, _, _), v in b.items() if l == 4)) for b in bins]
        peak = max(1, max((e+y for e,y in values), default=0))
        scale = (bottom-top)/peak
        dx = (right-left)*step/(end-start)
        for fraction in (0, .5, 1):
            y = bottom-(bottom-top)*fraction
            c.create_line(left,y,right,y,fill="#777777",dash=(2,4))
            c.create_text(left-5,y,text=str(round(peak*fraction)),anchor="e",fill=self.fg)
        for i,(e,y) in enumerate(values):
            x = left+i*dx
            width = min(dx, right-x)
            if e:
                c.create_rectangle(x+1,bottom-e*scale,x+max(0.5,width-1),bottom,fill=self.red,outline="")
            if y:
                c.create_rectangle(x+1,bottom-(e+y)*scale,x+max(0.5,width-1),bottom-e*scale,fill=self.yellow,outline="")
            if i == self.selected:
                c.create_rectangle(x,top,x+width,bottom,outline=self.fg,width=2)
        # Separate boot strip, sharing the same horizontal time scale.
        boot_top, boot_bottom = bottom+9, bottom+43
        c.create_text(left-5, boot_bottom-10, text="Boot", anchor="e", fill=self.green)
        c.create_line(left, boot_bottom, right, boot_bottom, fill="#777777")
        self.boot_bounds = (boot_top, boot_bottom+3)
        self.boot_positions = []
        label_end = left-6
        for stamp in boots:
            x = left + (right-left)*(stamp-start)/(end-start)
            self.boot_positions.append((x, stamp))
            c.create_line(x, boot_top+15, x, boot_bottom, fill=self.green, width=2)
            c.create_polygon(x-4, boot_top+15, x+4, boot_top+15, x, boot_top+21, fill=self.green, outline="")
            label = datetime.datetime.fromtimestamp(stamp).strftime("%H:%M:%S")
            item = c.create_text(x, boot_top, text=label, anchor="n", fill=self.green)
            x1, _, x2, _ = c.bbox(item)
            shift = max(0, left-x1) - max(0, x2-right)
            if shift:
                c.move(item, shift, 0)
                x1, _, x2, _ = c.bbox(item)
            if x1 < label_end+6:
                c.delete(item)
            else:
                label_end = x2
        if not boots:
            c.create_text(left+6, boot_top+15, text="No boot markers in this period", anchor="w", fill=self.fg)
        for i in range(5):
            f=i/4
            stamp=start+(end-start)*f
            fmt="%d/%m %H:%M" if end-start>=86400 else "%H:%M:%S" if end-start<3600 else "%H:%M"
            c.create_text(left+(right-left)*f,boot_bottom+15,text=datetime.datetime.fromtimestamp(stamp).strftime(fmt),fill=self.fg,anchor="w" if i==0 else "e" if i==4 else "center")
        self.bounds = (left,right,top,bottom)

    def click(self, event):
        if not self.data or not hasattr(self,"bounds"):
            return
        left,right,top,bottom=self.bounds
        if left-4 <= event.x <= right+4 and self.boot_bounds[0] <= event.y <= self.boot_bounds[1]:
            if self.boot_positions:
                x, stamp = min(self.boot_positions, key=lambda item: abs(item[0]-event.x))
                if abs(x-event.x) <= 16:
                    self.hint.set("Boot (approx.): " + datetime.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S"))
                else:
                    self.hint.set("Click a green boot marker to show its date and time.")
            else:
                self.hint.set("No boot markers in this period.")
            return
        if not (left <= event.x <= right and top <= event.y <= bottom):
            return
        start,end,step,bins,firsts,boots=self.data
        i=min(len(bins)-1,int((event.x-left)/(right-left)*(end-start)/step))
        self.selected=i
        self.draw()
        a=datetime.datetime.fromtimestamp(start+i*step).strftime("%Y-%m-%d %H:%M:%S")
        b=datetime.datetime.fromtimestamp(min(end,start+(i+1)*step)).strftime("%Y-%m-%d %H:%M:%S")
        counts=bins[i]
        boot_times = [stamp for stamp in boots if start+i*step <= stamp < start+(i+1)*step or (i == len(bins)-1 and stamp == end)]
        self.hint.set(f"{a} – {b} | {sum(counts.values())} errors / warnings | {len(boot_times)} boots")
        win=tk.Toplevel(self)
        win.title("Journal timeline - interval details")
        win.geometry("850x420")
        ttk.Label(win,text=self.hint.get(),padding=8).pack(fill="x")
        frame=ttk.Frame(win,padding=8)
        frame.pack(fill="both",expand=True)
        view=tk.Text(frame,wrap="none",font=self.app.log_font,background=self.bg,foreground=self.fg)
        scroll = ttk.Scrollbar(frame, command=view.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=view.xview)
        view.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        view.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        view.tag_configure("error",foreground=self.red)
        view.tag_configure("warning",foreground=self.yellow)
        targets = {}
        for number, ((level,sender,msg),count) in enumerate(counts.most_common()):
            key = (level, sender, msg)
            tag = "jump_" + str(number)
            targets[tag] = (firsts[i][key], level, sender, msg)
            display_msg = msg.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\r")
            view.insert("end",f"{count:>6}  {'ERROR' if level<=3 else 'WARN'}  {sender}: {display_msg}\n", ("error" if level<=3 else "warning", tag))
        user_mode = self.master.user_mode
        scanned_uid = self.master.scanned_uid
        def jump(event):
            for tag in view.tag_names(view.index(f"@{event.x},{event.y}")):
                if tag in targets:
                    error = self.app.jump_to_message(self.connection, self.namespace, *targets[tag], user_mode=user_mode, user_uid=scanned_uid)
                    if error:
                        messagebox.showinfo("Jump to journal", error, parent=win)
                    return "break"
        view.bind("<Double-Button-1>", jump)
        if not counts:
            view.insert("end","No errors or warnings in this interval.\n")
        for stamp in boot_times:
            view.tag_configure("boot", foreground=self.green)
            view.insert("end", "BOOT (approx.)  " + datetime.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S") + "\n", "boot")
        view.configure(state="disabled")
        def select_all(event):
            view.tag_add("sel","1.0","end-1c")
            return "break"
        for key in ("plus", "equal", "KP_Add"):
            win.bind("<Control-" + key + ">", lambda e: self.app.zoom(1))
        for key in ("minus", "KP_Subtract"):
            win.bind("<Control-" + key + ">", lambda e: self.app.zoom(-1))
        win.bind("<Control-0>", lambda e: self.app.zoom(0))
        view.bind("<Control-Button-4>", lambda e: self.app.zoom(1))
        view.bind("<Control-Button-5>", lambda e: self.app.zoom(-1))
        view.bind("<Control-MouseWheel>", self.app.zoom_wheel)
        view.bind("<Control-a>",select_all)
        footer = ttk.Frame(win, padding=6)
        footer.pack(fill="x")
        ttk.Label(footer, text="Double-click a message to jump to its first occurrence in the main journal.").pack(side="left")
        ttk.Button(footer,text="Copy all",command=lambda:self.app.clipboard(view.get("1.0","end-1c"))).pack(side="right")
