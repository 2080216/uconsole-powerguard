#!/bin/bash
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
rm -f /etc/udev/hwdb.d/70-uconsole-trackball.hwdb
systemd-hwdb update
udevadm trigger --subsystem-match=input --action=change
echo "Removed: trackball press is a middle click again."
