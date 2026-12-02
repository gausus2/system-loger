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

Initial project planning. Version 0.1.0 is the first implementation milestone, not a released or tested application.

## License

GPL-3.0. Original reused code remains subject to its existing copyright and license notices.
