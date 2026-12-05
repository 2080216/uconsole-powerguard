#!/bin/bash
# Usage: sudo ./install.sh [--with-battlog]
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
cd "$(dirname "$0")"
command -v i2cget >/dev/null || apt-get install -y i2c-tools
ls /sys/bus/i2c/devices/*-0034/name >/dev/null 2>&1 && grep -q axp /sys/bus/i2c/devices/*-0034/name \
  || { echo "No AXP PMIC found at 0x34 - is this a uConsole?"; exit 1; }
install -m 755 uconsole-powerguard.py /usr/local/bin/uconsole-powerguard.py
[ -f /etc/default/uconsole-powerguard ] || install -m 644 uconsole-powerguard.conf /etc/default/uconsole-powerguard
install -m 644 systemd/uconsole-powerguard.service /etc/systemd/system/
install -m 755 cpu-boost /usr/local/bin/cpu-boost
install -m 644 systemd/cpu-boost.desktop /usr/share/applications/cpu-boost.desktop
python3 -c "import PyQt6.QtWidgets" 2>/dev/null || apt-get install -y python3-pyqt6
install -m 755 cpu-boost-tray /usr/local/bin/cpu-boost-tray
install -m 644 systemd/cpu-boost-tray.desktop /etc/xdg/autostart/cpu-boost-tray.desktop
if [ "$1" = "--with-battlog" ]; then
  install -m 755 extras/battlog.sh /usr/local/bin/battlog.sh
  install -m 644 extras/battlog.service /etc/systemd/system/
  systemctl daemon-reload; systemctl enable --now battlog.service
fi
systemctl daemon-reload
systemctl enable uconsole-powerguard.service
systemctl restart uconsole-powerguard.service
sleep 2
journalctl -u uconsole-powerguard -n 3 --no-pager -o cat
echo "Installed. Config: /etc/default/uconsole-powerguard"
