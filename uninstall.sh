#!/bin/bash
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
for s in uconsole-powerguard battlog; do
  systemctl disable --now $s.service 2>/dev/null || true
  rm -f /etc/systemd/system/$s.service
done
rm -f /usr/local/bin/uconsole-powerguard.py /usr/local/bin/battlog.sh /usr/local/bin/cpu-boost /usr/share/applications/cpu-boost.desktop /usr/local/bin/cpu-boost-tray /etc/xdg/autostart/cpu-boost-tray.desktop
rm -rf /var/lib/uconsole-powerguard
echo "(The speaker click extra is per-user: run extras/speaker-noclick/uninstall.sh as your normal user.)"
systemctl daemon-reload
echo "Removed. Config left at /etc/default/uconsole-powerguard; PMIC settings revert on next full power loss."
