#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python3 -m compileall -q system_loger
sudo apt-get install -y python3-tk
sudo install -d /opt/system-loger/system_loger /usr/local/bin /usr/local/share/applications
sudo install -m 644 system_loger/*.py /opt/system-loger/system_loger/
# Record the installed source revision, not the current checkout at GUI runtime.
if git rev-parse --verify HEAD >/dev/null 2>&1; then
    commit=$(git rev-parse HEAD)
    commit_date=$(git show -s --format=%cs HEAD)
else
    commit="unknown"
    commit_date="unknown"
fi
printf '%s\n%s\n' "$commit" "$commit_date" | sudo tee /opt/system-loger/system_loger/build-info.txt >/dev/null

sudo install -m 755 launcher /usr/local/bin/system-loger
sudo install -D -m 644 system-loger.svg /usr/local/share/icons/hicolor/scalable/apps/system-loger.svg
sudo install -m 644 system-loger.desktop /usr/local/share/applications/system-loger.desktop
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    sudo gtk-update-icon-cache -f -t /usr/local/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    sudo update-desktop-database /usr/local/share/applications || true
fi
echo "Installed. Run system-loger as your normal user."
