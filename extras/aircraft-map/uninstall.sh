#!/bin/bash
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
CONF=/usr/local/share/tar1090/html/config.js
rm -f /usr/local/bin/aircraft-map /usr/share/applications/aircraft-map.desktop
if [ -f "$CONF" ] && grep -q "aircraft-map: live receiver" "$CONF"; then
  sed -i '/--- uconsole-powerguard aircraft-map: live receiver/,/--- end aircraft-map live gps ---/d' "$CONF"
fi
sed -i 's# --net-connector 127.0.0.1,2947,gpsd_in##' /etc/default/readsb 2>/dev/null || true
systemctl is-active --quiet readsb && systemctl restart readsb || true
echo "Aircraft Map removed (readsb boot setting left as is: systemctl enable readsb to restore)."
