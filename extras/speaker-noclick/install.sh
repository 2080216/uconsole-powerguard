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

# Something other than PipeWire holding the speaker directly leaves PipeWire with only
# "Dummy Output" (no sound at all). Seen: the fluidsynth user service, which Debian
# enables by default when it comes in as a dependency (e.g. of ScummVM).
seen=" "
for fd in /proc/[0-9]*/fd/*; do
  case "$(readlink "$fd" 2>/dev/null)" in /dev/snd/pcmC*p) ;; *) continue ;; esac
  pid=${fd#/proc/}; pid=${pid%%/*}
  comm=$(cat /proc/$pid/comm 2>/dev/null || true)
  case "$comm" in pipewire*|wireplumber|"") continue ;; esac
  case "$seen" in *" $pid "*) continue ;; esac; seen="$seen$pid "
  echo "WARNING: '$comm' (pid $pid) has the sound card open directly, so PipeWire can't use it."
  if [ "$comm" = fluidsynth ]; then
    echo "  fix: systemctl --user disable --now fluidsynth && systemctl --user mask fluidsynth && systemctl --user restart wireplumber"
  fi
done
