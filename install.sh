#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python3 -m compileall -q system_loger
sudo apt-get install -y python3-tk
sudo install -d /opt/system-loger/system_loger /usr/local/bin /usr/local/share/applications
sudo install -m 644 system_loger/*.py /opt/system-loger/system_loger/
sudo install -m 755 launcher /usr/local/bin/system-loger
sudo install -m 644 system-loger.desktop /usr/local/share/applications/system-loger.desktop
echo "Installed. Run system-loger as your normal user."
