# System Loger

Advanced lightweight Linux system log monitor — standalone Python 3 / Tkinter application.

## Design requirements

- System, kernel and user journals, systemd unit logs, journal namespaces and ordinary log files.
- Boot, time, priority, unit and text filters; live monitoring with pause/resume.
- Every log view and detail window must support selecting and copying text, Ctrl+C, Ctrl+A, right-click Copy and Copy All. Tables must support copying selected rows and all visible filtered rows as plain text.
- Read-only monitoring by default; no root GUI requirement.
- Responsive UI with bounded log history and background readers.
- Light/dark themes, saved filters and plain-text export.
- Minimal dependencies; no web server or database.
- Debian package and regression tests before stable release.

## Architecture

Reuse only relevant, tested log-reading, timestamp, priority, unit-type and highlighting logic from [gausus2/system-monitoring-center](https://github.com/gausus2/system-monitoring-center). Build the UI independently. Preserve copyright and GPL-3.0 notices when reusing code.

## Status

Version 0.1.0 is an initial runnable prototype, not yet GUI-tested. It includes system/kernel/user journal queries, namespace/unit/boot/time/priority filters, regex search, text and gzip log files, copy and export, and optional three-second refresh. True streaming live follow, full application themes, detail views, saved profiles, file boot filters and Debian packaging are planned. Journal priority filtering uses native journal metadata; embedded WARP levels are currently used for display. File mode uses only the file, search and line-count settings.

## Install (Ubuntu / Debian)

```bash
git clone https://github.com/gausus2/system-loger.git
cd system-loger
bash install.sh
system-loger
```

Run the GUI as your ordinary user. Journal visibility depends on existing permissions. The installer checks Python syntax, installs python3-tk and copies the application to /opt/system-loger, with a launcher in /usr/local/bin and a desktop menu entry.

## Update

```bash
git pull
bash install.sh
```

Close the application before updating.

## License

GPL-3.0. Original reused code remains subject to its existing copyright and license notices.
