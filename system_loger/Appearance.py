"""Independent GUI and log appearance settings."""
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "system-loger" / "settings.json"
MODES = ("System", "Light", "Dark")

SCALES = ("Auto", "80%", "90%", "100%", "125%", "150%", "175%", "200%")
SIZES = ("System",) + tuple(str(n) for n in range(8, 25))

def normalize_scale(value):
    if value == "Auto":
        return value
    if not isinstance(value, str):
        return None
    number = value.strip().removesuffix("%").strip()
    if number.isascii() and number.isdecimal() and len(number) <= 3 and 75 <= int(number) <= 200:
        return f"{int(number)}%"
    return None


def load():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    result = {key: data.get(key) if data.get(key) in MODES else "System" for key in ("gui", "log")}
    for key, choices in (("scale", SCALES), ("gui_size", SIZES), ("log_size", SIZES), ("icons", ("System", "None"))):
        result[key] = data.get(key) if data.get(key) in choices else choices[0]
    result["scale"] = normalize_scale(data.get("scale")) or "Auto"
    return result

def save(gui, log, **options):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG.with_suffix(".tmp")
    data = load()
    data.update(gui=gui, log=log, **options)
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temp.replace(CONFIG)

class GuiTheme:
    def __init__(self, root):
        self.root = root
        self.style = ttk.Style(root)
        self.native = self.style.theme_use()
        self.native_bg = root.cget("background")
        self.native_fg = self.style.lookup("TLabel", "foreground") or "black"
        self.native_field = self.style.lookup("TEntry", "fieldbackground") or "white"
        self.native_dark = self.is_dark(self.native_bg)
        for name, dark in (("LogerDark", True), ("LogerLight", False)):
            bg, fg, field, button = ("#26292e", "#e2e5e9", "#191c21", "#363b43") if dark else ("#eeeeee", "#202020", "#ffffff", "#e1e3e5")
            edge = "#626870" if dark else "#b7bbc0"
            settings = {
                ".": {"configure": {"background": bg, "foreground": fg, "fieldbackground": field, "bordercolor": edge, "lightcolor": edge, "darkcolor": edge, "focuscolor": edge, "arrowcolor": fg, "troughcolor": bg, "selectbackground": "#34699a", "selectforeground": "#ffffff", "insertcolor": fg}},
                "TButton": {"configure": {"background": button, "bordercolor": edge, "lightcolor": button, "darkcolor": button, "focuscolor": edge}, "map": {"background": [("active", "#4b6179" if dark else "#cbd9e7"), ("pressed", "#34699a")], "foreground": [("disabled", "#888888")]}},
                "TCheckbutton": {"map": {"background": [("active", button)]}},
                "TEntry": {"configure": {"bordercolor": edge, "lightcolor": edge, "darkcolor": edge}, "map": {"bordercolor": [("focus", "#87919d" if dark else "#8796a6")]}},
                "TScrollbar": {"configure": {"background": button, "bordercolor": edge, "lightcolor": button, "darkcolor": button, "arrowcolor": fg}},
                "TCombobox": {"configure": {"bordercolor": edge, "lightcolor": edge, "darkcolor": edge, "background": button, "arrowcolor": fg}, "map": {"fieldbackground": [("readonly", field)], "foreground": [("readonly", fg)], "selectbackground": [("readonly", "#34699a")], "bordercolor": [("focus", "#87919d" if dark else "#8796a6")]}},
                "Treeview": {"configure": {"background": field, "fieldbackground": field, "foreground": fg}, "map": {"background": [("selected", "#34699a")], "foreground": [("selected", "#ffffff")]}},
                "Treeview.Heading": {"configure": {"background": button, "foreground": fg}},
            }
            self.style.theme_create(name, parent="clam", settings=settings)

    def is_dark(self, color):
        try:
            r, g, b = self.root.winfo_rgb(color)
            return .2126*r + .7152*g + .0722*b < 32768
        except tk.TclError:
            return False

    def apply(self, mode, system_dark):
        dark = system_dark if mode == "System" else mode == "Dark"
        native = mode == "System" and dark == self.native_dark
        self.style.theme_use(self.native if native else ("LogerDark" if dark else "LogerLight"))
        self.style.configure("Error.TLabel", foreground="#ff8585" if dark else "#a00000")
        self.style.configure("Warning.TLabel", foreground="#e8c46d" if dark else "#805200")
        self.style.configure("Notice.TLabel", foreground="#9fc5ff" if dark else "#315ca8")
        bg = self.native_bg if native else ("#26292e" if dark else "#eeeeee")
        fg = self.native_fg if native else ("#e2e5e9" if dark else "#202020")
        field = self.native_field if native else ("#191c21" if dark else "#ffffff")
        for pattern, value in (("*Toplevel.background", bg), ("*Menu.background", bg), ("*Menu.foreground", fg), ("*Menu.activeBackground", "#34699a"), ("*Menu.activeForeground", "#ffffff"), ("*TCombobox*Listbox.background", field), ("*TCombobox*Listbox.foreground", fg), ("*TCombobox*Listbox.selectBackground", "#34699a"), ("*TCombobox*Listbox.selectForeground", "#ffffff")):
            self.root.option_add(pattern, value)
        def walk(widget):
            if isinstance(widget, (tk.Tk, tk.Toplevel)):
                widget.configure(background=bg)
            elif isinstance(widget, tk.Menu):
                widget.configure(background=bg, foreground=fg, activebackground="#34699a", activeforeground="#ffffff")
            elif isinstance(widget, ttk.Combobox):
                try:
                    pop = widget.tk.call("ttk::combobox::PopdownWindow", str(widget))
                    widget.tk.call(pop + ".f.l", "configure", "-background", field, "-foreground", fg, "-selectbackground", "#34699a", "-selectforeground", "#ffffff")
                except tk.TclError:
                    pass
            for child in widget.winfo_children():
                walk(child)
        walk(self.root)
