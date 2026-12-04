#!/bin/bash
set -e
systemctl --user disable uconsole-speaker-keepalive.service 2>/dev/null || true
rm -f ~/.config/wireplumber/wireplumber.conf.d/51-uconsole-speaker-no-suspend.conf \
      ~/.config/systemd/user/uconsole-speaker-keepalive.service
systemctl --user daemon-reload; systemctl --user restart wireplumber
echo "Speaker click fix removed."
