#!/bin/bash
# Speaker click fix for PipeWire + WirePlumber >= 0.5. Run as your NORMAL user (no sudo).
set -e
[ "$(id -u)" = 0 ] && { echo "run as your desktop user, not root"; exit 1; }
cd "$(dirname "$0")"
command -v wireplumber >/dev/null || { echo "WirePlumber not found (PipeWire required)"; exit 1; }
install -Dm644 51-uconsole-speaker-no-suspend.conf ~/.config/wireplumber/wireplumber.conf.d/51-uconsole-speaker-no-suspend.conf
install -Dm644 uconsole-speaker-keepalive.service ~/.config/systemd/user/uconsole-speaker-keepalive.service
systemctl --user daemon-reload
systemctl --user enable uconsole-speaker-keepalive.service
systemctl --user restart wireplumber   # also triggers the keepalive
sleep 6
grep -h "^state" /proc/asound/card*/pcm*p/sub0/status 2>/dev/null | grep -q RUNNING \
  && echo "OK: speaker output is open and streaming silence" \
  || echo "Installed, but no output is RUNNING yet - see README troubleshooting"
