"""Small desktop icons; use GTK icon lookup if available, otherwise PNG files."""
import os
import subprocess
from pathlib import Path
import tkinter as tk

def icon_theme():
    for cmd in (["xfconf-query", "-c", "xsettings", "-p", "/Net/IconThemeName"],
                ["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"]):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=1)
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip().strip("'\"")
        except (OSError, subprocess.SubprocessError):
            pass
    return "hicolor"

class Icons:
    def __init__(self, root):
        self.root = root
        self.theme = icon_theme()
        self.cache = {}
        self.gtk_theme = None
        self.gtk = None
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
            self.gtk = Gtk
            self.gtk_theme = Gtk.IconTheme.new()
            self.gtk_theme.set_custom_theme(self.theme)
        except (ImportError, ValueError, RuntimeError):
            pass

    def get(self, name, size):
        key = (name, size)
        if key in self.cache:
            return self.cache[key]
        image = None
        if self.gtk_theme is not None:
            try:
                import base64
                pixbuf = self.gtk_theme.load_icon(name, size, self.gtk.IconLookupFlags.FORCE_SIZE)
                ok, data = pixbuf.save_to_bufferv("png", [], [])
                if ok:
                    image = tk.PhotoImage(master=self.root, data=base64.b64encode(data))
            except Exception:
                pass
        if image is None:
            # PNG-only fallback, without mandatory GTK/Pillow dependencies.
            roots = [Path.home() / ".icons", Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "icons"]
            roots += [Path(p) / "icons" for p in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if p]
            for theme in dict.fromkeys((self.theme, "hicolor", "Adwaita")):
                if image is not None:
                    break
                for root in roots:
                    for dimension in (size, 16, 24, 32, 48):
                        for category in ("actions", "devices", "apps", "status", "places"):
                            path = root / theme / f"{dimension}x{dimension}" / category / (name + ".png")
                            if path.is_file():
                                try:
                                    image = tk.PhotoImage(master=self.root, file=str(path))
                                    factor = max(1, round(max(image.width(), image.height()) / size))
                                    if factor > 1:
                                        image = image.subsample(factor, factor)
                                except tk.TclError:
                                    image = None
                                if image is not None:
                                    break
                        if image is not None:
                            break
                    if image is not None:
                        break
        self.cache[key] = image
        return image
