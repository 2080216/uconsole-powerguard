#!/bin/bash
# Aircraft map extra: readsb + tar1090 following your live GPS, plus an on-demand launcher.
# Usage: sudo ./install.sh [--disable-readsb-boot]
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
cd "$(dirname "$0")"
TS=$(date +%F-%H%M%S)
CONF=/usr/local/share/tar1090/html/config.js

if ! readsb --version 2>&1 | grep -q wiedehopf || [ ! -f /etc/default/readsb ]; then
  echo "readsb (wiedehopf) not found. Install it first:"
  echo "  https://github.com/wiedehopf/adsb-scripts/wiki/Automatic-installation-for-readsb"; exit 1
fi
if [ ! -f "$CONF" ]; then
  echo "tar1090 not found. Install it first (it can be installed while readsb is stopped):"
  echo "  wget -O /tmp/tar1090.sh https://raw.githubusercontent.com/wiedehopf/tar1090/master/install.sh"
  echo "  sudo bash /tmp/tar1090.sh /run/readsb"; exit 1
fi
command -v gpspipe >/dev/null || echo "Note: gpsd not found - the map works, but without live GPS."

# 1. readsb: read the receiver position from gpsd
if ! grep -q "gpsd_in" /etc/default/readsb; then
  cp /etc/default/readsb /etc/default/readsb.bak-$TS
  sed -i 's#^NET_OPTIONS="\(.*\)"#NET_OPTIONS="\1 --net-connector 127.0.0.1,2947,gpsd_in"#' /etc/default/readsb
  echo "readsb: added gpsd input"
fi

# 2. tar1090: move the receiver marker with the GPS (config.js survives tar1090 updates)
if grep -q "onLocationChange({ coords" "$CONF"; then
  echo "tar1090: live GPS snippet already present"
else
  cp "$CONF" "$CONF.bak-$TS"; [ -n "$(tail -c1 "$CONF")" ] && echo >> "$CONF"; cat tar1090-live-gps.js >> "$CONF"
  echo "tar1090: added live GPS snippet"
fi

# 3. launcher + menu entry
install -m 755 aircraft-map /usr/local/bin/aircraft-map
cat > /usr/share/applications/aircraft-map.desktop <<DESK
[Desktop Entry]
Type=Application
Name=Aircraft Map
Comment=Live ADS-B aircraft map (readsb + tar1090) following your GPS
Exec=/usr/local/bin/aircraft-map
Icon=airplane-mode
Terminal=false
Categories=Network;HamRadio;
StartupWMClass=aircraft-map
DESK

# 4. optional: keep readsb from grabbing the SDR at boot (launcher starts it on demand)
if [ "$1" = "--disable-readsb-boot" ]; then systemctl disable --now readsb; echo "readsb: disabled at boot"; fi
systemctl is-active --quiet readsb && systemctl restart readsb
echo "Done. Open 'Aircraft Map' from the menu (close SDR apps first)."
