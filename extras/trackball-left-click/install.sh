#!/bin/bash
# Make the uConsole trackball press a left click (it sends middle click by default).
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
cd "$(dirname "$0")"
install -m 644 70-uconsole-trackball.hwdb /etc/udev/hwdb.d/70-uconsole-trackball.hwdb
systemd-hwdb update
udevadm trigger --subsystem-match=input --action=change
echo "Done: trackball press = left click (applies now and after reboot)."
