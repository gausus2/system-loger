"""Read-only SSH transport using the user's existing OpenSSH configuration."""
import re
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import threading
from contextlib import contextmanager

def target(host, port):
    host = host.strip()
    if not re.fullmatch(r"(?:[A-Za-z0-9_.-]+@)?(?:[A-Za-z0-9_.-]+|\[[0-9A-Fa-f:]+\]|[0-9A-Fa-f:]+)", host) or host.startswith("-"):
        raise ValueError("Use hostname, IP or user@host")
    port = int(port) if str(port).strip() else None
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid SSH port")
    return host, port

def command(connection, argv):
    if connection is None:
        return list(argv)
    host, port = connection
    cmd = ["ssh", "-T", "-o", "BatchMode=yes", 
           "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2"]
    if port is not None:
        cmd += ["-p", str(port)]
    return cmd + ["--", host, shlex.join(argv)]

def run(connection, argv, timeout=30):
    return subprocess.run(command(connection, argv), capture_output=True, text=True,
                          errors="replace", timeout=timeout)

@contextmanager
def stream(connection, argv, timeout=120):
    """Yield stdout lines without buffering the journal or blocking on stderr."""
    cmd = command(connection, argv)
    with tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=stderr,
                                   text=True, errors="replace")
        expired = threading.Event()
        def stop():
            if process.poll() is None:
                expired.set()
                process.kill()
        timer = threading.Timer(timeout, stop)
        timer.daemon = True
        timer.start()
        try:
            state = {}
            yield process.stdout, state
            rc = process.wait()
            if expired.is_set():
                raise subprocess.TimeoutExpired(cmd, timeout)
            stderr.seek(0)
            notice = stderr.read(65536).decode("utf-8", errors="replace").strip()
            state["stderr"] = notice
            state["returncode"] = rc
            if rc and not (rc == 1 and any(a.startswith("--grep=") for a in argv) and not notice):
                raise RuntimeError(notice or f"Command failed (exit {rc})")
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()


def namespaces(connection):
    script = 'for p in /var/log/journal/*.* /run/log/journal/*.*; do if test -d "$p"; then printf "%s\\n" "${p##*/}"; fi; done'
    result = run(connection, ["sh", "-c", script], timeout=12)
    found = set()
    if result.returncode == 0:
        for line in result.stdout.splitlines():
            match = re.fullmatch(r"[0-9a-fA-F]{32}\.([A-Za-z0-9_.-]+)", line)
            if match:
                found.add(match.group(1))
    result = run(connection, ["systemctl", "list-units", "--all", "--type=service",
                              "--plain", "--no-legend", "systemd-journald@*.service"], timeout=12)
    if result.returncode == 0:
        for line in result.stdout.splitlines():
            parts = line.split()
            if parts:
                match = re.fullmatch(r"systemd-journald@([A-Za-z0-9_.-]+)\.service", parts[0])
                if match:
                    found.add(match.group(1))
    return sorted(found, key=str.casefold)

# Remember only validated host/user and port; never store SSH credentials.
CONNECTIONS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "system-loger" / "ssh-connections.json"

def load_connections():
    try:
        data = json.loads(CONNECTIONS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    connections = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        try:
            connection = target(entry.get("host", ""), entry.get("port") or "")
        except (ValueError, TypeError, AttributeError):
            continue
        if connection not in connections:
            connections.append(connection)
    return connections

def save_connections(connections):
    CONNECTIONS.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONNECTIONS.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump([{"host": host, "port": port} for host, port in connections], stream, indent=2)
            stream.write("\n")
            stream.flush()
            temporary.replace(CONNECTIONS)
        finally:
            temporary.unlink(missing_ok=True)
