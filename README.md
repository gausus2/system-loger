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

Current version: **0.1.35** (2026-12-13).

Stable development milestone, with user-tested core GUI features. Includes local and SSH journals, dynamic user and unit discovery, namespace filtering, text/gzip/native journal files, syntax highlighting, zoom, System Status with severity statistics and an interactive timeline, and optional AI diagnostics through ChatGPT in a browser or the OpenAI API. API analysis has not yet been verified with a funded account. Journal visibility depends on permissions. Debian packaging and formal regression tests remain planned.

## Version history

| Version | Date | Changes |
| --- | --- | --- |
| 0.1.35 | 2026-12-13 | Use systemctl edit --full for full unit editing, rather than --force which permits creating missing units. |
| 0.1.34 | 2026-12-13 | Resolve the default terminal executable and adapt editor launch arguments to the terminal. |
| 0.1.33 | 2026-12-05 | Highlight the double-clicked status report line and clarify mouse navigation instructions. |
| 0.1.32 | 2026-12-05 | Jump directly from repeated messages and their timestamps in System Status or User Status to the first journal occurrence. |
| 0.1.31 | 2026-12-04 | Separate boot markers into an aligned timeline strip with time labels and clickable date/time. |
| 0.1.30 | 2026-12-04 | Add green estimated boot-time markers to System Status and User Status timelines. |
| 0.1.29 | 2026-12-04 | Install a bundled application icon in the desktop icon theme and register it in the application menu. |
| 0.1.28 | 2026-12-04 | Add Find (Ctrl+F), literal search, Next/Previous, Mark all and Match case in the displayed log. Rename Search / regex to Filter / regex. |
| 0.1.27 | 2026-12-04 | Add fixed column headings above the main journal view, adapting to Boot time and User selection. |
| 0.1.26 | 2026-12-04 | Format boot time as HHHH:MM:SS.ffffff, retaining microsecond precision and timeline navigation. |
| 0.1.25 | 2026-12-04 | Add optional monotonic boot-time timestamps with microsecond precision to journal lines. |
| 0.1.24 | 2026-12-04 | Include PID and unit metadata in status scans so timeline sender labels match the main journal. |
| 0.1.23 | 2026-12-04 | Automatically adjust journal filters and load a short interval for missing timeline messages. |
| 0.1.22 | 2026-12-04 | Add User Status with UID-filtered statistics, timeline, and AI Diagnostics. |
| 0.1.21 | 2026-12-04 | Discover User units by streaming UID-filtered journal JSON metadata instead of field enumeration. |
| 0.1.20 | 2026-12-04 | Fix User source unit discovery and filtering across system and user journal fields, retaining selected UID. |
| 0.1.19 | 2026-12-04 | Remove 80% and 90% GUI scaling presets; custom scaling remains available. |
| 0.1.18 | 2026-12-04 | Allow custom GUI scaling from 75% to 200% in the editable dropdown. |
| 0.1.17 | 2026-12-04 | Add 80% and 90% GUI scaling options. |
| 0.1.16 | 2026-12-04 | Add persistent GUI scaling, GUI/log font sizes, display information and optional system-theme toolbar icons. |
| 0.1.15 | 2026-12-04 | Color severity shortcut hints and emphasize the displayed entry count in the status bar. |
| 0.1.14 | 2026-12-04 | Move Open log above Source and the active host indicator to the bottom status bar. |
| 0.1.13 | 2026-12-04 | Remove File from selectable source choices; Open log still activates File mode automatically. |
| 0.1.12 | 2026-12-04 | Prefer Debian/Ubuntu system default terminal with a single command argument; remove session and output redirection from terminal launch. |
| 0.1.11 | 2026-12-04 | Pass service edit commands directly to the default terminal launcher and suppress Python SyntaxWarning in its child environment. |
| 0.1.10 | 2026-12-04 | Use the preferred desktop/system terminal launcher rather than selecting a terminal emulator by name. |
| 0.1.09 | 2026-12-04 | Prefer direct XFCE terminal launch and display terminal startup diagnostics. |
| 0.1.08 | 2026-12-04 | Add confirmed interactive service editing with systemctl edit and edit --force on local and SSH hosts. |
| 0.1.07 | 2026-12-04 | Fix forward and backward severity navigation across adjacent entries with the same priority. |
| 0.1.06 | 2026-12-04 | Add i/I navigation for journal NOTICE priority and persistent shortcut hints in log footers. |
| 0.1.05 | 2026-12-04 | Add lnav-style keyboard navigation between displayed errors and warnings. |
| 0.1.04 | 2026-12-04 | Share mouse/keyboard zoom and main log syntax highlighting in unit status and journal windows; display journal priorities. |
| 0.1.03 | 2026-12-04 | Fix context menu lifetime; remember successful SSH connections and allow reconnecting or removing them from the SSH menu. |
| 0.1.02 | 2026-12-04 | Right-click system journal entries to inspect current unit status and all retained unit journal entries on the same host. |
| 0.1.01 | 2026-12-04 | Preserve the current milestone; add version, date, installed commit and revision-specific README link to Settings. |
| 0.1.0 | Initial prototype | Initial journal viewer and subsequent development leading to the first numbered milestone. |

Increment the final two-digit version component for each subsequent version (0.1.02, 0.1.03, etc.). Update the version date and short change description in the application and this history. The installer records the actual Git commit and its date.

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


## Optional AI Diagnostics (OpenAI)

After a System Status scan, click **AI Diagnostics**, review/edit the report, and explicitly confirm sending it to OpenAI. Results appear in the application. AI suggestions are never executed automatically. Report redaction is best-effort; manually remove any sensitive data before sending. The report contains summary statistics and selected messages, not the complete journal.

Configure your own API key, model and response language under **Settings → AI Diagnostics**. The key is session-only by default; optional desktop keyring persistence requires `secret-tool` and a working Secret Service. `OPENAI_API_KEY` is also supported. No API key belongs in this repository. API usage is billed separately to each user's own OpenAI account. No API request is made without explicit confirmation. The core log viewer requires no API key or online AI service.

### ChatGPT in your browser (no API key)

In AI Diagnostics, review/edit the report and choose **Open ChatGPT (browser)**. The application copies the report and analysis instructions to your clipboard and opens ChatGPT. Paste and submit yourself. No API request is made, and no journal data is included in the browser URL. ChatGPT account limits apply. API analysis remains available separately.

## Unit inspection

Right-click an entry associated with a systemd system unit in System or Kernel journal mode to show its current status or all retained journal entries for that unit. The detail window uses the displayed entry's host and journal namespace; the main filters remain unchanged. Unit names come from journal metadata, not message text. User and File modes do not offer system-unit inspection. Commands are read-only; a nonzero systemctl status exit code may indicate an inactive or missing unit rather than a transport error.

## Saved SSH connections

The SSH menu remembers successful connections (host/user and optional port) in `$XDG_CONFIG_HOME/system-loger/ssh-connections.json`, defaulting to `~/.config/system-loger/ssh-connections.json`. Select a saved connection to reconnect, choose New SSH connection to add another, or use Remove saved connection. No passwords or private keys are stored. Previously used connections must be entered once after upgrading.

Unit detail windows support Ctrl+mouse wheel, Ctrl+plus/minus and Ctrl+0, sharing the main log font size. Unit journal details use the same formatted journal entries, severity metadata and syntax highlighting as the main log. Unit status retains systemctl's text output with heuristic highlighting. Colors and the selected log theme are inherited when the detail window opens.

### Severity navigation

With focus in the log text, press `e` for the next error, `E` (Shift+e) for the previous error, `w` for the next warning or `W` (Shift+w) for the previous warning. Press `i` / `I` (Shift+i) for the next / previous NOTICE entry (journal priority 5). The shortcuts are shown in the footer. NOTICE navigation requires journal priority metadata, not plain text or systemctl status output. Navigation uses displayed severity tags, including adjacent lines, and does not wrap or change filters. Journal views use effective journal priorities; plain text and systemctl status use heuristic severity. Main log auto refresh pauses when navigating. Shortcuts do not apply to input fields.

### Optional service editing

Right-click a system service journal entry and choose **Edit service (override)** or **Edit service (--full)**. After confirmation, System Loger opens an interactive terminal on the same host, using sudo for local/non-root SSH connections and direct systemctl for explicit root SSH connections. The override option edits a drop-in; --full edits the complete unit, creating a full replacement under /etc/systemd/system when the original is a vendor unit. Existing drop-ins are not removed. Neither option uses --force. System Loger does not automatically restart the service. Cancel in the editor without saving to discard changes. Requires a configured default terminal launcher and appropriate authorization. Debian/Ubuntu resolves the x-terminal-emulator system alternative to its actual executable and adapts command arguments to common terminal emulators; xdg-terminal-exec and XFCE's exo-open are fallbacks when unavailable. Monitoring remains read-only by default.

The Source menu offers System, Kernel and User. Use **Open log** to select a file; Source then displays File automatically. Select a journal source again to return to journal mode.

### Display and icons

Settings provides GUI and log themes, GUI/log font sizes (System or 8–24 pt), GUI scaling (Auto, presets or any whole percentage from 75–200%) and system icons (System or None). Auto uses Tk's startup DPI; manual percentages are relative to 96 DPI. Tk scaling affects point-sized fonts; fixed pixel dimensions and per-monitor DPI changes are not fully handled by Tk 8.6. Settings displays screen size and effective Tk DPI/scaling. Ctrl+0 resets log zoom to the selected default. Small toolbar icons use the detected desktop icon theme via GTK 3 if its Python bindings are already installed, otherwise a best-effort PNG lookup. Missing icons fall back to text-only buttons. No new required packages.

### User Status

User Status reuses System Status with an independent user selector, initially using the selected user from the main window if available. Select an account to filter by journal `_UID`, or All users for all accessible records (same scope as Source: User / All users). Includes the same periods, severity counts, timeline, repeated messages and AI Diagnostics. Current failed user units are checked only for a selected account matching the local or SSH login UID and when its user manager is accessible; other accounts are explicitly marked as not checked. Timeline jumps automatically load the required host, namespace and User selection if needed. System Status is unchanged.

Timeline double-click first searches the displayed journal. If missing, it selects the captured host and namespace, clears restrictive filters, loads approximately one minute either side of the first occurrence, and retries after rendering. System Status can fall back to User / All users to include accessible user-journal records. This changes the main window filters and stops auto refresh; it does not modify journal files.

**Boot time:** Toggle the checkbox to show the journal's `__MONOTONIC_TIMESTAMP` as hours:minutes:seconds and six fractional digits (HHHH:MM:SS.ffffff; hours continue beyond 24) at the far left of each journal entry, before the existing date/time. This is the recorded monotonic receipt time for that entry's boot (microseconds, not nanoseconds; suspend time is excluded). Works with local and SSH journals and binary journal files; plain text logs are unchanged. Unit journal windows use the setting when opened. Timeline jumps work with or without the prefix. Default is off.

The main log view has a fixed header above the scrolling text. It follows the displayed journal format (including optional boot time and user prefix), horizontal scrolling, theme and log font size. Plain text files show a generic header. The header is not included in copied/exported log entries or severity counts.

### Find in log

Use **Find** in the status bar or **Ctrl+F** to open a non-modal search window. Typing literal text jumps to the first match. Next/Previous wrap around the displayed log; Enter/Shift+Enter navigate, Mark all highlights matches, Match case is optional, and Escape closes the window and removes highlighting. Opening Find stops auto refresh. Find searches only the currently displayed text without changing journal filters or re-reading the journal. The upper Filter / regex field remains a journal/file filter.

The installer registers System Loger in the desktop application menu (System category) and installs its own SVG icon in `/usr/local/share/icons/hicolor/scalable/apps/`. The desktop entry uses `Icon=system-loger`. No additional packages are required for installation.

Status timelines show green Boot (approx.) markers for boot IDs present in the scanned records. Boot time is estimated from the earliest available monotonic timestamp for each boot and its corresponding wall-clock timestamp. Clock changes, suspend and missing early records can affect the estimate. Clicking an interval also lists the boot times within it. Boot markers do not contribute to warning/error totals. User Status can only detect boots represented in the selected user's accessible journal records.

The boot timeline is displayed in a separate strip below the error/warning chart, using the same time axis. Marker labels show HH:MM:SS where space permits; clicking a green marker shows its full estimated boot date/time. This leaves the existing severity aggregation and click-to-inspect behavior unchanged.

Double-click any message or its timestamp in the TOP 30 REPEATED ERROR / WARNING MESSAGES section of System Status or User Status to jump to its first occurrence within the scanned period. The existing timeline jump logic automatically adjusts the main journal filters and loads the required interval when necessary.
